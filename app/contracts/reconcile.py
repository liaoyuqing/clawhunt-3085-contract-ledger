"""ContractLedgerMapper.reconcile() 的引擎：源行 + 台账行 -> 七项检查 -> 可持久化报告。"""

from __future__ import annotations

import dataclasses
import datetime as dt
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.contracts.checks import CHECK_ORDER, CheckResult, run_all_checks, summarize
from app.contracts.companies import RosterSource
from app.contracts.models import ImportBatch, ReconcileIssue
from app.db.base import utcnow


@dataclasses.dataclass
class ReconcileResult:
    batch_id: uuid.UUID | None
    org_id: uuid.UUID
    as_of: str
    status: str
    checks: list[CheckResult]
    summary: dict

    def check(self, key: str) -> CheckResult:
        for c in self.checks:
            if c.key == key:
                return c
        raise KeyError(key)

    @property
    def passed(self) -> bool:
        return self.status == "passed"

    def to_json(self) -> dict:
        return {
            "batch_id": str(self.batch_id) if self.batch_id else None,
            "org_id": str(self.org_id),
            "as_of": self.as_of,
            "status": self.status,
            "check_keys": [c.key for c in self.checks],
            "checks": [c.to_json() for c in self.checks],
            "summary": self.summary,
        }


class ReconcileEngine:
    """纯计算，不碰库；测试可以把同样的输入直接喂进来。"""

    def __init__(self, roster_source: RosterSource, due_soon_days: int = 90) -> None:
        if not 0 <= due_soon_days <= 3650:
            raise ValueError("due_soon_days must be within 0..3650")
        self.roster_source = roster_source
        self.due_soon_days = due_soon_days

    def run(self, org_id: uuid.UUID, source_rows: list[dict], ledger_rows: list[dict], as_of: dt.date) -> ReconcileResult:
        roster = self.roster_source.list_roster(org_id)
        checks = run_all_checks(source_rows, ledger_rows, roster, as_of, self.due_soon_days)
        if [c.key for c in checks] != list(CHECK_ORDER):
            raise RuntimeError("check registry order drifted")
        summary = summarize(checks)
        return ReconcileResult(None, org_id, as_of.isoformat(), summary["status"], checks, summary)


def persist_result(session: Session, batch: ImportBatch, result: ReconcileResult) -> None:
    """落库：先删本批次旧问题行（重跑幂等），再写新行。"""
    session.execute(
        delete(ReconcileIssue).where(
            ReconcileIssue.org_id == batch.org_id, ReconcileIssue.batch_id == batch.id
        )
    )
    for chk in result.checks:
        for item in chk.issues:
            session.add(
                ReconcileIssue(
                    org_id=batch.org_id,
                    site_id=batch.site_id,
                    created_by=batch.created_by,
                    batch_id=batch.id,
                    check_key=chk.key,
                    severity=chk.severity,
                    row_no=item.get("row_no"),
                    contract_no=item.get("contract_no"),
                    payload=item,
                )
            )
    batch.report_status = result.status
    batch.summary = result.summary
    batch.finished_at = utcnow()
    result.batch_id = batch.id


def load_issues(session: Session, org_id: uuid.UUID, batch_id: uuid.UUID) -> list[ReconcileIssue]:
    return list(
        session.scalars(
            select(ReconcileIssue)
            .where(
                ReconcileIssue.org_id == org_id,
                ReconcileIssue.batch_id == batch_id,
                ReconcileIssue.deleted_at.is_(None),
            )
            .order_by(ReconcileIssue.row_no.nulls_first(), ReconcileIssue.check_key)
        )
    )
