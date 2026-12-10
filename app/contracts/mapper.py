"""ContractLedgerMapper：源文件 -> 台账 -> 七项对账。reconcile() 是本单交付的钩子。"""

from __future__ import annotations

import csv
import datetime as dt
import io
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.contracts.amounts import AmountParseError, parse_amount_to_fen
from app.contracts.companies import DbRosterSource, match_company
from app.contracts.models import Contract, DriftInjection, ImportBatch
from app.contracts.reconcile import ReconcileEngine, ReconcileResult, persist_result

COLUMN_MAP = {
    "contract_no": "合同编号",
    "contract_type": "合同类型",
    "status": "合同状态",
    "amount" + "_fen": "合同金额",
    "deposit" + "_fen": "押金",
    "period_start": "起租日",
    "period_end": "止租日",
    "company_name": "签约主体",
    "credit_code": "统一社会信用代码",
    "previous_contract_no": "续签原合同",
}
REQUIRED_COLUMNS = ("合同编号", "合同类型", "合同状态", "合同金额", "起租日", "止租日")
STATUS_ALIASES = {
    "草稿": "draft", "履行中": "active", "生效": "active", "已到期": "expired",
    "已终止": "terminated", "已续签": "renewed", "续签": "renewed",
}
TYPE_ALIASES = {"租赁": "lease", "会员": "membership", "服务": "service", "场地": "venue"}


class SourceFormatError(ValueError):
    """源文件结构不对（缺列、空文件）。"""


def _norm(value: str, aliases: dict) -> str:
    v = (value or "").strip()
    return aliases.get(v, v.lower())


def _to_date(value: str) -> dt.date | None:
    text = (value or "").strip().replace("/", "-").replace(".", "-")
    if not text:
        return None
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return dt.date.fromisoformat(text)


