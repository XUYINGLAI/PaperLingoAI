"""阅读进度请求 DTO。"""
from __future__ import annotations

from pydantic import BaseModel, Field, model_validator


class ProgressIn(BaseModel):
    current_block_id: str | None = None
    current_section_id: str | None = None
    percent: float | None = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def _at_least_one(self) -> "ProgressIn":
        if (
            self.current_block_id is None
            and self.current_section_id is None
            and self.percent is None
        ):
            raise ValueError("至少提供一个字段")
        return self
