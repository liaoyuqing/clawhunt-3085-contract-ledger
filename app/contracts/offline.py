"""离线自证：不连数据库、不联网，用生产路径的纯函数跑七项检查并生成对账单 xlsx。

- 源行解析、台账行映射、七项检查、xlsx 生成全部复用生产代码（不复制一份逻辑）；
- 名册来自 samples/roster.json（或调用方内嵌的元组），company_id 用 uuid5 稳定生成；
- 只写两个文件：reconcile_report.json 与 contract_statement.xlsx。
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import uuid
from pathlib import Path

from app.contracts.companies import RosterEntry
from app.contracts.mapper import ContractLedgerMapper
from app.contracts.reconcile import ReconcileEngine
from app.contracts.statement import write_statement

ORG_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
ROSTER_NS = uuid.UUID("30850000-0000-4000-8000-000000000000")


class _ListRoster:
    """RosterSource 的内存实现：离线自证不查库。"""

    def __init__(self, entries: list[RosterEntry]) -> None:
        self._entries = list(entries)

    def list_roster(self, org_id: uuid.UUID) -> list[RosterEntry]:
        return list(self._entries)


@dataclasses.dataclass(frozen=True)
class OfflineContract:
    """write_statement() 需要的合同字段（与 ORM Contract 同名属性，鸭子类型）。"""

    source_row_no: int
    contract_no: str
    contract_type: str
    status: str
    raw_company_name: str | None
    signed_on: dt.date | None
    period_start: dt.date
    period_end: dt.date
    amount_fen: int
    deposit_fen: int
    previous_contract_no: str | None


def roster_from_pairs(pairs) -> list[RosterEntry]:
    """[(名称, 信用代码, 状态)] -> RosterEntry；company_id 由 uuid5 稳定生成。"""
    return [
        RosterEntry(uuid.uuid5(ROSTER_NS, f"{name}|{code}"), name, code, status)
        for name, code, status in pairs
    ]


def load_roster(path: Path) -> list[RosterEntry]:
    return roster_from_pairs(json.loads(path.read_text(encoding="utf-8")))


def contracts_from_source(source_rows: list[dict]) -> list[OfflineContract]:
    out = []
    for r in source_rows:
        out.append(OfflineContract(
            source_row_no=r["row_no"],
            contract_no=r["contract_no"],
            contract_type=r["contract_type"],
            status=r["status"],
            raw_company_name=r.get("company_name"),
            signed_on=r.get("signed_on"),
            period_start=r["period_start"] or dt.date(1970, 1, 1),
            period_end=r["period_end"] or dt.date(1970, 1, 1),
            amount_fen=int(r["amount_fen"] or 0),
            deposit_fen=int(r["deposit_fen"] or 0),
            previous_contract_no=r.get("previous_contract_no"),
        ))
    return out


def run_offline_data(
    source_text: str, roster_entries: list[RosterEntry], as_of: dt.date, out_dir: Path,
    due_soon_days: int = 90,
) -> dict:
    """内嵌/传入的源文本 + 名册 -> 七项检查报告 + xlsx（全程纯函数）。"""
    source_rows = ContractLedgerMapper.parse_source(source_text)
    ledger_rows = ContractLedgerMapper.ledger_rows_from_source(source_rows, roster_entries)
    result = ReconcileEngine(_ListRoster(roster_entries), due_soon_days).run(
        ORG_ID, source_rows, ledger_rows, as_of
    )
    report = result.to_json()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "reconcile_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    xlsx = write_statement(contracts_from_source(source_rows), "虚构机构示例", as_of.isoformat(), report)
    (out_dir / "contract_statement.xlsx").write_bytes(xlsx)
    return report


def run_offline(
    source: Path, roster_path: Path, as_of: dt.date, out_dir: Path, due_soon_days: int = 90,
) -> dict:
    """从 samples/ 读文件跑离线对账（CLI 与测试用）。"""
    return run_offline_data(
        source.read_text(encoding="utf-8-sig"), load_roster(roster_path), as_of, out_dir, due_soon_days
    )
