"""词汇条目、用户收藏与复习记录。"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, SmallInteger,
    String, Text, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class VocabularyItem(Base):
    __tablename__ = "vocabulary_items"
    __table_args__ = (
        CheckConstraint(
            "difficulty IS NULL OR difficulty IN ('A1','A2','B1','B2','C1','C2')",
            name="ck_vocab_difficulty",
        ),
        CheckConstraint(
            "difficulty_source IS NULL OR difficulty_source IN ('model_estimate','dictionary')",
            name="ck_vocab_difficulty_source",
        ),
        CheckConstraint(
            "category IN ('academic','technical','phrase','user_focus','other')",
            name="ck_vocab_category",
        ),
        CheckConstraint("source IN ('extracted','manual')", name="ck_vocab_source"),
        CheckConstraint(
            "learning_value IS NULL OR (learning_value >= 1 AND learning_value <= 5)",
            name="ck_vocab_learning_value",
        ),
        Index("uq_vocab_paper_word", "paper_id", "normalized_word", unique=True),
        Index("ix_vocab_paper_rank", "paper_id", "rank"),
        Index("ix_vocab_word", "normalized_word"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), nullable=False
    )
    source_block_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_blocks.id", ondelete="SET NULL")
    )
    source_block_ids: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    word: Mapped[str] = mapped_column(Text, nullable=False)
    lemma: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_word: Mapped[str] = mapped_column(Text, nullable=False)
    phonetic: Mapped[str | None] = mapped_column(Text)
    part_of_speech: Mapped[str | None] = mapped_column(String(20))
    meaning_zh: Mapped[str | None] = mapped_column(Text)
    context_meaning: Mapped[str | None] = mapped_column(Text)
    example_sentence: Mapped[str | None] = mapped_column(Text)
    example_translation: Mapped[str | None] = mapped_column(Text)
    difficulty: Mapped[str | None] = mapped_column(String(5))
    difficulty_source: Mapped[str | None] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(
        String(20), nullable=False, default="other", server_default=text("'other'")
    )
    is_technical_term: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    learning_value: Mapped[int | None] = mapped_column(SmallInteger)
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="extracted",
        server_default=text("'extracted'"),
    )
    rank: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UserVocabulary(Base):
    __tablename__ = "user_vocabulary"
    __table_args__ = (
        CheckConstraint(
            "learning_status IN ('new','learning','reviewing','mastered')",
            name="ck_user_vocab_learning_status",
        ),
        Index("uq_user_vocab", "user_id", "vocabulary_item_id", unique=True),
        Index(
            "ix_user_vocab_due", "user_id", "next_review_at",
            postgresql_where=text("next_review_at IS NOT NULL"),
        ),
        Index("ix_user_vocab_status", "user_id", "learning_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    vocabulary_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vocabulary_items.id", ondelete="CASCADE"), nullable=False,
    )
    learning_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="new", server_default=text("'new'")
    )
    interval_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    review_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    next_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
        onupdate=func.now(),
    )


class VocabularyReview(Base):
    __tablename__ = "vocabulary_reviews"
    __table_args__ = (
        CheckConstraint(
            "result IN ('unknown','fuzzy','known')", name="ck_review_result"
        ),
        Index("ix_reviews_user_time", "user_id", text("reviewed_at DESC")),
        Index(
            "ix_reviews_user_item", "user_id", "vocabulary_item_id",
            text("reviewed_at DESC"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    vocabulary_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vocabulary_items.id", ondelete="CASCADE"), nullable=False,
    )
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    interval_before_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    interval_after_days: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    next_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
