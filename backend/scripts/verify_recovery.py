"""隔离验证脚本：入队丢失补偿 + 「解析成功但无翻译任务」恢复。

覆盖本轮修复的两个线索（PaperLingo 后端）：
A. 数据库已建任务、Redis 短暂不可用导致入队失败：任务会一直是 queued；
   修复后用「queued 超龄扫描 + 幂等重投」恢复，重复载荷不会重复执行。
B. 解析成功与翻译任务创建之间的退出窗口：论文停在 translation_status=
   not_started 且没有任何 translate 任务；修复后用「周期补偿扫描」补建，
   且不会重复建任务、不会重复生成译文、不会重复调用模型。
C. 卡在 queued/running 的论文阶段状态：任务被取消或执行中崩溃后，
   papers 的阶段字段可能永远停在 queued/running；修复后由维护循环先锁 papers
   行、再在事务内按最新任务终态回写（含与 create_job 的并发竞态用例）。

用法（在 backend 目录执行）：
    .venv\\Scripts\\python.exe scripts\\verify_recovery.py

隔离边界（不改 .env、不碰开发库与用户论文）：
- 数据库：paperlingo_test（只建本脚本自己的论文/任务，结束按主键清理）；
- Redis：REDIS_URL 的 DB 2（脚本会清掉自己写入的载荷，不碰 DB 0/1 队列）；
- 存储：data/storage_test（本脚本不写文件）；
- 模型：假 Provider，不调用 DeepSeek、不读取真实密钥。

补偿参数（架构裁决：本轮保持常量，不做配置化）：
- 维护间隔 60 秒；
- queued 判定阈值 45 秒（保证 Redis 恢复后 ≤1 个维护周期被重投）；
- 单任务补投成功后的节流 600 秒；补投失败不写节流，每个维护周期重试一次；
- 重启后第一轮维护立即执行（维护在 Worker 循环开头，last_maintenance=0），不等 60 秒。

【串行前置条件（必须遵守）】
本脚本与 8010 隔离后端、测试工程师的其他用例共用 paperlingo_test + Redis DB2，
运行期间必须串行：先停掉 8010 隔离后端，确认测试工程师没有在跑其他用例，再执行。
[A]/[B]/[C]/[E]/[F] 只操作本脚本构造的数据（[B] 用 paper_ids 限定范围）；
[D] 段调用真实的 Worker 维护循环，其中 recover_orphaned_translations 是**全库扫描**，
可能碰到同一测试库里其他人的论文——只会补建翻译任务，不删除任何数据；若测试库里有
别人正在跑的用例，请先等他们结束或改用空库，避免互相干扰。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

BACKEND = Path(__file__).resolve().parents[1]


# ---------------- 环境隔离：必须在导入 app 之前设置 ----------------
def _load_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        values[key] = val
    return values


def _test_db_url(env: dict[str, str]) -> str:
    raw = env.get("PAPERLINGO_DB", "")
    if "://" in raw:
        return raw.rsplit("/", 1)[0] + "/paperlingo_test"
    from urllib.parse import quote_plus
    user = env.get("PAPERLINGO_DB_USER", "edu")
    host = env.get("PAPERLINGO_DB_HOST", "127.0.0.1")
    port = env.get("PAPERLINGO_DB_PORT", "5433")
    return (
        f"postgresql+psycopg2://{quote_plus(user)}:{quote_plus(raw)}"
        f"@{host}:{port}/paperlingo_test"
    )


def _test_redis_url(env: dict[str, str]) -> str:
    from urllib.parse import urlsplit, urlunsplit
    raw = env.get("REDIS_URL", "") or "redis://127.0.0.1:6381/0"
    parts = urlsplit(raw)
    return urlunsplit((parts.scheme, parts.netloc, "/2", parts.query, parts.fragment))


_env = _load_env(BACKEND / ".env")
os.environ["PAPERLINGO_DB"] = _test_db_url(_env)
os.environ["REDIS_URL"] = _test_redis_url(_env)
os.environ["STORAGE_DIR"] = str(BACKEND / "data" / "storage_test")
os.environ["AUTH_MODE"] = "single_user"
os.environ["DEEPSEEK_API_KEY"] = ""  # 强制使用假 Provider，不触达真实接口

# 以脚本方式运行时 backend 不在 sys.path 中
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# ---------------- 导入项目模块（环境已隔离） ----------------
from sqlalchemy import delete, select, text  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402

from app.bootstrap import bootstrap  # noqa: E402
from app.config import settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.database import SessionLocal, init_db  # noqa: E402
from app.models import (  # noqa: E402
    DocumentBlock, Job, Paper, TranslationSegment,
)
from app.core.storage import storage  # noqa: E402
from app.services import jobs as jobs_service  # noqa: E402
from app.services import parsing as parsing_service  # noqa: E402
from app.services import reading as reading_service  # noqa: E402
from app.services.translation import run_translate  # noqa: E402
from app.tasks.queue import (  # noqa: E402
    QUEUE_BY_JOB_TYPE, RedisTaskQueue, enqueue_job,
)
from app.tasks.worker import Worker  # noqa: E402
from app.translators.base import (  # noqa: E402
    TranslationBatchResult, TranslationBlockResult,
)

UTC = timezone.utc
NOW = lambda: datetime.now(UTC)  # noqa: E731

CREATED_PAPERS: list = []


class Checker:
    def __init__(self) -> None:
        self.passed = 0
        self.failures: list[str] = []

    def check(self, name: str, cond: bool, detail: str = "") -> bool:
        if cond:
            self.passed += 1
            print(f"  PASS  {name}")
        else:
            self.failures.append(name)
            print(f"  FAIL  {name}  {detail}")
        return cond


def make_paper(session, user, *, translation="not_started", deleted=False, title=None):
    paper = Paper(
        user_id=user.id, source_type="pdf",
        display_title=title or f"__verify__{uuid4().hex[:8]}",
        parse_status="succeeded", translation_status=translation,
        deleted_at=NOW() if deleted else None,
    )
    session.add(paper)
    session.flush()
    CREATED_PAPERS.append(paper.id)
    return paper


def make_blocks(session, paper, count=2, status="pending"):
    blocks = []
    for index in range(count):
        block = DocumentBlock(
            paper_id=paper.id, order_index=index, block_type="paragraph",
            raw_text=f"Verification sentence {index}.", normalized_text=f"Verification sentence {index}.",
            translation_status=status,
        )
        session.add(block)
        blocks.append(block)
    session.flush()
    return blocks


def make_job(session, paper, job_type, status, *, created_before_seconds=0,
             finished_before_seconds=None, block_id=None):
    job = Job(
        paper_id=paper.id, user_id=paper.user_id, job_type=job_type,
        status=status, block_id=block_id,
        created_at=NOW() - timedelta(seconds=created_before_seconds),
        finished_at=(
            NOW() - timedelta(seconds=finished_before_seconds)
            if finished_before_seconds is not None else None
        ),
    )
    session.add(job)
    session.flush()
    return job


def payload_text(job) -> str:
    return json.dumps(
        {"job_id": str(job.id), "paper_id": str(job.paper_id)}, ensure_ascii=False
    )


def queue_of(job) -> str:
    return QUEUE_BY_JOB_TYPE[job.job_type]


class FakeProvider:
    """计入调用次数的假翻译 Provider（不触达 DeepSeek）。"""

    name = "fake"
    model = "fake-model"
    prompt_version = "verify-v1"

    def __init__(self) -> None:
        self.requests: list[list[str]] = []

    def translate_batch(self, request) -> TranslationBatchResult:
        self.requests.append([block.block_id for block in request.blocks])
        return TranslationBatchResult(results=[
            TranslationBlockResult(
                block_id=block.block_id,
                translated_text="译文：" + block.protected_text,
                status="success",
            )
            for block in request.blocks
        ])


def test_a_lost_queued_job(check: Checker, session, user, redis_client):
    print("\n[A] 数据库已建任务、Redis 入队失败后的恢复")
    paper_lost = make_paper(session, user)
    paper_fresh = make_paper(session, user)
    lost = make_job(session, paper_lost, "parse", "queued", created_before_seconds=600)
    fresh = make_job(session, paper_fresh, "parse", "queued", created_before_seconds=0)
    session.commit()

    found = jobs_service.find_lost_queued_jobs(session, min_age_seconds=90)
    found_ids = {job.id for job in found}
    check.check("超龄 queued 任务被识别为入队丢失", lost.id in found_ids)
    check.check("刚创建的 queued 任务不被误判", fresh.id not in found_ids)

    enqueue_job(lost)
    payload = payload_text(lost)
    items = redis_client.lrange(queue_of(lost), 0, -1)
    check.check("重投后载荷确实进入 Redis 队列", items.count(payload) == 1,
                f"count={items.count(payload)}")

    claimed = jobs_service.claim_job(session, lost.id)
    session.expire_all()
    status = session.get(Job, lost.id).status
    check.check("重复载荷只被执行一次（原子领取成功）", claimed and status == "running")

    check.check("同一任务重复领取被拒绝",
                jobs_service.claim_job(session, lost.id) is False)
    redis_client.lrem(queue_of(lost), 0, payload)
    return lost


def test_b_orphaned_translation(check: Checker, session, user):
    print("\n[B] 解析成功但没有翻译任务（退出窗口）的恢复")
    paper_orphan = make_paper(session, user)
    make_blocks(session, paper_orphan, 2)
    make_job(session, paper_orphan, "parse", "succeeded", created_before_seconds=180,
             finished_before_seconds=120)

    # 否定用例 1：用户主动取消过翻译（取消任务在解析成功之后创建）
    paper_canceled = make_paper(session, user)
    make_blocks(session, paper_canceled, 2)
    make_job(session, paper_canceled, "parse", "succeeded", created_before_seconds=300,
             finished_before_seconds=240)
    make_job(session, paper_canceled, "translate", "canceled", created_before_seconds=60)

    # 否定用例 2：论文已删除
    paper_deleted = make_paper(session, user, deleted=True)
    make_blocks(session, paper_deleted, 2)
    make_job(session, paper_deleted, "parse", "succeeded", created_before_seconds=180,
             finished_before_seconds=120)

    # 否定用例 3：没有可译块
    paper_empty = make_paper(session, user)
    make_job(session, paper_empty, "parse", "succeeded", created_before_seconds=180,
             finished_before_seconds=120)

    # 重解析场景：旧翻译任务在第二次解析之前，不能挡住恢复
    paper_reparse = make_paper(session, user)
    make_blocks(session, paper_reparse, 2)
    make_job(session, paper_reparse, "translate", "succeeded", created_before_seconds=1200)
    make_job(session, paper_reparse, "parse", "succeeded", created_before_seconds=180,
             finished_before_seconds=120)
    session.commit()

    scope = [
        paper_orphan.id, paper_canceled.id, paper_deleted.id,
        paper_empty.id, paper_reparse.id,
    ]
    created = jobs_service.recover_orphaned_translations(session, paper_ids=scope)
    by_paper: dict = {}
    for job in created:
        by_paper.setdefault(job.paper_id, []).append(job)

    check.check("断档论文补建了翻译任务", len(by_paper.get(paper_orphan.id, [])) == 1)
    session.expire_all()
    check.check("论文阶段推进到 queued",
                session.get(Paper, paper_orphan.id).translation_status == "queued")
    check.check("取消过翻译的论文不被重新拉起", paper_canceled.id not in by_paper)
    check.check("已删除论文不补建", paper_deleted.id not in by_paper)
    check.check("无可用块的论文不补建", paper_empty.id not in by_paper)
    check.check("重解析后旧翻译任务不挡恢复", len(by_paper.get(paper_reparse.id, [])) == 1)

    again = jobs_service.recover_orphaned_translations(session, paper_ids=scope)
    check.check("重复扫描不重复建任务", len(again) == 0)

    session.expire_all()
    paper = session.get(Paper, paper_orphan.id)
    count = session.execute(
        select(Job.id).where(Job.paper_id == paper.id, Job.job_type == "translate")
    ).all()
    check.check("同一论文只有 1 个 translate 任务", len(count) == 1, f"count={len(count)}")
    return paper


def test_c_no_duplicate_translation(check: Checker, session, user):
    print("\n[C] 已成功译文不会被重复生成、不会重复调用模型")
    paper = make_paper(session, user)
    pending, succeeded, failed = make_blocks(session, paper, 3)
    session.execute(
        text("UPDATE document_blocks SET translation_status='succeeded' WHERE id=:i"),
        {"i": succeeded.id},
    )
    session.execute(
        text("UPDATE document_blocks SET translation_status='failed' WHERE id=:i"),
        {"i": failed.id},
    )
    session.commit()

    job, created = jobs_service.create_job(session, paper, "translate")
    session.commit()
    jobs_service.claim_job(session, job.id)
    job = session.get(Job, job.id)
    provider = FakeProvider()
    run_translate(session, job, provider)

    sent = {block_id for request in provider.requests for block_id in request}
    check.check("待译与上次失败的块被翻译", str(pending.id) in sent and str(failed.id) in sent)
    check.check("已成功的块再次进入翻译任务时不调用模型",
                str(succeeded.id) not in sent)
    session.expire_all()
    check.check("已成功块状态保持 succeeded",
                session.get(DocumentBlock, succeeded.id).translation_status == "succeeded")

    job2, created2 = jobs_service.create_job(session, paper, "translate")
    session.commit()
    jobs_service.claim_job(session, job2.id)
    job2 = session.get(Job, job2.id)
    before = len(provider.requests)
    run_translate(session, job2, provider)
    check.check("全部块已成功时整篇重跑 0 次模型调用",
                len(provider.requests) == before,
                f"calls={len(provider.requests) - before}")


def test_d_worker_maintenance(check: Checker, session, user, redis_client):
    print("\n[D] Worker 维护循环的端到端补偿（启动/周期扫描）")
    paper = make_paper(session, user)
    make_blocks(session, paper, 2)
    make_job(session, paper, "parse", "succeeded", created_before_seconds=180,
             finished_before_seconds=120)
    lost = make_job(session, paper, "cleanup", "queued", created_before_seconds=600)
    session.commit()

    worker = Worker()
    worker._maintain()  # 等价于启动后第一轮维护

    session.expire_all()
    translate_jobs = session.execute(
        select(Job).where(Job.paper_id == paper.id, Job.job_type == "translate")
    ).scalars().all()
    check.check("维护循环补建了翻译任务",
                len(translate_jobs) == 1 and translate_jobs[0].status == "queued")

    payload_lost = payload_text(lost)
    payload_translate = payload_text(translate_jobs[0]) if translate_jobs else ""
    lost_items = redis_client.lrange(queue_of(lost), 0, -1)
    tr_items = redis_client.lrange(queue_of(translate_jobs[0]), 0, -1) if translate_jobs else []
    check.check("丢失入队的任务被重投进队列", payload_lost in lost_items)
    check.check("补建的翻译任务已入队", payload_translate in tr_items)

    worker._maintain()  # 第二轮：不应重复建任务、不应重复补投
    session.expire_all()
    translate_count = session.execute(
        select(Job.id).where(Job.paper_id == paper.id, Job.job_type == "translate")
    ).all()
    lost_items = redis_client.lrange(queue_of(lost), 0, -1)
    check.check("第二轮不重复建任务", len(translate_count) == 1)
    check.check("第二轮不重复补投（10 分钟节流）", lost_items.count(payload_lost) == 1,
                f"count={lost_items.count(payload_lost)}")

    redis_client.lrem(queue_of(lost), 0, payload_lost)
    if translate_jobs:
        redis_client.lrem(queue_of(translate_jobs[0]), 0, payload_translate)


def test_e_api_requeue(check: Checker, session, user, redis_client):
    print("\n[E] dedup 分支的幂等补投（接口层）")
    from app.api import deps as api_deps

    check.check("可翻译块常量与 parsing 模块一致",
                jobs_service.TRANSLATABLE_BLOCK_TYPES
                == parsing_service.TRANSLATABLE_BLOCK_TYPES)

    paper = make_paper(session, user, translation="queued")
    job, _created = jobs_service.create_job(session, paper, "parse")
    session.commit()

    api_deps.requeue_queued_job(job)
    payload = payload_text(job)
    items = redis_client.lrange(queue_of(job), 0, -1)
    check.check("queued 任务被补投", items.count(payload) == 1)
    redis_client.lrem(queue_of(job), 0, payload)

    jobs_service.claim_job(session, job.id)
    session.expire_all()
    job = session.get(Job, job.id)
    api_deps.requeue_queued_job(job)
    check.check("running 任务不补投",
                redis_client.lrange(queue_of(job), 0, -1).count(payload) == 0)

    paper_queued = make_paper(session, user, translation="queued")
    job_q, _ = jobs_service.create_job(session, paper_queued, "parse")
    session.commit()
    original = api_deps.enqueue_job

    def _redis_down(_job):
        raise RuntimeError("redis down")

    api_deps.enqueue_job = _redis_down
    status_code = None
    try:
        api_deps.requeue_queued_job(job_q)
    except AppError as exc:
        status_code = exc.status_code
    finally:
        api_deps.enqueue_job = original
    check.check("补投失败返回 503（不吞异常）", status_code == 503,
                f"status={status_code}")


def test_f_crash_window(check: Checker, session, backend_dir: Path):
    print("\n[F] 解析成功后、建翻译任务前进程被杀 → 重启对账（真实子进程）")
    child_source = textwrap.dedent(f"""
        import os, sys
        from pathlib import Path
        BACKEND = Path({str(backend_dir)!r})
        sys.path.insert(0, str(BACKEND))

        from app.bootstrap import bootstrap
        from app.core.storage import storage
        from app.database import SessionLocal, init_db
        from app.models import Paper
        from app.parsers.base import ParsedBlock, ParsedDocument
        from app.services import jobs as jobs_module
        from app.services import parsing as parsing_module
        from app.tasks.runner import process_job

        class FakeParser:
            name = "fake"
            version = "verify"

            def supports(self, *, filename="", mime_type=""):
                return True

            def parse(self, file_path, *, paper_id):
                blocks = [
                    ParsedBlock(order_index=i, block_type="paragraph",
                                text=f"Crash window paragraph {{i}}.", page_number=1,
                                bbox=None)
                    for i in range(2)
                ]
                return ParsedDocument(
                    title="crash-window", authors=[], abstract=None, keywords=[],
                    page_count=1, sections=[], blocks=blocks, figures=[],
                    parser_name="fake", parser_version="verify", metadata={{}},
                )

        init_db()
        with SessionLocal() as session:
            user = bootstrap(session)
            paper = Paper(user_id=user.id, source_type="pdf",
                          display_title="__verify_crash__",
                          parse_status="not_started", translation_status="not_started")
            session.add(paper)
            session.flush()
            key = f"papers/{{paper.id}}/original.pdf"
            storage.put_bytes(key, b"%PDF-1.4 crash-window", "application/pdf")
            paper.storage_key = key
            paper.file_mime = "application/pdf"
            job, _ = jobs_module.create_job(session, paper, "parse")
            session.commit()
            paper_id, job_id = paper.id, job.id
        print(paper_id, flush=True)

        parsing_module.get_parser = lambda **kwargs: FakeParser()
        _original_create_job = jobs_module.create_job

        def _crashing_create_job(session, paper, job_type, **kwargs):
            if job_type == "translate":
                os._exit(7)  # 关键：解析已成功提交，建 translate 任务前进程退出
            return _original_create_job(session, paper, job_type, **kwargs)

        jobs_module.create_job = _crashing_create_job

        with SessionLocal() as session:
            if not jobs_module.claim_job(session, job_id):
                print("CLAIM_FAILED", flush=True)
                sys.exit(3)
        process_job(job_id)
        print("NO_CRASH", flush=True)
        sys.exit(9)
    """)
    with tempfile.NamedTemporaryFile(
        "w", suffix=".py", delete=False, encoding="utf-8"
    ) as handle:
        handle.write(child_source)
        child_path = handle.name
    try:
        result = subprocess.run(
            [sys.executable, child_path], cwd=str(backend_dir),
            env=os.environ.copy(), capture_output=True, text=True, timeout=180,
        )
    finally:
        Path(child_path).unlink(missing_ok=True)

    check.check("子进程按预期在窗口内退出（exit=7）", result.returncode == 7,
                f"code={result.returncode} stderr={result.stderr[-300:]}")
    first_line = (result.stdout or "").strip().splitlines()
    if result.returncode != 7 or not first_line:
        return
    paper_id = UUID(first_line[0].strip())
    CREATED_PAPERS.append(paper_id)

    session.expire_all()
    paper = session.get(Paper, paper_id)
    check.check("解析结果已落库（parse_status=succeeded）",
                paper is not None and paper.parse_status == "succeeded")
    check.check("翻译状态仍是 not_started",
                paper is not None and paper.translation_status == "not_started")
    translate_rows = session.execute(
        select(Job.id).where(Job.paper_id == paper_id, Job.job_type == "translate")
    ).all()
    check.check("断档时没有任何 translate 任务行", len(translate_rows) == 0)

    created = jobs_service.recover_orphaned_translations(session, paper_ids=[paper_id])
    check.check("对账补建了翻译任务（只建一个）", len(created) == 1)
    again = jobs_service.recover_orphaned_translations(session, paper_ids=[paper_id])
    check.check("再次对账不重复建", len(again) == 0)
    final_count = session.execute(
        select(Job.id).where(Job.paper_id == paper_id, Job.job_type == "translate")
    ).all()
    check.check("同一论文只有 1 个 translate 任务", len(final_count) == 1)
    storage.delete(f"papers/{paper_id}/original.pdf")


def test_g_stage_status_reconcile(check: Checker, session, user):
    print("\n[G] 卡住的论文阶段状态回写（行锁 + 事务内判定）")
    p_parse_failed = make_paper(session, user)
    p_parse_failed.parse_status = "queued"
    make_job(session, p_parse_failed, "parse", "failed",
             created_before_seconds=120, finished_before_seconds=90)

    p_translate_ok = make_paper(session, user, translation="queued")
    make_job(session, p_translate_ok, "translate", "succeeded",
             created_before_seconds=120, finished_before_seconds=90)

    p_translate_canceled = make_paper(session, user, translation="running")
    make_job(session, p_translate_canceled, "translate", "canceled",
             created_before_seconds=120, finished_before_seconds=90)

    p_active = make_paper(session, user)
    p_active.parse_status = "queued"
    make_job(session, p_active, "parse", "queued", created_before_seconds=0)

    p_block_only = make_paper(session, user, translation="queued")
    block = make_blocks(session, p_block_only, 1)[0]
    make_job(session, p_block_only, "translate_block", "succeeded",
             created_before_seconds=120, finished_before_seconds=90,
             block_id=block.id)
    session.commit()

    jobs_service.reconcile_paper_stage_status(session)
    session.expire_all()
    check.check("parse 任务 failed → 论文 parse_status=failed",
                session.get(Paper, p_parse_failed.id).parse_status == "failed")
    check.check("translate 任务 succeeded → 论文 translation_status=succeeded",
                session.get(Paper, p_translate_ok.id).translation_status == "succeeded")
    check.check("translate 任务 canceled → 论文 translation_status=not_started",
                session.get(Paper, p_translate_canceled.id).translation_status
                == "not_started")
    check.check("存在活跃 queued 任务时不覆盖",
                session.get(Paper, p_active.id).parse_status == "queued")
    check.check("只有 translate_block 任务时不回写",
                session.get(Paper, p_block_only.id).translation_status == "queued")

    # 并发：事务 A 里 create_job 尚未提交，事务 B 的对账必须跳过该论文
    p_race = make_paper(session, user)
    p_race.parse_status = "queued"
    make_job(session, p_race, "parse", "failed",
             created_before_seconds=120, finished_before_seconds=90)
    session.commit()

    holder = SessionLocal()
    holder_paper = holder.get(Paper, p_race.id)
    jobs_service.create_job(holder, holder_paper, "parse")  # 持有 papers 行锁，不提交

    outcome: dict = {}

    def _run_reconcile() -> None:
        with SessionLocal() as other:
            outcome["updated"] = jobs_service.reconcile_paper_stage_status(other)

    thread = threading.Thread(target=_run_reconcile)
    thread.start()
    time.sleep(1.0)          # 让事务 B 先卡在行锁上
    holder.commit()          # 事务 A 提交：新任务变为可见
    holder.close()
    thread.join(timeout=30)

    session.expire_all()
    final_paper = session.get(Paper, p_race.id)
    active_jobs = session.execute(
        select(Job.id).where(Job.paper_id == p_race.id, Job.job_type == "parse",
                             Job.status == "queued")
    ).all()
    check.check("并发 create_job 时论文状态不被覆盖（仍为 queued）",
                final_paper is not None and final_paper.parse_status == "queued",
                f"parse_status={final_paper and final_paper.parse_status}")
    check.check("并发场景下只保留 1 个活跃 parse 任务", len(active_jobs) == 1,
                f"count={len(active_jobs)}")


def test_h_paper_detail_job_brief(check: Checker, session, user):
    print("\n[H] PaperDetail.latest_jobs：url_import 分组与 error 字段（契约 §8.3）")
    paper = make_paper(session, user)
    failed = make_job(session, paper, "url_import", "failed",
                      created_before_seconds=120, finished_before_seconds=90)
    failed.error_code = "URL_FETCH_FAILED"
    failed.error_message = "目标服务器返回 403"
    make_job(session, paper, "parse", "succeeded",
             created_before_seconds=60, finished_before_seconds=30)
    session.commit()

    detail = reading_service.serialize_detail(session, paper, user)
    jobs = detail["latest_jobs"]
    check.check("latest_jobs 含 url_import 分组", "url_import" in jobs)
    brief = jobs.get("url_import") or {}
    check.check("url_import 摘要含 id/status/error",
                brief.get("id") == str(failed.id)
                and brief.get("status") == "failed"
                and (brief.get("error") or {}).get("code") == "URL_FETCH_FAILED"
                and (brief.get("error") or {}).get("message") == "目标服务器返回 403")
    check.check("摘要保留 stage/progress 字段",
                {"stage", "progress"} <= set(brief))
    check.check("成功任务 error 为 null",
                (jobs.get("parse") or {}).get("error") is None)
    check.check("现有 PaperDetail 字段未变（抽样）",
                {"parsed_title", "source_url", "file_url", "document_version",
                 "storage_ready", "parse_status", "display_status"} <= set(detail))


def cleanup(session, redis_client) -> None:
    if not CREATED_PAPERS:
        return
    papers = list(CREATED_PAPERS)
    seg_ids = [row for (row,) in session.execute(
        select(TranslationSegment.id).where(TranslationSegment.paper_id.in_(papers))
    )]
    if seg_ids:
        session.execute(delete(TranslationSegment).where(TranslationSegment.id.in_(seg_ids)))
    job_ids = [row for (row,) in session.execute(
        select(Job.id).where(Job.paper_id.in_(papers))
    )]
    if job_ids:
        session.execute(delete(Job).where(Job.id.in_(job_ids)))
    block_ids = [row for (row,) in session.execute(
        select(DocumentBlock.id).where(DocumentBlock.paper_id.in_(papers))
    )]
    if block_ids:
        session.execute(delete(DocumentBlock).where(DocumentBlock.id.in_(block_ids)))
    session.execute(delete(Paper).where(Paper.id.in_(papers)))
    session.commit()
    leftover = session.execute(
        select(Paper.id).where(Paper.id.in_(papers))
    ).all()
    print(f"\n清理：论文 {len(papers)} 篇、任务 {len(job_ids)} 个、块 {len(block_ids)} 个、"
          f"译文 {len(seg_ids)} 条；残留 {len(leftover)}")


def _mask_dsn(url: str) -> str:
    """只保留驱动、主机、端口与库名，绝不打印口令。"""
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(url)
    host = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def main() -> int:
    print(f"数据库：{_mask_dsn(settings.db_url)}")
    print(f"Redis DB：{settings.redis_url.rsplit('/', 1)[-1]}")
    check = Checker()
    try:
        init_db()
    except OperationalError as exc:
        print(f"无法连接测试数据库：{str(exc)[:200]}")
        return 2

    redis_client = RedisTaskQueue().client
    redis_client.ping()

    with SessionLocal() as session:
        user = bootstrap(session)
        try:
            test_a_lost_queued_job(check, session, user, redis_client)
            test_b_orphaned_translation(check, session, user)
            test_c_no_duplicate_translation(check, session, user)
            test_d_worker_maintenance(check, session, user, redis_client)
            test_e_api_requeue(check, session, user, redis_client)
            test_f_crash_window(check, session, BACKEND)
            test_g_stage_status_reconcile(check, session, user)
            test_h_paper_detail_job_brief(check, session, user)
        finally:
            session.rollback()
            cleanup(session, redis_client)

    print(f"\n结果：通过 {check.passed} 项，失败 {len(check.failures)} 项")
    if check.failures:
        print("失败项：" + "；".join(check.failures))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
