"""术语服务：生效术语合并、版本指纹、CRUD 辅助。"""
from __future__ import annotations

import hashlib
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, GLOSSARY_TERM_NOT_FOUND, SYSTEM_TERM_READONLY, TERM_EXISTS
from app.models import GlossaryTerm


def effective_terms(session: Session, user_id: UUID) -> list[GlossaryTerm]:
    """全局启用术语 + 当前用户启用术语；同一 normalized_term 用户覆盖全局。"""
    rows = session.execute(
        select(GlossaryTerm).where(
            GlossaryTerm.enabled.is_(True),
            or_(
                GlossaryTerm.owner_user_id.is_(None),
                GlossaryTerm.owner_user_id == user_id,
            ),
        )
    ).scalars().all()
    merged: dict[str, GlossaryTerm] = {}
    for row in rows:
        key = row.normalized_term
        existing = merged.get(key)
        if existing is None:
            merged[key] = row
        elif existing.owner_user_id is None and row.owner_user_id is not None:
            merged[key] = row
    return sorted(merged.values(), key=lambda r: (r.normalized_term, r.term))


def glossary_version(session: Session, user_id: UUID) -> str:
    """术语表指纹：term|protection_mode|case_sensitive 排序后 SHA-256 前 16 位。"""
    parts = [
        f"{t.term}|{t.protection_mode}|{int(t.case_sensitive)}"
        for t in effective_terms(session, user_id)
    ]
    digest = hashlib.sha256("\n".join(sorted(parts)).encode("utf-8")).hexdigest()
    return digest[:16]


def serialize_term(term: GlossaryTerm) -> dict:
    is_user = term.owner_user_id is not None
    return {
        "id": str(term.id),
        "term": term.term,
        "explanation": term.explanation,
        "category": term.category,
        "source": term.source,
        "protection_mode": term.protection_mode,
        "case_sensitive": term.case_sensitive,
        "scope": "user" if is_user else "global",
        "editable": is_user,
        "created_at": term.created_at.isoformat() if term.created_at else None,
        "updated_at": term.updated_at.isoformat() if term.updated_at else None,
    }


def list_terms(
    session: Session,
    user_id: UUID,
    *,
    scope: str = "effective",
    q: str | None = None,
    category: str | None = None,
    cursor: str | None = None,
    limit: int = 20,
) -> dict:
    """列表：effective 为用户覆盖后的合并视图；分页在合并后按 normalized_term 游标。"""
    if scope == "global":
        stmt = select(GlossaryTerm).where(GlossaryTerm.owner_user_id.is_(None))
        rows = session.execute(stmt).scalars().all()
    elif scope == "user":
        stmt = select(GlossaryTerm).where(GlossaryTerm.owner_user_id == user_id)
        rows = session.execute(stmt).scalars().all()
    else:
        rows = effective_terms(session, user_id)

    if q:
        needle = q.lower()
        rows = [r for r in rows if needle in r.term.lower()]
    if category:
        rows = [r for r in rows if r.category == category]
    rows = sorted(rows, key=lambda r: (r.normalized_term, str(r.id)))
    if cursor:
        rows = [r for r in rows if r.normalized_term > cursor]
    has_more = len(rows) > limit
    page = rows[:limit]
    next_cursor = page[-1].normalized_term if has_more and page else None
    return {
        "items": [serialize_term(r) for r in page],
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


def _normalize(term: str) -> str:
    return term.strip().lower()


def create_term(
    session: Session,
    user_id: UUID,
    *,
    term: str,
    explanation: str | None,
    category: str,
    protection_mode: str,
    case_sensitive: bool,
) -> GlossaryTerm:
    normalized = _normalize(term)
    exists = session.execute(
        select(GlossaryTerm.id).where(
            GlossaryTerm.owner_user_id == user_id,
            GlossaryTerm.normalized_term == normalized,
        )
    ).first()
    if exists:
        raise AppError(409, TERM_EXISTS, "同名术语已存在")
    row = GlossaryTerm(
        owner_user_id=user_id, term=term.strip(), normalized_term=normalized,
        explanation=explanation, category=category, source="user",
        protection_mode=protection_mode, case_sensitive=case_sensitive,
        enabled=True,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def get_user_term(session: Session, user_id: UUID, term_id: UUID) -> GlossaryTerm:
    row = session.get(GlossaryTerm, term_id)
    if row is None or row.owner_user_id != user_id:
        raise AppError(404, GLOSSARY_TERM_NOT_FOUND, "术语不存在或无权访问")
    return row


def update_term(session: Session, user_id: UUID, term_id: UUID, values: dict) -> GlossaryTerm:
    row = session.get(GlossaryTerm, term_id)
    if row is None:
        raise AppError(404, GLOSSARY_TERM_NOT_FOUND, "术语不存在或无权访问")
    if row.owner_user_id is None:
        raise AppError(403, SYSTEM_TERM_READONLY, "系统术语只读")
    if row.owner_user_id != user_id:
        raise AppError(404, GLOSSARY_TERM_NOT_FOUND, "术语不存在或无权访问")
    if "term" in values and values["term"] is not None:
        normalized = _normalize(values["term"])
        conflict = session.execute(
            select(GlossaryTerm.id).where(
                GlossaryTerm.owner_user_id == user_id,
                GlossaryTerm.normalized_term == normalized,
                GlossaryTerm.id != row.id,
            )
        ).first()
        if conflict:
            raise AppError(409, TERM_EXISTS, "同名术语已存在")
        row.term = values["term"].strip()
        row.normalized_term = normalized
    for field in ("explanation", "category", "protection_mode", "case_sensitive"):
        if field in values and values[field] is not None:
            setattr(row, field, values[field])
    row.updated_at = func.now()
    session.commit()
    session.refresh(row)
    return row


def delete_term(session: Session, user_id: UUID, term_id: UUID) -> None:
    row = session.get(GlossaryTerm, term_id)
    if row is None:
        raise AppError(404, GLOSSARY_TERM_NOT_FOUND, "术语不存在或无权访问")
    if row.owner_user_id is None:
        raise AppError(403, SYSTEM_TERM_READONLY, "系统术语只读")
    if row.owner_user_id != user_id:
        raise AppError(404, GLOSSARY_TERM_NOT_FOUND, "术语不存在或无权访问")
    session.delete(row)
    session.commit()
