"""SQLAlchemy 2 引擎：按当前环境变量重建；远端测试库偶发断连，连接层做探活 + 断连重试。"""

from __future__ import annotations

import time

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError

from app.db.schema import Settings

_CACHE: dict = {}
_CONNECT_ATTEMPTS = 3
_RETRY_BACKOFF_SECONDS = (0.5, 1.5)


def _is_disconnect(exc: BaseException) -> bool:
    """只认「连接被掐断」，SQL 写错不在此列：SQLAlchemy 标了 connection_invalidated，或驱动报 Operational/Interface。"""
    if isinstance(exc, DBAPIError) and exc.connection_invalidated:
        return True
    orig = getattr(exc, "orig", exc)
    return type(orig).__name__ in {"OperationalError", "InterfaceError", "ConnectionException"}


def _install_connect_retry(engine: Engine) -> None:
    """建连阶段遇到断连类错误时退避重试；其它异常照常抛出，不做无差别重试。"""

    @event.listens_for(engine, "do_connect")
    def _retry_do_connect(dialect, conn_rec, cargs, cparams):  # noqa: ANN001
        last: BaseException | None = None
        for attempt in range(_CONNECT_ATTEMPTS):
            try:
                return dialect.connect(*cargs, **cparams)
            except Exception as exc:  # noqa: BLE001 - 只有断连类才重试，其余立刻抛
                if not _is_disconnect(exc) or attempt == _CONNECT_ATTEMPTS - 1:
                    raise
                last = exc
                time.sleep(_RETRY_BACKOFF_SECONDS[min(attempt, len(_RETRY_BACKOFF_SECONDS) - 1)])
        raise last  # pragma: no cover - 循环内已保证要么 return 要么 raise


def get_engine(settings: Settings | None = None) -> Engine:
    s = settings or Settings()
    url = s.url_with_search_path()
    key = (url, s.isolate_schema)
    eng = _CACHE.get(key)
    if eng is None:
        eng = create_engine(
            url,
            pool_pre_ping=True,   # 取连接前先探活，池里被服务端掐断的旧连接直接丢弃重建
            pool_recycle=180,     # 远端 PG 会掐长连接，定期回收，不把旧连接留到下一轮
            pool_size=5,
            max_overflow=5,
            future=True,
            connect_args={
                "connect_timeout": 30,
                "keepalives": 1,
                "keepalives_idle": 30,
            },
        )
        _install_connect_retry(eng)
        _CACHE[key] = eng
    return eng


def dispose_all() -> None:
    for eng in list(_CACHE.values()):
        eng.dispose()
    _CACHE.clear()


def ensure_schema(engine: Engine, schema: str) -> None:
    """幂等创建 schema（只建不删；别的单的 schema 绝不碰）。"""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
