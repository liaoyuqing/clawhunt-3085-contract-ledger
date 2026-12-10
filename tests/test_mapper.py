"""端到端：源文件 -> 台账 -> reconcile() 七项对账，含 AC1 人为改坏 100 分的反例。"""

import datetime as dt

import pytest
from sqlalchemy import text

from app.contracts.mapper import ContractLedgerMapper, SourceFormatError
from app.contracts.models import Contract, ImportBatch
from app.contracts.reconcile import load_issues
from tests.conftest import target_schema_name

pytestmark = pytest.mark.use_db

AS_OF = dt.date(2026, 3, 15)
CSV = (
    "合同编号,合同类型,合同状态,合同金额,押金,起租日,止租日,签约主体,统一社会信用代码,续签原合同\n"
    "HT-2024-001,租赁,履行中,24000.00,6000.00,2024-01-01,2026-12-31,青禾云创科技有限公司,91310000TEST0001XA,\n"
    "HT-2024-002,服务,履行中,\"8,800.00\",,2024-02-01,2026-06-13,远帆数据服务有限公司,91310000TEST0003XC,\n"
    "HT-2024-003,会员,已到期,7200.00,800.00,2022-01-01,2023-12-31,拾光文化传媒有限公司,91310000TEST0004XD,\n"
    "HT-2024-004,场地,已终止,9000.00,1000.00,2024-08-01,2025-07-31,青禾云创科技有限公司,91310000TEST0001XA,\n"
    "HT-2024-005,会员,履行中,6000.00,600.00,2024-03-01,2027-02-28,木棉空间设计工作室,91310000TEST0002XB,\n"
    "HT-2024-006,会员,履行中,5800.00,580.00,2024-04-01,2027-03-31,常青藤管理咨询有限公司,91310000TEST0005XE,\n"
    "HT-2024-007,服务,草稿,72.00,0.00,2024-05-01,2025-04-30,青禾云创科技有限公司,91310000TEST0001XA,\n"
    "HT-2024-008,会员,履行中,3600.00,0.00,2024-05-01,2027-04-30,雾松商务咨询有限公司,91310000TEST0006XF,\n"
)


def _import(session, org_id, data=CSV, name="t.csv"):
    mapper = ContractLedgerMapper()
    batch = mapper.import_source_file(session, org_id, name, data)
    session.commit()
    return mapper, batch


def test_import_uses_generic_cleaner_and_never_stores_float(session, org_id, roster):
    _mapper, batch = _import(session, org_id)
    assert batch.row_count == 8
    rows = session.query(Contract).filter_by(org_id=org_id).order_by(Contract.source_row_no).all()
    # 金额全部是整数分；千分位与双引号不影响清洗
    assert [r.amount_fen for r in rows] == [2400000, 880000, 720000, 900000, 600000, 580000, 7200, 360000]
    assert all(isinstance(r.amount_fen, int) for r in rows)
    assert rows[0].source_row_no == 2  # 表头第 1 行，数据从第 2 行编号
    assert rows[0].company_id is not None and rows[2].company_id is not None


def test_missing_columns_rejected(session, org_id):
    bad = "合同编号,合同金额\nHT-1,1.00\n"
    with pytest.raises(SourceFormatError) as e:
        ContractLedgerMapper().import_source_file(session, org_id, "bad.csv", bad)
    assert "missing required columns" in str(e.value)


def test_reconcile_clean_file_passes_all_seven(session, org_id, roster):
    mapper, batch = _import(session, org_id)
    result = mapper.reconcile(session, org_id, batch.id, source_data=CSV, as_of=AS_OF)
    session.commit()
    assert result.passed, result.summary["blocking_failed"]
    assert len(result.checks) == 7
    # 到期提示是 info：命中也不影响总判定
    assert result.check("expiring_soon").detail["count"] == 1  # 止租 2026-06-13 = as_of + 90 天
    assert result.check("expiring_soon").severity == "info"
    assert session.get(ImportBatch, batch.id).report_status == "passed"


