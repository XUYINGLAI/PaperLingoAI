"""模型聚合导出：database.init_db 依赖这里完成全部映射注册。"""
from app.models.block import DocumentBlock
from app.models.enums import (
    BlockTranslationStatus, BlockType, FigureExtractionSource,
    FigureExtractionStatus, GlossaryCategory, GlossarySource, JobStatus, JobType,
    LearningStatus, PaperSourceType, ProtectionMode, ReviewResult, SegmentStatus,
    StageStatus, VocabularyCategory, VocabularySource,
)
from app.models.figure import FigureAsset
from app.models.glossary import GlossaryTerm
from app.models.job import Job
from app.models.paper import Paper
from app.models.progress import ReadingProgress
from app.models.section import PaperSection
from app.models.translation import TranslationSegment
from app.models.user import User
from app.models.vocabulary import UserVocabulary, VocabularyItem, VocabularyReview

__all__ = [
    "User", "Paper", "PaperSection", "DocumentBlock", "FigureAsset",
    "TranslationSegment", "GlossaryTerm", "VocabularyItem", "UserVocabulary",
    "VocabularyReview", "ReadingProgress", "Job",
    "PaperSourceType", "StageStatus", "BlockType", "BlockTranslationStatus",
    "SegmentStatus", "FigureExtractionSource", "FigureExtractionStatus",
    "JobType", "JobStatus", "GlossaryCategory", "GlossarySource",
    "ProtectionMode", "VocabularyCategory", "VocabularySource",
    "LearningStatus", "ReviewResult",
]
