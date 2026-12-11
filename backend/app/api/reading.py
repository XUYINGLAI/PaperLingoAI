"""阅读模块接口：内容流、目录、图片列表、阅读进度。

前置条件（解析成功、游标合法性等）由 reading 服务统一校验。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api import deps
from app.database import get_db
from app.models import User
from app.schemas.progress import ProgressIn
from app.services import papers as papers_service
from app.services import reading as reading_service

router = APIRouter()


@router.get("/api/v1/papers/{paper_id}/content")
def get_content(
    paper_id: str,
    section_id: str | None = Query(None),
    cursor: str | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    include_translation: bool = Query(True),
    block_types: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """按 order_index 升序返回阅读内容；limit 默认 100、最大 200。"""
    paper = papers_service.get_paper(db, user, paper_id)
    return reading_service.list_content(
        db, paper, user,
        section_id=section_id,
        block_types=block_types,
        cursor=cursor,
        limit=limit,
        include_translation=include_translation,
    )


@router.get("/api/v1/papers/{paper_id}/outline")
def get_outline(
    paper_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """章节目录；需解析成功，否则服务层返回 409 PAPER_NOT_PARSED。"""
    paper = papers_service.get_paper(db, user, paper_id)
    return reading_service.get_outline(db, paper)


@router.get("/api/v1/papers/{paper_id}/figures")
def get_figures(
    paper_id: str,
    cursor: str | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """图片列表（分页，含 unavailable 项，url=null）。"""
    paper = papers_service.get_paper(db, user, paper_id)
    return reading_service.list_figures(
        db, paper, user, cursor=cursor, limit=limit
    )


@router.get("/api/v1/papers/{paper_id}/progress")
def get_progress(
    paper_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """阅读进度；无记录返回契约默认值（percent=0 等）。"""
    paper = papers_service.get_paper(db, user, paper_id)
    progress = reading_service.get_progress(db, user.id, paper.id)
    return reading_service.progress_payload(paper.id, progress)


@router.put("/api/v1/papers/{paper_id}/progress")
def put_progress(
    paper_id: str,
    payload: ProgressIn,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """阅读进度幂等 Upsert；块/章节必须属于该论文，否则 400。"""
    paper = papers_service.get_paper(db, user, paper_id)
    return reading_service.upsert_progress(
        db, user, paper,
        current_block_id=payload.current_block_id,
        current_section_id=payload.current_section_id,
        percent=payload.percent,
    )
