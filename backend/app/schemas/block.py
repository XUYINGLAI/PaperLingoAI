"""内容块响应 DTO（契约字段）。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ProtectedTermDTO(BaseModel):
    original: str
    placeholder: str
    preserved: bool = True
    spans: list[dict[str, int]] = []


class BlockDTO(BaseModel):
    id: str
    section_id: str | None = None
    page_number: int | None = None
    order_index: int
    block_type: str
    original_text: str | None = None
    translated_text: str | None = None
    translation_status: str
    protected_terms: list[dict[str, Any]] = []
    bbox: dict[str, Any] | None = None
    table_data: dict[str, Any] | None = None
    figure: dict[str, Any] | None = None
