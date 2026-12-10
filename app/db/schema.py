"""schema 名称解析：全工程只从这里取，禁止在别处写死。"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field


class SchemaNameError(ValueError):
    pass


_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def normalize_schema(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise SchemaNameError("schema name is empty")
    if not _IDENT.match(name):
        raise SchemaNameError(
            f"invalid schema name {name!r}: use lowercase letters, digits and underscore, <=63 chars"
        )
    if name == "public":
        raise SchemaNameError("refusing to run against the shared 'public' schema in tests")
    return name


@dataclass(frozen=True)
class Settings:
    """全部从环境变量读；测试与脚本可以显式注入覆盖。"""

    database_url: str = field(default_factory=lambda: os.environ.get("DATABASE_URL", ""))
    schema: str = field(default_factory=lambda: os.environ.get("DB_SCHEMA", "contract_ledger"))
    # 测试库专用：TEST_DB_SCHEMA 优先于 DB_SCHEMA，避免测试误落生产 schema
    test_schema: str = field(default_factory=lambda: os.environ.get("TEST_DB_SCHEMA", ""))
    isolate_schema: bool = field(
        default_factory=lambda: os.environ.get("SCHEMA_ISOLATE", "1") not in ("0", "false", "no")
    )
    due_soon_days: int = field(default_factory=lambda: int(os.environ.get("DUE_SOON_DAYS", "90")))

    def resolved_schema(self) -> str:
        return normalize_schema(self.test_schema or self.schema)

    def url_with_search_path(self) -> str:
        url = (self.database_url or "").strip()
        if not url:
            raise RuntimeError("DATABASE_URL is not set")
        sep = "&" if "?" in url else "?"
        if "options=" in url:
            return url
        return f"{url}{sep}options=-csearch_path%3D{self.resolved_schema()}"


def settings() -> Settings:
    return Settings()
