"""在线隔离验证：真停 Redis → 上传/点解析得到 503 → Redis 恢复 → 自动跑完。

覆盖架构裁决中的验证矩阵：
- Redis 不可用时上传/重复点解析：接口 503，数据库留下 1 个 queued 任务；
- Redis 恢复后 ≤ 1 个维护周期（60 秒，留到 90 秒）任务被自动重投并执行完；
- 同一论文只有一个 parse 任务、一个 translate 任务，不会出现第二个活跃任务；
- 重复投递同一任务载荷只执行一次（假解析器调用计数不变）；
- 已成功块再次触发整篇翻译时 0 次模型调用（假 provider 计数不变）。

实现方式（不碰开发环境）：
- 用本地 TCP 代理把「应用要连的 Redis」和真实 Redis 隔开，停代理 = Redis 不可用；
- TestClient 在同一进程里跑真实 FastAPI 应用（含内联 Worker）；
- 数据库 paperlingo_test、Redis DB 2、存储 data/storage_test；
- 解析器与翻译 Provider 都换成假实现，不联网、不调用 DeepSeek、不读密钥。

补偿参数（架构裁决：本轮保持常量）：维护间隔 60 秒 / queued 阈值 45 秒 /
单任务补投成功后的节流 600 秒；补投失败不写节流，每个维护周期重试一次；
重启后第一轮维护立即执行，不等 60 秒。

【串行前置条件】本脚本与 8010 隔离后端、测试工程师其他用例共用 paperlingo_test +
Redis DB2，运行期间必须串行：先停 8010 隔离后端，确认没有其他用例在跑再执行。
脚本会临时占用本地端口 6391（Redis 代理），结束时自动释放。

用法（在 backend 目录执行，约 70–100 秒）：
    .venv\\Scripts\\python.exe scripts\\verify_recovery_online.py
"""
from __future__ import annotations

import os
import socket
import socketserver
import sys
import threading
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PROXY_PORT = 6391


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


def _redis_target(env: dict[str, str]) -> tuple[str, int]:
    from urllib.parse import urlsplit
    raw = env.get("REDIS_URL", "") or "redis://127.0.0.1:6381/0"
    parts = urlsplit(raw)
    return parts.hostname or "127.0.0.1", parts.port or 6379


_env = _load_env(BACKEND / ".env")
_redis_host, _redis_port = _redis_target(_env)
os.environ["PAPERLINGO_DB"] = _test_db_url(_env)
# 应用连代理端口；代理停掉就等于 Redis 不可用（可随时恢复，不动共享容器）
os.environ["REDIS_URL"] = f"redis://127.0.0.1:{PROXY_PORT}/2"
os.environ["STORAGE_DIR"] = str(BACKEND / "data" / "storage_test")
os.environ["RUN_INLINE_WORKER"] = "true"
os.environ["AUTH_MODE"] = "single_user"
os.environ["DEEPSEEK_API_KEY"] = ""  # 只用假 Provider

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402

from app.bootstrap import bootstrap  # noqa: E402
from app.config import settings  # noqa: E402
from app.core.storage import storage  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DocumentBlock, Job, Paper, TranslationSegment  # noqa: E402
from app.parsers.base import ParsedBlock, ParsedDocument  # noqa: E402
from app.services import jobs as jobs_service  # noqa: E402
from app.services import parsing as parsing_service  # noqa: E402
from app.tasks import runner as runner_module  # noqa: E402
from app.tasks.queue import ALL_QUEUES, enqueue_job  # noqa: E402
from app.translators.base import (  # noqa: E402
    TranslationBatchResult, TranslationBlockResult,
)


