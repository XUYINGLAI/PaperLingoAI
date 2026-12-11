"""自研 Worker：消费 Redis LIST 队列，领取任务、心跳、维护与重启恢复。

恢复链：
1. 启动时把数据库里 queued 的任务重新入队（_requeue_pending）；
2. 维护循环每 60 秒补偿一次：心跳超时回收、queued 超龄任务重投、
   「解析成功但没有翻译任务」的论文补建翻译任务（_maintain）。
API 内联守护线程与独立进程（python -m app.tasks.worker）共用本类。
"""
from __future__ import annotations

import logging
import threading
import time
from uuid import UUID

from sqlalchemy import select

from app.bootstrap import bootstrap
from app.config import settings
from app.core.logging import setup_logging
from app.database import SessionLocal, init_db
from app.models import Job
from app.services.jobs import (
    claim_job, disable_vocabulary_jobs, fail_stuck_jobs, find_lost_queued_jobs,
    reconcile_paper_stage_status, recover_orphaned_translations, touch_heartbeat,
)
from app.tasks.queue import RedisTaskQueue, enqueue_job
from app.tasks.runner import process_job

logger = logging.getLogger("paperlingo.worker")

# ---- 补偿参数（架构裁决：本轮保持常量，不做配置化）----
# 1) 维护间隔 60 秒；
# 2) queued 判定阈值 45 秒（正常入队 1–2 秒即被领取，45 秒远大于正常延迟，
#    又保证 Redis 恢复后该任务在下一个维护周期一定满足条件 → ≤1 个周期恢复）；
# 3) 单任务补投成功后的节流 600 秒：长任务占住 Worker 时，队列里同一任务最多
#    6 条重复载荷/小时，重复载荷由 claim_job 原子领取兜底，只执行一次。
# 补投失败不写节流：Redis 持续不可用时每个维护周期（60 秒）重试一次。
MAINTENANCE_INTERVAL_SECONDS = 60.0
LOST_QUEUED_AGE_SECONDS = 45
REQUEUE_THROTTLE_SECONDS = 600.0
# 队列读取失败的日志限频：Redis 断开时 Worker 每 2 秒重试一次，日志不能刷屏。
QUEUE_ERROR_LOG_INTERVAL_SECONDS = 60.0


