"""pytest 夹具。schema 名一律来自环境变量，禁止在测试里写死（上次按单把 schema 写死，非默认 schema 下全挂）。

环境变量：
  DATABASE_URL   PostgreSQL 16 连接串（必填，未设置则整组用例 skip 并给出原因）
  DB_SCHEMA      业务 schema 名，默认 cl3085_test；必须是合法小写标识符且不等于 public
  TEST_DB_SCHEMA 若设置则优先于 DB_SCHEMA（与 production 代码共用同一套读取替换逻辑）
  DUE_SOON_DAYS  到期提示窗口，默认 90
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.contracts.models import ContractCompany  # noqa: E402
from app.db.engine import dispose_all, ensure_schema, get_engine  # noqa: E402
from app.db.schema import Settings, normalize_schema  # noqa: E402
from app.db.version import downgrade_base, upgrade_head  # noqa: E402

SESSION_NEEDS_DB = [False]


def _uses_db(request) -> bool:
    """用例本身或所在模块打了 @pytest.mark.use_db 就认为要连库。"""
    return request.node.get_closest_marker("use_db") is not None


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(session, config, items):
    """session 级 settings 夹具拿不到 request.node，改用「本次会话是否有库用例」这个全局判断。"""
    SESSION_NEEDS_DB[0] = any(i.get_closest_marker("use_db") is not None for i in items)


def pytest_addoption(parser):
    parser.addoption(
        "--schema-check",
        action="store_true",
        default=False,
        help="写 evidence/schema_check.json 记录实际连到的 schema（非默认 schema 自检用）",
    )


def pytest_sessionfinish(session, exitstatus):
    path = os.environ.get("SCHEMA_CHECK_OUT") or ""
    if not SCHEMA_CHECK[0] or not path:
        return
    expected = target_schema_name()
    import json as _json

    got = _json.loads(SCHEMA_CHECK[0])
    got["expected"] = expected
    got["match"] = got["schema"] == expected
    with open(path, "w", encoding="utf-8") as fh:
        _json.dump(got, fh, ensure_ascii=False)
    if not got["match"]:
        session.exitstatus = 1


def pytest_configure(config):
    config.addinivalue_line("markers", "use_db: 需要 PostgreSQL 16 的用例（会自动建 schema、跑迁移、清表）")


SCHEMA_CHECK = [""]


def _record_schema_check(engine) -> None:
    """--schema-check：会话结束时把「实际连到的 schema」写进文件，非脚手架无法伪造。"""
    with engine.connect() as conn:
        row = conn.execute(text("select current_schema(), current_database()")).one()
        rev = conn.execute(text("select version_num from alembic_version")).scalar()
    SCHEMA_CHECK[0] = f'{{"schema": "{row[0]}", "database": "{row[1]}", "alembic": "{rev}"}}'


TABLES = (
    "contract__reconcile_issue",
    "contract__drift_injection",
    "contract__contract",
    "contract__import_batch",
    "contract__company",
)


# 每个用例结束后再清一次：用例内部 commit 过的行（名册、台账）若留到下一个用例，
# 会被下一用例 setUp 里的 roster.commit() 之外的 TRUNCATE 清掉，但在改用例单独跑/乱序跑时
# 残留数据会让断言漂移。清理放在 teardown 是更稳的时序。
def target_schema_name() -> str:
    raw = os.environ.get("TEST_DB_SCHEMA") or os.environ.get("DB_SCHEMA") or "cl3085_test"
    return normalize_schema(raw)


@pytest.fixture(scope="session")
def settings():
    """注意：autouse 的 clean_db 也要库，所以「是否碰库」按 use_db 标记判断，而不是看 fixturenames。"""
    if not SESSION_NEEDS_DB[0]:
        # 纯函数用例不碰库：即便没配 DATABASE_URL 也照常执行，只有真正要库的用例才 skip
        yield None
        return
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL not set: point it at a PostgreSQL 16 test database")
    # test_schema 显式传入，避免 Settings 再回落到 DB_SCHEMA 造成「设了 TEST_DB_SCHEMA 却连了 DB_SCHEMA」
    yield Settings(
        database_url=os.environ["DATABASE_URL"],
        schema=target_schema_name(),
        test_schema=target_schema_name(),
    )


@pytest.fixture(scope="session")
def migrated(settings):
    eng = get_engine(settings)
    ensure_schema(eng, settings.resolved_schema())
    upgrade_head(eng)
    yield eng
    _record_schema_check(eng)
    dispose_all()


@pytest.fixture(scope="session")
def engine(migrated):
    """仅依赖迁移的用例（纯函数测试）挂这个，不必连库也能跑。"""
    return migrated


@pytest.fixture()
def session(engine):
    from sqlalchemy.orm import Session

    with Session(engine) as s:
        yield s
        s.rollback()


def _truncate(engine, schema: str) -> None:
    tables = ", ".join('"' + schema + '"."' + t + '"' for t in TABLES)
    with engine.connect() as conn:
        conn.execute(text("TRUNCATE TABLE " + tables + " CASCADE"))
        conn.commit()


@pytest.fixture()
def org_id() -> uuid.UUID:
    return uuid.UUID("11111111-1111-4111-8111-111111111111")


@pytest.fixture()
def site_id() -> uuid.UUID:
    return uuid.UUID("22222222-2222-4222-8222-222222222222")


@pytest.fixture(autouse=True)
def clean_db(request):
    """只给打了 @pytest.mark.use_db 的用例清库，纯函数用例不连库。"""
    if not SESSION_NEEDS_DB[0]:
        yield
        return
    _truncate(get_engine(), target_schema_name())
    yield
    if SESSION_NEEDS_DB[0]:
        _truncate(get_engine(), target_schema_name())


@pytest.fixture()
def roster(session, org_id):
    """虚构名册：6 家会员企业，与 samples/roster.json 完全一致（编造名称 + 非真实格式的测试信用代码）。"""
    entries = [
        ("青禾云创科技有限公司", "91310000TEST0001XA", "active"),
        ("木棉空间设计工作室", "91310000TEST0002XB", "active"),
        ("远帆数据服务有限公司", "91310000TEST0003XC", "active"),
        ("拾光文化传媒有限公司", "91310000TEST0004XD", "inactive"),
        ("常青藤管理咨询有限公司", "91310000TEST0005XE", "active"),
        ("雾松商务咨询有限公司", "91310000TEST0006XF", "active"),
    ]
    rows = [ContractCompany(org_id=org_id, name=n, credit_code=c, status=s) for n, c, s in entries]
    session.add_all(rows)
    session.commit()
    return rows