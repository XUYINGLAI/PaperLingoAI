"""结构化日志与 request_id 上下文。

约定：日志只记录 ID、阶段、耗时、计数；禁止记录正文、译文、密钥。
"""
from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="")
job_id_var: ContextVar[str] = ContextVar("job_id", default="")


class ContextFilter(logging.Filter):
    """把 contextvar 中的 request_id / job_id 注入日志格式。"""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get() or "-"
        record.job_id = job_id_var.get() or "-"
        return True


def setup_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if getattr(root, "_paperlingo_configured", False):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s request_id=%(request_id)s "
            "job_id=%(job_id)s %(message)s"
        )
    )
    handler.addFilter(ContextFilter())
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level, logging.INFO))
    # 降低第三方噪声
    logging.getLogger("httpx").setLevel(logging.WARNING)
    root._paperlingo_configured = True  # type: ignore[attr-defined]


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex
