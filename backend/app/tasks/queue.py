"""Redis LIST 队列（环境没有 RQ/Celery，用自研队列）。"""
from __future__ import annotations

import json
from typing import Any

import redis

from app.config import settings

Q_URL_IMPORT = "paperlingo:q:url_import"
Q_PARSE = "paperlingo:q:parse"
Q_TRANSLATE = "paperlingo:q:translate"
Q_VOCABULARY = "paperlingo:q:vocabulary"
Q_CLEANUP = "paperlingo:q:cleanup"

ALL_QUEUES = [Q_URL_IMPORT, Q_PARSE, Q_TRANSLATE, Q_VOCABULARY, Q_CLEANUP]

QUEUE_BY_JOB_TYPE = {
    "url_import": Q_URL_IMPORT,
    "parse": Q_PARSE,
    "translate": Q_TRANSLATE,
    "translate_block": Q_TRANSLATE,
    "vocabulary": Q_VOCABULARY,
    "cleanup": Q_CLEANUP,
}


class RedisTaskQueue:
    def __init__(self, url: str | None = None) -> None:
        self.client = redis.from_url(
            url or settings.redis_url, decode_responses=True
        )

    def enqueue(self, queue: str, payload: dict[str, str]) -> None:
        self.client.rpush(queue, json.dumps(payload, ensure_ascii=False))

    def dequeue(
        self, queues: list[str] | None = None, timeout: int = 3
    ) -> dict[str, Any] | None:
        result = self.client.blpop(queues or ALL_QUEUES, timeout=timeout)
        if not result:
            return None
        _queue, raw = result
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def ping(self) -> bool:
        return bool(self.client.ping())


def enqueue_job(job) -> None:
    """按任务类型入队；调用方负责在 DB 提交之后调用。"""
    queue = QUEUE_BY_JOB_TYPE.get(job.job_type)
    if queue is None:
        return
    RedisTaskQueue().enqueue(
        queue, {"job_id": str(job.id), "paper_id": str(job.paper_id)}
    )
