"""SQLAlchemy 2 引擎：每次调用按当前环境变量重建，测试可在同一进程里切 schema。"""

from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool

from app.db.schema import Settings

_cache: dict = {}


def get_engine(settings: Settings | None = None) -> Engine:
    s = settings or Settings()
    url = s.url_with_search_path()
    key = (url, s.isolate_schema)
    eng = _cache.get(key)
    if eng is None:
        # 远端测试库偶发断连（Socket is not connected / server closed）：connect_args 里
        # 设 connect_timeout 与 keepalives，避免单次网络抖动把整条用例判红。
        eng = create_engine(
            url,
            poolclass=NullPool,
            future=True,
            connect_args={"connect_timeout": 30, "keepalives": 1, "keepalives_idle": 30},
        )
        _cache[key] = eng
    return eng


def dispose_all() -> None:
    for eng in list(_cache.values()):
        eng.dispose()
    _cache.clear()


def ensure_schema(engine: Engine, schema: str) -> None:
    """幂等创建 schema（只建不删；别的单的 schema 绝不碰）。"""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
