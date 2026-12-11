"""论文相关请求 DTO。"""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class ImportUrlIn(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    target_language: str = "zh-CN"
    auto_parse: bool = True

    @field_validator("target_language")
    @classmethod
    def _only_zh(cls, value: str) -> str:
        if value != "zh-CN":
            raise ValueError("MVP 仅支持 zh-CN")
        return value


class ForceIn(BaseModel):
    force: bool = False


class DisplayTitleIn(BaseModel):
    """PATCH /papers/{id} 请求体（CR-001）。

    - 缺字段/类型错误由全局异常处理返回 400 VALIDATION_ERROR；
    - 字符串内容的合法性（去空白后 1–200、禁止控制字符）由服务层校验，
      失败返回 422 INVALID_TITLE；null 表示清除别名。
    """

    display_title: str | None