class ContractLedgerMapper:
    """钩点：reconcile()——用通用清洗器重放源文件金额，再与入库 amount_fen 逐项核对。"""

    def __init__(self, roster_source_factory=None, due_soon_days: int = 90) -> None:
        self._roster_factory = roster_source_factory or DbRosterSource
        self.due_soon_days = due_soon_days

    # ---------------------------------------------------------- 解析
    @staticmethod
    def parse_source(data: bytes | str) -> list[dict]:
        """CSV/TSV 源文件 -> 行字典列表。表头为第 1 行，数据从第 2 行开始编号。"""
        text = data.decode("utf-8-sig") if isinstance(data, bytes) else data.lstrip("﻿")
        sample = text[:4096]
        delimiter = "	" if sample.count("	") > sample.count(",") else ","
        rows = [r for r in csv.reader(io.StringIO(text), delimiter=delimiter)]
        if not rows:
            raise SourceFormatError("source file is empty")
        header = [c.strip() for c in rows[0]]
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise SourceFormatError(f"missing required columns: {missing}")
        out = []
        for row_no, cells in enumerate(rows[1:], start=2):
            if not any((c or "").strip() for c in cells):
                continue
            raw = {header[i]: (cells[i] if i < len(cells) else "") for i in range(len(header))}
            rec = {"row_no": row_no, "raw": raw}
            rec["contract_no"] = raw.get("合同编号", "").strip()
            rec["contract_type"] = _norm(raw.get("合同类型", ""), TYPE_ALIASES)
            rec["status"] = _norm(raw.get("合同状态", ""), STATUS_ALIASES)
            rec["company_name"] = raw.get("签约主体", "").strip() or None
            rec["credit_code"] = raw.get("统一社会信用代码", "").strip() or None
            rec["previous_contract_no"] = raw.get("续签原合同", "").strip() or None
            for fld, col in (("amount_fen", "合同金额"), ("deposit_fen", "押金")):
                try:
                    rec[fld] = parse_amount_to_fen(raw.get(col))
                except AmountParseError as exc:
                    rec[fld] = None
                    rec.setdefault("errors", []).append(
                        {"field": fld, "code": exc.code, "raw": raw.get(col), "reason": exc.reason}
                    )
            for fld, col in (("signed_on", "签订日期"), ("period_start", "起租日"), ("period_end", "止租日")):
                try:
                    rec[fld] = _to_date(raw.get(col, ""))
                except ValueError:
                    rec[fld] = None
                    rec.setdefault("errors", []).append(
                        {"field": fld, "code": "DATE_UNPARSEABLE", "raw": raw.get(col)}
                    )
            out.append(rec)
        return out

    # ---------------------------------------------------------- 入库
    def import_source_file(
        self,
        session: Session,
        org_id: uuid.UUID,
        source_file: str,
        data: bytes | str,
        site_id: uuid.UUID | None = None,
        created_by: uuid.UUID | None = None,
    ) -> ImportBatch:
        """把源文件映射进台账：金额列走通用清洗器，签约主体走名册匹配。"""
        rows = self.parse_source(data)
        batch = ImportBatch(
            org_id=org_id, site_id=site_id, created_by=created_by,
            source_file=source_file, row_count=len(rows), report_status="importing",
        )
        session.add(batch)
        session.flush()
        roster = self._roster_factory(session).list_roster(org_id)
        for r in rows:
            company, _how = match_company(roster, r.get("company_name"), r.get("credit_code"))
            session.add(
                Contract(
                    org_id=org_id, site_id=site_id, created_by=created_by,
                    contract_no=r["contract_no"], contract_type=r["contract_type"],
                    status=r["status"], source_file=source_file, source_row_no=r["row_no"],
                    amount_fen=int(r["amount_fen"] or 0), deposit_fen=int(r["deposit_fen"] or 0),
                    signed_on=r.get("signed_on"),
                    period_start=r["period_start"] or dt.date(1970, 1, 1),
                    period_end=r["period_end"] or dt.date(1970, 1, 1),
                    company_id=company.company_id if company else None,
                    raw_company_name=r.get("company_name"),
                    raw_credit_code=r.get("credit_code"),
                    previous_contract_no=r.get("previous_contract_no"),
                )
            )
        session.flush()
        return batch

    # ---------------------------------------------------------- 钩子
    def source_rows(self, source_file: str, data: bytes | str, batch: ImportBatch) -> list[dict]:
        """重放源文件（只读，不改源文件）：每行金额都经通用清洗器解析成整数分。"""
        rows = self.parse_source(data)
        for r in rows:
            r["source_file"] = source_file
            r["batch_id"] = batch.id
        return rows

    def ledger_rows(self, session: Session, org_id: uuid.UUID, source_file: str) -> list[dict]:
        rows = session.scalars(
            select(Contract).where(
                Contract.org_id == org_id,
                Contract.source_file == source_file,
                Contract.deleted_at.is_(None),
            )
        ).all()
        return [
            {
                "source_row_no": c.source_row_no,
                "contract_no": c.contract_no,
                "contract_type": c.contract_type,
                "status": c.status,
                "amount_fen": int(c.amount_fen),
                "deposit_fen": int(c.deposit_fen),
                "period_end": c.period_end,
                "company_id": c.company_id,
            }
            for c in rows
        ]

    @staticmethod
    def ledger_rows_from_source(source_rows: list[dict], roster: list) -> list[dict]:
        """纯函数：按 import_source_file 的映射规则把源行变成台账行（不连库）。

        离线自证与 PG 路径共用同一套映射语义：金额 int() 落分、主体走 match_company；
        这样离线算出来的检查结果才能和入库后的 reconcile() 对齐。
        """
        out = []
        for r in source_rows:
            company, _how = match_company(roster, r.get("company_name"), r.get("credit_code"))
            out.append({
                "source_row_no": r["row_no"],
                "contract_no": r["contract_no"],
                "contract_type": r["contract_type"],
                "status": r["status"],
                "amount_fen": int(r["amount_fen"] or 0),
                "deposit_fen": int(r["deposit_fen"] or 0),
                "period_end": r["period_end"],
                "company_id": company.company_id if company else None,
            })
        return out

    def reconcile(
        self,
        session: Session,
        org_id: uuid.UUID,
        batch_id: uuid.UUID,
        source_data: bytes | str | None = None,
        as_of: dt.date | None = None,
    ) -> ReconcileResult:
        """七项对账主钩子。

        - source_data 缺省时不能用「库里的值」冒充源值，必须显式传回源文件字节；
          测试与 CLI 都从原始文件重读，保证「源文件 vs 入库」是两条独立数据路径。
        - as_of 缺省取 UTC 今天；到期提示按 as_of..as_of+due_soon_days 计算。
        """
        if source_data is None:
            raise ValueError("source_data is required: reconcile compares the source file, not the ledger")
        batch = session.get(ImportBatch, batch_id)
        if batch is None or batch.org_id != org_id or batch.deleted_at is not None:
            raise LookupError(f"import batch {batch_id} not found for org")
        as_of = as_of or dt.datetime.now(dt.timezone.utc).date()
        src = self.source_rows(batch.source_file, source_data, batch)
        led = self.ledger_rows(session, org_id, batch.source_file)
        result = ReconcileEngine(self._roster_factory(session), self.due_soon_days).run(
            org_id, src, led, as_of
        )
        persist_result(session, batch, result)
        return result

    # ---------------------------------------------------------- 运维辅助
    @staticmethod
    def apply_drift(
        session: Session, org_id: uuid.UUID, batch_id: uuid.UUID,
        row_no: int, field: str, delta_fen: int, note: str | None = None,
    ) -> None:
        """人为制造「入库 ≠ 源文件」的差异：只改台账行，并记一条审计注入记录。

        用于 AC 反例（把第 N 行金额改大/改小 X 分）以及真实调账留痕；不改源文件。
        """
        if field not in ("amount_fen", "deposit_fen"):
            raise ValueError("field must be amount_fen or deposit_fen")
        if field == "amount_fen":
            stmt = update(Contract).where(
                Contract.org_id == org_id, Contract.source_row_no == row_no,
                Contract.deleted_at.is_(None),
            ).values(amount_fen=Contract.amount_fen + delta_fen)
        else:
            stmt = update(Contract).where(
                Contract.org_id == org_id, Contract.source_row_no == row_no,
                Contract.deleted_at.is_(None),
            ).values(deposit_fen=Contract.deposit_fen + delta_fen)
        res = session.execute(stmt)
        if res.rowcount != 1:
            raise LookupError(f"row_no {row_no} matched {res.rowcount} ledger rows")
        session.add(
            DriftInjection(
                org_id=org_id, batch_id=batch_id, target_row_no=row_no, field=field,
                delta_fen=delta_fen, note=note or "manual drift",
            )
        )
        session.flush()