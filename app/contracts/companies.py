"""签约主体匹配：会员名册接口桩（S2-CRM 契约见 README「对接点」）。"""

from __future__ import annotations

import dataclasses
import re
import unicodedata
import uuid
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts.models import ContractCompany

_NOISE = re.compile(r"\s+")


def normalize_company_name(name: str | None) -> str:
    """公司名归一：全角转半角、去空白、去首尾括号。只用于比对，不改原始值。"""
    if not name:
        return ""
    text = unicodedata.normalize("NFKC", str(name))
    text = _NOISE.sub("", text)
    return text.strip("()")


def normalize_credit_code(code: str | None) -> str:
    if not code:
        return ""
    return unicodedata.normalize("NFKC", str(code)).replace(" ", "").upper()


@dataclasses.dataclass(frozen=True)
class RosterEntry:
    company_id: uuid.UUID
    name: str
    credit_code: str
    status: str

    @property
    def name_key(self) -> str:
        return normalize_company_name(self.name)

    @property
    def code_key(self) -> str:
        return normalize_credit_code(self.credit_code)


@dataclasses.dataclass(frozen=True)
class CompanyMatch:
    row_no: int
    contract_no: str
    raw_name: str | None
    raw_code: str | None
    company: RosterEntry | None
    matched_by: str  # credit_code | name | none


class RosterSource(Protocol):
    def list_roster(self, org_id: uuid.UUID) -> list[RosterEntry]:
        ...  # pragma: no cover - protocol declaration


def match_company(roster: list[RosterEntry], raw_name, raw_code) -> tuple[RosterEntry | None, str]:
    """信用代码优先、名称兜底；两者都有且指向不同企业时视为不一致，不猜。"""
    code_key = normalize_credit_code(raw_code)
    name_key = normalize_company_name(raw_name)
    by_code = next((r for r in roster if code_key and r.code_key == code_key), None)
    by_name = next((r for r in roster if name_key and r.name_key == name_key), None)
    if by_code is not None:
        if by_name is not None and by_name.company_id != by_code.company_id:
            return None, "none"
        return by_code, "credit_code"
    if by_name is not None:
        return by_name, "name"
    return None, "none"


class DbRosterSource:
    """会员名册来自 CRM 会员表；本单读名册镜像表（导入时由 CRM 接口桩同步）。"""

    def __init__(self, session: Session) -> None:
        self.session = session

    def list_roster(self, org_id: uuid.UUID) -> list[RosterEntry]:
        rows = self.session.scalars(
            select(ContractCompany).where(
                ContractCompany.org_id == org_id, ContractCompany.deleted_at.is_(None)
            )
        ).all()
        return [RosterEntry(r.id, r.name, r.credit_code, r.status) for r in rows]
