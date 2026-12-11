"""词汇与复习请求 DTO。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class VocabularyCreateIn(BaseModel):
    vocabulary_item_id: str


class ReviewIn(BaseModel):
    vocabulary_item_id: str
    result: Literal["unknown", "fuzzy", "known"]


class CollectIn(BaseModel):
    """任意单词收藏请求（CR-004）。

    word 内容合法性（单个英文单词）由服务层校验并返回 422 INVALID_WORD；
    缺字段/类型错误仍按全局口径返回 400 VALIDATION_ERROR。
    """

    paper_id: str
    word: str
    block_id: str
    context_sentence: str | None = None
