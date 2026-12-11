"""解析服务：调用 DocumentParser，把 ParsedDocument 落为 sections/blocks/figures。"""
from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.services.translation_filter import is_label_fragment
from app.core.storage import storage
from app.models import (
    DocumentBlock, FigureAsset, Job, Paper, PaperSection,
)
from app.parsers.base import ParsedDocument, ParserError, normalize_text
from app.parsers.registry import get_parser
from app.services.jobs import finish_job, set_job_progress

logger = logging.getLogger("paperlingo.parsing")

# 不可翻译块：解析后直接标记 skipped，不进入翻译队列
SKIP_BLOCK_TYPES = {"formula", "code", "reference", "figure", "table", "citation"}
TRANSLATABLE_BLOCK_TYPES = {"heading", "paragraph", "caption", "list", "footnote"}

MIME_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif",
            "image/bmp": "bmp", "image/tiff": "tiff", "image/webp": "webp"}


def _empty_sha() -> str:
    return hashlib.sha256(b"").hexdigest()


def run_parse(session: Session, job: Job) -> Job | None:
    """执行解析任务；成功返回需要入队的下一个任务（翻译），否则 None。"""
    paper = session.get(Paper, job.paper_id)
    if paper is None or not paper.storage_key:
        finish_job(session, job, status="failed", error_code="PERSIST_FAILED",
                   error_message="原始文件不存在")
        if paper is not None:
            paper.parse_status = "failed"
            session.commit()
        return None
    file_path = storage.local_path(paper.storage_key)
    if file_path is None:
        finish_job(session, job, status="failed", error_code="PERSIST_FAILED",
                   error_message="原始文件缺失")
        paper.parse_status = "failed"
        session.commit()
        return None

    set_job_progress(session, job, stage="normalize", progress=10)
    try:
        parser = get_parser(
            filename=paper.original_filename or "",
            mime_type=paper.file_mime or "",
        )
        parsed = parser.parse(file_path, paper_id=paper.id)
    except ParserError as exc:
        logger.warning("解析器错误 paper=%s code=%s", paper.id, exc.code)
        paper.parse_status = "failed"
        finish_job(session, job, status="failed", error_code="PARSE_FAILED",
                   error_message=exc.message)
        return None
    except Exception:
        logger.exception("解析异常 paper=%s", paper.id)
        paper.parse_status = "failed"
        finish_job(session, job, status="failed", error_code="PARSE_FAILED",
                   error_message="解析器内部错误")
        return None

    # 先把图片写入对象存储（DB 事务失败时由清理任务回收孤儿文件）
    set_job_progress(session, job, stage="persist", progress=60)
    figure_files: dict[int, str] = {}
    try:
        for figure in parsed.figures:
            if figure.image_bytes is None or figure.extraction_status == "unavailable":
                continue
            ext = MIME_EXT.get(figure.mime_type or "", "png")
            key = f"figures/{paper.id}/{uuid.uuid4().hex}.{ext}"
            storage.put_bytes(key, figure.image_bytes, figure.mime_type)
            figure_files[figure.anchor_order_index] = key
    except Exception:
        logger.exception("图片落盘失败 paper=%s", paper.id)
        paper.parse_status = "failed"
        finish_job(session, job, status="failed", error_code="PERSIST_FAILED",
                   error_message="图片写入失败")
        return None

    try:
        _persist(session, paper, parsed, figure_files)
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("解析落库失败 paper=%s", paper.id)
        paper.parse_status = "failed"
        session.add(paper)
        finish_job(session, job, status="failed", error_code="PERSIST_FAILED",
                   error_message="解析结果写入失败")
        return None

    # 解析成功：任务收尾，并自动创建翻译任务
    job.progress = 100
    set_job_progress(session, job, stage="persist", progress=100)
    finish_job(session, job, status="succeeded")
    paper.parse_status = "succeeded"
    session.commit()

    next_job = None
    has_translatable = session.execute(
        select(func.count()).select_from(DocumentBlock).where(
            DocumentBlock.paper_id == paper.id,
            DocumentBlock.block_type.in_(TRANSLATABLE_BLOCK_TYPES),
            DocumentBlock.translation_status == "pending",
        )
    ).scalar_one()
    if paper.translation_status in ("not_started",) and has_translatable:
        from app.services.jobs import create_job
        next_job, _created = create_job(session, paper, "translate")
        session.commit()
    return next_job


