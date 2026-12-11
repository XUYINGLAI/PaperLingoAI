"""后台任务接口：查询、重试、取消。

任务统一通过 jobs 服务校验归属；重试与取消沿用服务层的状态机约束。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api import deps
from app.core.errors import AppError, JOB_ACTIVE, JOB_NOT_FOUND
from app.database import get_db
from app.models import User
from app.services import jobs as jobs_service

router = APIRouter()


@router.get("/api/v1/jobs/{job_id}")
def get_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """任务详情（Job DTO，含 result 摘要与错误信息）。"""
    jid = deps.uuid_or_404(job_id, JOB_NOT_FOUND, "任务不存在或无权访问")
    job = jobs_service.get_job(db, jid, user.id)
    return jobs_service.serialize_job(db, job)


@router.post("/api/v1/jobs/{job_id}/retry", status_code=202)
def retry_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """重试 failed/canceled 任务，创建新任务（retry_of_id 指向原任务）。"""
    jid = deps.uuid_or_404(job_id, JOB_NOT_FOUND, "任务不存在或无权访问")
    job = jobs_service.get_job(db, jid, user.id)

    # retry_job 内部会校验状态（JOB_NOT_RETRYABLE），并返回已有活跃任务
    new_job, created = jobs_service.retry_job(db, job, user.id)
    if not created:
        raise AppError(409, JOB_ACTIVE, "该阶段已有活跃任务")

    deps.enqueue_or_503(new_job)
    return deps.job_ref(new_job, deduplicated=False)


@router.post("/api/v1/jobs/{job_id}/cancel", status_code=202)
def cancel_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """取消任务：queued 立即 canceled；running 置取消标记由 Worker 边界退出。"""
    jid = deps.uuid_or_404(job_id, JOB_NOT_FOUND, "任务不存在或无权访问")
    job = jobs_service.get_job(db, jid, user.id)
    job = jobs_service.cancel_job(db, job)
    return jobs_service.serialize_job(db, job)
