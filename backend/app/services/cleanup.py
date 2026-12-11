"""清理服务：论文软删后的对象存储文件删除与数据库硬删。"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.storage import storage
from app.models import FigureAsset, Job, Paper
from app.services.jobs import finish_job

logger = logging.getLogger("paperlingo.cleanup")


def run_cleanup(session: Session, job: Job) -> None:
    paper = session.get(Paper, job.paper_id)
    if paper is None:
        finish_job(session, job, status="failed", error_code="PAPER_NOT_FOUND",
                   error_message="论文不存在")
        return

    keys: list[str] = []
    if paper.storage_key:
        keys.append(paper.storage_key)
    keys.extend(
        key for (key,) in session.execute(
            select(FigureAsset.storage_key).where(
                FigureAsset.paper_id == paper.id,
                FigureAsset.storage_key.isnot(None),
            )
        )
    )
    try:
        for key in keys:
            storage.delete(key)  # 不存在视为成功，保证幂等
    except Exception:
        logger.exception("清理文件失败 paper=%s，保留墓碑重试", paper.id)
        finish_job(session, job, status="failed", error_code="PERSIST_FAILED",
                   error_message="文件清理失败")
        return

    # 文件删完再硬删数据库行；级联删除章节/块/图片/译文/词汇/任务
    session.delete(paper)
    session.commit()
    # 注意：cleanup job 自身随 paper 级联删除，无需再更新状态。
