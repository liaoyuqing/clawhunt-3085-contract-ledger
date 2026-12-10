"""非默认 schema 的硬校验：证明本套件既不写死 schema，也不会偷偷落到 public 或别的 schema。

主会话复核时会用 --schema-check 复跑；也可单独跑：
    TEST_DB_SCHEMA=cl3085_verify_a pytest tests/test_schema_isolation.py -q
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from app.contracts.mapper import ContractLedgerMapper

pytestmark = pytest.mark.use_db

ROOT = Path(__file__).resolve().parents[1]


def test_runs_on_configured_schema_not_default(session, settings, org_id, roster):
    """settings 里的 schema 必须等于环境变量给的，且连接当前 search_path 指向它。"""
    expected = os.environ.get("TEST_DB_SCHEMA") or os.environ.get("DB_SCHEMA")
    if expected:
        assert settings.resolved_schema() == expected
    current = session.execute(text("select current_schema()")).scalar_one()
    assert current == settings.resolved_schema()
    assert current != "public"


def test_tables_live_only_in_target_schema(session, settings):
    """public 下不应出现本工程的表（否则说明有代码绕过了 search_path）。"""
    schema = settings.resolved_schema()
    here = set(
        session.execute(
            text("select table_name from information_schema.tables where table_schema = :s"),
            {"s": schema},
        ).scalars()
    )
    assert "contract__contract" in here
    stray = session.execute(
        text(
            "select count(*) from information_schema.tables where table_schema = 'public' "
            "and table_name like 'contract\_\_%'"
        )
    ).scalar_one()
    assert stray == 0, "contract tables leaked into public schema"


def test_child_process_inherits_schema_env():
    """子进程（真实 CLI 入口）在没有额外参数时也必须用同一个 schema。"""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    out = subprocess.run(
        [sys.executable, "-c",
         "from app.db.schema import Settings; print(Settings().resolved_schema())"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120,
    )
    assert out.returncode == 0, out.stderr
    print_schema = out.stdout.strip().splitlines()[-1]
    expected = os.environ.get("TEST_DB_SCHEMA") or os.environ.get("DB_SCHEMA")
    if expected:
        assert print_schema == expected