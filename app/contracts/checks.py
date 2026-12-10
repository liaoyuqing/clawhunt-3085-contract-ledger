"""7 个对账检查项 + 汇总。每个函数只吃内存里的源行与台账行，返回 CheckResult。"""

from __future__ import annotations

import dataclasses
import datetime as dt
from collections import Counter, defaultdict
from typing import Iterable

from app.contracts.companies import RosterEntry, match_company
from app.contracts.models import CONTRACT_STATUSES, CONTRACT_TYPES


def _sorted_counter(c: Counter) -> dict:
    return {k: c[k] for k in sorted(c, key=lambda x: (str(type(x)), str(x)))}


@dataclasses.dataclass
class CheckResult:
    key: str
    title: str
    severity: str  # error | info
    passed: bool
    detail: dict = dataclasses.field(default_factory=dict)
    issues: list = dataclasses.field(default_factory=list)  # list[dict] -> ReconcileIssue.payload

    def to_json(self) -> dict:
        return dataclasses.asdict(self)


def _issue(row_no, contract_no, **payload) -> dict:
    return {"row_no": row_no, "contract_no": contract_no, **payload}

# ---------------------------------------------------------------- 1 合同份数守恒
def check_row_count(source_rows: list, ledger_rows: list) -> CheckResult:
    src = Counter(r["status"] for r in source_rows)
    led = Counter(r["status"] for r in ledger_rows)
    per_status = []
    issues = []
    for status in sorted(set(src) | set(led)):
        s, l = src.get(status, 0), led.get(status, 0)
        ok = s == l
        per_status.append({"status": status, "source": s, "ledger": l, "delta": l - s, "ok": ok})
        if not ok:
            issues.append(_issue(None, None, kind="status_delta", status=status, source=s, ledger=l))
    src_total, led_total = len(source_rows), len(ledger_rows)
    ok = src_total == led_total and all(p["ok"] for p in per_status)
    if src_total != led_total:
        issues.append(_issue(None, None, kind="total_delta", source=src_total, ledger=led_total))
    return CheckResult(
        key="contract_count",
        title="合同份数守恒（总数 + 按状态分组）",
        severity="error",
        passed=ok,
        detail={"source_total": src_total, "ledger_total": led_total, "by_status": per_status},
        issues=issues,
    )


# ---------------------------------------------------------------- 2/3 金额与押金
def _sum_by_type(rows: Iterable[dict], field: str, no_key: str) -> dict:
    out = defaultdict(int)
    for r in rows:
        out[r["contract_type"]] += _amount(r, field, no_key)
    return {t: out.get(t, 0) for t in sorted(out)}


def _amount(row: dict, field: str, no_key: str = "row_no") -> int:
    """源行解析失败（None）按 0 计，但会在 unparsed_rows 里点名，绝不静默当成真实金额。

    no_key：源行用 row_no、台账行用 source_row_no 取行号，两种行结构不同。
    """
    value = row.get(field)
    return int(value) if value is not None else 0


def check_amount_sum(key: str, title: str, source_rows: list, ledger_rows: list, field: str) -> CheckResult:
    src_total = sum(_amount(r, field) for r in source_rows)
    led_total = sum(_amount(r, field, "source_row_no") for r in ledger_rows)
    src_by_type = _sum_by_type(source_rows, field, "row_no")
    led_by_type = _sum_by_type(ledger_rows, field, "source_row_no")
    by_type = []
    issues = []
    for t in sorted(set(src_by_type) | set(led_by_type)):
        s, l = src_by_type.get(t, 0), led_by_type.get(t, 0)
        by_type.append({"contract_type": t, "source_fen": s, "ledger_fen": l, "delta_fen": l - s, "ok": s == l})
    # 逐行对位：同一源行号，源值 vs 入库值
    ledger_by_row = {r["source_row_no"]: r for r in ledger_rows}
    for r in source_rows:
        led = ledger_by_row.get(r["row_no"])
        s = _amount(r, field)
        l = _amount(led, field, "source_row_no") if led is not None else 0
        if l != s:
            issues.append(
                _issue(
                    r["row_no"],
                    r["contract_no"],
                    kind="row_delta",
                    field=field,
                    source_fen=s,
                    ledger_fen=l if led is not None else None,
                    delta_fen=l - s,
                )
            )
    add_blank = field == "amount_fen"  # 合同金额必填；押金空 = 0 元是真实业务常态
    unparsed = [r["row_no"] for r in source_rows if r.get(field) is None and (add_blank or (r.get("raw") or {}).get("押金"))]
    for rn in unparsed:
        # 解析不出来的源金额不能按 0 计入合计，必须单独报出来（否则差额被悄悄抹平）
        row = next(x for x in source_rows if x["row_no"] == rn)
        raw = (row.get("raw") or {}).get("合同金额" if field == "amount_fen" else "押金")
        issues.append(_issue(rn, row.get("contract_no"), kind="unparsed_amount", field=field, raw_value=raw))
    for t in by_type:
        if not t["ok"]:
            issues.append(_issue(None, None, kind="type_delta", contract_type=t["contract_type"],
                                 source_fen=t["source_fen"], ledger_fen=t["ledger_fen"], delta_fen=t["delta_fen"]))
    delta = led_total - src_total
    ok = delta == 0 and not unparsed and all(t["ok"] for t in by_type)
    return CheckResult(
        key=key,
        title=title,
        severity="error",
        passed=ok,
        detail={
            "source_total_fen": src_total,
            "ledger_total_fen": led_total,
            "delta_fen": delta,
            "by_contract_type": by_type,
            "unparsed_rows": unparsed,
        },
        issues=issues,
    )


