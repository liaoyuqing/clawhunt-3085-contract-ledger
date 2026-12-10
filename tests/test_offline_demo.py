"""离线自证：不连数据库、不联网也能复现七项检查与对账单；并与 PG 路径结果对齐。"""

import datetime as dt
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from app.contracts.checks import CHECK_ORDER
from app.contracts.offline import run_offline

ROOT = Path(__file__).resolve().parents[1]
AS_OF = dt.date(2026, 3, 15)
SOURCE = ROOT / "samples" / "sample_contract_ledger.csv"
ROSTER = ROOT / "samples" / "roster.json"


def _report(tmp_path) -> dict:
    return run_offline(SOURCE, ROSTER, AS_OF, tmp_path)


def test_offline_demo_without_database(tmp_path):
    report = _report(tmp_path)
    checks = {c["key"]: c for c in report["checks"]}
    assert [c["key"] for c in report["checks"]] == list(CHECK_ORDER)
    assert report["status"] == "failed"
    assert report["summary"]["check_passed"] == 4
    assert checks["contract_count"]["detail"]["source_total"] == 20
    assert checks["contract_count"]["detail"]["ledger_total"] == 20
    assert checks["amount_sum"]["detail"]["source_total_fen"] == 25860050
    assert checks["amount_sum"]["detail"]["delta_fen"] == 0
    assert checks["deposit_sum"]["detail"]["source_total_fen"] == 4570000
    cc = checks["cross_check"]["detail"]
    assert len(cc["active_members_without_contract"]) == 1
    assert len(cc["contracts_not_in_roster"]) == 1
    exp = checks["expiring_soon"]["detail"]
    assert exp["count"] == 1 and exp["contracts"][0]["days_left"] == 77
    assert (tmp_path / "reconcile_report.json").exists()
    assert (tmp_path / "contract_statement.xlsx").exists()


def test_offline_demo_xlsx_dual_columns(tmp_path):
    _report(tmp_path)
    wb = load_workbook(tmp_path / "contract_statement.xlsx")
    ws = wb["明细"]
    assert ws.max_row - 1 == 20
    amounts = [ws.cell(r, 9).value for r in range(2, 22)]
    yuans = [ws.cell(r, 10).value for r in range(2, 22)]
    assert all(isinstance(v, int) for v in amounts)
    assert all(isinstance(v, str) for v in yuans)
    assert sum(amounts) == 25860050
    assert all(Decimal(y) * 100 == f for y, f in zip(yuans, amounts))
    assert wb["汇总"].cell(9, 5).value == 25860050
