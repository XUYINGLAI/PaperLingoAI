"""解析器抽象与统一 DTO。

业务层只认识这里的 ParsedDocument；具体 PDF/DOCX 库只出现在实现文件中。
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import UUID

BlockType = Literal[
    "heading", "paragraph", "figure", "caption", "table",
    "formula", "code", "citation", "reference", "list", "footnote",
]
ExtractionSource = Literal["embedded_image", "vector_region", "page_screenshot"]
ExtractionStatus = Literal["extracted", "fallback_page_crop", "unavailable"]


def normalize_text(text: str | None) -> str | None:
    """文本规范化：NFC 归一、直引号、折叠空白、合并软换行。

    翻译与词汇校验共用同一口径，保证例句“逐字”比较可成立。
    """
    if text is None:
        return None
    value = unicodedata.normalize("NFC", text)
    value = (
        value.replace("“", '"').replace("”", '"')
        .replace("‘", "'").replace("’", "'")
    )
    # 连字符换行："- \n" → "-"（避免把词拆开）
    value = re.sub(r"-\s*\n\s*", "-", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


@dataclass(frozen=True)
class BBox:
    x1: float
    y1: float
    x2: float
    y2: float
    unit: Literal["pt"] = "pt"
    origin: Literal["bottom-left"] = "bottom-left"


@dataclass(frozen=True)
class ParsedSection:
    section_key: str | None
    title: str | None
    level: int
    order_index: int
    page_start: int | None = None
    page_end: int | None = None


@dataclass(frozen=True)
class ParsedBlock:
    order_index: int
    block_type: BlockType
    text: str
    page_number: int | None
    bbox: BBox | None
    section_key: str | None = None
    table_data: dict[str, Any] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedFigure:
    anchor_order_index: int
    caption_order_index: int | None
    page_number: int | None
    bbox: BBox | None
    label: str | None
    image_bytes: bytes | None
    mime_type: str | None
    width: int
    height: int
    sha256: str | None
    extraction_source: ExtractionSource
    extraction_status: ExtractionStatus


@dataclass(frozen=True)
class ParsedDocument:
    title: str | None
    authors: list[dict[str, str]]
    abstract: str | None
    keywords: list[str]
    page_count: int | None
    sections: list[ParsedSection]
    blocks: list[ParsedBlock]
    figures: list[ParsedFigure]
    parser_name: str
    parser_version: str
    metadata: dict[str, Any]


class DocumentParser(Protocol):
    name: str
    version: str

    def supports(self, *, filename: str, mime_type: str) -> bool: ...

    def parse(self, file_path: Path, *, paper_id: UUID) -> ParsedDocument: ...


class ParserError(Exception):
    """解析器内部错误；服务层映射为 PARSE_FAILED / INVALID_FILE。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def inspect_pdf_bytes(data: bytes) -> int:
    """上传时快速检查 PDF：可打开、未加密、返回页数。

    业务层通过 parsers.base 调用，不直接 import pymupdf。
    """
    import pymupdf  # 延迟导入，端口模块保持轻量

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise ParserError("INVALID_FILE", "PDF 文件损坏")
    try:
        if doc.needs_pass:
            raise ParserError("INVALID_FILE", "PDF 已加密")
        if doc.page_count <= 0:
            raise ParserError("INVALID_FILE", "PDF 没有页面")
        return doc.page_count
    finally:
        doc.close()
