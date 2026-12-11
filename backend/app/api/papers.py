"""论文导入与文件流接口。

上传/导入先同步落库（含 job），再入队；入队失败不清除记录，返回 503。
媒体（原文件/图片）支持 ?st= 短期签名，也接受当前用户身份直接访问。
"""
from __future__ import annotations

from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, Form, Query, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api import deps
from app.config import settings
from app.core.errors import (
    AppError,
    FIGURE_NOT_FOUND,
    FILE_GONE,
    INVALID_MEDIA_TOKEN,
    PAPER_ALREADY_PARSED,
    PAPER_IMPORTING,
    PAPER_NOT_FOUND,
    VALIDATION_ERROR,
)
from app.core.storage import storage
from app.database import get_db
from app.models import FigureAsset, Paper, User
from app.schemas.paper import DisplayTitleIn, ForceIn, ImportUrlIn
from app.services import jobs as jobs_service
from app.services import papers as papers_service
from app.services import reading as reading_service

router = APIRouter()


def _get_paper_any_user(db: Session, paper_id: UUID) -> Paper:
    """按 ID 取未删除论文（不校验归属；媒体签名分支使用）。"""
    paper = db.get(Paper, paper_id)
    if paper is None or paper.deleted_at is not None:
        raise AppError(404, PAPER_NOT_FOUND, "论文不存在或无权访问")
    return paper


def _content_disposition(mime: str | None, download: bool) -> str:
    """PDF 默认 inline，其它格式与 download=1 用 attachment。"""
    disposition = "inline" if (mime == "application/pdf" and not download) else "attachment"
    return disposition


def _file_headers(
    *, mime: str | None, filename: str, sha256: str | None, download: bool
) -> dict:
    """组装下载响应头：ETag 用 sha256，文件名按 RFC 5987 编码。"""
    headers: dict[str, str] = {}
    if sha256:
        headers["ETag"] = f'"{sha256}"'
    disposition = _content_disposition(mime, download)
    headers["Content-Disposition"] = (
        f"{disposition}; filename*=UTF-8''{quote(filename or 'file', safe='')}"
    )
    return headers


