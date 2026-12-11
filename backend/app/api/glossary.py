"""术语表接口：列表/新增/更新/删除。

约束：
- category 必须属于 9 类枚举；protection_mode 仅 protect / translate；
- 只允许编辑/删除用户术语，系统术语返回 403 SYSTEM_TERM_READONLY。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api import deps
from app.core.errors import AppError, GLOSSARY_TERM_NOT_FOUND, VALIDATION_ERROR
from app.database import get_db
from app.models import GlossaryCategory, ProtectionMode, User
from app.schemas.glossary import GlossaryCreateIn, GlossaryUpdateIn
from app.services import glossary as glossary_service

router = APIRouter()

# 由枚举生成合法集合，避免与模型约束脱节
VALID_CATEGORIES = {item.value for item in GlossaryCategory}
VALID_PROTECTION_MODES = {item.value for item in ProtectionMode}
VALID_SCOPES = {"global", "user", "effective"}


def _validate_category(category: str | None) -> None:
    if category is not None and category not in VALID_CATEGORIES:
        raise AppError(
            400, VALIDATION_ERROR, "category 不合法",
            {"allowed": sorted(VALID_CATEGORIES)},
        )


def _validate_protection_mode(mode: str | None) -> None:
    if mode is not None and mode not in VALID_PROTECTION_MODES:
        raise AppError(
            400, VALIDATION_ERROR, "protection_mode 不合法",
            {"allowed": sorted(VALID_PROTECTION_MODES)},
        )


@router.get("/api/v1/glossary")
def list_terms(
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(None),
    q: str | None = Query(None),
    category: str | None = Query(None),
    scope: str = Query("effective"),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """术语列表：scope=global/user/effective（默认 effective，用户覆盖系统）。"""
    if scope not in VALID_SCOPES:
        raise AppError(
            400, VALIDATION_ERROR, "scope 不合法",
            {"allowed": sorted(VALID_SCOPES)},
        )
    _validate_category(category)
    return glossary_service.list_terms(
        db, user.id,
        scope=scope, q=q, category=category, cursor=cursor, limit=limit,
    )


@router.post("/api/v1/glossary", status_code=201)
def create_term(
    payload: GlossaryCreateIn,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """新增用户术语；同名（归一化后）409 TERM_EXISTS。"""
    _validate_category(payload.category)
    _validate_protection_mode(payload.protection_mode)
    term = glossary_service.create_term(
        db, user.id,
        term=payload.term,
        explanation=payload.explanation,
        category=payload.category,
        protection_mode=payload.protection_mode,
        case_sensitive=payload.case_sensitive,
    )
    return glossary_service.serialize_term(term)


@router.put("/api/v1/glossary/{term_id}")
def update_term(
    term_id: str,
    payload: GlossaryUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """部分更新用户术语；系统术语/非本人术语由服务层拒绝。"""
    tid = deps.uuid_or_404(
        term_id, GLOSSARY_TERM_NOT_FOUND, "术语不存在或无权访问"
    )
    # exclude_none：只提交客户端明确提供的字段
    values = payload.model_dump(exclude_none=True)
    _validate_category(values.get("category"))
    _validate_protection_mode(values.get("protection_mode"))

    term = glossary_service.update_term(db, user.id, tid, values)
    return glossary_service.serialize_term(term)


@router.delete("/api/v1/glossary/{term_id}", status_code=204)
def delete_term(
    term_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> Response:
    """删除用户术语；系统术语返回 403 SYSTEM_TERM_READONLY。"""
    tid = deps.uuid_or_404(
        term_id, GLOSSARY_TERM_NOT_FOUND, "术语不存在或无权访问"
    )
    glossary_service.delete_term(db, user.id, tid)
    return Response(status_code=204)
