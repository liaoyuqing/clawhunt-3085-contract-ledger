"""离线自证与 PG 路径的一致性（需要数据库；单独成文件，避免纯离线用例被库夹具拖住）。"""

import datetime as dt
from pathlib import Path

import pytest

from app.contracts.offline import run_offline

ROOT = Path(__file__).resolve().parents[1]
AS_OF = dt.date(2026, 3, 15)
SOURCE = ROOT / "samples" / "sample_contract_ledger.csv"
ROSTER = ROOT / "samples" / "roster.json"


def _report(tmp_path) -> dict:
    return run_offline(SOURCE, ROSTER, AS_OF, tmp_path)


def _strip(obj):
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in ("company_id", "ledger_company_id")}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def _normalized(report: dict) -> dict:
    return {
        "status": report["status"],
        "check_passed": report["summary"]["check_passed"],
        "checks": [
            {
                "key": c["key"], "passed": c["passed"], "issue_count": c["issue_count"],
                "issues": _strip(c["issues"]), "detail": _strip(c["detail"]),
            }
            for c in report["summary"]["checks"]
        ],
    }


@pytest.mark.use_db
def test_offline_matches_pg_path(session, org_id, roster, tmp_path):
    """离线（纯函数）与 PG（入库后 reconcile）必须给出同一份七项检查结果。"""
    from app.contracts.mapper import ContractLedgerMapper

    data = SOURCE.read_bytes()
    mapper = ContractLedgerMapper()
    batch = mapper.import_source_file(session, org_id, SOURCE.name, data)
    pg = mapper.reconcile(session, org_id, batch.id, source_data=data, as_of=AS_OF)
    off = _report(tmp_path)
    assert _normalized(off) == _normalized(pg.to_json())


@pytest.mark.use_db
def test_embedded_selfcheck_matches_pg_path(session, org_id, roster, tmp_path):
    """正文里贴的单文件脚本（内嵌数据）与 PG 路径必须逐项一致。"""
    from app.contracts.mapper import ContractLedgerMapper
    from app.contracts.offline import roster_from_pairs, run_offline_data
    from scripts.offline_selfcheck import ROSTER, SAMPLE_CSV

    data = SOURCE.read_bytes()
    mapper = ContractLedgerMapper()
    batch = mapper.import_source_file(session, org_id, SOURCE.name, data)
    pg = mapper.reconcile(session, org_id, batch.id, source_data=data, as_of=AS_OF)
    off = run_offline_data(SAMPLE_CSV, roster_from_pairs(ROSTER), AS_OF, tmp_path)
    assert _normalized(off) == _normalized(pg.to_json())