@router.post("/api/v1/papers/upload", status_code=201)
async def upload_paper(
    request: Request,
    auto_parse: bool = Form(True),
    title: str | None = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """上传 PDF/DOCX：同步校验落盘，解析任务异步执行。

    Q3 单文件口径：一次只接受一个 file 字段；多文件请求按 400
    VALIDATION_ERROR 拒绝，不提供批量上传/上传队列。
    读取上限取 PDF/DOCX 较大值 + 1 字节：多出的 1 字节用于让服务层
    识别“实际文件超过限制”并返回 413，避免把超大文件完整读入内存。
    """
    form = await request.form()
    file_values = [value for key, value in form.multi_items() if key == "file"]
    if len(file_values) != 1:
        raise AppError(
            400, VALIDATION_ERROR, "一次只能导入一篇论文（只接受一个文件）"
        )
    file = file_values[0]
    read_limit = max(settings.max_pdf_mb, settings.max_docx_mb) * 1024 * 1024 + 1
    data = file.file.read(read_limit)

    paper, job = papers_service.create_upload(
        db, user, filename=file.filename, data=data,
        auto_parse=auto_parse, title=title,
    )
    if job is not None:
        deps.enqueue_or_503(job)

    return {
        "paper": reading_service.serialize_summary(db, paper),
        "job": deps.job_ref(job) if job is not None else None,
        "deduplicated": False,
    }


@router.post("/api/v1/papers/import-url", status_code=202)
def import_url(
    payload: ImportUrlIn,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """URL 导入：同步安全预检 + 建记录，下载/落盘/解析由 url_import 任务完成。"""
    paper, job = papers_service.create_url_import(
        db, user, payload.url, payload.auto_parse
    )
    deps.enqueue_or_503(job)
    return {
        "paper": reading_service.serialize_summary(db, paper),
        "job": deps.job_ref(job),
    }


@router.get("/api/v1/papers")
def list_papers(
    limit: int = Query(20, ge=1, le=100),
    cursor: str | None = Query(None),
    q: str | None = Query(None),
    status: str | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """论文列表（分页，按 created_at 倒序；status 过滤 display_status）。"""
    return papers_service.list_papers(
        db, user, q=q, status=status, cursor=cursor, limit=limit
    )


@router.get("/api/v1/papers/{paper_id}")
def get_paper(
    paper_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """论文详情（PaperDetail，含最新任务摘要与文件签名 URL）。"""
    paper = papers_service.get_paper(db, user, paper_id)
    return reading_service.serialize_detail(db, paper, user)


@router.patch("/api/v1/papers/{paper_id}")
def rename_paper(
    paper_id: str,
    payload: DisplayTitleIn,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """重命名论文（CR-001）：只改 display_title；null 清除别名。

    内容非法 → 422 INVALID_TITLE；请求体结构错误 → 400 VALIDATION_ERROR；
    论文不存在/非本人 → 404 PAPER_NOT_FOUND。
    """
    paper = papers_service.rename_paper(
        db, user, paper_id, payload.display_title
    )
    return reading_service.serialize_summary(db, paper)


@router.delete("/api/v1/papers/{paper_id}", status_code=204)
def delete_paper(
    paper_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> Response:
    """软删除论文并创建 cleanup 任务；重复删除幂等返回 204。"""
    job = papers_service.delete_paper(db, user, paper_id)
    if job is not None:
        deps.enqueue_or_503(job)
    return Response(status_code=204)


@router.get("/api/v1/papers/{paper_id}/file")
def paper_file(
    paper_id: str,
    request: Request,
    st: str | None = Query(None),
    download: bool = Query(False),
    db: Session = Depends(get_db),
) -> FileResponse:
    """原始文件流。

    - 有 st：验签并校验资源/用户/token_version 绑定，不依赖 Bearer；
    - 无 st：使用当前用户并校验论文归属（single_user 下即本人）。
    Starlette FileResponse 原生支持 Range（206）。
    """
    # 只要查询参数“存在”就必须验签（?st= 空值也按非法签名处理）
    if st is not None:
        pid = deps.uuid_or_404(paper_id, PAPER_NOT_FOUND, "论文不存在或无权访问")
        user = deps.user_from_media_token(
            db, st, resource_type="paper_file", resource_id=str(pid)
        )
        paper = _get_paper_any_user(db, pid)
        if paper.user_id != user.id:
            raise AppError(401, INVALID_MEDIA_TOKEN, "媒体签名与资源不匹配")
        path, mime, filename = papers_service.file_info(db, user, str(pid))
    else:
        user = deps.get_current_user(request, db)
        paper = papers_service.get_paper(db, user, paper_id)
        path, mime, filename = papers_service.file_info(db, user, paper_id)

    headers = _file_headers(
        mime=mime, filename=filename, sha256=paper.file_sha256, download=download
    )
    return FileResponse(path, media_type=mime, headers=headers)


@router.get("/api/v1/figures/{figure_id}/file")
def figure_file(
    figure_id: str,
    request: Request,
    st: str | None = Query(None),
    db: Session = Depends(get_db),
) -> FileResponse:
    """图片流：签名校验同原文件；unavailable 或无存储键按 404 处理。"""
    fid = deps.uuid_or_404(figure_id, FIGURE_NOT_FOUND, "图片不存在")
    if st is not None:
        user = deps.user_from_media_token(
            db, st, resource_type="figure", resource_id=str(fid)
        )
    else:
        user = deps.get_current_user(request, db)

    figure = db.get(FigureAsset, fid)
    if figure is None:
        raise AppError(404, FIGURE_NOT_FOUND, "图片不存在")
    paper = db.get(Paper, figure.paper_id)
    if paper is None or paper.deleted_at is not None:
        raise AppError(404, FIGURE_NOT_FOUND, "图片不存在")

    if paper.user_id != user.id:
        # 无签名时按资源不可见处理；签名与资源归属不一致视为签名非法
        if st is not None:
            raise AppError(401, INVALID_MEDIA_TOKEN, "媒体签名与资源不匹配")
        raise AppError(404, FIGURE_NOT_FOUND, "图片不存在")

    if figure.extraction_status == "unavailable" or not figure.storage_key:
        raise AppError(404, FIGURE_NOT_FOUND, "图片不可用")
    path = storage.local_path(figure.storage_key)
    if path is None:
        raise AppError(410, FILE_GONE, "图片文件已清理")

    headers = {
        "ETag": f'"{figure.sha256}"',
        "Cache-Control": "private, max-age=86400",
    }
    return FileResponse(
        path, media_type=figure.mime_type or "image/png", headers=headers
    )


@router.post("/api/v1/papers/{paper_id}/parse", status_code=202)
def parse_paper(
    paper_id: str,
    response: Response,
    payload: ForceIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(deps.get_current_user),
) -> dict:
    """触发解析：活跃任务返回 200 dedup；已解析且 force=false 返回 409。"""
    paper = papers_service.get_paper(db, user, paper_id)
    force = bool(payload.force) if payload is not None else False

    # URL 导入尚未落盘（下载/存储阶段未完成）时不允许直接解析
    if paper.source_type == "url" and not paper.storage_key:
        raise AppError(
            409, PAPER_IMPORTING, "原始文件尚未就绪，导入任务仍在进行",
            {"paper_id": str(paper.id)},
        )
    if paper.parse_status == "succeeded" and not force:
        raise AppError(
            409, PAPER_ALREADY_PARSED, "论文已解析成功；如需重新解析请传 force=true"
        )

    job, created = jobs_service.create_job(db, paper, "parse")
    if not created:
        # 已有活跃任务：补投一次（上次入队可能因 Redis 不可用丢失），仍按 dedup 返回 200
        deps.requeue_queued_job(job)
        response.status_code = 200
        return deps.job_ref(job, deduplicated=True)

    db.commit()
    deps.enqueue_or_503(job)
    return deps.job_ref(job, deduplicated=False)
