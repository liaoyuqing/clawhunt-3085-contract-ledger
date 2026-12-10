"""对账单 xlsx：AC3 元值 == 整数分精确换算；明细页一合同一行；全程不经浮点。"""

import datetime as dt
import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from app.contracts.mapper import ContractLedgerMapper
from app.contracts.models import Contract
from app.contracts.money import fen_to_decimal, fen_to_yuan_text
from app.contracts.statement import subtotal_by_type, write_statement

pytestmark = pytest.mark.use_db
AS_OF = dt.date(2026, 3, 15)
CSV = (
    "合同编号,合同类型,合同状态,合同金额,押金,起租日,止租日,签约主体,统一社会信用代码\n"
    "HT-1,租赁,履行中,24000.00,6000.00,2024-01-01,2026-12-31,青禾云创科技有限公司,91310000TEST0001XA\n"
    "HT-2,服务,履行中,\"8,800.00\",0,2024-02-01,2026-06-13,远帆数据服务有限公司,91310000TEST0003XC\n"
    "HT-3,会员,履行中,3600.05,360.05,2024-05-01,2027-04-30,雾松商务咨询有限公司,91310000TEST0006XF\n"
    "HT-4,会员,履行中,0.01,0.02,2024-05-01,2027-04-30,木棉空间设计工作室,91310000TEST0002XB\n"
    "HT-5,场地,已终止,1000.00,100.00,2024-08-01,2025-07-31,青禾云创科技有限公司,91310000TEST0001XA\n"
)


def _load(session, org_id, roster=None):
    mapper = ContractLedgerMapper()
    batch = mapper.import_source_file(session, org_id, "s.csv", CSV)
    result = mapper.reconcile(session, org_id, batch.id, source_data=CSV, as_of=AS_OF)
    session.commit()
    rows = session.query(Contract).filter_by(org_id=org_id).all()
    data = write_statement(rows, "虚构机构示例", "2026-03-15", result.to_json())
    return rows, result, load_workbook(io.BytesIO(data))


def test_summary_sheet_yuan_equals_fen(session, org_id, roster):
    rows, result, wb = _load(session, org_id)
    ws = wb["汇总"]
    assert ws["A1"].value == "虚构机构示例 合同台账对账单"
    # 表头行 4，数据 5..8 四种类型 + 第 9 行合计
    header = [c.value for c in ws[4]]
    assert header[:4] == ["合同类型", "合同份数", "合同金额小计(元)", "押金小计(元)"]
    for r in range(5, 10):
        amount_yuan, deposit_yuan = ws.cell(r, 3).value, ws.cell(r, 4).value
        amount_fen, deposit_fen = ws.cell(r, 5).value, ws.cell(r, 6).value
        # 核心判据：元值 == 整数分 / 100（Decimal 精确比较），且两位小数格式
        assert Decimal(amount_yuan) == fen_to_decimal(amount_fen)
        assert Decimal(deposit_yuan) == fen_to_decimal(deposit_fen)
        assert isinstance(amount_yuan, str) and amount_yuan.count(".") == 1 and len(amount_yuan.split(".")[1]) == 2
        assert ws.cell(r, 3).number_format == "#,##0.00"
    # 合计行逐列对上，且与源文件清洗合计一致（AC1 差额 0 的同源数据）
    total = ws.cell(9, 5).value
    assert total == result.check("amount_sum").detail["source_total_fen"]
    assert Decimal(ws.cell(9, 4).value) * 100 == result.check("deposit_sum").detail["source_total_fen"]
    assert ws.cell(9, 6).value == result.check("deposit_sum").detail["source_total_fen"]
    assert ws.cell(9, 2).value == 5


def test_rare_cents_do_not_drift(session, org_id, roster):
    # 0.01 元与 x.05 元这类「分位上带 1/5」的金额最容易在浮点里丢分
    rows, _r, wb = _load(session, org_id)
    ws = wb["明细"]
    # 明细页分列在前：第 9 列=金额(分)、第 10 列=金额(元)；第 11/12 列是押金(分/元)
    cells = {ws.cell(r, 2).value: (ws.cell(r, 10).value, ws.cell(r, 9).value) for r in range(2, ws.max_row + 1)}
    assert cells["HT-4"] == ("0.01", 1)          # 若元值走 float，0.01 会变成 0.010000000000000002
    assert cells["HT-3"] == ("3600.05", 360005)
    assert cells["HT-2"] == ("8800.00", 880000)
    assert all(Decimal(v[0]) * 100 == v[1] for v in cells.values())


