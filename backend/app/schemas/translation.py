"""翻译响应 DTO（契约字段）。"""
from __future__ import annotations

from pydantic import BaseModel


class TranslationEntryDTO(BaseModel):
    block_id: str
    order_index: int
    status: str
    original_text: str | None = None
    translated_text: str | None = None
    model: str | None = None
    error_code: str | None = None
    updated_at: str | None = None
