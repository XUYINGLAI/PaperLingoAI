"""术语表：owner_user_id 为 NULL 表示系统全局术语。"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text, func, text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class GlossaryTerm(Base):
    __tablename__ = "glossary_terms"
    __table_args__ = (
        CheckConstraint(
            "category IN ('model','algorithm','dataset','framework','person',"
            "'organization','abbreviation','custom','other')",
            name="ck_glossary_category",
        ),
        CheckConstraint(
            "source IN ('system','user','import')", name="ck_glossary_source"
        ),
        CheckConstraint(
            "protection_mode IN ('protect','translate')",
            name="ck_glossary_protection_mode",
        ),
        # 契约要求不依赖 NULLS NOT DISTINCT，用两个部分唯一索引实现
        Index(
            "uq_glossary_global_term", "normalized_term", unique=True,
            postgresql_where=text("owner_user_id IS NULL"),
        ),
        Index(
            "uq_glossary_user_term", "owner_user_id", "normalized_term", unique=True,
            postgresql_where=text("owner_user_id IS NOT NULL"),
        ),
        Index(
            "ix_glossary_lookup", "owner_user_id", "normalized_term",
            postgresql_where=text("enabled = true"),
        ),
        Index(
            "ix_glossary_global", "normalized_term",
            postgresql_where=text("owner_user_id IS NULL AND enabled = true"),
        ),
        Index("ix_glossary_category", "category"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    term: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_term: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(
        String(20), nullable=False, default="other", server_default=text("'other'")
    )
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, default="user", server_default=text("'user'")
    )
    protection_mode: Mapped[str] = mapped_column(
        String(20), nullable=False, default="protect",
        server_default=text("'protect'"),
    )
    case_sensitive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
        onupdate=func.now(),
    )
