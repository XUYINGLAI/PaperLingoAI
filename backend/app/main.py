"""FastAPI 应用入口：配置、建表、种子、内联 Worker、路由与统一错误。"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.bootstrap import bootstrap
from app.config import settings
from app.core.errors import (
    AppError, app_error_handler, http_exception_handler,
    unhandled_exception_handler, validation_error_handler,
)
from app.core.logging import new_request_id, request_id_var, setup_logging
from app.database import SessionLocal, init_db
from app.tasks.worker import Worker

logger = logging.getLogger("paperlingo.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(settings.log_level)
    init_db()
    with SessionLocal() as session:
        bootstrap(session)
    worker: Worker | None = None
    if settings.run_inline_worker:
        worker = Worker()
        worker.start_background()
        logger.info("内联 Worker 已启动")
    yield
    if worker is not None:
        worker.stop()


app = FastAPI(
    title="PaperLingo AI API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    """为每个请求生成 request_id，写入上下文与响应头。"""
    rid = new_request_id()
    request.state.request_id = rid
    token = request_id_var.set(rid)
    try:
        response = await call_next(request)
    finally:
        request_id_var.reset(token)
    response.headers["X-Request-Id"] = rid
    return response


app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

# 路由注册（所有业务路由前缀 /api/v1；健康检查在根路径）
from app.api import (  # noqa: E402  路由导入放在应用配置之后
    auth, glossary, jobs, meta, papers, reading, translations, vocabulary,
)

app.include_router(auth.router)
app.include_router(papers.router)
app.include_router(jobs.router)
app.include_router(reading.router)
app.include_router(translations.router)
app.include_router(glossary.router)
app.include_router(vocabulary.router)
app.include_router(meta.router)
app.include_router(meta.root_router)
