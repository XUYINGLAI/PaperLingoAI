"""全部状态枚举（Python 侧字符串常量）。

数据库列统一用 String + CheckConstraint，不用 PostgreSQL 原生 ENUM，
便于后续扩展取值。
"""
from __future__ import annotations

from enum import Enum


class PaperSourceType(str, Enum):
    pdf = "pdf"
    docx = "docx"
    url = "url"


class StageStatus(str, Enum):
    """论文三阶段（解析/翻译/词汇）的通用状态。"""

    not_started = "not_started"
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    partial = "partial"
    failed = "failed"


class BlockType(str, Enum):
    heading = "heading"
    paragraph = "paragraph"
    figure = "figure"
    caption = "caption"
    table = "table"
    formula = "formula"
    code = "code"
    citation = "citation"
    reference = "reference"
    list = "list"
    footnote = "footnote"


class BlockTranslationStatus(str, Enum):
    pending = "pending"
    translating = "translating"
    succeeded = "succeeded"
    failed = "failed"
    skipped = "skipped"
    stale = "stale"


class SegmentStatus(str, Enum):
    succeeded = "succeeded"
    failed = "failed"
    invalid = "invalid"


class FigureExtractionSource(str, Enum):
    embedded_image = "embedded_image"
    vector_region = "vector_region"
    page_screenshot = "page_screenshot"


class FigureExtractionStatus(str, Enum):
    extracted = "extracted"
    fallback_page_crop = "fallback_page_crop"
    unavailable = "unavailable"


class JobType(str, Enum):
    url_import = "url_import"
    parse = "parse"
    translate = "translate"
    translate_block = "translate_block"
    vocabulary = "vocabulary"
    cleanup = "cleanup"


class JobStatus(str, Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    canceled = "canceled"


class GlossaryCategory(str, Enum):
    model = "model"
    algorithm = "algorithm"
    dataset = "dataset"
    framework = "framework"
    person = "person"
    organization = "organization"
    abbreviation = "abbreviation"
    custom = "custom"
    other = "other"


class GlossarySource(str, Enum):
    system = "system"
    user = "user"
    import_ = "import"


class ProtectionMode(str, Enum):
    protect = "protect"
    translate = "translate"


class VocabularyCategory(str, Enum):
    academic = "academic"
    technical = "technical"
    phrase = "phrase"
    user_focus = "user_focus"
    other = "other"


class VocabularySource(str, Enum):
    extracted = "extracted"
    manual = "manual"


class LearningStatus(str, Enum):
    new = "new"
    learning = "learning"
    reviewing = "reviewing"
    mastered = "mastered"


class ReviewResult(str, Enum):
    unknown = "unknown"
    fuzzy = "fuzzy"
    known = "known"
