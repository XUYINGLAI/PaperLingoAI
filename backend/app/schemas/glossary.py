"""术语请求 DTO。"""
from __future__ import annotations

from pydantic import BaseModel, Field

CATEGORIES = {
    "model", "algorithm", "dataset", "framework", "person",
    "organization", "abbreviation", "custom", "other",
}


class GlossaryCreateIn(BaseModel):
    term: str = Field(min_length=1, max_length=255)
    explanation: str | None = Field(default=None, max_length=2000)
    category: str = "other"
    protection_mode: str = "protect"
    case_sensitive: bool = False


class GlossaryUpdateIn(BaseModel):
    term: str | None = Field(default=None, min_length=1, max_length=255)
    explanation: str | None = Field(default=None, max_length=2000)
    category: str | None = None
    protection_mode: str | None = None
    case_sensitive: bool | None = None
