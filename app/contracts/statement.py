"""「合同台账对账单」xlsx 生成：汇总页按合同类型给份数/金额小计/押金小计，明细页一合同一行。"""

from __future__ import annotations

import dataclasses
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.contracts.models import CONTRACT_TYPES, Contract
from app.contracts.money import fen_to_yuan_str, fen_to_yuan_text

TYPE_LABELS = {
    "lease": "租赁合同",
    "membership": "会员合同",
    "service": "服务合同",
    "venue": "场地合同",
}
STATUS_LABELS = {
    "draft": "草稿", "active": "履行中", "expired": "已到期",
    "terminated": "已终止", "renewed": "已续签",
}
MONEY_FORMAT = "#,##0.00"


@dataclasses.dataclass(frozen=True)
class TypeSubtotal:
    contract_type: str
    count: int
    amount_fen: int
    deposit_fen: int


def subtotal_by_type(contracts: list[Contract]) -> list[TypeSubtotal]:
    """按合同类型小计：份数用 len，金额/押金用整数分累加，不出现浮点。"""
    acc = {t: [0, 0] for t in CONTRACT_TYPES}
    counts = {t: 0 for t in CONTRACT_TYPES}
    for c in contracts:
        t = c.contract_type if c.contract_type in acc else "other"
        acc.setdefault(t, [0, 0])
        counts.setdefault(t, 0)
        counts[t] += 1
        acc[t][0] += int(c.amount_fen)
        acc[t][1] += int(c.deposit_fen)
    order = list(CONTRACT_TYPES) + [t for t in acc if t not in CONTRACT_TYPES]
    return [TypeSubtotal(t, counts[t], acc[t][0], acc[t][1]) for t in order if counts[t] or t in CONTRACT_TYPES]


_THIN = Side(style="thin", color="999999")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_HEAD_FILL = PatternFill("solid", fgColor="E8EEF7")


def _header(ws, row: int, titles: list[str]) -> None:
    for i, t in enumerate(titles, start=1):
        cell = ws.cell(row=row, column=i, value=t)
        cell.font = Font(bold=True)
        cell.fill = _HEAD_FILL
        cell.border = _BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _money_cell(ws, row: int, col: int, fen: int, fmt: str = MONEY_FORMAT):
    """元值单元格：整数分直除百的十进制字符串（openpyxl 写为精确小数），不经二进制浮点。"""
    cell = ws.cell(row=row, column=col, value=fen_to_yuan_str(fen))
    cell.number_format = fmt
    cell.border = _BORDER
    return cell


