"""任务服务：创建、幂等、状态机、重试、取消、心跳与超时回收。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    AppError, JOB_ACTIVE, JOB_NOT_CANCELABLE, JOB_NOT_FOUND, JOB_NOT_RETRYABLE,
)
from app.models import (
    DocumentBlock, FigureAsset, Job, JobStatus, JobType, Paper, PaperSection,
    TranslationSegment,
)

ACTIVE_STATUSES = ("queued", "running")

STAGE_BY_TYPE = {
    "url_import": "validate",
    "parse": "layout",
    "translate": "prepare",
    "translate_block": "prepare",
    "vocabulary": "extract",
    "cleanup": "enumerate",
}

PAPER_STAGE_FIELD = {
    "parse": "parse_status",
    "translate": "translation_status",
    "translate_block": None,
    "vocabulary": "vocabulary_status",
    "url_import": None,
    "cleanup": None,
}


def find_active_job(
    session: Session, paper_id: UUID, job_type: str, block_id: UUID | None = None
) -> Job | None:
    stmt = select(Job).where(
        Job.paper_id == paper_id,
        Job.job_type == job_type,
        Job.status.in_(ACTIVE_STATUSES),
    )
    stmt = stmt.where(Job.block_id == block_id) if block_id is not None else stmt.where(
        Job.block_id.is_(None)
    )
    return session.execute(stmt.order_by(Job.created_at.desc())).scalars().first()


def create_job(
    session: Session,
    paper: Paper,
    job_type: str,
    *,
    block_id: UUID | None = None,
    retry_of_id: UUID | None = None,
) -> tuple[Job, bool]:
    """创建任务；已有同类活跃任务时返回 (existing, False)。

    使用 savepoint + 部分唯一索引兜底并发竞态。
    """
    existing = find_active_job(session, paper.id, job_type, block_id)
    if existing is not None:
        return existing, False
    job = Job(
        paper_id=paper.id, user_id=paper.user_id, job_type=job_type,
        block_id=block_id, status=JobStatus.queued.value, stage=STAGE_BY_TYPE.get(job_type),
        progress=0, retry_of_id=retry_of_id,
    )
    try:
        with session.begin_nested():
            session.add(job)
            session.flush()
    except IntegrityError:
        existing = find_active_job(session, paper.id, job_type, block_id)
        if existing is not None:
            return existing, False
        raise
    field = PAPER_STAGE_FIELD.get(job_type)
    if field:
        # 用显式 UPDATE 而不是 setattr：即使目标值本来就是 queued，也要让本事务
        # 持有 papers 行的锁，与维护循环的阶段状态对账在同一行上串行，避免对账
        # 在「任务已 INSERT 但事务未提交」的窗口里把刚创建的 queued 覆盖成旧终态。
        session.execute(
            update(Paper).where(Paper.id == paper.id).values(**{field: "queued"})
        )
    return job, True


def get_job(session: Session, job_id: UUID, user_id: UUID) -> Job:
    job = session.get(Job, job_id)
    if job is None:
        raise AppError(404, JOB_NOT_FOUND, "任务不存在或无权访问")
    # 通过论文归属校验，避免跨用户读取任务
    paper = session.get(Paper, job.paper_id)
    if paper is None or paper.user_id != user_id:
        raise AppError(404, JOB_NOT_FOUND, "任务不存在或无权访问")
    return job


def serialize_job(session: Session, job: Job) -> dict:
    """任务 DTO；result 按任务类型动态汇总（jobs 表本身不存 result）。"""
    result = None
    if job.status == JobStatus.succeeded.value:
        result = _build_result(session, job)
    error = None
    if job.error_code:
        error = {"code": job.error_code, "message": job.error_message or ""}
    return {
        "id": str(job.id),
        "paper_id": str(job.paper_id),
        "job_type": job.job_type,
        "status": job.status,
        "stage": job.stage,
        "progress": job.progress,
        "total_units": job.total_units,
        "completed_units": job.completed_units,
        "failed_units": job.failed_units,
        "cancel_requested": job.cancel_requested_at is not None,
        "error": error,
        "retry_of_id": str(job.retry_of_id) if job.retry_of_id else None,
        "result": result,
        "created_at": _iso(job.created_at),
        "started_at": _iso(job.started_at),
        "finished_at": _iso(job.finished_at),
        "heartbeat_at": _iso(job.heartbeat_at),
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _build_result(session: Session, job: Job) -> dict:
    if job.job_type == "parse":
        block_count = session.execute(
            select(func.count()).select_from(DocumentBlock).where(
                DocumentBlock.paper_id == job.paper_id
            )
        ).scalar_one()
        section_count = session.execute(
            select(func.count()).select_from(PaperSection).where(
                PaperSection.paper_id == job.paper_id
            )
        ).scalar_one()
        figure_count = session.execute(
            select(func.count()).select_from(FigureAsset).where(
                FigureAsset.paper_id == job.paper_id
            )
        ).scalar_one()
        paper = session.get(Paper, job.paper_id)
        return {
            "block_count": int(block_count),
            "section_count": int(section_count),
            "figure_count": int(figure_count),
            "document_version": paper.document_version if paper else None,
        }
    if job.job_type in ("translate", "translate_block"):
        rows = session.execute(
            select(DocumentBlock.translation_status, func.count())
            .where(DocumentBlock.paper_id == job.paper_id)
            .group_by(DocumentBlock.translation_status)
        ).all()
        counts = {status: int(count) for status, count in rows}
        if job.job_type == "translate_block":
            block = session.get(DocumentBlock, job.block_id) if job.block_id else None
            return {
                "block_id": str(job.block_id) if job.block_id else None,
                "status": block.translation_status if block else None,
            }
        glossary_version = session.execute(
            select(TranslationSegment.glossary_version)
            .where(TranslationSegment.paper_id == job.paper_id,
                   TranslationSegment.status == "succeeded")
            .limit(1)
        ).scalar_one_or_none()
        return {
            "succeeded": counts.get("succeeded", 0),
            "failed": counts.get("failed", 0),
            "skipped": counts.get("skipped", 0),
            "glossary_version": glossary_version,
        }
    if job.job_type == "vocabulary":
        from app.models import VocabularyItem
        count = session.execute(
            select(func.count()).select_from(VocabularyItem).where(
                VocabularyItem.paper_id == job.paper_id
            )
        ).scalar_one()
        return {"item_count": int(count)}
    if job.job_type == "url_import":
        paper = session.get(Paper, job.paper_id)
        return {
            "paper_id": str(job.paper_id),
            "file_sha256": paper.file_sha256 if paper else None,
            "file_mime": paper.file_mime if paper else None,
        }
    if job.job_type == "cleanup":
        return {"deleted_rows": True}
    return {}


def retry_job(session: Session, job: Job, user_id: UUID) -> tuple[Job, bool]:
    if job.status not in ("failed", "canceled"):
        raise AppError(409, JOB_NOT_RETRYABLE, "该任务状态不允许重试")
    paper = session.get(Paper, job.paper_id)
    if paper is None or paper.user_id != user_id:
        raise AppError(404, JOB_NOT_FOUND, "任务不存在或无权访问")
    active = find_active_job(session, job.paper_id, job.job_type, job.block_id)
    if active is not None:
        return active, False
    new_job, created = create_job(
        session, paper, job.job_type, block_id=job.block_id, retry_of_id=job.id
    )
    session.commit()
    return new_job, created


def cancel_job(session: Session, job: Job) -> Job:
    if job.status == "queued":
        job.status = "canceled"
        job.finished_at = datetime.now(timezone.utc)
        session.commit()
        session.refresh(job)
        return job
    if job.status == "running":
        job.cancel_requested_at = datetime.now(timezone.utc)
        session.commit()
        session.refresh(job)
        return job
    raise AppError(409, JOB_NOT_CANCELABLE, "任务已结束，无法取消")


def claim_job(session: Session, job_id: UUID) -> bool:
    """原子领取：只有 queued → running 成功的 Worker 才执行。"""
    result = session.execute(
        update(Job)
        .where(Job.id == job_id, Job.status == "queued")
        .values(
            status="running",
            started_at=datetime.now(timezone.utc),
            heartbeat_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        .returning(Job.id)
    ).first()
    session.commit()
    return result is not None


def touch_heartbeat(session: Session, job_id: UUID) -> None:
    session.execute(
        update(Job).where(Job.id == job_id).values(
            heartbeat_at=datetime.now(timezone.utc)
        )
    )
    session.commit()


def disable_vocabulary_jobs(session: Session) -> int:
    """CR-006：停用自动词汇提取后，把历史 queued/running vocabulary 任务
    标记为 canceled + VOCABULARY_DISABLED，不再执行提取。

    只改任务行，不动 papers 的既有 vocabulary_status（已不参与完成判定），
    也不删除任何 vocabulary_items / user_vocabulary 数据。
    """
    rows = session.execute(
        select(Job).where(
            Job.job_type == "vocabulary",
            Job.status.in_(("queued", "running")),
        )
    ).scalars().all()
    now = datetime.now(timezone.utc)
    for job in rows:
        job.status = "canceled"
        job.error_code = "VOCABULARY_DISABLED"
        job.error_message = "自动词汇提取已停用（CR-006）"
        job.finished_at = now
        job.heartbeat_at = now
    if rows:
        session.commit()
    return len(rows)


def fail_stuck_jobs(session: Session, timeout_minutes: int = 10) -> int:
    """维护循环：running 且心跳超过阈值（或从未心跳）的任务置 failed。"""
    threshold = datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)
    rows = session.execute(
        select(Job).where(
            Job.status == "running",
            (Job.heartbeat_at.is_(None)) | (Job.heartbeat_at < threshold),
        )
    ).scalars().all()
    for job in rows:
        job.status = "failed"
        job.error_code = "HEARTBEAT_TIMEOUT"
        job.error_message = "Worker 心跳超时"
        job.finished_at = datetime.now(timezone.utc)
        # 同步论文阶段状态，避免界面永远停在 running
        paper = session.get(Paper, job.paper_id)
        field = PAPER_STAGE_FIELD.get(job.job_type)
        if paper is not None and field and getattr(paper, field) == "running":
            setattr(paper, field, "failed")
    if rows:
        session.commit()
    return len(rows)


# ---------------- 启动/周期补偿（入队丢失与解析→翻译断档） ----------------

def _terminal_target(status: str | None) -> str:
    """最新任务的终态 → 论文阶段状态（失败→failed，取消/无任务→not_started）。"""
    if status == "succeeded":
        return "succeeded"
    if status == "failed":
        return "failed"
    return "not_started"


def reconcile_paper_stage_status(session: Session) -> int:
    """把卡在 queued/running 的论文阶段状态按最新任务终态回写，返回改动行数。

    背景：任务被取消或执行中进程崩溃后，papers 的阶段字段可能停在
    queued/running（服务端从不把 parse_status/translation_status 置 running，
    fail_stuck_jobs 也只同步 running 的阶段字段），列表会一直显示
    「解析中/翻译中」。本函数只改这两列，不碰块、译文、任务行。

    原子性：先对候选 papers 行 `FOR UPDATE SKIP LOCKED` 加锁，再在锁内判定，
    判定与回写同属一个事务。create_job 现在也会在同一事务里 UPDATE papers 行，
    因此「任务已 INSERT、事务未提交」的窗口里对账会直接跳过该论文（SKIP LOCKED），
    不会把新任务的 queued 覆盖成旧终态。

    映射：最新一次终态任务 succeeded→succeeded、failed→failed、
    canceled→not_started、无任务→not_started。translation 阶段只看 translate
    任务；translate_block 不参与回写，只在「只有 translate_block 任务」时跳过。
    """
    candidates = session.execute(
        select(Paper.id).where(
            Paper.deleted_at.is_(None),
            or_(
                Paper.parse_status.in_(("queued", "running")),
                Paper.translation_status.in_(("queued", "running")),
            ),
        ).with_for_update(skip_locked=True)
    ).scalars().all()

    updated = 0
    for paper_id in candidates:
        active_parse = session.execute(
            select(Job.id).where(
                Job.paper_id == paper_id, Job.job_type == "parse",
                Job.status.in_(("queued", "running")),
            ).limit(1)
        ).first()
        if active_parse is None:
            latest_parse = session.execute(
                select(Job.status)
                .where(Job.paper_id == paper_id, Job.job_type == "parse")
                .order_by(Job.created_at.desc(), Job.id.desc())
                .limit(1)
            ).scalar_one_or_none()
            session.execute(
                update(Paper).where(Paper.id == paper_id).values(
                    parse_status=_terminal_target(latest_parse)
                )
            )
            updated += 1

        active_translate = session.execute(
            select(Job.id).where(
                Job.paper_id == paper_id,
                Job.job_type.in_(("translate", "translate_block")),
                Job.status.in_(("queued", "running")),
            ).limit(1)
        ).first()
        latest_translate = session.execute(
            select(Job.status)
            .where(Job.paper_id == paper_id, Job.job_type == "translate")
            .order_by(Job.created_at.desc(), Job.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        has_block_jobs = session.execute(
            select(Job.id).where(
                Job.paper_id == paper_id, Job.job_type == "translate_block"
            ).limit(1)
        ).first() is not None
        if active_translate is None and (
            latest_translate is not None or not has_block_jobs
        ):
            session.execute(
                update(Paper).where(Paper.id == paper_id).values(
                    translation_status=_terminal_target(latest_translate)
                )
            )
            updated += 1

    session.commit()  # 无论是否有改动都提交：释放 SKIP LOCKED 加的行锁
    return updated


# 可翻译块类型（契约口径）。定义在这里而不是 import parsing：parsing 反向依赖
# 本模块，会形成循环导入；verify_recovery.py 有断言保证两处常量一致。
TRANSLATABLE_BLOCK_TYPES = {"heading", "paragraph", "caption", "list", "footnote"}

# 正常入队后 1–2 秒内就会被 Worker 领取。阈值取 45 秒：远大于正常领取延迟，
# 又保证 Redis 恢复后该任务在下一个维护周期（60 秒）一定满足条件，
# 即「≤ 1 个维护周期」内被重投。
LOST_QUEUED_AGE_SECONDS = 45


def find_lost_queued_jobs(
    session: Session,
    *,
    min_age_seconds: int = LOST_QUEUED_AGE_SECONDS,
    limit: int = 200,
) -> list[Job]:
    """查找疑似入队丢失的 queued 任务（数据库有记录、Redis 队列里没有载荷）。

    只看 status=queued 且创建时间超过阈值，不查 Redis：Redis 正是故障源。
    重投产生的重复载荷由 claim_job 的原子领取（queued → running）兜底，
    同一任务不会被重复执行。
    """
    threshold = datetime.now(timezone.utc) - timedelta(seconds=min_age_seconds)
    return session.execute(
        select(Job)
        .where(Job.status == "queued", Job.created_at < threshold)
        .order_by(Job.created_at)
        .limit(limit)
    ).scalars().all()


def recover_orphaned_translations(
    session: Session, *, limit: int = 50,
    paper_ids: list[UUID] | None = None,
) -> list[Job]:
    """恢复「解析成功但翻译任务从未创建」的论文，返回新建的翻译任务。

    真实退出窗口：parsing.run_parse 先提交解析结果（_persist 内就把
    parse_status 置 succeeded），随后才创建 translate 任务；进程在这两步
    之间退出，就留下「解析成功、translation_status=not_started、没有任何
    translate 任务行」的论文，自动链路不会再被触发。

    判定条件（当前实现，写成可核对的形式）：
    1. 论文未删除、parse_status=succeeded、translation_status=not_started；
    2. 以「最近一次 succeeded 的 parse 任务的 finished_at」为界，其后不存在
       任何 translate / translate_block 任务行 —— 用户主动取消过的翻译不会再
       被拉起，重解析后早于本次解析的旧任务也不会挡住恢复；
    3. 仍有 block_type ∈ (heading, paragraph, caption, list, footnote) 且带文本
       的 pending/failed/stale 块；
    4. 创建仍走 create_job（活跃任务去重 + 部分唯一索引兜底），可重复调用。

    ``paper_ids`` 只用于限定范围（单篇恢复或隔离验证），默认扫全部候选。
    任务创建后翻译只处理未成功的块，已成功译文与已完成的模型调用都不会重复。
    """
    stmt = select(Paper).where(
        Paper.deleted_at.is_(None),
        Paper.parse_status == "succeeded",
        Paper.translation_status == "not_started",
    )
    if paper_ids is not None:
        stmt = stmt.where(Paper.id.in_(list(paper_ids)))
    candidates = session.execute(
        stmt.order_by(Paper.created_at).limit(limit)
    ).scalars().all()

    created: list[Job] = []
    for paper in candidates:
        last_parse_at = session.execute(
            select(func.max(Job.finished_at)).where(
                Job.paper_id == paper.id,
                Job.job_type == "parse",
                Job.status == "succeeded",
            )
        ).scalar_one()
        if last_parse_at is None:
            continue
        # 容差 5 秒：解析完成时间由应用进程写入、任务 created_at 由数据库
        # 生成，时钟微小偏差时不能把刚建的翻译任务误判成「不存在」。翻译任务
        # 只可能在解析成功之后创建，容差不会误判正常的重解析场景。
        handled = session.execute(
            select(Job.id).where(
                Job.paper_id == paper.id,
                Job.job_type.in_(("translate", "translate_block")),
                Job.created_at >= last_parse_at - timedelta(seconds=5),
            ).limit(1)
        ).first()
        if handled is not None:
            continue
        pending_blocks = session.execute(
            select(func.count()).select_from(DocumentBlock).where(
                DocumentBlock.paper_id == paper.id,
                DocumentBlock.block_type.in_(TRANSLATABLE_BLOCK_TYPES),
                DocumentBlock.translation_status.in_(("pending", "failed", "stale")),
                (DocumentBlock.normalized_text.isnot(None))
                | (DocumentBlock.raw_text.isnot(None)),
            )
        ).scalar_one()
        if not pending_blocks:
            continue
        job, was_created = create_job(session, paper, "translate")
        if not was_created:
            continue
        session.commit()
        created.append(job)
    return created


def set_job_progress(
    session: Session,
    job: Job,
    *,
    stage: str | None = None,
    progress: int | None = None,
    total_units: int | None = None,
    completed_units: int | None = None,
    failed_units: int | None = None,
) -> None:
    if stage is not None:
        job.stage = stage
    if progress is not None:
        job.progress = max(0, min(100, int(progress)))
    if total_units is not None:
        job.total_units = total_units
    if completed_units is not None:
        job.completed_units = completed_units
    if failed_units is not None:
        job.failed_units = failed_units
    job.heartbeat_at = datetime.now(timezone.utc)
    session.commit()


def finish_job(
    session: Session,
    job: Job,
    *,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    job.status = status
    # CR-005（契约 v1.2 §5.14 规则 5）：只有成功任务把进度置 100；
    # 失败/取消保留最后的真实进度（0–99 任意值），避免处理进度页
    # 出现“失败/已取消 100%”。旧数据里的 failed+100 由前端降级不显示百分比。
    if status == "succeeded":
        job.progress = 100
    job.finished_at = datetime.now(timezone.utc)
    job.heartbeat_at = datetime.now(timezone.utc)
    if error_code:
        job.error_code = error_code
        job.error_message = (error_message or "")[:500]
    session.commit()