# ---------------------------------------------------------------- 4 未匹配签约主体
def check_unmatched_company(source_rows: list, ledger_rows: list, roster: list[RosterEntry]) -> CheckResult:
    ledger_by_row = {r["source_row_no"]: r for r in ledger_rows}
    issues = []
    for r in source_rows:
        led = ledger_by_row.get(r["row_no"]) or {}
        entry, how = match_company(roster, r.get("company_name"), r.get("credit_code"))
        if entry is None:
            issues.append(
                _issue(
                    r["row_no"],
                    r["contract_no"],
                    kind="unmatched_company",
                    raw_company_name=r.get("company_name"),
                    raw_credit_code=r.get("credit_code"),
                    reason="name_and_code_disagree" if led.get("company_id") is None else "no_roster_hit",
                )
            )
        elif led.get("company_id") != entry.company_id:
            issues.append(
                _issue(
                    r["row_no"],
                    r["contract_no"],
                    kind="company_link_mismatch",
                    raw_company_name=r.get("company_name"),
                    ledger_company_id=str(led.get("company_id")),
                    matched_company_id=str(entry.company_id),
                    matched_by=how,
                )
            )
    return CheckResult(
        key="unmatched_company",
        title="未匹配签约主体（行号 / 原始名称 / 原始信用代码）",
        severity="error",
        passed=not issues,
        detail={"matched": len(source_rows) - len(issues), "unmatched": len(issues), "roster_size": len(roster)},
        issues=issues,
    )
# ---------------------------------------------------------------- 5 续签链
def check_renewal_chain(source_rows: list) -> CheckResult:
    """按「续签原合同」指针建链：断链（指向不存在的合同/指向自己）与成环（任意长度）都要报。"""
    by_no = {}
    for r in source_rows:
        by_no.setdefault(r["contract_no"], r)
    prev_of = {r["contract_no"]: (r.get("previous_contract_no") or "").strip() for r in source_rows}
    issues = []
    broken = []
    for r in source_rows:
        prev = prev_of[r["contract_no"]]
        if not prev:
            continue
        if prev == r["contract_no"]:
            broken.append(_issue(r["row_no"], r["contract_no"], kind="self_link", previous_contract_no=prev))
        elif prev not in by_no:
            broken.append(
                _issue(r["row_no"], r["contract_no"], kind="dangling", previous_contract_no=prev)
            )
    issues.extend(broken)
    cycles = []
    seen_global = set()
    for start in sorted(prev_of):
        path = []
        node = start
        while node and node in prev_of and node not in seen_global:
            if node in path:
                cyc = path[path.index(node):]
                cycles.append(cyc)
                issues.extend(
                    _issue(by_no[c]["row_no"], c, kind="cycle", chain=cyc) for c in cyc
                )
                break
            path.append(node)
            nxt = prev_of.get(node, "")
            node = nxt if nxt in prev_of else ""
        seen_global.update(path)
    unique_cycles = sorted({tuple(sorted(c)) for c in cycles})
    return CheckResult(
        key="renewal_chain",
        title="续签链（断链 / 成环）",
        severity="error",
        passed=not broken and not unique_cycles,
        detail={
            "broken_links": len(broken),
            "cycles": len(unique_cycles),
            "cycle_contract_nos": [list(c) for c in unique_cycles],
        },
        issues=issues,
    )


