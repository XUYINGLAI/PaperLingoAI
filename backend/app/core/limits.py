"""上传/下载/解析限制常量（从配置读取，集中一处便于审计）。"""
from __future__ import annotations

from dataclasses import dataclass

from app.config import settings


@dataclass(frozen=True)
class Limits:
    max_pdf_bytes: int = settings.max_pdf_mb * 1024 * 1024
    max_docx_bytes: int = settings.max_docx_mb * 1024 * 1024
    max_pdf_pages: int = settings.max_pdf_pages
    url_max_download_bytes: int = settings.url_max_download_mb * 1024 * 1024
    url_timeout_seconds: int = settings.url_fetch_timeout_seconds
    url_max_redirects: int = settings.url_max_redirects


limits = Limits()
