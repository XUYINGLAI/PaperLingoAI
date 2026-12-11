"""图片响应 DTO（契约字段）。"""
from __future__ import annotations

from pydantic import BaseModel


class FigureDTO(BaseModel):
    id: str
    block_id: str
    caption_block_id: str | None = None
    url: str | None = None
    mime_type: str | None = None
    width: int | None = None
    height: int | None = None
    fig_label: str | None = None
    page_number: int | None = None
    order_index: int
    extraction_status: str
    caption_original: str | None = None
    caption_translated: str | None = None
    fallback: dict | None = None
