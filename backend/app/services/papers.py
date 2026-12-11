"""论文服务：上传校验、去重、URL 导入、列表、删除。"""
from __future__ import annotations

import hashlib
import io
import logging
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.errors import (
    AppError, FILE_TOO_LARGE, INVALID_FILE, INVALID_TITLE, PAPER_DUPLICATE,
    PAPER_NOT_FOUND, UNSUPPORTED_MEDIA_TYPE,
)
from app.core.storage import storage
from app.models import FigureAsset, Job, Paper, User
from app.parsers.base import ParserError, inspect_pdf_bytes
from app.services.jobs import create_job
from app.services.reading import effective_title, serialize_summary
from app.schemas.common import decode_cursor, encode_cursor

logger = logging.getLogger("paperlingo.papers")

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MB = 1024 * 1024


def _validate_upload(data: bytes) -> tuple[str, str, str, int | None]:
    """魔术字节判定类型 + 大小/页数/加密校验。

    返回 (source_type, ext, mime, page_count)。
    """
    if not data:
        raise AppError(422, INVALID_FILE, "文件为空")
    if data[:5] == b"%PDF-":
        if len(data) > settings.max_pdf_mb * MB:
            raise AppError(413, FILE_TOO_LARGE, "PDF 超过大小限制")
        try:
            pages = inspect_pdf_bytes(data)
        except ParserError as exc:
            raise AppError(422, INVALID_FILE, exc.message)
        if pages > settings.max_pdf_pages:
            raise AppError(422, INVALID_FILE, "PDF 页数超过限制")
        return "pdf", "pdf", "application/pdf", pages
    if data[:2] == b"PK":
        if len(data) > settings.max_docx_mb * MB:
            raise AppError(413, FILE_TOO_LARGE, "DOCX 超过大小限制")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise AppError(415, UNSUPPORTED_MEDIA_TYPE, "仅支持 PDF/DOCX")
        except zipfile.BadZipFile:
            raise AppError(422, INVALID_FILE, "文件损坏")
        return "docx", "docx", DOCX_MIME, None
    raise AppError(415, UNSUPPORTED_MEDIA_TYPE, "仅支持 PDF/DOCX")


MAX_DISPLAY_TITLE_LENGTH = 200


def normalize_display_title(value: str | None) -> str | None:
    """校验并规范化论文显示名（CR-001）。

    - None 表示清除别名，直接返回 None；
    - 字符串去首尾空白后必须 1–200 字符；
    - 禁止 Unicode 控制字符（Cc，含 \\n \\t \\r 等）。
    任何不合法内容统一抛 422 INVALID_TITLE（请求体结构错误另由框架返回 400）。
    """
    if value is None:
        return None
    stripped = value.strip()
    if not stripped or len(stripped) > MAX_DISPLAY_TITLE_LENGTH:
        raise AppError(422, INVALID_TITLE, "论文名称长度必须为 1–200 个字符")
    if any(unicodedata.category(ch) == "Cc" for ch in stripped):
        raise AppError(422, INVALID_TITLE, "论文名称不得包含控制字符")
    return stripped


def create_upload(
    session: Session,
    user: User,
    *,
    filename: str | None,
    data: bytes,
    auto_parse: bool,
    title: str | None,
) -> tuple[Paper, Job | None]:
    source_type, ext, mime, pages = _validate_upload(data)
    # CR-001：上传 title 表单字段是用户显示名，写入 display_title；
    # papers.title 只承接解析器识别出的解析标题（由 _persist 写入）。
    display_title = normalize_display_title(title)
    sha = hashlib.sha256(data).hexdigest()

    existing = session.execute(
        select(Paper).where(
            Paper.user_id == user.id,
            Paper.file_sha256 == sha,
            Paper.deleted_at.is_(None),
        )
    ).scalars().first()
    if existing is not None:
        raise AppError(
            409, PAPER_DUPLICATE, "该文件已上传过",
            {"existing_paper_id": str(existing.id),
             "title": effective_title(existing)},
        )

    paper_id = uuid4()
    key = f"papers/{paper_id}/original.{ext}"
    storage.put_bytes(key, data, mime)

    safe_name = Path(filename).name if filename else f"upload.{ext}"
    paper = Paper(
        id=paper_id, user_id=user.id, title=None, display_title=display_title,
        source_type=source_type, source_url=None,
        original_filename=safe_name, file_sha256=sha,
        file_size_bytes=len(data), file_mime=mime, storage_key=key,
        page_count=pages,
        parse_status="not_started", translation_status="not_started",
        vocabulary_status="not_started",
    )
    try:
        session.add(paper)
        session.flush()
        job = None
        if auto_parse:
            job, _created = create_job(session, paper, "parse")
        session.commit()
    except Exception:
        session.rollback()
        storage.delete(key)
        raise
    return paper, job