# ---------------------------------------------------------------- 6 交叉核对
def check_cross_check(source_rows, ledger_rows, roster: list[RosterEntry]) -> CheckResult:
    led_by_row = {r["source_row_no"]: r for r in ledger_rows}
    with_contract = set()
    for r in source_rows:
        if r["status"] == "active":
            entry, _ = match_company(roster, r.get("company_name"), r.get("credit_code"))
            if entry is not None:
                with_contract.add(entry.company_id)
    active_members = [e for e in roster if e.status == "active"]
    roster_ids = {e.company_id for e in roster}
    no_contract = [
        {"company_id": str(e.company_id), "name": e.name, "credit_code": e.credit_code}
        for e in sorted(active_members, key=lambda x: x.name)
        if e.company_id not in with_contract
    ]
    not_in_roster = []
    seen = set()
    for r in source_rows:
        if r["status"] != "active":
            continue
        entry, _ = match_company(roster, r.get("company_name"), r.get("credit_code"))
        key = entry.company_id if entry is not None else ("raw", r.get("company_name"), r.get("credit_code"))
        if entry is not None and entry.company_id in roster_ids:
            continue
        if key in seen:
            continue
        seen.add(key)
        not_in_roster.append(
            {
                "row_no": r["row_no"],
                "contract_no": r["contract_no"],
                "raw_company_name": r.get("company_name"),
                "raw_credit_code": r.get("credit_code"),
                "ledger_company_id": str((led_by_row.get(r["row_no"]) or {}).get("company_id")),
            }
        )
    issues = [
        _issue(None, None, kind="active_member_without_contract", company_id=x["company_id"],
               name=x["name"], credit_code=x["credit_code"])
        for x in no_contract
    ] + [
        _issue(x["row_no"], x["contract_no"], kind="contract_company_not_in_roster",
               raw_company_name=x["raw_company_name"], raw_credit_code=x["raw_credit_code"])
        for x in not_in_roster
    ]
    return CheckResult(
        key="cross_check",
        title="交叉核对（会员无履行中合同 / 履行中合同企业不在名册）",
        severity="error",
        passed=not no_contract and not not_in_roster,
        detail={
            "active_members": len(active_members),
            "active_members_without_contract": no_contract,
            "contracts_not_in_roster": not_in_roster,
        },
        issues=issues,
    )


# ---------------------------------------------------------------- 7 到期提示
def check_expiring_soon(source_rows, as_of: dt.date, days: int) -> CheckResult:
    if days < 0:
        raise ValueError("due_soon_days must be >= 0")
    horizon = as_of + dt.timedelta(days=days)
    hits = []
    for r in source_rows:
        if r["status"] != "active":
            continue
        end = r["period_end"]
        if isinstance(end, str):
            end = dt.date.fromisoformat(end)
        if end is None or end < as_of:
            continue
        if end > horizon:
            continue
        hits.append(
            {
                "row_no": r["row_no"],
                "contract_no": r["contract_no"],
                "contract_type": r["contract_type"],
                "company_name": r.get("company_name"),
                "period_end": end.isoformat(),
                "days_left": (end - as_of).days,
                "amount_fen": r.get("amount_fen"),
            }
        )
    hits.sort(key=lambda x: (x["period_end"], x["contract_no"]))
    return CheckResult(
        key="expiring_soon",
        title=f"到期提示（{as_of.isoformat()} 起未来 {days} 天内到期）",
        severity="info",
        passed=True,
        detail={"as_of": as_of.isoformat(), "horizon": horizon.isoformat(), "days": days, "count": len(hits), "contracts": hits},
        issues=[],
    )

CHECK_ORDER = (
    "contract_count",
    "amount_sum",
    "deposit_sum",
    "unmatched_company",
    "renewal_chain",
    "cross_check",
    "expiring_soon",
)


def run_all_checks(source_rows, ledger_rows, roster, as_of: dt.date, due_soon_days: int = 90) -> list[CheckResult]:
    return [
        check_row_count(source_rows, ledger_rows),
        check_amount_sum("amount_sum", "合同金额合计（按类型小计）", source_rows, ledger_rows, "amount_fen"),
        check_amount_sum("deposit_sum", "押金合计（按类型小计）", source_rows, ledger_rows, "deposit_fen"),
        check_unmatched_company(source_rows, ledger_rows, roster),
        check_renewal_chain(source_rows),
        check_cross_check(source_rows, ledger_rows, roster),
        check_expiring_soon(source_rows, as_of, due_soon_days),
    ]


def summarize(checks: list[CheckResult]) -> dict:
    """汇总：七项逐条 + 总判定。info 项只计数不判失败。"""
    blocking = [c for c in checks if c.severity == "error"]
    return {
        "status": "failed" if any(not c.passed for c in blocking) else "passed",
        "check_total": len(checks),
        "check_passed": sum(1 for c in checks if c.passed),
        "blocking_failed": [c.key for c in blocking if not c.passed],
        "checks": [
            {
                "key": c.key,
                "title": c.title,
                "severity": c.severity,
                "passed": c.passed,
                "issue_count": len(c.issues),
                "issues": c.issues,
                "detail": c.detail,
            }
            for c in checks
        ],
    }


def allowed_statuses() -> tuple:
    return CONTRACT_STATUSES


def allowed_types() -> tuple:
    return CONTRACT_TYPES