"""路由层公共依赖与工具。

职责：
- ``get_current_user``：single_user 模式固定 owner；jwt 模式解析 Bearer。
- 用户 DTO 序列化（字段严格按契约 4.3）。
- 媒体签名校验：``st`` 签名绑定资源类型/ID/用户/token_version。
- ``JobRef`` 组装与异步任务入队（入队失败统一转 503）。
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

if TYPE_CHECKING:  # 只用于类型标注，模块导入期不加载适配器
    from app.translators.base import LlmClient

from app.config import settings
from app.core.errors import (
    AppError,
    FORBIDDEN,
    INTERNAL_ERROR,
    INVALID_MEDIA_TOKEN,
    INVALID_TOKEN,
    SERVICE_UNAVAILABLE,
    TOKEN_EXPIRED,
    UNAUTHORIZED,
)
from app.core.media import decode_media_payload
from app.core.security import decode_jwt
from app.database import get_db
from app.models import User
from app.tasks.queue import enqueue_job

logger = logging.getLogger("paperlingo.api.deps")


def uuid_or_404(value: str, code: str, message: str) -> UUID:
    """路径 UUID 解析失败按资源不存在处理（契约：资源类非法 UUID → 404）。"""
    try:
        return UUID(value)
    except (ValueError, TypeError):
        raise AppError(404, code, message)


def _owner_user(db: Session) -> User:
    """single_user 模式：按 SEED_OWNER_EMAIL（忽略大小写）取固定 owner。"""
    owner_email = (settings.seed_owner_email or "").strip().lower()
    user = db.execute(
        select(User).where(func.lower(User.email) == owner_email)
    ).scalars().first()
    if user is None:
        # bootstrap 正常会在启动时创建 owner；缺失属于运行配置异常
        raise AppError(500, INTERNAL_ERROR, "单用户 owner 不存在，请检查启动种子")
    return user


def _bearer_token(request: Request) -> str:
    """从 Authorization 头取 Bearer Token；缺失或格式错误一律 401。"""
    header = request.headers.get("Authorization") or ""
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AppError(401, UNAUTHORIZED, "缺少有效身份凭证")
    return token.strip()


def _user_from_jwt(request: Request, db: Session) -> User:
    """jwt 模式：验签 → 取用户 → 校验 token_version / is_active。"""
    token = _bearer_token(request)
    try:
        payload = decode_jwt(token)
    except (ValueError, TypeError) as exc:
        # decode_jwt 用异常消息区分过期与其它非法情况；
        # TypeError 兜底 exp 等字段类型异常，统一按无效凭证处理
        if str(exc) == "expired":
            raise AppError(401, TOKEN_EXPIRED, "身份凭证已过期")
        raise AppError(401, INVALID_TOKEN, "身份凭证无效")

    try:
        user_id = UUID(str(payload.get("sub")))
    except (ValueError, TypeError):
        raise AppError(401, INVALID_TOKEN, "身份凭证无效")

    user = db.get(User, user_id)
    if user is None:
        raise AppError(401, INVALID_TOKEN, "身份凭证无效")
    # 登出会使 token_version 自增，旧 Token 立即失效
    if int(payload.get("ver", -1)) != int(user.token_version or 0):
        raise AppError(401, INVALID_TOKEN, "身份凭证已失效")
    if not user.is_active:
        raise AppError(403, FORBIDDEN, "用户已被禁用")
    return user


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """当前用户依赖。

    - AUTH_MODE=single_user：不要求 Bearer，固定返回 owner（契约 4.1）。
    - AUTH_MODE=jwt：必须携带合法 Bearer Token。
    """
    if settings.auth_mode == "jwt":
        return _user_from_jwt(request, db)
    return _owner_user(db)


def serialize_user(user: User) -> dict:
    """User DTO：id,email,display_name,settings,created_at。"""
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "settings": user.settings or {},
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def user_from_media_token(
    db: Session, token: str | None, *, resource_type: str, resource_id: str
) -> User:
    """校验收媒体签名并返回签名绑定的用户。

    校验项：签名与过期时间（decode_media_payload 内完成）、资源类型、
    资源 ID、用户是否存在、token_version 是否一致。
    """
    try:
        payload = decode_media_payload(token)
    except (ValueError, TypeError):
        # 任何签名解析异常都按无效媒体签名处理，不向客户端泄露细节
        payload = None
    if not payload:
        raise AppError(401, INVALID_MEDIA_TOKEN, "媒体签名无效或已过期")
    if payload.get("r") != resource_type or str(payload.get("id")) != resource_id:
        raise AppError(401, INVALID_MEDIA_TOKEN, "媒体签名与资源不匹配")
    try:
        user_id = UUID(str(payload.get("uid")))
        token_version = int(payload.get("ver", -1))
    except (ValueError, TypeError):
        raise AppError(401, INVALID_MEDIA_TOKEN, "媒体签名无效或已过期")

    user = db.get(User, user_id)
    if user is None or token_version != int(user.token_version or 0):
        raise AppError(401, INVALID_MEDIA_TOKEN, "媒体签名无效或已过期")
    return user


def get_llm_client() -> "LlmClient":
    """请求级 LlmClient（CR-004 唯一例外：函数内懒加载适配器）。

    只用于“任意词收藏”的按需释义；路由与服务只依赖
    translators.base.LlmClient 端口。单词释义超时 15 秒。
    """
    from app.translators.deepseek import DeepSeekLlmClient

    return DeepSeekLlmClient(timeout=15)


def job_ref(job, deduplicated: bool = False) -> dict:
    """JobRef DTO：job_id,paper_id,job_type,status,status_url,deduplicated。"""
    return {
        "job_id": str(job.id),
        "paper_id": str(job.paper_id),
        "job_type": job.job_type,
        "status": job.status,
        "status_url": f"/api/v1/jobs/{job.id}",
        "deduplicated": deduplicated,
    }


def enqueue_or_503(job) -> None:
    """任务已提交落库后再入队；队列不可用返回 503，绝不回滚已创建记录。"""
    try:
        enqueue_job(job)
    except Exception:
        logger.exception("任务入队失败 job=%s", job.id)
        raise AppError(503, SERVICE_UNAVAILABLE, "任务队列暂不可用，请稍后重试")


def requeue_queued_job(job) -> None:
    """仅当任务仍处于 queued 时补投一次；入队失败沿用 503 语义，不吞异常。

    用于重复触发命中 dedup、直接返回同一个任务的分支：若上一次入队因 Redis
    短暂不可用失败，任务会一直停在 queued（前端轮询不到终态）。补投让用户
    重试即可立即恢复，不必等维护周期。
    重复载荷由 claim_job 的原子领取兜底，同一任务只会执行一次；入队失败时
    仍按队列不可用返回 503，与新建任务的路径保持一致。
    """
    if job is None or job.status != "queued":
        return
    enqueue_or_503(job)
