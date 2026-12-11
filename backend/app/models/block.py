"""文档内容块（核心表）：阅读流唯一排序依据是 order_index。"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class DocumentBlock(Base):
    __tablename__ = "document_blocks"
    __table_args__ = (
        CheckConstraint(
            "block_type IN ('heading','paragraph','figure','caption','table','formula',"
            "'code','citation','reference','list','footnote')",
            name="ck_blocks_type",
        ),
        CheckConstraint(
            "translation_status IN ('pending','translating','succeeded','failed','skipped','stale')",
            name="ck_blocks_translation_status",
        ),
        CheckConstraint(
            "(bbox_x1 IS NULL AND bbox_y1 IS NULL AND bbox_x2 IS NULL AND bbox_y2 IS NULL) "
            "OR (bbox_x1 IS NOT NULL AND bbox_y1 IS NOT NULL AND bbox_x2 IS NOT NULL AND bbox_y2 IS NOT NULL)",
            name="ck_blocks_bbox_all_or_none",
        ),
        CheckConstraint(
            "bbox_x2 IS NULL OR (bbox_x2 >= bbox_x1 AND bbox_y2 >= bbox_y1)",
            name="ck_blocks_bbox_order",
        ),
        UniqueConstraint("paper_id", "order_index", name="uq_blocks_paper_order"),
        Index("ix_blocks_paper_section_order", "paper_id", "section_id", "order_index"),
        Index("ix_blocks_paper_type", "paper_id", "block_type"),
        Index(
            "ix_blocks_translate_queue", "paper_id", "order_index",
            postgresql_where=text(
                "translation_status IN ('pending','failed','stale') "
                "AND block_type NOT IN ('formula','code','reference','figure')"
            ),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), nullable=False
    )
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("paper_sections.id", ondelete="SET NULL")
    )
    page_number: Mapped[int | None] = mapped_column(Integer)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    block_type: Mapped[str] = mapped_column(String(20), nullable=False)
    raw_text: Mapped[str | None] = mapped_column(Text)
    normalized_text: Mapped[str | None] = mapped_column(Text)
    translation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default=text("'pending'")
    )
    protected_terms: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    table_data: Mapped[dict | None] = mapped_column(JSONB)
    bbox_x1: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    bbox_y1: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    bbox_x2: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    bbox_y2: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    bbox_unit: Mapped[str] = mapped_column(
        String(5), nullable=False, default="pt", server_default=text("'pt'")
    )
    bbox_origin: Mapped[str] = mapped_column(
        String(20), nullable=False, default="bottom-left",
        server_default=text("'bottom-left'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
        onupdate=func.now(),
    )
