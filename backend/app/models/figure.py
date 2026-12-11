"""图片资源表：只存 storage_key/哈希/尺寸，不存二进制。"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric,
    String, Text, func, text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class FigureAsset(Base):
    __tablename__ = "figure_assets"
    __table_args__ = (
        CheckConstraint(
            "extraction_source IN ('embedded_image','vector_region','page_screenshot')",
            name="ck_figures_source",
        ),
        CheckConstraint(
            "extraction_status IN ('extracted','fallback_page_crop','unavailable')",
            name="ck_figures_status",
        ),
        CheckConstraint(
            "(extraction_status = 'unavailable' AND storage_key IS NULL) OR "
            "(extraction_status <> 'unavailable' AND storage_key IS NOT NULL)",
            name="ck_figures_storage_consistency",
        ),
        CheckConstraint(
            "(bbox_x1 IS NULL AND bbox_y1 IS NULL AND bbox_x2 IS NULL AND bbox_y2 IS NULL) "
            "OR (bbox_x1 IS NOT NULL AND bbox_y1 IS NOT NULL AND bbox_x2 IS NOT NULL AND bbox_y2 IS NOT NULL)",
            name="ck_figures_bbox_all_or_none",
        ),
        Index("uq_figures_block", "block_id", unique=True),
        Index(
            "uq_figures_caption_block", "caption_block_id", unique=True,
            postgresql_where=text("caption_block_id IS NOT NULL"),
        ),
        Index("ix_figures_paper_order", "paper_id", "order_index"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), nullable=False
    )
    block_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_blocks.id", ondelete="CASCADE"),
        nullable=False,
    )
    caption_block_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_blocks.id", ondelete="SET NULL")
    )
    storage_key: Mapped[str | None] = mapped_column(Text)
    mime_type: Mapped[str | None] = mapped_column(String(100))
    width_px: Mapped[int | None] = mapped_column(Integer)
    height_px: Mapped[int | None] = mapped_column(Integer)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    fig_label: Mapped[str | None] = mapped_column(Text)
    extraction_source: Mapped[str] = mapped_column(String(20), nullable=False)
    extraction_status: Mapped[str] = mapped_column(String(20), nullable=False)
    bbox_x1: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    bbox_y1: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    bbox_x2: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    bbox_y2: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    page_width_pt: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    page_height_pt: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
    dpi: Mapped[int | None] = mapped_column(Integer)
    alt_text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