def test_reconcile_requires_source_data(session, org_id, roster):
    # 不允许拿库里的值冒充源值：不传源文件就必须报错
    mapper, batch = _import(session, org_id)
    with pytest.raises(ValueError):
        mapper.reconcile(session, org_id, batch.id, source_data=None, as_of=AS_OF)


def test_ac1_tamper_one_row_by_100_fen(session, org_id, roster):
    mapper, batch = _import(session, org_id)
    before = mapper.reconcile(session, org_id, batch.id, source_data=CSV, as_of=AS_OF)
    assert before.passed
    cleaner_total = before.check("amount_sum").detail["source_total_fen"]
    # 人为把第 3 行（HT-2024-002，8,800.00 元）金额改大 100 分
    ContractLedgerMapper.apply_drift(session, org_id, batch.id, row_no=3, field="amount_fen", delta_fen=100, note="AC1")
    session.commit()
    after = mapper.reconcile(session, org_id, batch.id, source_data=CSV, as_of=AS_OF)
    session.commit()
    chk = after.check("amount_sum")
    assert not after.passed and after.status == "failed"
    assert chk.detail["source_total_fen"] == cleaner_total
    assert chk.detail["ledger_total_fen"] - chk.detail["source_total_fen"] == 100
    assert chk.detail["delta_fen"] == 100
    issue = [i for i in chk.issues if i["kind"] == "row_delta"][0]
    assert (issue["row_no"], issue["contract_no"], issue["delta_fen"]) == (3, "HT-2024-002", 100)
    # 同一次失败落到 contract__reconcile_issue，可直接从库里查
    stored = [i for i in load_issues(session, org_id, batch.id)
              if i.check_key == "amount_sum" and i.row_no == 3]
    assert len(stored) == 1 and stored[0].payload["delta_fen"] == 100
    assert stored[0].contract_no == "HT-2024-002"
    # 基准值已被 --no-reset 之外的写入改过，逐档注入后精确校验差额，再原路还原
    ContractLedgerMapper.apply_drift(session, org_id, batch.id, row_no=3, field="amount_fen", delta_fen=-100, note="AC1 reset")
    # 边界：1 分、99 分、101 分、-100 分都要精确报出差额，0 分必须回到通过
    for delta in (1, 99, 101, -100, 0):
        ContractLedgerMapper.apply_drift(session, org_id, batch.id, row_no=3, field="amount_fen", delta_fen=delta, note=f"edge {delta}")
        r = mapper.reconcile(session, org_id, batch.id, source_data=CSV, as_of=AS_OF)
        assert r.check("amount_sum").detail["delta_fen"] == delta
        assert r.passed is (delta == 0)
        ContractLedgerMapper.apply_drift(session, org_id, batch.id, row_no=3, field="amount_fen", delta_fen=-delta, note="edge reset")


def test_reconcile_is_idempotent(session, org_id, roster):
    mapper, batch = _import(session, org_id)
    data = CSV
    first = mapper.reconcile(session, org_id, batch.id, source_data=data, as_of=AS_OF)
    n1 = len(load_issues(session, org_id, batch.id))
    second = mapper.reconcile(session, org_id, batch.id, source_data=data, as_of=AS_OF)
    n2 = len(load_issues(session, org_id, batch.id))
    assert first.summary == second.summary and n1 == n2


def test_tenant_isolation(session, org_id, roster):
    import uuid
    other = uuid.UUID("99999999-9999-4999-8999-999999999999")
    mapper, batch = _import(session, org_id)
    with pytest.raises(LookupError):
        mapper.reconcile(session, other, batch.id, source_data=CSV, as_of=AS_OF)
    assert mapper.ledger_rows(session, other, "t.csv") == []


def test_schema_is_not_hardcoded(session):
    """证明确实跑在非默认 schema 上：当前 search_path 与 alembic_version 都在 DB_SCHEMA/TEST_DB_SCHEMA 指定的 schema 里。"""
    schema = target_schema_name()
    current = session.execute(text("select current_schema()")).scalar()
    assert current == schema
    assert schema != "public"
    rev = session.execute(text("select count(*) from alembic_version")).scalar()
    assert rev == 1