def _persist(
    session: Session,
    paper: Paper,
    parsed: ParsedDocument,
    figure_files: dict[int, str],
) -> None:
    """单事务替换旧结构；失败回滚，旧版本保持不变。"""
    existing_blocks = session.execute(
        select(func.count()).select_from(DocumentBlock).where(
            DocumentBlock.paper_id == paper.id
        )
    ).scalar_one()
    if existing_blocks:
        paper.document_version = (paper.document_version or 1) + 1
        # 重解析后旧译文/词汇已随旧块失效，阶段回到未开始，由自动链路重新触发
        paper.translation_status = "not_started"
        paper.vocabulary_status = "not_started"

    # 重解析：旧图/块/章节整体删除（译文随块级联删除）
    session.execute(delete(FigureAsset).where(FigureAsset.paper_id == paper.id))
    session.execute(delete(DocumentBlock).where(DocumentBlock.paper_id == paper.id))
    session.execute(delete(PaperSection).where(PaperSection.paper_id == paper.id))

    section_ids: dict[str, uuid.UUID] = {}
    for section in parsed.sections:
        key = section.section_key or ""
        row = PaperSection(
            id=uuid.uuid4(), paper_id=paper.id, parent_id=None,
            section_key=section.section_key, title=section.title,
            level=section.level, order_index=section.order_index,
            page_start=section.page_start, page_end=section.page_end,
        )
        session.add(row)
        section_ids[key] = row.id
    session.flush()

    block_ids: dict[int, uuid.UUID] = {}
    caption_text_by_order: dict[int, str] = {}
    for block in parsed.blocks:
        status = "skipped"
        if (
            block.block_type in TRANSLATABLE_BLOCK_TYPES
            and (block.text or "").strip()
            and not block.extra.get("skip_translation")
            and not is_label_fragment(block.text)
        ):
            status = "pending"
        row = DocumentBlock(
            id=uuid.uuid4(), paper_id=paper.id,
            section_id=section_ids.get(block.section_key or ""),
            page_number=block.page_number,
            order_index=block.order_index,
            block_type=block.block_type,
            raw_text=block.text or None,
            normalized_text=normalize_text(block.text),
            translation_status=status,
            protected_terms=[],
            table_data=block.table_data,
            bbox_x1=block.bbox.x1 if block.bbox else None,
            bbox_y1=block.bbox.y1 if block.bbox else None,
            bbox_x2=block.bbox.x2 if block.bbox else None,
            bbox_y2=block.bbox.y2 if block.bbox else None,
            bbox_unit="pt", bbox_origin="bottom-left",
        )
        session.add(row)
        block_ids[block.order_index] = row.id
        if block.block_type == "caption":
            caption_text_by_order[block.order_index] = block.text
    session.flush()

    page_sizes = {
        item["page"]: item for item in parsed.metadata.get("page_sizes", [])
    }
    for figure in parsed.figures:
        anchor_id = block_ids.get(figure.anchor_order_index)
        if anchor_id is None:
            continue
        caption_id = block_ids.get(figure.caption_order_index) if figure.caption_order_index is not None else None
        storage_key = figure_files.get(figure.anchor_order_index)
        extraction_status = figure.extraction_status
        # 一致性兜底：非 unavailable 必须有文件；否则降级为 unavailable
        if extraction_status != "unavailable" and not storage_key:
            extraction_status = "unavailable"
        page_size = page_sizes.get(figure.page_number, {})
        row = FigureAsset(
            id=uuid.uuid4(), paper_id=paper.id, block_id=anchor_id,
            caption_block_id=caption_id, storage_key=storage_key,
            mime_type=figure.mime_type, width_px=figure.width or None,
            height_px=figure.height or None,
            file_size_bytes=len(figure.image_bytes) if figure.image_bytes else None,
            sha256=figure.sha256 or _empty_sha(),
            page_number=figure.page_number, order_index=figure.anchor_order_index,
            fig_label=figure.label, extraction_source=figure.extraction_source,
            extraction_status=extraction_status,
            bbox_x1=figure.bbox.x1 if figure.bbox else None,
            bbox_y1=figure.bbox.y1 if figure.bbox else None,
            bbox_x2=figure.bbox.x2 if figure.bbox else None,
            bbox_y2=figure.bbox.y2 if figure.bbox else None,
            page_width_pt=page_size.get("width"), page_height_pt=page_size.get("height"),
            dpi=None,
            alt_text=caption_text_by_order.get(figure.caption_order_index)
            if figure.caption_order_index is not None else None,
        )
        session.add(row)

    # 文档头更新（CR-001）：
    # - papers.title 只存解析标题，有非空解析结果时覆盖（用于追溯与提示词上下文）；
    # - display_title 是用户别名，解析/重解析流程永不写入；
    # - arxiv_id/doi 仅在原值为空时用解析结果回填。
    if parsed.title:
        paper.title = parsed.title
    if not paper.arxiv_id and parsed.metadata.get("arxiv_id"):
        paper.arxiv_id = parsed.metadata["arxiv_id"]
    if not paper.doi and parsed.metadata.get("doi"):
        paper.doi = parsed.metadata["doi"]
    # BUG-05：首次解析或重解析都以解析器作者结果为准（重解析时 paper.authors
    # 已有旧值也不能跳过，否则作者元数据会永久停留在旧版本）。
    if parsed.authors and (not paper.authors or existing_blocks):
        paper.authors = parsed.authors
    if not paper.abstract and parsed.abstract:
        paper.abstract = parsed.abstract
    if not paper.keywords and parsed.keywords:
        paper.keywords = parsed.keywords
    if parsed.page_count:
        paper.page_count = parsed.page_count
    paper.parser_name = parsed.parser_name
    paper.parser_version = parsed.parser_version
    paper.doc_metadata = parsed.metadata
    paper.parse_status = "succeeded"
    paper.updated_at = datetime.now(timezone.utc)
