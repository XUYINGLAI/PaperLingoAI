"""阅读服务：论文详情/内容/目录/图片/进度的组装与媒体签名 URL。"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.media import media_url
from app.core.storage import storage
from app.models import (
    DocumentBlock, FigureAsset, Job, Paper, PaperSection, ReadingProgress,
    TranslationSegment, User,
)


def effective_title(paper: Paper) -> str | None:
    """有效标题（CR-001）：display_title 去空白后非空则用它，否则用解析标题。

    二者都为空时返回 None；展示层（前端）负责显示“未命名论文”。
    """
    display = (paper.display_title or "").strip()
    return display or paper.title


def display_status(paper: Paper) -> str:
    """由导入/解析/翻译状态推导展示状态（不落库）。

    CR-006：vocabulary 维度停用——不再返回 vocabulary，也不参与
    ready/partial 判定；翻译成功/部分成功即可读，不等待词汇提取。
    """
    if paper.parse_status == "failed":
        return "failed"
    if paper.source_type == "url" and not paper.storage_key:
        return "importing"
    if paper.parse_status in ("queued", "running"):
        return "parsing"
    if paper.translation_status in ("queued", "running"):
        return "translating"
    if paper.translation_status == "failed":
        return "failed"
    if paper.translation_status == "partial":
        return "partial"
    if paper.parse_status == "succeeded":
        return "ready"
    return "parsing"


def _stage_percent(status: str) -> int:
    return {
        "not_started": 0, "queued": 10, "running": 50,
        "succeeded": 100, "partial": 100, "failed": 100,
    }.get(status, 0)


def progress_of(paper: Paper) -> dict:
    parse = _stage_percent(paper.parse_status)
    translation = _stage_percent(paper.translation_status)
    # CR-006：vocabulary 不参与总体进度；字段保留兼容（新论文为 0/旧值）
    vocabulary = _stage_percent(paper.vocabulary_status)
    overall = round(5 + 0.35 * parse + 0.60 * translation)
    return {
        "overall": min(100, overall),
        "parse": parse,
        "translation": translation,
        "vocabulary": vocabulary,
    }


def _latest_job(session: Session, paper_id: UUID, job_type: str) -> Job | None:
    return session.execute(
        select(Job).where(Job.paper_id == paper_id, Job.job_type == job_type)
        .order_by(Job.created_at.desc()).limit(1)
    ).scalars().first()


def _job_brief(job: Job | None) -> dict | None:
    """任务摘要（契约 §8.3）：失败/取消且带 error_code 时附 error，其余为 null。"""
    if job is None:
        return None
    error = None
    if job.status in ("failed", "canceled") and job.error_code:
        error = {"code": job.error_code, "message": job.error_message or ""}
    return {
        "id": str(job.id), "status": job.status,
        "stage": job.stage, "progress": job.progress,
        "error": error,
    }


def serialize_summary(session: Session, paper: Paper) -> dict:
    return {
        "id": str(paper.id),
        # title 为有效标题（显示名优先），display_title 为别名原文（未设置为 null）
        "title": effective_title(paper),
        "display_title": paper.display_title,
        "source_type": paper.source_type,
        "parse_status": paper.parse_status,
        "translation_status": paper.translation_status,
        "vocabulary_status": paper.vocabulary_status,
        "display_status": display_status(paper),
        "readable": paper.parse_status == "succeeded",
        "page_count": paper.page_count,
        "target_language": paper.target_language,
        "progress": progress_of(paper),
        "created_at": paper.created_at.isoformat() if paper.created_at else None,
        "updated_at": paper.updated_at.isoformat() if paper.updated_at else None,
    }


def paper_file_url(paper: Paper, user: User) -> str:
    base = f"/api/v1/papers/{paper.id}/file"
    token = media_url("paper_file", str(paper.id), str(user.id), user.token_version)
    return base + token


def serialize_detail(session: Session, paper: Paper, user: User) -> dict:
    data = serialize_summary(session, paper)
    storage_ready = bool(
        paper.storage_key and storage.exists(paper.storage_key)
    )
    data.update({
        # 解析标题只读，用于追溯与“恢复原始标题”；重命名不会修改它
        "parsed_title": paper.title,
        "authors": paper.authors or [],
        "abstract": paper.abstract,
        "keywords": paper.keywords or [],
        "doi": paper.doi,
        "arxiv_id": paper.arxiv_id,
        "source_url": paper.source_url,
        "original_filename": paper.original_filename,
        "file_size_bytes": paper.file_size_bytes,
        "file_mime": paper.file_mime,
        "storage_ready": storage_ready,
        "file_url": paper_file_url(paper, user) if paper.storage_key else None,
        "document_version": paper.document_version,
        "latest_jobs": {
            # url_import（2026-12-09 新增，附加字段）：URL 导入失败后的重试入口与原因
            "url_import": _job_brief(_latest_job(session, paper.id, "url_import")),
            "parse": _job_brief(_latest_job(session, paper.id, "parse")),
            "translate": _job_brief(_latest_job(session, paper.id, "translate")),
            "vocabulary": _job_brief(_latest_job(session, paper.id, "vocabulary")),
        },
    })
    return data


def serialize_section(session: Session, section: PaperSection) -> dict:
    first_block = session.execute(
        select(DocumentBlock.id)
        .where(DocumentBlock.section_id == section.id)
        .order_by(DocumentBlock.order_index).limit(1)
    ).scalar_one_or_none()
    return {
        "id": str(section.id),
        "parent_id": str(section.parent_id) if section.parent_id else None,
        "section_key": section.section_key,
        "title": section.title,
        "level": section.level,
        "order_index": section.order_index,
        "page_start": section.page_start,
        "page_end": section.page_end,
        "first_block_id": str(first_block) if first_block else None,
    }


def serialize_figure(
    session: Session, figure: FigureAsset, paper: Paper, user: User
) -> dict:
    url = None
    if figure.storage_key:
        url = f"/api/v1/figures/{figure.id}/file" + media_url(
            "figure", str(figure.id), str(user.id), user.token_version
        )
    caption_original = None
    caption_translated = None
    if figure.caption_block_id:
        caption = session.get(DocumentBlock, figure.caption_block_id)
        if caption is not None:
            caption_original = caption.normalized_text or caption.raw_text
            current = session.execute(
                select(TranslationSegment).where(
                    TranslationSegment.block_id == caption.id,
                    TranslationSegment.is_current.is_(True),
                    TranslationSegment.status == "succeeded",
                ).limit(1)
            ).scalars().first()
            if current is not None:
                caption_translated = current.translated_text
    return {
        "id": str(figure.id),
        "block_id": str(figure.block_id),
        "caption_block_id": str(figure.caption_block_id) if figure.caption_block_id else None,
        "url": url,
        "mime_type": figure.mime_type,
        "width": figure.width_px,
        "height": figure.height_px,
        "fig_label": figure.fig_label,
        "page_number": figure.page_number,
        "order_index": figure.order_index,
        "extraction_status": figure.extraction_status,
        "caption_original": caption_original,
        "caption_translated": caption_translated,
        "fallback": {
            "page_number": figure.page_number,
            "pdf_url": paper_file_url(paper, user) if paper.storage_key else None,
        },
    }


def serialize_block(
    block: DocumentBlock,
    *,
    translated_text: str | None,
    figure: dict | None = None,
) -> dict:
    bbox = None
    if block.bbox_x1 is not None:
        bbox = {
            "x1": float(block.bbox_x1), "y1": float(block.bbox_y1),
            "x2": float(block.bbox_x2), "y2": float(block.bbox_y2),
            "unit": block.bbox_unit, "origin": block.bbox_origin,
        }
    return {
        "id": str(block.id),
        "section_id": str(block.section_id) if block.section_id else None,
        "page_number": block.page_number,
        "order_index": block.order_index,
        "block_type": block.block_type,
        "original_text": block.raw_text,
        "translated_text": translated_text,
        "translation_status": block.translation_status,
        "protected_terms": block.protected_terms or [],
        "bbox": bbox,
        "table_data": block.table_data,
        "figure": figure,
    }


def current_translations(
    session: Session, block_ids: list[UUID]
) -> dict[UUID, str]:
    """批量取当前有效译文，避免逐块查询。"""
    if not block_ids:
        return {}
    rows = session.execute(
        select(TranslationSegment.block_id, TranslationSegment.translated_text).where(
            TranslationSegment.block_id.in_(block_ids),
            TranslationSegment.is_current.is_(True),
            TranslationSegment.status == "succeeded",
        )
    ).all()
    return {block_id: text for block_id, text in rows if text}


def list_translations(
    session: Session,
    paper: Paper,
    *,
    section_id: str | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 100,
) -> dict:
    """块级译文视图（含失败/跳过块）。"""
    from app.schemas.common import decode_cursor, encode_cursor

    stmt = select(DocumentBlock).where(DocumentBlock.paper_id == paper.id)
    if section_id:
        try:
            stmt = stmt.where(DocumentBlock.section_id == UUID(section_id))
        except ValueError:
            stmt = stmt.where(DocumentBlock.section_id.is_(None))
    if status:
        stmt = stmt.where(DocumentBlock.translation_status == status)
    stmt = stmt.order_by(DocumentBlock.order_index.asc())
    rows = session.execute(stmt).scalars().all()

    start = 0
    if cursor:
        raw = decode_cursor(cursor)
        for index, block in enumerate(rows):
            if f"{block.order_index}|{block.id}" == raw:
                start = index + 1
                break
    page = rows[start:start + limit]
    has_more = len(rows) > start + limit
    next_cursor = None
    if has_more and page:
        last = page[-1]
        next_cursor = encode_cursor(f"{last.order_index}|{last.id}")

    translations = current_translations(session, [b.id for b in page])
    items = []
    for block in page:
        current = translations.get(block.id)
        latest_segment = session.execute(
            select(TranslationSegment).where(
                TranslationSegment.block_id == block.id
            ).order_by(TranslationSegment.created_at.desc()).limit(1)
        ).scalars().first()
        items.append({
            "block_id": str(block.id),
            "order_index": block.order_index,
            "status": block.translation_status,
            "original_text": block.raw_text,
            "translated_text": current,
            "model": latest_segment.model if latest_segment else None,
            "error_code": latest_segment.error_code if latest_segment else None,
            "updated_at": (
                latest_segment.created_at.isoformat() if latest_segment else None
            ),
        })
    return {"items": items, "next_cursor": next_cursor, "has_more": has_more}


def list_content(
    session: Session,
    paper: Paper,
    user: User,
    *,
    section_id: str | None = None,
    block_types: str | None = None,
    cursor: str | None = None,
    limit: int = 100,
    include_translation: bool = True,
) -> dict:
    """阅读流：按 order_index 升序分页，附带图片与当前译文。"""
    from app.core.errors import AppError, PAPER_NOT_PARSED, VALIDATION_ERROR
    from app.schemas.common import decode_cursor, encode_cursor

    if paper.parse_status != "succeeded":
        raise AppError(409, PAPER_NOT_PARSED, "论文尚未解析成功")

    stmt = select(DocumentBlock).where(DocumentBlock.paper_id == paper.id)
    if section_id:
        try:
            stmt = stmt.where(DocumentBlock.section_id == UUID(section_id))
        except ValueError:
            raise AppError(400, VALIDATION_ERROR, "section_id 非法")
    if block_types:
        allowed = [t.strip() for t in block_types.split(",") if t.strip()]
        stmt = stmt.where(DocumentBlock.block_type.in_(allowed))
    if cursor:
        raw = decode_cursor(cursor)
        try:
            last_order = int(raw.split("|")[0])
        except (ValueError, IndexError):
            raise AppError(400, "INVALID_CURSOR", "分页游标非法")
        stmt = stmt.where(DocumentBlock.order_index > last_order)
    stmt = stmt.order_by(DocumentBlock.order_index.asc()).limit(limit + 1)
    rows = session.execute(stmt).scalars().all()
    has_more = len(rows) > limit
    page = rows[:limit]

    ids = [block.id for block in page]
    figure_map: dict[UUID, dict] = {}
    if ids:
        figure_rows = session.execute(
            select(FigureAsset).where(FigureAsset.block_id.in_(ids))
        ).scalars().all()
        for figure in figure_rows:
            figure_map[figure.block_id] = serialize_figure(session, figure, paper, user)

    translations = current_translations(session, ids) if include_translation else {}
    items = [
        serialize_block(
            block,
            translated_text=translations.get(block.id) if include_translation else None,
            figure=figure_map.get(block.id),
        )
        for block in page
    ]
    next_cursor = None
    if has_more and page:
        last = page[-1]
        next_cursor = encode_cursor(f"{last.order_index}|{last.id}")
    return {
        "paper_id": str(paper.id),
        "document_version": paper.document_version,
        "items": items,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "meta": {"section_id": section_id, "block_count": len(items)},
    }


def get_outline(session: Session, paper: Paper) -> dict:
    from app.core.errors import AppError, PAPER_NOT_PARSED

    if paper.parse_status != "succeeded":
        raise AppError(409, PAPER_NOT_PARSED, "论文尚未解析成功")
    sections = session.execute(
        select(PaperSection).where(PaperSection.paper_id == paper.id)
        .order_by(PaperSection.order_index.asc())
    ).scalars().all()
    return {
        "paper_id": str(paper.id),
        "sections": [serialize_section(session, section) for section in sections],
    }


def list_figures(
    session: Session,
    paper: Paper,
    user: User,
    *,
    cursor: str | None = None,
    limit: int = 100,
) -> dict:
    from app.core.errors import AppError, PAPER_NOT_PARSED
    from app.schemas.common import decode_cursor, encode_cursor

    if paper.parse_status != "succeeded":
        raise AppError(409, PAPER_NOT_PARSED, "论文尚未解析成功")
    stmt = select(FigureAsset).where(FigureAsset.paper_id == paper.id)
    if cursor:
        raw = decode_cursor(cursor)
        try:
            last_order = int(raw.split("|")[0])
        except (ValueError, IndexError):
            raise AppError(400, "INVALID_CURSOR", "分页游标非法")
        stmt = stmt.where(FigureAsset.order_index > last_order)
    stmt = stmt.order_by(FigureAsset.order_index.asc()).limit(limit + 1)
    rows = session.execute(stmt).scalars().all()
    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = None
    if has_more and page:
        last = page[-1]
        next_cursor = encode_cursor(f"{last.order_index}|{last.id}")
    return {
        "items": [serialize_figure(session, figure, paper, user) for figure in page],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


def upsert_progress(
    session: Session,
    user: User,
    paper: Paper,
    *,
    current_block_id: str | None,
    current_section_id: str | None,
    percent: float | None,
) -> dict:
    """阅读进度 Upsert；块/章节必须属于该论文。"""
    from datetime import datetime, timezone
    from app.core.errors import AppError, VALIDATION_ERROR

    block_uuid = None
    section_uuid = None
    if current_block_id:
        try:
            block_uuid = UUID(current_block_id)
        except ValueError:
            raise AppError(400, VALIDATION_ERROR, "current_block_id 非法")
        block = session.get(DocumentBlock, block_uuid)
        if block is None or block.paper_id != paper.id:
            raise AppError(400, VALIDATION_ERROR, "current_block_id 不属于该论文")
    if current_section_id:
        try:
            section_uuid = UUID(current_section_id)
        except ValueError:
            raise AppError(400, VALIDATION_ERROR, "current_section_id 非法")
        section = session.get(PaperSection, section_uuid)
        if section is None or section.paper_id != paper.id:
            raise AppError(400, VALIDATION_ERROR, "current_section_id 不属于该论文")

    row = session.get(ReadingProgress, (user.id, paper.id))
    if row is None:
        row = ReadingProgress(user_id=user.id, paper_id=paper.id, percent=0)
        session.add(row)
    if current_block_id is not None:
        row.current_block_id = block_uuid
    if current_section_id is not None:
        row.current_section_id = section_uuid
    if percent is not None:
        row.percent = percent
    row.last_read_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(row)
    return progress_payload(paper.id, row)


def get_progress(session: Session, user_id: UUID, paper_id: UUID) -> ReadingProgress | None:
    return session.get(ReadingProgress, (user_id, paper_id))


def progress_payload(paper_id: UUID, progress: ReadingProgress | None) -> dict:
    if progress is None:
        return {
            "paper_id": str(paper_id), "current_block_id": None,
            "current_section_id": None, "percent": 0.0, "last_read_at": None,
        }
    return {
        "paper_id": str(paper_id),
        "current_block_id": str(progress.current_block_id) if progress.current_block_id else None,
        "current_section_id": str(progress.current_section_id) if progress.current_section_id else None,
        "percent": float(progress.percent or 0),
        "last_read_at": progress.last_read_at.isoformat() if progress.last_read_at else None,
    }
