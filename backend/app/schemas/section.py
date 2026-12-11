"""章节响应 DTO（契约字段）。"""
from __future__ import annotations

from pydantic import BaseModel


class SectionDTO(BaseModel):
    id: str
    parent_id: str | None = None
    section_key: str | None = None
    title: str | None = None
    level: int
    order_index: int
    page_start: int | None = None
    page_end: int | None = None
    first_block_id: str | None = None
