"""合同台账领域表。金额全部金额列名以 _fen 结尾、类型 BigInteger（整数分）。"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, OrgScopedMixin

CONTRACT_STATUSES = ("draft", "active", "expired", "terminated", "renewed")
CONTRACT_TYPES = ("lease", "membership", "service", "venue")


class Contract(OrgScopedMixin, Base):
    __tablename__ = "contract__contract"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','active','expired','terminated','renewed')", name="ck_contract_status"
        ),
        CheckConstraint("amount_fen >= 0", name="ck_contract_amount_non_negative"),
        CheckConstraint("deposit_fen >= 0", name="ck_contract_deposit_non_negative"),
        CheckConstraint("period_end >= period_start", name="ck_contract_period_order"),
        CheckConstraint(
            "contract_type IN ('lease','membership','service','venue')",
            name="ck_contract_type",
        ),
        UniqueConstraint("org_id", "source_file", "source_row_no", name="uq_contract_source_row"),
        Index("ix_contract_org_status", "org_id", "status"),
        Index("ix_contract_org_period_end", "org_id", "period_end"),
    )

    contract_no: Mapped[str] = mapped_column(String(64), nullable=False)
    contract_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    source_file: Mapped[str] = mapped_column(String(255), nullable=False)
    source_row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_fen: Mapped[int] = mapped_column(BigInteger, nullable=False)
    deposit_fen: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    signed_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    period_start: Mapped[dt.date] = mapped_column(Date, nullable=False)
    period_end: Mapped[dt.date] = mapped_column(Date, nullable=False)
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contract__company.id", ondelete="SET NULL"), nullable=True, index=True
    )
    raw_company_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    raw_credit_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    previous_contract_no: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ContractCompany(OrgScopedMixin, Base):
    """会员企业名册（来自会员中心 / CRM，本单用接口桩灌入）。"""

    __tablename__ = "contract__company"
    __table_args__ = (
        CheckConstraint("status IN ('active','inactive','deregistered')", name="ck_company_status"),
        UniqueConstraint("org_id", "credit_code", name="uq_company_credit_code"),
        UniqueConstraint("org_id", "name", name="uq_company_name"),
    )

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    credit_code: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")


class ImportBatch(OrgScopedMixin, Base):
    """一次源文件导入与对账运行。"""

    __tablename__ = "contract__import_batch"

    source_file: Mapped[str] = mapped_column(String(255), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    report_status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReconcileIssue(OrgScopedMixin, Base):
    """对账问题明细：每条检查项的问题行都落这里，报告正文与 xlsx 从同一份数据出。"""

    __tablename__ = "contract__reconcile_issue"
    __table_args__ = (Index("ix_issue_org_check", "org_id", "check_key"),)

    batch_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contract__import_batch.id", ondelete="CASCADE"), nullable=False, index=True
    )
    check_key: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(8), nullable=False, default="error")
    row_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    contract_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class DriftInjection(OrgScopedMixin, Base):
    """对账运行期人为注入的差异（AC 反例专用，也允许真实业务按单号调账时使用）。"""

    __tablename__ = "contract__drift_injection"

    batch_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contract__import_batch.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_row_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_contract_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    field: Mapped[str] = mapped_column(String(32), nullable=False)
    delta_fen: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)