def test_detail_sheet_one_row_per_contract(session, org_id, roster):
    rows, _r, wb = _load(session, org_id)
    ws = wb["明细"]
    assert ws.max_row - 1 == len(rows) == 5
    nos = [ws.cell(r, 2).value for r in range(2, ws.max_row + 1)]
    assert nos == ["HT-1", "HT-2", "HT-3", "HT-4", "HT-5"]
    assert [ws.cell(r, 1).value for r in range(2, 7)] == [2, 3, 4, 5, 6]
    assert ws.cell(2, 3).value == "租赁合同" and ws.cell(2, 4).value == "履行中"


def test_summary_has_reconcile_conclusion(session, org_id):
    """本用例自带名册：conftest 的 roster 夹具会 commit，把本用例同一 session 里的台账行冲掉。"""
    from app.contracts.models import ContractCompany
    for n, c in [("青禾云创科技有限公司", "91310000TEST0001XA"), ("木棉空间设计工作室", "91310000TEST0002XB"),
                 ("远帆数据服务有限公司", "91310000TEST0003XC"), ("雾松商务咨询有限公司", "91310000TEST0006XF")]:
        session.add(ContractCompany(org_id=org_id, name=n, credit_code=c, status="active"))
    session.commit()
    _rows, result, wb = _load(session, org_id)
    ws = wb["汇总"]
    values = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    conclusion = next(v for v in values if v.startswith("状态 "))
    assert conclusion == "状态 passed，七项检查 7/7 通过", conclusion
    # 表头行里出现七个检查项 key，各带判定结果（人看的 xlsx 也要能看出是七项）
    keys = [v for v in values if v in result.summary["blocking_failed"] or v in (
        "contract_count", "amount_sum", "deposit_sum", "unmatched_company",
        "renewal_chain", "cross_check", "expiring_soon")]
    assert set(keys) == {c["key"] for c in result.summary["checks"]}


def test_detail_fen_columns_are_int_and_sum_matches_summary(session, org_id, roster):
    """分列是数值单元格，可直接 SUM；元列只是 divmod 出来的展示文本。"""
    rows, result, wb = _load(session, org_id)
    ws = wb["明细"]
    amounts = [ws.cell(r, 9).value for r in range(2, ws.max_row + 1)]
    deposits = [ws.cell(r, 11).value for r in range(2, ws.max_row + 1)]
    assert all(isinstance(v, int) for v in amounts + deposits)
    assert all(ws.cell(r, 9).number_format == "#,##0" for r in range(2, ws.max_row + 1))
    assert sum(amounts) == result.check("amount_sum").detail["source_total_fen"]
    assert sum(deposits) == result.check("deposit_sum").detail["source_total_fen"]
    summary = wb["汇总"]
    assert summary.cell(9, 5).value == sum(amounts)
    assert summary.cell(9, 6).value == sum(deposits)
    # 元列：逐行 Decimal(文本) * 100 == 分整数，且是两位小数字符串
    for r, amt in zip(range(2, ws.max_row + 1), amounts):
        text = ws.cell(r, 10).value
        assert isinstance(text, str) and text.count('.') == 1 and len(text.split('.')[1]) == 2
        assert Decimal(text) * 100 == amt


def test_subtotal_is_pure_int_math(session, org_id, roster):
    rows, _r, _wb = _load(session, org_id)
    subs = subtotal_by_type(rows)
    assert [s.contract_type for s in subs] == ["lease", "membership", "service", "venue"]
    assert [s.count for s in subs] == [1, 2, 1, 1]
    assert all(isinstance(s.amount_fen, int) and isinstance(s.deposit_fen, int) for s in subs)
    assert sum(s.amount_fen for s in subs) == sum(c.amount_fen for c in rows)
    assert fen_to_yuan_text(sum(s.amount_fen for s in subs)) == "37,400.06"