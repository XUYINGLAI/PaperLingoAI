"""启动独立测试后端：paperlingo_test + 独立 Redis DB + storage_test + 端口 8010。

约束：
- 不改 backend/.env；只在子进程环境中覆盖数据库/Redis/存储；
- 不触碰共享库 paperlingo 与 8000 后端；
- 不打印任何密钥。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote_plus, urlsplit, urlunsplit

BACKEND = Path(__file__).resolve().parents[1]


def load_env(path: Path) -> dict[str, str]:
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


def test_db_url(env: dict[str, str]) -> str:
    raw = env.get("PAPERLINGO_DB", "")
    if "://" in raw:
        # 保留 SQLAlchemy 驱动前缀，只替换库名
        return raw.rsplit("/", 1)[0] + "/paperlingo_test"
    user = env.get("PAPERLINGO_DB_USER", "edu")
    host = env.get("PAPERLINGO_DB_HOST", "127.0.0.1")
    port = env.get("PAPERLINGO_DB_PORT", "5433")
    return (
        f"postgresql+psycopg2://{quote_plus(user)}:{quote_plus(raw)}"
        f"@{host}:{port}/paperlingo_test"
    )


def test_redis_url(env: dict[str, str]) -> str:
    raw = env.get("REDIS_URL", "")
    if not raw:
        return raw
    parts = urlsplit(raw)
    db = (parts.path or "/0").lstrip("/") or "0"
    if db == "0":
        # 使用独立 Redis DB 1，避免消费共享队列
        return urlunsplit((parts.scheme, parts.netloc, "/1", parts.query, parts.fragment))
    return raw


def main() -> int:
    env_file = load_env(BACKEND / ".env")
    child_env = os.environ.copy()
    child_env.update({
        "PAPERLINGO_DB": test_db_url(env_file),
        "REDIS_URL": test_redis_url(env_file),
        "STORAGE_DIR": str(BACKEND / "data" / "storage_test"),
        "RUN_INLINE_WORKER": "true",
        "AUTH_MODE": "single_user",
    })
    cmd = [
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", "127.0.0.1", "--port", "8010",
    ]
    print("starting test backend on http://127.0.0.1:8010 (db=paperlingo_test)")
    return subprocess.call(cmd, cwd=str(BACKEND), env=child_env)


if __name__ == "__main__":
    raise SystemExit(main())
