"""Alembic 环境：连接串与 schema 全部来自环境变量（DATABASE_URL / DB_SCHEMA），不写死。"""

from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.base import Base  # noqa: E402
from app.contracts import models  # noqa: F401,E402  (注册表)
from app.db.schema import Settings  # noqa: E402

config = context.config
if config.config_file_name is not None and config.get_main_option("configure_logger", "1") == "1":
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url_and_schema():
    s = Settings()
    return s.url_with_search_path(), s.resolved_schema()


def run_migrations_offline() -> None:
    # 离线模式（alembic upgrade --sql）不需要注入连接，直接取环境变量拼 URL
    url, _schema = _url_and_schema()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
        include_schemas=False,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    injected = config.attributes.get("connection")
    if injected is not None:
        context.configure(
            connection=injected,
            target_metadata=target_metadata,
            compare_type=True,
            include_schemas=False,
        )
        with context.begin_transaction():
            context.run_migrations()
        return
    url, _schema = _url_and_schema()
    section = config.get_section(config.config_ini_section) or {}
    section["sqlalchemy.url"] = url
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_schemas=False,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()