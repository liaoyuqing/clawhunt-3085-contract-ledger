"""合同台账对账接口（/api/v1/contract-ledger）。"""

from __future__ import annotations

import datetime as dt
import os
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.contracts.mapper import SourceFormatError
from app.contracts.models import ImportBatch
from app.contracts.money import fen_to_yuan_text
from app.db.engine import get_engine
from app.services import ledger as svc

router = APIRouter(prefix="/api/v1/contract-ledger", tags=["contract-ledger"])


def get_session() -> Session:
    engine = get_engine()
    with Session(engine) as session:
        yield session


def org_id_from_header(x_org_id: str | None = Header(default=None)) -> uuid.UUID:
    if not x_org_id:
        raise HTTPException(status_code=400, detail={"code": "ORG_REQUIRED"})
    try:
        return uuid.UUID(x_org_id)
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "ORG_INVALID"})


def _due_soon_days() -> int:
    return int(os.environ.get("DUE_SOON_DAYS", "90"))


@router.post("/reconcile")
async def reconcile(
    request: Request,
    source_file: str = Query(..., min_length=1, max_length=200),
    as_of: str | None = Query(default=None),
    org_id: uuid.UUID = Depends(org_id_from_header),
    session: Session = Depends(get_session),
):
    """请求体就是源文件原始字节（CSV/TSV）。返回七项检查结果与对账单下载地址。"""
    data = await request.body()
    if not data:
        raise HTTPException(status_code=422, detail={"code": "SOURCE_EMPTY"})
    try:
        batch, result = svc.run_reconcile(
            session, org_id, source_file, data,
            as_of=dt.date.fromisoformat(as_of) if as_of else None,
            due_soon_days=_due_soon_days(),
        )
    except SourceFormatError as exc:
        raise HTTPException(status_code=422, detail={"code": "SOURCE_FORMAT", "message": str(exc)})
    session.commit()
    return {
        "batch_id": str(batch.id),
        "report": result.to_json(),
        "statement_url": f"/api/v1/contract-ledger/batches/{batch.id}/statement.xlsx",
    }


@router.get("/batches/{batch_id}/statement.xlsx")
def statement(
    batch_id: uuid.UUID,
    org_id: uuid.UUID = Depends(org_id_from_header),
    session: Session = Depends(get_session),
):
    batch = session.get(ImportBatch, batch_id)
    if batch is None or batch.org_id != org_id or batch.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "BATCH_NOT_FOUND"})
    as_of = batch.finished_at.date().isoformat() if batch.finished_at else ""
    report = {"status": batch.report_status, **(batch.summary or {})}
    payload = svc.statement_bytes(
        session, org_id, batch.source_file, as_of, report, f"机构 {str(org_id)[:8]}"
    )
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="contract-statement-{batch_id}.xlsx"'},
    )


@router.get("/batches/{batch_id}")
def batch_report(
    batch_id: uuid.UUID,
    org_id: uuid.UUID = Depends(org_id_from_header),
    session: Session = Depends(get_session),
):
    batch = session.get(ImportBatch, batch_id)
    if batch is None or batch.org_id != org_id or batch.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "BATCH_NOT_FOUND"})
    return {"batch_id": str(batch.id), "source_file": batch.source_file, "status": batch.report_status, "summary": batch.summary}


@router.get("/health")
def health():
    return {"ok": True, "money_text_sample": fen_to_yuan_text(123456789)}