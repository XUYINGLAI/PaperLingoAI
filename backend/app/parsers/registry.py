"""按文件类型选择解析器；未来替换 Docling 只需在这里增加注册。"""
from __future__ import annotations

from app.parsers.base import ParserError
from app.parsers.docx_parser import DocxParser
from app.parsers.pdf_parser import PdfParser

_PARSERS = [PdfParser(), DocxParser()]


def get_parser(*, filename: str, mime_type: str):
    for parser in _PARSERS:
        if parser.supports(filename=filename, mime_type=mime_type):
            return parser
    raise ParserError("UNSUPPORTED_MEDIA_TYPE", "不支持的文件类型")