# ---------------- 可停/可启的本地 Redis 代理 ----------------
class RedisProxy:
    def __init__(self, port: int, target: tuple[str, int]) -> None:
        self.port = port
        self.target = target
        self._server = None
        self._thread = None
        self._sockets: set = set()
        self._lock = threading.Lock()

    class _Handler(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            proxy = self.server.proxy  # type: ignore[attr-defined]
            try:
                upstream = socket.create_connection(proxy.target, timeout=5)
            except OSError:
                return
            with proxy._lock:
                proxy._sockets.update((self.request, upstream))

            def pump(src, dst) -> None:
                try:
                    while True:
                        data = src.recv(65536)
                        if not data:
                            break
                        dst.sendall(data)
                except OSError:
                    pass
                finally:
                    try:
                        dst.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass

            worker = threading.Thread(
                target=pump, args=(upstream, self.request), daemon=True
            )
            worker.start()
            pump(self.request, upstream)
            worker.join(timeout=2)
            with proxy._lock:
                for item in (self.request, upstream):
                    proxy._sockets.discard(item)
                    try:
                        item.close()
                    except OSError:
                        pass

    def start(self) -> None:
        proxy = self

        class _Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

            def __init__(self, address, handler) -> None:
                self.proxy = proxy
                super().__init__(address, handler)

        self._server = _Server(("127.0.0.1", self.port), RedisProxy._Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        with self._lock:
            sockets = list(self._sockets)
        for item in sockets:
            try:
                item.close()
            except OSError:
                pass


# ---------------- 假解析器 / 假 Provider ----------------
class FakeParser:
    name = "fake"
    version = "verify-online"
    calls = 0

    def supports(self, *, filename: str = "", mime_type: str = "") -> bool:
        return True

    def parse(self, file_path, *, paper_id):
        FakeParser.calls += 1
        blocks = [
            ParsedBlock(order_index=index, block_type="paragraph",
                        text=f"Online recovery paragraph {index}.",
                        page_number=1, bbox=None)
            for index in range(2)
        ]
        return ParsedDocument(
            title="online-recovery", authors=[], abstract=None, keywords=[],
            page_count=1, sections=[], blocks=blocks, figures=[],
            parser_name="fake", parser_version="verify-online", metadata={},
        )


class FakeProvider:
    name = "fake"
    model = "fake-model"
    prompt_version = "verify-online"
    calls = 0

    def translate_batch(self, request) -> TranslationBatchResult:
        FakeProvider.calls += 1
        return TranslationBatchResult(results=[
            TranslationBlockResult(
                block_id=block.block_id,
                translated_text="译文：" + block.protected_text,
                status="success",
            )
            for block in request.blocks
        ])


checks_passed = 0
failures: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    global checks_passed
    if cond:
        checks_passed += 1
        print(f"  PASS  {name}")
    else:
        failures.append(name)
        print(f"  FAIL  {name}" + (f"  {detail}" if detail else ""))


def wait_for(predicate, timeout: float, interval: float = 1.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def _mask_dsn(url: str) -> str:
    """只保留驱动、主机、端口与库名，绝不打印口令。"""
    from urllib.parse import urlsplit, urlunsplit
    parts = urlsplit(url)
    host = parts.netloc.rsplit("@", 1)[-1]
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def main() -> int:
    import hashlib

    import pymupdf

    print(f"数据库：{_mask_dsn(settings.db_url)}")
    print(f"应用 Redis：127.0.0.1:{PROXY_PORT}/2 → 真实 {_redis_host}:{_redis_port}/2")
    print(f"Worker 维护周期：60 秒，queued 判定阈值 45 秒\n")

    # 生成一份最小的真实 PDF（走真实上传校验）
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text(
        (72, 100),
        "Online recovery verification paragraph for PaperLingo backend.",
        fontsize=11,
    )
    pdf_bytes = document.tobytes()
    document.close()
    sha = hashlib.sha256(pdf_bytes).hexdigest()

    parsing_service.get_parser = lambda **kwargs: FakeParser()
    runner_module.DeepSeekTranslationProvider = lambda client: FakeProvider()

    proxy = RedisProxy(PROXY_PORT, (_redis_host, _redis_port))
    paper_id = None

    print("[1] Redis 不可用时上传")
    with TestClient(app) as client:
        try:
            response = client.post(
                "/api/v1/papers/upload",
                files={"file": ("recovery.pdf", pdf_bytes, "application/pdf")},
                data={"auto_parse": "true"},
            )
            check("上传返回 503", response.status_code == 503,
                  f"status={response.status_code} body={response.text[:200]}")

            with SessionLocal() as session:
                paper = session.execute(
                    select(Paper).where(Paper.file_sha256 == sha)
                ).scalars().first()
                if paper is not None:
                    paper_id = paper.id
                    check("论文已落库但未解析", paper.parse_status == "queued",
                          f"parse_status={paper.parse_status}")
                    jobs = session.execute(
                        select(Job).where(Job.paper_id == paper.id,
                                          Job.job_type == "parse")
                    ).scalars().all()
                    check("数据库留下 1 个 queued 解析任务",
                          len(jobs) == 1 and jobs[0].status == "queued",
                          f"count={len(jobs)}")
                else:
                    check("论文已落库但未解析", False, "paper 不存在")

            if paper_id is not None:
                print("[2] Redis 仍不可用时重复点解析")
                second = client.post(f"/api/v1/papers/{paper_id}/parse")
                check("重复点解析返回 503（补投不吞异常）",
                      second.status_code == 503,
                      f"status={second.status_code}")
                with SessionLocal() as session:
                    jobs = session.execute(
                        select(Job).where(Job.paper_id == paper_id,
                                          Job.job_type == "parse")
                    ).scalars().all()
                    check("没有产生第二个活跃解析任务", len(jobs) == 1,
                          f"count={len(jobs)}")

                print("[3] 恢复 Redis，等待维护周期自动跑完")
                started_at = time.monotonic()
                proxy.start()

                def parse_done() -> bool:
                    with SessionLocal() as session:
                        job = session.execute(
                            select(Job).where(Job.paper_id == paper_id,
                                              Job.job_type == "parse")
                        ).scalars().first()
                        return job is not None and job.status == "succeeded"

                ok = wait_for(parse_done, timeout=100)
                check("≤ 1 个维护周期内解析任务自动完成", ok,
                      f"elapsed={time.monotonic() - started_at:.1f}s")

                def translation_done() -> bool:
                    with SessionLocal() as session:
                        paper = session.get(Paper, paper_id)
                        return (paper is not None
                                and paper.translation_status == "succeeded")

                ok = wait_for(translation_done, timeout=60)
                elapsed = time.monotonic() - started_at
                check("翻译链路自动接上并完成", ok, f"elapsed={elapsed:.1f}s")
                check("总耗时 ≤ 90 秒（1 个维护周期 + 余量）", elapsed <= 90,
                      f"elapsed={elapsed:.1f}s")

                with SessionLocal() as session:
                    paper = session.get(Paper, paper_id)
                    jobs = session.execute(
                        select(Job).where(Job.paper_id == paper_id)
                    ).scalars().all()
                    parse_jobs = [job for job in jobs if job.job_type == "parse"]
                    translate_jobs = [job for job in jobs if job.job_type == "translate"]
                    blocks = session.execute(
                        select(DocumentBlock).where(DocumentBlock.paper_id == paper_id)
                    ).scalars().all()
                    check("只有 1 个 parse 任务", len(parse_jobs) == 1,
                          f"count={len(parse_jobs)}")
                    check("只有 1 个 translate 任务", len(translate_jobs) == 1,
                          f"count={len(translate_jobs)}")
                    check("两个块都已翻译成功",
                          all(b.translation_status == "succeeded" for b in blocks)
                          and len(blocks) == 2,
                          f"blocks={[b.translation_status for b in blocks]}")
                    check("假解析器只执行了 1 次（重复载荷不重复执行）",
                          FakeParser.calls == 1, f"calls={FakeParser.calls}")
                    check("假 Provider 只调用 1 次（两个块同批）",
                          FakeProvider.calls == 1, f"calls={FakeProvider.calls}")

                    print("[4] 重复投递同一 parse 载荷")
                    parse_job = parse_jobs[0]
                    enqueue_job(parse_job)
                    time.sleep(4)
                    check("重复载荷未被重复执行（解析器调用仍为 1）",
                          FakeParser.calls == 1, f"calls={FakeParser.calls}")

                print("[5] 翻译完成后再次触发整篇翻译")
                third = client.post(f"/api/v1/papers/{paper_id}/translate")
                check("再次触发翻译被接受（202/200）",
                      third.status_code in (200, 202),
                      f"status={third.status_code}")

                def second_translate_done() -> bool:
                    with SessionLocal() as session:
                        jobs = session.execute(
                            select(Job).where(Job.paper_id == paper_id,
                                              Job.job_type == "translate")
                        ).scalars().all()
                        return bool(jobs) and jobs[-1].status in (
                            "succeeded", "failed", "canceled")

                wait_for(second_translate_done, timeout=30)
                check("已成功块不再调用模型（Provider 调用仍为 1）",
                      FakeProvider.calls == 1, f"calls={FakeProvider.calls}")
        finally:
            # 按主键清理本脚本创建的数据
            if paper_id is not None:
                cleanup(paper_id)
            proxy.stop()

    print(f"\n结果：通过 {checks_passed} 项，失败 {len(failures)} 项")
    if failures:
        print("失败项：" + "；".join(failures))
        return 1
    print("全部通过")
    return 0


def cleanup(paper_id) -> None:
    with SessionLocal() as session:
        seg_ids = [row for (row,) in session.execute(
            select(TranslationSegment.id).where(
                TranslationSegment.paper_id == paper_id)
        )]
        if seg_ids:
            session.execute(delete(TranslationSegment).where(
                TranslationSegment.id.in_(seg_ids)))
        job_ids = [row for (row,) in session.execute(
            select(Job.id).where(Job.paper_id == paper_id)
        )]
        if job_ids:
            session.execute(delete(Job).where(Job.id.in_(job_ids)))
        block_ids = [row for (row,) in session.execute(
            select(DocumentBlock.id).where(DocumentBlock.paper_id == paper_id)
        )]
        if block_ids:
            session.execute(delete(DocumentBlock).where(
                DocumentBlock.id.in_(block_ids)))
        session.execute(delete(Paper).where(Paper.id == paper_id))
        session.commit()
        leftover = session.execute(
            select(Paper.id).where(Paper.id == paper_id)
        ).all()
    storage.delete(f"papers/{paper_id}/original.pdf")
    print(f"\n清理：论文 1 篇、任务 {len(job_ids)} 个、块 {len(block_ids)} 个、"
          f"译文 {len(seg_ids)} 条；残留 {len(leftover)}")


if __name__ == "__main__":
    sys.exit(main())
