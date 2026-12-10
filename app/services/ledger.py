"""用例层：导入预览、跑对账、生成对账单（路由只做参数校验与租户绑定）。"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts.mapper import ContractLedgerMapper
from app.contracts.models import Contract, ImportBatch
from app.contracts.reconcile import ReconcileResult
from app.contracts.statement import write_statement


def run_reconcile(
    session: Session, org_id: uuid.UUID, source_file: str, data: bytes,
    source_name: str | None = None, as_of: dt.date | None = None, due_soon_days: int = 90,
) -> tuple[ImportBatch, ReconcileResult]:
    mapper = ContractLedgerMapper(due_soon_days=due_soon_days)
    batch = mapper.import_source_file(session, org_id, source_file, data)
    result = mapper.reconcile(session, org_id, batch.id, source_data=data, as_of=as_of)
    return batch, result


def statement_bytes(
    session: Session,
    org_id: uuid.UUID,
    source_file: str,
    as_of: str,
    report: dict,
    org_label: str,
) -> bytes:
    """report 传完整对账报告（带七项检查与问题行），对账单据此附「对账结论」区。"""
    rows = session.scalars(
        select(Contract).where(
            Contract.org_id == org_id,
            Contract.source_file == source_file,
            Contract.deleted_at.is_(None),
        )
    ).all()
    return write_statement(list(rows), org_label, as_of, report)