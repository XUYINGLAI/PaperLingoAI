"""短期媒体签名 URL。

st = base64url(payload) + "." + base64url(HMAC-SHA256(payload))
payload 绑定：资源类型、资源 ID、用户 ID、token_version、过期时间。
签名参数禁止写日志。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import quote

from app.config import settings


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign_media_token(
    resource_type: str,
    resource_id: str,
    user_id: str,
    token_version: int,
    ttl: int | None = None,
) -> str:
    payload: dict[str, Any] = {
        "r": resource_type,
        "id": resource_id,
        "uid": user_id,
        "ver": token_version,
        "exp": int(time.time()) + (ttl or settings.media_token_ttl),
    }
    raw = _b64url(json.dumps(payload, separators=(",", ":")).encode())
    sig = hmac.new(
        settings.secret_key.encode("utf-8"), raw.encode("ascii"), hashlib.sha256
    ).digest()
    return raw + "." + _b64url(sig)


def decode_media_payload(token: str | None) -> dict | None:
    """只验签并返回 payload（用于先确认签名，再做资源/用户绑定校验）。"""
    if not token or "." not in token:
        return None
    raw, sig_b64 = token.rsplit(".", 1)
    expected = hmac.new(
        settings.secret_key.encode("utf-8"), raw.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        if not hmac.compare_digest(expected, _b64url_decode(sig_b64)):
            return None
        payload = json.loads(_b64url_decode(raw))
    except (ValueError, json.JSONDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return payload


def verify_media_token(
    token: str | None,
    resource_type: str,
    resource_id: str,
    user_id: str,
    token_version: int,
) -> bool:
    if not token or "." not in token:
        return False
    raw, sig_b64 = token.rsplit(".", 1)
    expected = hmac.new(
        settings.secret_key.encode("utf-8"), raw.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        if not hmac.compare_digest(expected, _b64url_decode(sig_b64)):
            return False
        payload = json.loads(_b64url_decode(raw))
    except (ValueError, json.JSONDecodeError):
        return False
    return (
        payload.get("r") == resource_type
        and str(payload.get("id")) == resource_id
        and str(payload.get("uid")) == user_id
        and int(payload.get("ver", -1)) == int(token_version)
        and int(payload.get("exp", 0)) >= int(time.time())
    )


def media_url(
    resource_type: str, resource_id: str, user_id: str, token_version: int
) -> str:
    token = sign_media_token(resource_type, resource_id, user_id, token_version)
    return f"?st={quote(token, safe='')}"
