"""翻译模块接口：整篇翻译、块级翻译/重译、译文视图与翻译任务别名。

异步入口统一：create_job → commit → enqueue；活跃任务按契约返回 200 dedup。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import deps
from app.core.errors import (
    AppError,
    BLOCK_ALREADY_TRANSLATED,
    BLOCK_NOT_FOUND,
    BLOCK_NOT_TRANSLATABLE,
    JOB_ACTIVE,
    JOB_NOT_FOUND,
    PAPER_NOT_PARSED,
)
from app.database import get_db
from app.models import DocumentBlock, Paper, TranslationSegment, User
from app.schemas.paper import ForceIn
from app.services import jobs as jobs_service
from app.services import papers as papers_service
from app.services import reading as reading_service
from app.services import translation as translation_service

router = APIRouter()

# 可翻译块类型（契约：formula/code/reference/figure 等不翻译）
TRANSLATABLE_TYPES = {"heading", "paragraph", "caption", "list", "footnote"}


@router.post("/api/v1/papers/{paper_id}/translate", status_code=202)
def translate_paper(
    paper_id: str,
    response: Response,
    payload: ForceIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """整篇翻译：需解析成功；force=true 先把已有成功译文标记 stale 再重译。"""
    paper = papers_service.get_paper(db, user, paper_id)
    if paper.parse_status != "succeeded":
        raise AppError(409, PAPER_NOT_PARSED, "论文尚未解析成功，无法翻译")

    job, created = jobs_service.create_job(db, paper, "translate")
    if not created:
        # 已有活跃整篇翻译任务：不改变任何状态，幂等返回同一任务；
        # 补投一次以防上一次入队因 Redis 短暂不可用而丢失
        deps.requeue_queued_job(job)
        response.status_code = 200
        return deps.job_ref(job, deduplicated=True)

    force = bool(payload.force) if payload is not None else False
    if force:
        # 旧译文保留可读，直到新译文成功替换
        translation_service.mark_paper_stale(db, paper.id)

    db.commit()
    deps.enqueue_or_503(job)
    return deps.job_ref(job, deduplicated=False)


@router.get("/api/v1/papers/{paper_id}/translations")
def list_translations(
    paper_id: str,
    section_id: str | None = Query(None),
    status: str | None = Query(None),
    cursor: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """块级译文视图（含失败/跳过块），按 order_index 分页。"""
    paper = papers_service.get_paper(db, user, paper_id)
    return reading_service.list_translations(
        db, paper,
        section_id=section_id,
        status=status,
        cursor=cursor,
        limit=limit,
    )


def _load_block(db: Session, user: User, block_id: str) -> tuple[DocumentBlock, Paper]:
    """取块并通过块→论文校验归属；非法 UUID/不存在/非本人均 404。"""
    bid = deps.uuid_or_404(block_id, BLOCK_NOT_FOUND, "内容块不存在或无权访问")
    block = db.get(DocumentBlock, bid)
    if block is None:
        raise AppError(404, BLOCK_NOT_FOUND, "内容块不存在或无权访问")
    paper = db.get(Paper, block.paper_id)
    if paper is None or paper.deleted_at is not None or paper.user_id != user.id:
        raise AppError(404, BLOCK_NOT_FOUND, "内容块不存在或无权访问")
    return block, paper


def _trigger_block_translate(
    db: Session,
    user: User,
    block_id: str,
    *,
    allow_existing: bool,
) -> tuple[object, int]:
    """创建单块翻译任务，返回 (job, HTTP 状态码)。

    优先级：不可译 → 已有译文（仅 translate）→ 已有单块活跃任务（200）
    → 整篇翻译活跃（409）→ 新建任务（202）。
    """
    block, paper = _load_block(db, user, block_id)

    if block.block_type not in TRANSLATABLE_TYPES:
        raise AppError(409, BLOCK_NOT_TRANSLATABLE, "该类型内容块不参与翻译")

    if not allow_existing:
        current = db.execute(
            select(TranslationSegment.id).where(
                TranslationSegment.block_id == block.id,
                TranslationSegment.is_current.is_(True),
                TranslationSegment.status == "succeeded",
            )
        ).first()
        if current is not None:
            raise AppError(
                409, BLOCK_ALREADY_TRANSLATED, "该块已有译文，请使用 retranslate"
            )

    active_block = jobs_service.find_active_job(
        db, paper.id, "translate_block", block.id
    )
    if active_block is not None:
        deps.requeue_queued_job(active_block)
        return active_block, 200

    # 整篇翻译与单块翻译并发写同一批块会冲突，直接拒绝
    if jobs_service.find_active_job(db, paper.id, "translate", None) is not None:
        raise AppError(409, JOB_ACTIVE, "整篇翻译任务进行中，请稍后再试")

    job, created = jobs_service.create_job(
        db, paper, "translate_block", block_id=block.id
    )
    if not created:
        # 并发竞态下已被其它请求创建，按幂等返回；同样补投一次
        deps.requeue_queued_job(job)
        return job, 200

    db.commit()
    deps.enqueue_or_503(job)
    return job, 202


@router.post("/api/v1/blocks/{block_id}/translate", status_code=202)
def translate_block(
    block_id: str,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """单块翻译：已有成功译文返回 409，需改用 retranslate。"""
    job, status_code = _trigger_block_translate(
        db, user, block_id, allow_existing=False
    )
    response.status_code = status_code
    return deps.job_ref(job, deduplicated=status_code == 200)


@router.post("/api/v1/blocks/{block_id}/retranslate", status_code=202)
def retranslate_block(
    block_id: str,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """强制重译单块：允许已有译文，成功后替换当前译文并保留历史片段。"""
    job, status_code = _trigger_block_translate(
        db, user, block_id, allow_existing=True
    )
    response.status_code = status_code
    return deps.job_ref(job, deduplicated=status_code == 200)


@router.get("/api/v1/translations/jobs/{job_id}")
def get_translation_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """翻译任务进度别名：仅接受 translate / translate_block 类型。"""
    jid = deps.uuid_or_404(job_id, JOB_NOT_FOUND, "任务不存在或无权访问")
    job = jobs_service.get_job(db, jid, user.id)
    if job.job_type not in ("translate", "translate_block"):
        raise AppError(404, JOB_NOT_FOUND, "任务不存在或无权访问")
    return jobs_service.serialize_job(db, job)
