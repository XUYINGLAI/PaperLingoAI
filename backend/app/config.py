"""应用配置（pydantic-settings）。

读取 backend/.env 与进程环境变量（环境变量优先），不打印任何密钥。
PAPERLINGO_DB 兼容两种形态：
- 完整 DSN（本机为 postgresql+psycopg2://...），直接作为数据库 URL；
- 纯密码，则按 HOST/PORT/NAME/USER 组装 DSN。
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote_plus

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend 目录（app 的上一级），用于解析相对路径与 .env 位置
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """运行配置集合（进程内单例）。"""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---------- 数据库 ----------
    paperlingo_db: str = Field("", alias="PAPERLINGO_DB")
    paperlingo_db_host: str = Field("127.0.0.1", alias="PAPERLINGO_DB_HOST")
    paperlingo_db_port: str = Field("5433", alias="PAPERLINGO_DB_PORT")
    paperlingo_db_name: str = Field("paperlingo", alias="PAPERLINGO_DB_NAME")
    paperlingo_db_user: str = Field("edu", alias="PAPERLINGO_DB_USER")
    paperlingo_db_echo: bool = Field(False, alias="PAPERLINGO_DB_ECHO")

    # ---------- Redis ----------
    redis_url: str = Field("", alias="REDIS_URL")

    # ---------- DeepSeek ----------
    deepseek_api_key: str = Field("", alias="DEEPSEEK_API_KEY")
    deepseek_base_url: str = Field(
        "https://api.deepseek.com", alias="DEEPSEEK_BASE_URL"
    )
    deepseek_model: str = Field("deepseek-chat", alias="DEEPSEEK_MODEL")
    deepseek_timeout_seconds: int = Field(60, alias="DEEPSEEK_TIMEOUT_SECONDS")

    # ---------- 鉴权与签名 ----------
    paperlingo_secret_key: str = Field(
        "dev-insecure-change-me", alias="PAPERLINGO_SECRET_KEY"
    )
    auth_mode: str = Field("single_user", alias="AUTH_MODE")
    seed_owner_email: str = Field(
        "owner@paperlingo.local", alias="SEED_OWNER_EMAIL"
    )
    media_token_ttl_seconds: int = Field(900, alias="MEDIA_TOKEN_TTL_SECONDS")

    # ---------- 运行方式 ----------
    run_inline_worker: bool = Field(True, alias="RUN_INLINE_WORKER")
    storage_dir_raw: str = Field("data/storage", alias="STORAGE_DIR")

    # ---------- 限制 ----------
    max_pdf_mb: int = Field(50, alias="MAX_PDF_MB")
    max_docx_mb: int = Field(20, alias="MAX_DOCX_MB")
    max_pdf_pages: int = Field(500, alias="MAX_PDF_PAGES")
    url_fetch_timeout_seconds: int = Field(30, alias="URL_FETCH_TIMEOUT_SECONDS")
    url_max_redirects: int = Field(3, alias="URL_MAX_REDIRECTS")
    url_max_download_mb: int = Field(50, alias="URL_MAX_DOWNLOAD_MB")
    translate_batch_max_blocks: int = Field(12, alias="TRANSLATE_BATCH_MAX_BLOCKS")
    translate_token_budget: int = Field(4000, alias="TRANSLATE_TOKEN_BUDGET")
    # 批间并发上限（环境变量可调，默认 3）
    translate_concurrency: int = Field(3, alias="TRANSLATE_CONCURRENCY")
    vocab_batch_token_budget: int = Field(5000, alias="VOCAB_BATCH_TOKEN_BUDGET")

    # ---------- 其他 ----------
    cors_origins_raw: str = Field(
        "http://127.0.0.1:5173", alias="CORS_ORIGINS"
    )
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    polling_interval_seconds: int = 2

    # ---------- 派生属性 ----------
    @property
    def backend_dir(self) -> Path:
        return BACKEND_DIR

    @property
    def db_url(self) -> str:
        """完整 DSN 或由密码字段拼装。"""
        if "://" in self.paperlingo_db:
            return self.paperlingo_db
        return (
            f"postgresql+psycopg2://{quote_plus(self.paperlingo_db_user)}:"
            f"{quote_plus(self.paperlingo_db)}@{self.paperlingo_db_host}:"
            f"{self.paperlingo_db_port}/{self.paperlingo_db_name}"
        )

    @property
    def db_echo(self) -> bool:
        return bool(self.paperlingo_db_echo)

    @property
    def deepseek_base(self) -> str:
        return self.deepseek_base_url.rstrip("/")

    @property
    def secret_key(self) -> str:
        return self.paperlingo_secret_key

    @property
    def media_token_ttl(self) -> int:
        return self.media_token_ttl_seconds

    @property
    def storage_dir(self) -> Path:
        path = Path(self.storage_dir_raw)
        return path if path.is_absolute() else BACKEND_DIR / path

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins_raw.split(",") if o.strip()]


settings = Settings()
