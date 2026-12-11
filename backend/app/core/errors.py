"""统一异常与错误响应。

所有同步错误使用 {"error": {code, message, details, request_id}}；
异步任务的下游失败写在 job.error 中，不用 HTTP 错误表达。
"""
from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    """业务异常：携带 HTTP 状态码与稳定错误码。"""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


# ---------- 常用错误码常量（与 API 规范一致） ----------
VALIDATION_ERROR = "VALIDATION_ERROR"
URL_NOT_ALLOWED = "URL_NOT_ALLOWED"
INVALID_CURSOR = "INVALID_CURSOR"
UNAUTHORIZED = "UNAUTHORIZED"
INVALID_TOKEN = "INVALID_TOKEN"
TOKEN_EXPIRED = "TOKEN_EXPIRED"
INVALID_MEDIA_TOKEN = "INVALID_MEDIA_TOKEN"
INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
FORBIDDEN = "FORBIDDEN"
REGISTRATION_DISABLED = "REGISTRATION_DISABLED"
AUTH_DISABLED = "AUTH_DISABLED"
SYSTEM_TERM_READONLY = "SYSTEM_TERM_READONLY"
PAPER_NOT_FOUND = "PAPER_NOT_FOUND"
JOB_NOT_FOUND = "JOB_NOT_FOUND"
BLOCK_NOT_FOUND = "BLOCK_NOT_FOUND"
FIGURE_NOT_FOUND = "FIGURE_NOT_FOUND"
SECTION_NOT_FOUND = "SECTION_NOT_FOUND"
GLOSSARY_TERM_NOT_FOUND = "GLOSSARY_TERM_NOT_FOUND"
VOCABULARY_ITEM_NOT_FOUND = "VOCABULARY_ITEM_NOT_FOUND"
SAVED_WORD_NOT_FOUND = "SAVED_WORD_NOT_FOUND"
PAPER_DUPLICATE = "PAPER_DUPLICATE"
EMAIL_EXISTS = "EMAIL_EXISTS"
TERM_EXISTS = "TERM_EXISTS"
JOB_ACTIVE = "JOB_ACTIVE"
JOB_NOT_RETRYABLE = "JOB_NOT_RETRYABLE"
JOB_NOT_CANCELABLE = "JOB_NOT_CANCELABLE"
PAPER_NOT_PARSED = "PAPER_NOT_PARSED"
PAPER_IMPORTING = "PAPER_IMPORTING"
PAPER_ALREADY_PARSED = "PAPER_ALREADY_PARSED"
BLOCK_ALREADY_TRANSLATED = "BLOCK_ALREADY_TRANSLATED"
BLOCK_NOT_TRANSLATABLE = "BLOCK_NOT_TRANSLATABLE"
FILE_GONE = "FILE_GONE"
FILE_TOO_LARGE = "FILE_TOO_LARGE"
UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
INVALID_FILE = "INVALID_FILE"
INVALID_TITLE = "INVALID_TITLE"
INVALID_WORD = "INVALID_WORD"
WEAK_PASSWORD = "WEAK_PASSWORD"
RATE_LIMITED = "RATE_LIMITED"
INTERNAL_ERROR = "INTERNAL_ERROR"
SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "")


def error_body(
    code: str, message: str, details: dict[str, Any], request: Request
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": _request_id(request),
        }
    }


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(exc.code, exc.message, exc.details, request),
    )


async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    # 契约要求参数错误返回 400 VALIDATION_ERROR（而非 FastAPI 默认 422）；
    # 密码长度问题按契约单独返回 422 WEAK_PASSWORD。
    from fastapi.encoders import jsonable_encoder

    errors = jsonable_encoder(exc.errors())
    for err in errors:
        loc = err.get("loc") or []
        if "password" in loc and err.get("type") in (
            "string_too_short", "string_too_long",
        ):
            return JSONResponse(
                status_code=422,
                content=error_body(
                    WEAK_PASSWORD, "密码长度不符合要求", {"errors": errors}, request
                ),
            )
    details = {"errors": errors}
    return JSONResponse(
        status_code=400,
        content=error_body(VALIDATION_ERROR, "请求参数不合法", details, request),
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    # 未匹配路由等框架级错误也套用统一结构
    message = exc.detail if isinstance(exc.detail, str) else "请求失败"
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body("HTTP_ERROR", message, {}, request),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # 只记录异常类型，不记录请求体与密钥
    import logging

    logging.getLogger("paperlingo").exception(
        "未处理异常 request_id=%s type=%s", _request_id(request), type(exc).__name__
    )
    return JSONResponse(
        status_code=500,
        content=error_body(INTERNAL_ERROR, "服务端内部错误", {}, request),
    )
