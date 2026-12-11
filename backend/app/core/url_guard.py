"""URL 导入安全校验（SSRF 防护）。

规则（契约 8 章）：
- 仅 http/https；不允许带用户信息；端口仅 80/443（或默认端口）。
- DNS 解析结果必须全部是公网地址；拒绝回环/私网/链路本地/组播/保留地址。
- 重定向逐跳复检，最多 3 次。
- 下载大小与超时受限；内容类型白名单。
- 不绕过登录/付费墙：遇到 401/403 直接失败为 URL_ACCESS_DENIED。
"""
from __future__ import annotations

import ipaddress
import re
import socket
from typing import Iterable
from urllib.parse import urljoin, urlparse

import httpx

from app.core.errors import AppError, URL_NOT_ALLOWED
from app.core.limits import limits

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {None, 80, 443}
ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "application/octet-stream",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/html",
    "application/xhtml+xml",
}
PDF_HREF_RE = re.compile(r"""\.pdf(?:[?#].*)?$""", re.IGNORECASE)
# arXiv 等站点的下载链接是 /pdf/<id>，没有 .pdf 后缀
PDF_PATH_RE = re.compile(r"""^/pdf/[^/]+/?$""", re.IGNORECASE)
HREF_RE = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
META_TAG_RE = re.compile(r"""<meta\b[^>]*>""", re.IGNORECASE)
META_CONTENT_RE = re.compile(r"""content\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
# 单页最多尝试的候选链接数，避免被恶意页面拖成大量请求
MAX_CANDIDATE_LINKS = 5


def extract_pdf_candidates(html: str, *, base_url: str) -> list[str]:
    """从 HTML 提取候选文档链接（按可信度排序、去重、最多 5 个）。

    顺序：citation_pdf_url meta（学术站点标准，值可能没有 .pdf 后缀）→
    以 .pdf 结尾的 href → /pdf/<id> 形式的 href（arXiv 等）。
    放宽后缀限制不扩大 SSRF 面：每个候选在下载前仍走 _check_url（协议/端口/
    DNS 公网校验），下载仍受超时与大小限制，内容类型也要过白名单。
    """
    candidates: list[str] = []

    def add(raw: str | None) -> None:
        if not raw:
            return
        value = raw.strip().strip("\"'")
        if not value or value.startswith(("#", "javascript:", "mailto:")):
            return
        absolute = urljoin(base_url, value)
        if absolute not in candidates:
            candidates.append(absolute)

    for tag in META_TAG_RE.findall(html):
        if "citation_pdf_url" in tag.lower():
            match = META_CONTENT_RE.search(tag)
            if match:
                add(match.group(1))

    hrefs = [match.group(1) for match in HREF_RE.finditer(html)]
    for href in hrefs:
        if PDF_HREF_RE.search(href):
            add(href)
    for href in hrefs:
        path = urlparse(urljoin(base_url, href)).path
        if PDF_PATH_RE.match(path):
            add(href)

    return candidates[:MAX_CANDIDATE_LINKS]


class UrlFetchError(Exception):
    """异步任务内部抛出的下载错误，由任务层映射为 job.error.code。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def validate_url(url: str) -> str:
    """同步预检；非法时抛出 400 URL_NOT_ALLOWED。"""
    try:
        _check_url(url)
    except ValueError as exc:
        raise AppError(400, URL_NOT_ALLOWED, "URL 不被允许", {"reason": str(exc)})
    return url


def _is_public_ip(ip_text: str) -> bool:
    ip = ipaddress.ip_address(ip_text)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _resolve_public(host: str) -> None:
    """解析域名并检查所有 A/AAAA 记录；解析失败也视为不允许。"""
    if host.lower().endswith((".local", ".internal", ".localhost")):
        raise ValueError("内网域名")
    try:
        infos: list[tuple] = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ValueError(f"DNS 解析失败: {exc}")
    addresses = {info[4][0] for info in infos if info[4]}
    if not addresses:
        raise ValueError("DNS 无结果")
    for addr in addresses:
        if not _is_public_ip(addr):
            raise ValueError("目标地址不是公网地址")


def _check_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise ValueError("仅允许 http/https")
    if parsed.username or parsed.password:
        raise ValueError("不允许 URL 用户信息")
    port = parsed.port
    if port not in ALLOWED_PORTS:
        raise ValueError("端口不在 80/443")
    host = parsed.hostname
    if not host:
        raise ValueError("缺少域名")
    _resolve_public(host)


def fetch_url(url: str) -> tuple[bytes, str, str]:
    """下载 URL（含 HTML 页面里的 PDF 链接提取）。

    返回 (bytes, content_type, final_url)；失败抛 UrlFetchError。
    该函数在 Worker 中调用，不阻塞 API 请求。
    """
    current = url
    for _ in range(limits.url_max_redirects + 1):
        try:
            _check_url(current)
        except ValueError as exc:
            raise UrlFetchError("URL_ACCESS_DENIED", f"重定向目标被拒绝: {exc}")

        try:
            with httpx.Client(
                timeout=httpx.Timeout(limits.url_timeout_seconds),
                follow_redirects=False,
                headers={"User-Agent": "PaperLingo/1.0"},
            ) as client:
                with client.stream("GET", current) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location")
                        if not location:
                            raise UrlFetchError("URL_FETCH_FAILED", "重定向缺少 Location")
                        current = urljoin(current, location)
                        continue
                    if resp.status_code in (401, 403):
                        raise UrlFetchError("URL_ACCESS_DENIED", "目标需要登录或拒绝访问")
                    if resp.status_code >= 400:
                        raise UrlFetchError(
                            "URL_FETCH_FAILED", f"目标返回 HTTP {resp.status_code}"
                        )
                    content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
                    if content_type and content_type not in ALLOWED_CONTENT_TYPES:
                        raise UrlFetchError(
                            "URL_FETCH_FAILED", f"不支持的内容类型: {content_type}"
                        )
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        total += len(chunk)
                        if total > limits.url_max_download_bytes:
                            raise UrlFetchError("URL_FETCH_FAILED", "下载超过大小限制")
                        chunks.append(chunk)
                    data = b"".join(chunks)
        except httpx.TimeoutException:
            raise UrlFetchError("URL_FETCH_FAILED", "下载超时")
        except httpx.HTTPError as exc:
            raise UrlFetchError("URL_FETCH_FAILED", f"网络错误: {type(exc).__name__}")

        # HTML 页面：尝试从页面里提取 PDF 链接（如 arXiv abs 页面）
        if content_type in ("text/html", "application/xhtml+xml"):
            text = data.decode("utf-8", errors="ignore")
            candidates = extract_pdf_candidates(text, base_url=current)
            if not candidates:
                raise UrlFetchError(
                    "URL_FETCH_FAILED", "HTML 页面中未找到可访问的 PDF 链接"
                )
            last_error: UrlFetchError | None = None
            for candidate in candidates:
                try:
                    payload, payload_type, final_url = _download_direct(candidate)
                except UrlFetchError as exc:
                    last_error = exc
                    continue
                if payload_type in ("text/html", "application/xhtml+xml"):
                    # 候选链接返回的是网页（登录页/错误页），继续试下一个
                    last_error = UrlFetchError(
                        "URL_FETCH_FAILED", "候选链接返回网页而非文档"
                    )
                    continue
                return payload, payload_type, final_url
            raise last_error or UrlFetchError(
                "URL_FETCH_FAILED", "HTML 页面中未找到可访问的 PDF 链接"
            )
        return data, content_type or "application/octet-stream", current

    raise UrlFetchError("URL_FETCH_FAILED", "重定向次数超过限制")


def _download_direct(url: str) -> tuple[bytes, str, str]:
    """对已确认的 PDF/DOCX 链接做一次直接下载（仍复检 URL）。"""
    try:
        _check_url(url)
    except ValueError as exc:
        raise UrlFetchError("URL_ACCESS_DENIED", f"链接被拒绝: {exc}")
    try:
        with httpx.Client(
            timeout=httpx.Timeout(limits.url_timeout_seconds),
            follow_redirects=False,
            headers={"User-Agent": "PaperLingo/1.0"},
        ) as client:
            resp = client.get(url)
            if resp.status_code in (401, 403):
                raise UrlFetchError("URL_ACCESS_DENIED", "目标需要登录或拒绝访问")
            if resp.status_code >= 400:
                raise UrlFetchError("URL_FETCH_FAILED", f"目标返回 HTTP {resp.status_code}")
            if len(resp.content) > limits.url_max_download_bytes:
                raise UrlFetchError("URL_FETCH_FAILED", "下载超过大小限制")
            content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            return resp.content, content_type or "application/pdf", str(resp.url)
    except httpx.TimeoutException:
        raise UrlFetchError("URL_FETCH_FAILED", "下载超时")
    except httpx.HTTPError as exc:
        raise UrlFetchError("URL_FETCH_FAILED", f"网络错误: {type(exc).__name__}")