def create_url_import(
    session: Session, user: User, url: str, auto_parse: bool
) -> tuple[Paper, Job]:
    from app.core.url_guard import validate_url

    validate_url(url)  # 同步安全预检，非法直接 400
    existing = session.execute(
        select(Paper).where(
            Paper.user_id == user.id,
            Paper.source_url == url,
            Paper.deleted_at.is_(None),
        )
    ).scalars().first()
    if existing is not None:
        raise AppError(
            409, PAPER_DUPLICATE, "该 URL 已导入过",
            {"existing_paper_id": str(existing.id), "title": existing.title},
        )

    paper = Paper(
        user_id=user.id, source_type="url", source_url=url,
        original_filename=None, parse_status="not_started",
        translation_status="not_started", vocabulary_status="not_started",
        doc_metadata={"auto_parse": bool(auto_parse)},
    )
    session.add(paper)
    session.flush()
    job, _created = create_job(session, paper, "url_import")
    session.commit()
    return paper, job


def get_paper(session: Session, user: User, paper_id: str) -> Paper:
    try:
        pid = UUID(paper_id)
    except (ValueError, TypeError):
        raise AppError(404, PAPER_NOT_FOUND, "论文不存在或无权访问")
    paper = session.get(Paper, pid)
    if paper is None or paper.deleted_at is not None or paper.user_id != user.id:
        raise AppError(404, PAPER_NOT_FOUND, "论文不存在或无权访问")
    return paper


def rename_paper(
    session: Session, user: User, paper_id: str, display_title: str | None
) -> Paper:
    """重命名（CR-001）：只更新 display_title 与 updated_at。

    不触碰 title、document_version、三阶段状态、块、译文、词汇、阅读进度；
    与解析/翻译任务可并行，互不覆盖。
    """
    paper = get_paper(session, user, paper_id)
    paper.display_title = normalize_display_title(display_title)
    paper.updated_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(paper)
    return paper


def list_papers(
    session: Session,
    user: User,
    *,
    q: str | None = None,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 20,
) -> dict:
    stmt = (
        select(Paper)
        .where(Paper.user_id == user.id, Paper.deleted_at.is_(None))
        .order_by(Paper.created_at.desc(), Paper.id.desc())
    )
    if q:
        # CR-001：用户看到什么就搜什么——有效标题优先（display_title 回退 title）
        stmt = stmt.where(
            func.coalesce(Paper.display_title, Paper.title).ilike(f"%{q}%")
        )
    rows = session.execute(stmt).scalars().all()

    serialized = []
    for paper in rows:
        data = serialize_summary(session, paper)
        if status and data["display_status"] != status:
            continue
        serialized.append((paper, data))

    start = 0
    if cursor:
        raw = decode_cursor(cursor)
        for index, (paper, _data) in enumerate(serialized):
            key = f"{paper.created_at.isoformat()}|{paper.id}"
            if key == raw:
                start = index + 1
                break
    page = serialized[start:start + limit]
    has_more = len(serialized) > start + limit
    next_cursor = None
    if has_more and page:
        last = page[-1][0]
        next_cursor = encode_cursor(f"{last.created_at.isoformat()}|{last.id}")
    return {
        "items": [data for _paper, data in page],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


def delete_paper(session: Session, user: User, paper_id: str) -> Job | None:
    try:
        pid = UUID(paper_id)
    except (ValueError, TypeError):
        raise AppError(404, PAPER_NOT_FOUND, "论文不存在或无权访问")
    paper = session.get(Paper, pid)
    if paper is None or paper.user_id != user.id:
        raise AppError(404, PAPER_NOT_FOUND, "论文不存在或无权访问")
    if paper.deleted_at is not None:
        return None  # 幂等 204
    paper.deleted_at = datetime.now(timezone.utc)
    session.commit()
    job, _created = create_job(session, paper, "cleanup")
    session.commit()
    return job


def file_info(session: Session, user: User, paper_id: str) -> tuple[Path, str, str]:
    paper = get_paper(session, user, paper_id)
    if not paper.storage_key:
        raise AppError(404, PAPER_NOT_FOUND, "原始文件不存在")
    path = storage.local_path(paper.storage_key)
    if path is None:
        raise AppError(410, "FILE_GONE", "原始文件已清理")
    filename = paper.original_filename or f"paper.{paper.source_type}"
    return path, paper.file_mime or "application/octet-stream", filename


def figure_storage_keys(session: Session, paper_id: UUID) -> list[str]:
    return [
        key for (key,) in session.execute(
            select(FigureAsset.storage_key).where(
                FigureAsset.paper_id == paper_id,
                FigureAsset.storage_key.isnot(None),
            )
        )
    ]
