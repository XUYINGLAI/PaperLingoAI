"""词汇与学习接口：个人词库、收藏、复习队列、论文词汇。

收藏/删除遵循自然幂等：重复收藏 200，重复删除 204。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api import deps
from app.core.errors import AppError, PAPER_NOT_PARSED
from app.database import get_db
from app.models import User
from app.schemas.vocabulary import CollectIn, ReviewIn, VocabularyCreateIn
from app.services import learning as learning_service
from app.services import papers as papers_service
from app.services import vocabulary as vocabulary_service

router = APIRouter()


@router.get("/api/v1/vocabulary")
def list_vocabulary(
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(None),
    q: str | None = Query(None),
    paper_id: str | None = Query(None),
    difficulty: str | None = Query(None),
    part_of_speech: str | None = Query(None),
    learning_status: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """个人词库（按收藏时间倒序，游标分页）。"""
    return learning_service.list_saved(
        db, user.id,
        q=q, paper_id=paper_id, difficulty=difficulty,
        part_of_speech=part_of_speech, learning_status=learning_status,
        cursor=cursor, limit=limit,
    )


@router.post("/api/v1/vocabulary", status_code=201)
def save_vocabulary(
    payload: VocabularyCreateIn,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """收藏论文词汇：新建 201，已收藏 200（返回原条目）。"""
    entry, created = learning_service.save_word(
        db, user.id, payload.vocabulary_item_id
    )
    if not created:
        response.status_code = 200
    return entry


@router.delete("/api/v1/vocabulary/{entry_id}", status_code=204)
def delete_vocabulary(
    entry_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> Response:
    """取消收藏（按个人词库记录 ID）；本人重复删除幂等 204。"""
    learning_service.delete_saved(db, user.id, entry_id)
    return Response(status_code=204)


@router.get("/api/v1/vocabulary/review")
def review_queue(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """到期复习队列：next_review_at 已到期，或新建且未安排时间。"""
    return learning_service.review_queue(db, user.id, limit)


@router.post("/api/v1/vocabulary/review", status_code=201)
def submit_review(
    payload: ReviewIn,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """提交复习结果，更新间隔/次数/下次复习时间。"""
    return learning_service.submit_review(
        db, user.id, payload.vocabulary_item_id, payload.result
    )


@router.post("/api/v1/vocabulary/collect", status_code=201)
def collect_word(
    payload: CollectIn,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
    llm=Depends(deps.get_llm_client),
) -> dict:
    """任意单词加入个人词库（CR-004）。

    新收藏 201；已收藏 200（幂等，不新增行）。
    收藏先提交，释义生成失败不回滚，返回 definition_status=pending。
    """
    entry, created = learning_service.collect_word(
        db, user.id,
        paper_id=payload.paper_id,
        word=payload.word,
        block_id=payload.block_id,
        context_sentence=payload.context_sentence,
        llm=llm,
    )
    if not created:
        response.status_code = 200
    return entry


@router.get("/api/v1/vocabulary/lookup")
def lookup_word(
    paper_id: str = Query(...),
    word: str = Query(...),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """按论文 + 单词查询 {item, entry}；均可能为 null（CR-004）。"""
    return learning_service.lookup_word(
        db, user.id, paper_id=paper_id, word=word
    )


@router.post("/api/v1/vocabulary/{entry_id}/define")
def define_word(
    entry_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
    llm=Depends(deps.get_llm_client),
) -> dict:
    """手动重试释义：已 ready 幂等返回；失败仍 200 + pending（CR-004）。"""
    return learning_service.define_entry(db, user.id, entry_id, llm)


@router.get("/api/v1/papers/{paper_id}/vocabulary")
def paper_vocabulary(
    paper_id: str,
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(None),
    q: str | None = Query(None),
    category: str | None = Query(None),
    difficulty: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """论文词汇（含 collected/saved_entry_id），需解析成功。"""
    paper = papers_service.get_paper(db, user, paper_id)
    if paper.parse_status != "succeeded":
        raise AppError(409, PAPER_NOT_PARSED, "论文尚未解析成功")
    return vocabulary_service.list_paper_vocabulary(
        db, user.id, paper,
        q=q, category=category, difficulty=difficulty,
        cursor=cursor, limit=limit,
    )
