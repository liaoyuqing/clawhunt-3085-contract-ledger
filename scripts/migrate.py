"""Create the target schema (and optionally drop it) without touching other schemas.

Usage:
    python -m scripts.migrate ensure            # create schema if missing + alembic upgrade head
    python -m scripts.migrate drop              # drop ONLY the configured schema (opt-in)

Schema comes from --schema, else TEST_DB_SCHEMA, else DB_SCHEMA.  `public` is refused,
so a typo can never wipe the shared database.
"""
from __future__ import annotations

import argparse

from app.db.engine import ensure_schema, get_engine
from app.db.schema import Settings, normalize_schema
from app.db.version import upgrade_head


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["ensure", "drop"])
    ap.add_argument("--schema", default=None)
    args = ap.parse_args(argv)
    settings = Settings()
    # 显式 --schema 优先；否则 Settings 自己按 TEST_DB_SCHEMA -> DB_SCHEMA 解析
    schema = normalize_schema(args.schema) if args.schema else settings.resolved_schema()
    engine = get_engine(settings)
    if args.action == "drop":
        from sqlalchemy import text

        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        print(f"dropped schema={schema}")
        return 0
    ensure_schema(engine, schema)
    revision = upgrade_head(engine)
    if not revision:
        raise SystemExit(f"schema={schema} migrated but alembic_version is empty")
    print(f"schema={schema} alembic_head={revision}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())