def build_statement_workbook(
    contracts: list[Contract], org_label: str, as_of: str, report: dict | None = None,
) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "汇总"
    ws.append([f"{org_label} 合同台账对账单"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"对账基准日 {as_of} · 金额单位：元（由整数分精确换算）"])
    ws.append([])
    _header(ws, 4, ["合同类型", "合同份数", "合同金额小计(元)", "押金小计(元)", "金额小计(分)", "押金小计(分)"])
    subtotals = subtotal_by_type(contracts)
    r = 5
    for st in subtotals:
        ws.cell(row=r, column=1, value=TYPE_LABELS.get(st.contract_type, st.contract_type)).border = _BORDER
        ws.cell(row=r, column=2, value=st.count).border = _BORDER
        _money_cell(ws, r, 3, st.amount_fen)
        _money_cell(ws, r, 4, st.deposit_fen)
        cell = ws.cell(row=r, column=5, value=st.amount_fen)
        cell.number_format = "#,##0"
        cell.border = _BORDER
        cell = ws.cell(row=r, column=6, value=st.deposit_fen)
        cell.number_format = "#,##0"
        cell.border = _BORDER
        r += 1
    total_count = sum(st.count for st in subtotals)
    total_amount = sum(st.amount_fen for st in subtotals)
    total_deposit = sum(st.deposit_fen for st in subtotals)
    ws.cell(row=r, column=1, value="合计").font = Font(bold=True)
    ws.cell(row=r, column=1).border = _BORDER
    c = ws.cell(row=r, column=2, value=total_count)
    c.font = Font(bold=True)
    c.border = _BORDER
    _money_cell(ws, r, 3, total_amount).font = Font(bold=True)
    _money_cell(ws, r, 4, total_deposit).font = Font(bold=True)
    c = ws.cell(row=r, column=5, value=total_amount)
    c.font = Font(bold=True)
    c.border = _BORDER
    c = ws.cell(row=r, column=6, value=total_deposit)
    c.font = Font(bold=True)
    c.border = _BORDER
    r += 2
    summary = (report.get("summary") or report) if report is not None else {}
    if report is not None:
        ws.cell(row=r, column=1, value="对账结论").font = Font(bold=True)
        ws.cell(row=r + 1, column=1, value=(
            f"状态 {report.get('status')}，七项检查 {summary.get('check_passed')}/{summary.get('check_total')} 通过"
        ))
        r += 3
        _header(ws, r, ["检查项", "判定", "问题数", "说明"])
        r += 1
        for chk in summary.get("checks", []):
            ws.cell(row=r, column=1, value=chk["key"]).border = _BORDER
            verdict = "通过" if chk["passed"] else ("提示" if chk["severity"] == "info" else "失败")
            ws.cell(row=r, column=2, value=verdict).border = _BORDER
            ws.cell(row=r, column=3, value=chk["issue_count"]).border = _BORDER
            ws.cell(row=r, column=4, value=chk["title"]).border = _BORDER
            r += 1
    for i, w in enumerate([22, 12, 20, 20, 18, 18], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws2 = wb.create_sheet("明细")
    titles = [
        "行号", "合同编号", "合同类型", "合同状态", "签约主体", "签订日期", "起租日", "止租日",
        "合同金额(元)", "押金(元)", "金额(分)", "押金(分)", "续签原合同", "对账备注",
    ]
    _header(ws2, 1, titles)
    issues_by_row = {}
    if report is not None:
        for chk in report.get("checks", []):
            for iss in chk.get("issues", []):
                if iss.get("row_no"):
                    issues_by_row.setdefault(iss["row_no"], []).append(chk["key"])
        for chk in summary.get("checks", []):
            for iss in ((chk.get("detail") or {}).get("contracts", []) if chk["key"] == "expiring_soon" else []):
                if iss.get("row_no"):
                    issues_by_row.setdefault(iss["row_no"], []).append("expiring_soon")
    for idx, c0 in enumerate(sorted(contracts, key=lambda x: x.source_row_no), start=2):
        ws2.cell(row=idx, column=1, value=c0.source_row_no).border = _BORDER
        ws2.cell(row=idx, column=2, value=c0.contract_no).border = _BORDER
        ws2.cell(row=idx, column=3, value=TYPE_LABELS.get(c0.contract_type, c0.contract_type)).border = _BORDER
        ws2.cell(row=idx, column=4, value=STATUS_LABELS.get(c0.status, c0.status)).border = _BORDER
        ws2.cell(row=idx, column=5, value=c0.raw_company_name or "").border = _BORDER
        ws2.cell(row=idx, column=6, value=c0.signed_on.isoformat() if c0.signed_on else "").border = _BORDER
        ws2.cell(row=idx, column=7, value=c0.period_start.isoformat()).border = _BORDER
        ws2.cell(row=idx, column=8, value=c0.period_end.isoformat()).border = _BORDER
        _money_cell(ws2, idx, 9, int(c0.amount_fen))
        _money_cell(ws2, idx, 10, int(c0.deposit_fen))
        cell = ws2.cell(row=idx, column=11, value=int(c0.amount_fen))
        cell.number_format = "#,##0"
        cell.border = _BORDER
        cell = ws2.cell(row=idx, column=12, value=int(c0.deposit_fen))
        cell.number_format = "#,##0"
        cell.border = _BORDER
        ws2.cell(row=idx, column=13, value=c0.previous_contract_no or "").border = _BORDER
        note = "；".join(sorted(set(issues_by_row.get(c0.source_row_no, []))))
        ws2.cell(row=idx, column=14, value=note).border = _BORDER
    for i, w in enumerate([7, 16, 12, 10, 26, 12, 12, 12, 16, 14, 14, 14, 16, 30], start=1):
        ws2.column_dimensions[get_column_letter(i)].width = w
    ws2.freeze_panes = "A2"
    return wb


def write_statement(
    contracts: list[Contract], org_label: str, as_of: str, report: dict | None = None,
) -> bytes:
    wb = build_statement_workbook(contracts, org_label, as_of, report)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def money_text(fen: int) -> str:
    return fen_to_yuan_text(fen)