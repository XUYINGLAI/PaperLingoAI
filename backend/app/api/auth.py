"""鉴权与用户接口。

MVP 默认 AUTH_MODE=single_user：注册/登录禁用，所有请求以种子 owner 身份工作；
jwt 模式为预留能力，注册/登录按契约实现。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import deps
from app.config import settings
from app.core.errors import (
    AppError,
    AUTH_DISABLED,
    EMAIL_EXISTS,
    FORBIDDEN,
    INVALID_CREDENTIALS,
    REGISTRATION_DISABLED,
)
from app.core.security import create_jwt, hash_password, verify_password
from app.database import get_db
from app.models import User
from app.schemas.auth import LoginIn, RegisterIn

router = APIRouter()

# JWT 有效期 24 小时（秒），与 API 规范 10.1.2 的 expires_in 一致
TOKEN_EXPIRES_IN = 86400


@router.post("/api/v1/auth/register", status_code=201)
def register(payload: RegisterIn, db: Session = Depends(get_db)) -> dict:
    """注册（仅 jwt 模式）；邮箱统一小写存储并做大小写不敏感唯一校验。"""
    if settings.auth_mode != "jwt":
        raise AppError(403, REGISTRATION_DISABLED, "单用户模式下不开放注册")

    email = payload.email.strip().lower()
    exists = db.execute(
        select(User.id).where(func.lower(User.email) == email)
    ).first()
    if exists is not None:
        raise AppError(409, EMAIL_EXISTS, "邮箱已注册")

    user = User(
        email=email,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        settings={},
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return deps.serialize_user(user)


@router.post("/api/v1/auth/login")
def login(payload: LoginIn, db: Session = Depends(get_db)) -> dict:
    """登录（仅 jwt 模式）：校验密码与启用状态，签发 JWT。"""
    if settings.auth_mode != "jwt":
        raise AppError(403, AUTH_DISABLED, "单用户模式下无需登录")

    email = payload.email.strip().lower()
    user = db.execute(
        select(User).where(func.lower(User.email) == email)
    ).scalars().first()
    if user is None or not verify_password(payload.password, user.password_hash):
        # 统一提示，避免枚举邮箱
        raise AppError(401, INVALID_CREDENTIALS, "邮箱或密码错误")
    if not user.is_active:
        raise AppError(403, FORBIDDEN, "用户已被禁用")

    token = create_jwt(
        str(user.id), int(user.token_version or 0), expires_in=TOKEN_EXPIRES_IN
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": TOKEN_EXPIRES_IN,
        "user": deps.serialize_user(user),
    }


@router.post("/api/v1/auth/logout", status_code=204)
def logout(
    user: User = Depends(deps.get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """登出：token_version + 1，使所有旧 Token 与媒体签名 URL 失效。"""
    user.token_version = int(user.token_version or 0) + 1
    db.commit()
    return Response(status_code=204)


@router.get("/api/v1/users/me")
def me(user: User = Depends(deps.get_current_user)) -> dict:
    """当前用户信息；single_user 模式返回种子 owner。"""
    return deps.serialize_user(user)
