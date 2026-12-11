"""数据库连接与初始化。

契约口径：SQLAlchemy 2.x 同步 ORM；MVP 不用 Alembic，
启动时用 Base.metadata.create_all 建表（空库可直接建）。
"""
from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

engine = create_engine(
    settings.db_url,
    echo=settings.db_echo,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""


def get_db():
    """FastAPI 依赖：每个请求一个 Session，请求结束自动关闭。"""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """建表。导入 models 以注册全部映射后再 create_all。

    CR-001：create_all 不会给已存在的表加列，因此追加一次幂等 ALTER
    （只新增可空列，不重建、不丢已有论文）。这是兼容语句，不是迁移框架。
    """
    from app import models  # noqa: F401  仅为注册模型

    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(text(
            "ALTER TABLE papers ADD COLUMN IF NOT EXISTS display_title TEXT"
        ))
