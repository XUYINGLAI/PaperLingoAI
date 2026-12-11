"""任务分发（组合根）：唯一装配具体解析器/翻译器/LLM 客户端的地方。"""
from __future__ import annotations

import hashlib
import io
import logging
import zipfile
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.logging import job_id_var
from app.core.storage import storage
from app.core.url_guard import UrlFetchError, fetch_url
from app.database import SessionLocal
from app.models import Job, Paper
from app.parsers.base import ParserError, inspect_pdf_bytes
from app.services.cleanup import run_cleanup
from app.services.jobs import create_job, finish_job
from app.services.parsing import run_parse
from app.services.translation import run_translate, run_translate_block
from app.tasks.queue import enqueue_job
from app.translators.deepseek import DeepSeekLlmClient, DeepSeekTranslationProvider

logger = logging.getLogger("paperlingo.runner")

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def process_job(job_id: UUID) -> None:
    """执行一个已领取（running）任务；内部自建 Session。"""
    token = job_id_var.set(str(job_id))
    session: Session = SessionLocal()
    try:
        job = session.get(Job, job_id)
        if job is None:
            return
        next_job = None
        if job.job_type == "parse":
            next_job = run_parse(session, job)
        elif job.job_type == "translate":
            provider = DeepSeekTranslationProvider(DeepSeekLlmClient())
            next_job = run_translate(session, job, provider)
        elif job.job_type == "translate_block":
            provider = DeepSeekTranslationProvider(DeepSeekLlmClient())
            next_job = run_translate_block(session, job, provider)
        elif job.job_type == "vocabulary":
            # CR-006：自动词汇提取停用。历史任务不执行提取、不加载提示词，
            # 直接标记 canceled + VOCABULARY_DISABLED（job_type 保留兼容）。
            finish_job(session, job, status="canceled",
                       error_code="VOCABULARY_DISABLED",
                       error_message="自动词汇提取已停用（CR-006）")
        elif job.job_type == "url_import":
            next_job = run_url_import(session, job)
        elif job.job_type == "cleanup":
            run_cleanup(session, job)
        else:
            finish_job(session, job, status="failed", error_code="INTERNAL_ERROR",
                       error_message="未知任务类型")
        if next_job is not None:
            try:
                enqueue_job(next_job)
            except Exception:
                logger.exception("下游任务入队失败，等待重启恢复 job=%s", next_job.id)
    except Exception:
        logger.exception("任务执行异常 job=%s", job_id)
        session.rollback()
        try:
            job = session.get(Job, job_id)
            if job is not None and job.status == "running":
                finish_job(session, job, status="failed",
                           error_code="INTERNAL_ERROR",
                           error_message="任务内部错误")
        except Exception:
            logger.exception("标记任务失败时出错 job=%s", job_id)
    finally:
        session.close()
        job_id_var.reset(token)


def run_url_import(session: Session, job: Job) -> Job | None:
    """URL 导入：SSRF 校验 → 下载 → 校验格式 → 落盘 → 创建解析任务。"""
    paper = session.get(Paper, job.paper_id)
    if paper is None or not paper.source_url:
        finish_job(session, job, status="failed", error_code="INTERNAL_ERROR",
                   error_message="论文或来源地址不存在")
        return None

    job.stage = "fetch"
    session.commit()
    try:
        data, content_type, final_url = fetch_url(paper.source_url)
    except UrlFetchError as exc:
        paper.parse_status = "failed"
        paper.doc_metadata = {"error": exc.code}
        finish_job(session, job, status="failed", error_code=exc.code,
                   error_message=exc.message)
        return None

    source_type = None
    ext = None
    mime = None
    pages = None
    if data[:5] == b"%PDF-":
        try:
            pages = inspect_pdf_bytes(data)
        except ParserError as exc:
            paper.parse_status = "failed"
            finish_job(session, job, status="failed", error_code="URL_FETCH_FAILED",
                       error_message=exc.message)
            return None
        if pages > settings.max_pdf_pages:
            paper.parse_status = "failed"
            finish_job(session, job, status="failed", error_code="URL_FETCH_FAILED",
                       error_message="PDF 页数超过限制")
            return None
        if len(data) > settings.max_pdf_mb * 1024 * 1024:
            paper.parse_status = "failed"
            finish_job(session, job, status="failed", error_code="URL_FETCH_FAILED",
                       error_message="PDF 超过大小限制")
            return None
        source_type, ext, mime = "pdf", "pdf", "application/pdf"
    elif data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                valid = "word/document.xml" in zf.namelist()
        except zipfile.BadZipFile:
            valid = False
        if not valid:
            paper.parse_status = "failed"
            finish_job(session, job, status="failed", error_code="URL_FETCH_FAILED",
                       error_message="下载内容不是有效 DOCX")
            return None
        if len(data) > settings.max_docx_mb * 1024 * 1024:
            paper.parse_status = "failed"
            finish_job(session, job, status="failed", error_code="URL_FETCH_FAILED",
                       error_message="DOCX 超过大小限制")
            return None
        source_type, ext, mime = "docx", "docx", DOCX_MIME
    else:
        paper.parse_status = "failed"
        finish_job(session, job, status="failed", error_code="URL_FETCH_FAILED",
                   error_message="下载内容不是 PDF/DOCX")
        return None

    sha = hashlib.sha256(data).hexdigest()
    duplicate = session.execute(
        select(Paper).where(
            Paper.user_id == paper.user_id,
            Paper.file_sha256 == sha,
            Paper.deleted_at.is_(None),
            Paper.id != paper.id,
        )
    ).scalars().first()
    if duplicate is not None:
        paper.parse_status = "failed"
        paper.doc_metadata = {"error": "PAPER_DUPLICATE",
                              "existing_paper_id": str(duplicate.id)}
        finish_job(session, job, status="failed", error_code="PAPER_DUPLICATE",
                   error_message="该 URL 内容与已有论文重复")
        return None

    job.stage = "store"
    session.commit()
    key = f"papers/{paper.id}/original.{ext}"
    storage.put_bytes(key, data, mime)

    filename = Path(urlparse(final_url).path).name or f"url_import.{ext}"
    auto_parse = bool((paper.doc_metadata or {}).get("auto_parse", True))
    paper.source_type = "url"
    paper.storage_key = key
    paper.file_sha256 = sha
    paper.file_size_bytes = len(data)
    paper.file_mime = mime
    paper.page_count = pages
    paper.original_filename = filename
    paper.parse_status = "queued" if auto_parse else "not_started"
    session.commit()

    finish_job(session, job, status="succeeded")
    if not auto_parse:
        return None
    parse_job, _created = create_job(session, paper, "parse")
    session.commit()
    return parse_job