class Worker:
    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.queue = RedisTaskQueue()
        self._requeued_at: dict[UUID, float] = {}
        self._last_queue_error = 0.0

    def start_background(self) -> threading.Thread:
        thread = threading.Thread(target=self.run, name="paperlingo-worker", daemon=True)
        thread.start()
        return thread

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        logger.info("Worker 启动，队列=%s", "5 个")
        # CR-006：启动时先把历史 vocabulary 任务标记停用，避免重新入队后执行提取
        try:
            with SessionLocal() as session:
                disabled = disable_vocabulary_jobs(session)
            if disabled:
                logger.info("已停用历史 vocabulary 任务 %d 个", disabled)
        except Exception:
            logger.exception("停用历史 vocabulary 任务失败")
        self._requeue_pending()
        last_maintenance = 0.0
        while not self.stop_event.is_set():
            # 维护放在循环开头：重启后第一轮（last_maintenance=0）立即执行，
            # 不必等 60 秒；后续每个维护周期执行一次。长任务执行中维护会顺延到
            # 该任务结束（单线程 Worker），queued 任务的重启恢复由 _requeue_pending 兜底。
            now = time.monotonic()
            if now - last_maintenance > MAINTENANCE_INTERVAL_SECONDS:
                last_maintenance = now
                self._maintain()

            try:
                payload = self.queue.dequeue(timeout=2)
            except Exception as exc:
                # Redis 暂不可用：等待恢复，不退出进程；错误日志限频，避免刷屏
                now = time.monotonic()
                if now - self._last_queue_error >= QUEUE_ERROR_LOG_INTERVAL_SECONDS:
                    self._last_queue_error = now
                    logger.warning("队列读取失败，2 秒后重试（60 秒内不再重复记录）：%s", exc)
                self.stop_event.wait(2)
                continue

            if payload:
                self._handle_payload(payload)

    def _maintain(self) -> None:
        """周期补偿：心跳回收 → 阶段状态对账 → 入队重投 → 断档论文补建。

        每个动作各自捕获异常：任一失败都不影响其它补偿，也不退出 Worker。
        """
        recovered = 0
        try:
            with SessionLocal() as session:
                recovered = fail_stuck_jobs(session)
        except Exception:
            logger.exception("心跳维护失败")
        if recovered:
            logger.warning("回收心跳超时任务 %d 个", recovered)

        reconciled = 0
        try:
            with SessionLocal() as session:
                reconciled = reconcile_paper_stage_status(session)
        except Exception:
            logger.exception("回写论文阶段状态失败")
        if reconciled:
            logger.warning("回写卡住的论文阶段状态 %d 个", reconciled)

        lost: list[Job] = []
        try:
            with SessionLocal() as session:
                lost = find_lost_queued_jobs(session)
        except Exception:
            logger.exception("扫描待重投任务失败")
        requeued = 0
        for job in lost:
            if not self._should_requeue(job.id):
                continue
            try:
                enqueue_job(job)
            except Exception as exc:
                # Redis 仍不可用：不写节流，下一个维护周期（60 秒）再试；日志限频
                logger.warning("补偿重投失败（下个维护周期重试）job=%s：%s", job.id, exc)
                continue
            self._requeued_at[job.id] = time.monotonic()
            requeued += 1
        if requeued:
            logger.warning("补偿重投丢失入队的任务 %d 个", requeued)

        try:
            with SessionLocal() as session:
                created = recover_orphaned_translations(session)
        except Exception:
            logger.exception("扫描「解析成功但无翻译任务」论文失败")
            created = []
        for job in created:
            try:
                enqueue_job(job)
            except Exception:
                # 入队失败也有兜底：下一轮 queued 超龄扫描会把它重新捡起来
                logger.exception("补建翻译任务入队失败 job=%s", job.id)
        if created:
            logger.warning("恢复「解析成功但无翻译任务」的论文 %d 篇", len(created))

        # 清理过期节流记录，避免长时间运行后字典无限增长
        now = time.monotonic()
        for job_id, ts in list(self._requeued_at.items()):
            if now - ts > 3600:
                del self._requeued_at[job_id]

    def _should_requeue(self, job_id: UUID) -> bool:
        """补投节流：同一任务补投成功后 600 秒内不再补投；失败不写节流。"""
        last_success = self._requeued_at.get(job_id)
        return (
            last_success is None
            or time.monotonic() - last_success >= REQUEUE_THROTTLE_SECONDS
        )

    def _handle_payload(self, payload: dict) -> None:
        raw_id = payload.get("job_id")
        if not raw_id:
            return
        try:
            job_id = UUID(raw_id)
        except (ValueError, TypeError):
            return
        with SessionLocal() as session:
            if not claim_job(session, job_id):
                # 已被其他 Worker 领取 / 已取消 / 不存在
                return
        heartbeat_stop = threading.Event()
        heartbeat = threading.Thread(
            target=self._heartbeat, args=(job_id, heartbeat_stop), daemon=True
        )
        heartbeat.start()
        try:
            process_job(job_id)
        finally:
            heartbeat_stop.set()

    def _heartbeat(self, job_id: UUID, stop: threading.Event) -> None:
        while not stop.wait(30):
            try:
                with SessionLocal() as session:
                    touch_heartbeat(session, job_id)
            except Exception:
                logger.exception("心跳更新失败 job=%s", job_id)

    def _requeue_pending(self) -> None:
        """重启恢复：把数据库里 queued 的任务重新入队（重复载荷由原子领取兜底）。"""
        try:
            with SessionLocal() as session:
                jobs = session.execute(
                    select(Job).where(Job.status == "queued")
                ).scalars().all()
                for job in jobs:
                    enqueue_job(job)
            if jobs:
                logger.info("重启恢复：重新入队 %d 个 queued 任务", len(jobs))
        except Exception:
            logger.exception("重启恢复入队失败")


def main() -> None:
    setup_logging(settings.log_level)
    init_db()
    with SessionLocal() as session:
        bootstrap(session)
    Worker().run()


if __name__ == "__main__":
    main()
