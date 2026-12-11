"""运行配置与健康检查。

- ``router``：/api/v1/meta（无鉴权，只暴露非敏感配置）；
- ``root_router``：/healthz、/readyz（根路径，供编排系统探活）。
"""
from __future__ import annotations

import logging
from uuid import uuid4

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.tasks.queue import RedisTaskQueue

logger = logging.getLogger("paperlingo.api.meta")

router = APIRouter()
root_router = APIRouter()


@router.get("/api/v1/meta")
def get_meta() -> dict:
    """前端启动配置：鉴权模式、注册开关、上传限制、轮询间隔。"""
    return {
        "api_version": "v1",
        "auth_mode": settings.auth_mode,
        "registration_enabled": settings.auth_mode == "jwt",
        "target_languages": ["zh-CN"],
        "upload_limits": {
            "max_pdf_mb": settings.max_pdf_mb,
            "max_docx_mb": settings.max_docx_mb,
            "max_pdf_pages": settings.max_pdf_pages,
        },
        "polling_interval_seconds": settings.polling_interval_seconds,
    }


@root_router.get("/healthz")
def healthz() -> dict:
    """进程存活探针：不校验依赖。"""
    return {"status": "ok"}


def _check_storage() -> None:
    """存储目录必须存在且可写：写入临时文件后立即删除。"""
    root = settings.storage_dir
    if not root.is_dir():
        raise RuntimeError("storage 目录不存在")
    probe = root / f".readyz-{uuid4().hex}.tmp"
    probe.write_bytes(b"ok")
    probe.unlink()


@root_router.get("/readyz")
def readyz(db: Session = Depends(get_db)) -> JSONResponse:
    """依赖就绪探针：db / redis / storage 任一失败返回 503。"""
    checks = {"db": "error", "redis": "error", "storage": "error"}

    try:
        db.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception as exc:  # 不输出连接串等敏感信息
        logger.warning("readyz db 检查失败 type=%s", type(exc).__name__)

    try:
        if not RedisTaskQueue().ping():
            raise RuntimeError("redis ping 返回 false")
        checks["redis"] = "ok"
    except Exception as exc:
        logger.warning("readyz redis 检查失败 type=%s", type(exc).__name__)

    try:
        _check_storage()
        checks["storage"] = "ok"
    except Exception as exc:
        logger.warning("readyz storage 检查失败 type=%s", type(exc).__name__)

    healthy = all(value == "ok" for value in checks.values())
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={
            "status": "ok" if healthy else "unavailable",
            "checks": checks,
        },
    )
