"""通用 DTO 与分页游标工具。"""
from __future__ import annotations

import base64

from app.core.errors import AppError, INVALID_CURSOR


def encode_cursor(parts: str) -> str:
    """游标对客户端不透明：base64url 编码，内容由服务端定义。"""
    return base64.urlsafe_b64encode(parts.encode("utf-8")).rstrip(b"=").decode("ascii")


def decode_cursor(cursor: str) -> str:
    try:
        return base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("utf-8")
    except Exception:
        raise AppError(400, INVALID_CURSOR, "分页游标非法")
