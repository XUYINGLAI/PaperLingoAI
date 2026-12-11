"""论文聚合根（PaperDocument 文档头）。"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String,
    Text, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Paper(Base):
    __tablename__ = "papers"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('pdf','docx','url')", name="ck_papers_source_type"
        ),
        CheckConstraint(
            "parse_status IN ('not_started','queued','running','succeeded','partial','failed')",
            name="ck_papers_parse_status",
        ),
        CheckConstraint(
            "translation_status IN ('not_started','queued','running','succeeded','partial','failed')",
            name="ck_papers_translation_status",
        ),
        CheckConstraint(
            "vocabulary_status IN ('not_started','queued','running','succeeded','partial','failed')",
            name="ck_papers_vocabulary_status",
        ),
        CheckConstraint(
            "source_type <> 'url' OR source_url IS NOT NULL",
            name="ck_papers_url_has_source",
        ),
        Index(
            "uq_papers_user_file_hash", "user_id", "file_sha256", unique=True,
            postgresql_where=text("deleted_at IS NULL AND file_sha256 IS NOT NULL"),
        ),
        Index(
            "ix_papers_user_created", "user_id", text("created_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_papers_user_parse_status", "user_id", "parse_status",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
    )
    title: Mapped[str | None] = mapped_column(Text)
    # CR-001：用户显示名（别名）；NULL＝未改名。解析/重试流程永不写入该列。
    display_title: Mapped[str | None] = mapped_column(Text)
    authors: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    abstract: Mapped[str | None] = mapped_column(Text)
    keywords: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    doi: Mapped[str | None] = mapped_column(Text)
    arxiv_id: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(10), nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text)
    original_filename: Mapped[str | None] = mapped_column(Text)
    file_sha256: Mapped[str | None] = mapped_column(String(64))
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    file_mime: Mapped[str | None] = mapped_column(String(100))
    storage_key: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    source_language: Mapped[str] = mapped_column(
        String(10), nullable=False, default="en", server_default=text("'en'")
    )
    target_language: Mapped[str] = mapped_column(
        String(10), nullable=False, default="zh-CN", server_default=text("'zh-CN'")
    )
    parser_name: Mapped[str | None] = mapped_column(String(50))
    parser_version: Mapped[str | None] = mapped_column(String(50))
    doc_metadata: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    document_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    parse_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_started",
        server_default=text("'not_started'"),
    )
    translation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_started",
        server_default=text("'not_started'"),
    )
    vocabulary_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="not_started",
        server_default=text("'not_started'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
        onupdate=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
