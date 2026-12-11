"""统一后台任务表（解析/翻译/词汇/导入/清理共用）。"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Index, Integer, SmallInteger, String,
    Text, func, text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "job_type IN ('url_import','parse','translate','translate_block','vocabulary','cleanup')",
            name="ck_jobs_type",
        ),
        CheckConstraint(
            "status IN ('queued','running','succeeded','failed','canceled')",
            name="ck_jobs_status",
        ),
        CheckConstraint("progress >= 0 AND progress <= 100", name="ck_jobs_progress"),
        CheckConstraint(
            "(job_type = 'translate_block') = (block_id IS NOT NULL)",
            name="ck_jobs_block_only_for_retranslate",
        ),
        # 同一论文同一阶段最多一个未结束的整篇任务
        Index(
            "uq_jobs_active_paper_stage", "paper_id", "job_type", unique=True,
            postgresql_where=text("status IN ('queued','running') AND block_id IS NULL"),
        ),
        # 单块任务：同一论文同一块最多一个未结束任务
        Index(
            "uq_jobs_active_block", "paper_id", "block_id", unique=True,
            postgresql_where=text("status IN ('queued','running') AND block_id IS NOT NULL"),
        ),
        Index("ix_jobs_paper_created", "paper_id", text("created_at DESC")),
        Index("ix_jobs_user_created", "user_id", text("created_at DESC")),
        Index(
            "ix_jobs_running_heartbeat", "status", "heartbeat_at",
            postgresql_where=text("status = 'running'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    job_type: Mapped[str] = mapped_column(String(20), nullable=False)
    block_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_blocks.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="queued", server_default=text("'queued'")
    )
    stage: Mapped[str | None] = mapped_column(String(30))
    progress: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default=text("0")
    )
    total_units: Mapped[int | None] = mapped_column(Integer)
    completed_units: Mapped[int | None] = mapped_column(Integer)
    failed_units: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    cancel_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(Text)
    input_fingerprint: Mapped[str | None] = mapped_column(String(64))
    queue_job_id: Mapped[str | None] = mapped_column(String(100))
    retry_of_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
        onupdate=func.now(),
    )
