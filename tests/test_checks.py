"""七项检查的纯函数测试：每个检查项既有绿路径，也有故意改坏的反例。"""

import datetime as dt
import json
import uuid
from pathlib import Path

from app.contracts.checks import (
    CHECK_ORDER,
    check_amount_sum,
    check_cross_check,
    check_expiring_soon,
    check_renewal_chain,
    check_row_count,
    check_unmatched_company,
    run_all_checks,
    summarize,
)
from app.contracts.companies import RosterEntry
from app.contracts.mapper import ContractLedgerMapper

AS_OF = dt.date(2026, 3, 15)
C1 = uuid.UUID("11111111-1111-4111-8111-000000000001")
C2 = uuid.UUID("11111111-1111-4111-8111-000000000002")
UNKNOWN = uuid.UUID("11111111-1111-4111-8111-0000000000ff")

ROSTER = [
    RosterEntry(C1, "青禾云创科技有限公司", "91310000TEST0001XA", "active"),
    RosterEntry(C2, "木棉空间设计工作室", "91310000TEST0002XB", "active"),
]


def src(row_no, no, status="active", amount=100000, deposit=0, ctype="lease",
        end="2026-12-31", prev=None, name="青禾云创科技有限公司", code="91310000TEST0001XA"):
    """一条源行。amount/deposit 为 None 表示清洗失败。"""
    return {
        "row_no": row_no, "contract_no": no, "status": status, "contract_type": ctype,
        "amount_fen": amount, "deposit_fen": deposit,
        "period_end": dt.date.fromisoformat(end), "previous_contract_no": prev,
        "company_name": name, "credit_code": code,
        "raw": {"合同金额": "x", "押金": ""},
    }


def led(row_no, amount=100000, deposit=0, status="active", ctype="lease", company=C1):
    return {
        "source_row_no": row_no, "contract_no": f"HT-{row_no}", "status": status,
        "contract_type": ctype, "amount_fen": amount, "deposit_fen": deposit,
        "period_end": None, "company_id": company,
    }


def test_check_order_is_fixed_and_seven():
    assert CHECK_ORDER == (
        "contract_count", "amount_sum", "deposit_sum", "unmatched_company",
        "renewal_chain", "cross_check", "expiring_soon",
    )
    checks = run_all_checks([], [], [], AS_OF)
    assert [c.key for c in checks] == list(CHECK_ORDER)
    assert len(checks) == 7


def test_row_count_green_then_one_missing_row():
    s = [src(2, "HT-A"), src(3, "HT-B")]
    l = [led(2), led(3)]
    assert check_row_count(s, l).passed
    # 反例：台账少一行 -> 总数与按状态分组同时报差异
    r = check_row_count(s, [led(2)])
    assert not r.passed
    assert r.detail["source_total"] == 2 and r.detail["ledger_total"] == 1
    assert r.detail["by_status"][0]["delta"] == -1


def test_row_count_by_status_split():
    s = [src(2, "HT-A", status="active"), src(3, "HT-B", status="expired")]
    l = [led(2, status="active"), led(3, status="active")]
    r = check_row_count(s, l)
    assert not r.passed and r.detail["source_total"] == r.detail["ledger_total"] == 2
    bad = {x["status"]: x for x in r.detail["by_status"]}
    assert bad["expired"]["source"] == 1 and bad["expired"]["ledger"] == 0
    assert bad["active"]["ledger"] == 2


def test_amount_sum_green_and_by_type_subtotal():
    s = [src(2, "HT-A", amount=100000), src(3, "HT-B", amount=2500, ctype="service")]
    l = [led(2, 100000), led(3, 2500, ctype="service")]
    r = check_amount_sum("amount_sum", "t", s, l, "amount_fen")
    assert r.passed and r.detail["delta_fen"] == 0
    assert r.detail["source_total_fen"] == 102500


def test_amount_sum_exactly_100_fen_tamper():
    s = [src(2, "HT-A", amount=880000)]
    l = [led(2, 880100)]  # 人为把 1 行金额改大 100 分
    r = check_amount_sum("amount_sum", "t", s, l, "amount_fen")
    assert not r.passed
    assert r.detail["delta_fen"] == 100
    assert r.issues[0]["kind"] == "row_delta" and r.issues[0]["delta_fen"] == 100


def test_amount_sum_99_fen_and_101_fen_are_also_caught():
    s = [src(2, "HT-A", amount=880000)]
    for delta in (1, 99, 101, -100):
        r = check_amount_sum("amount_sum", "t", s, [led(2, 880000 + delta)], "amount_fen")
        assert not r.passed and r.detail["delta_fen"] == delta


def test_amount_sum_offsetting_tamper_caught_by_type_subtotal():
    # 两行一加一减，总额不变，但按类型小计不平 -> 必须判失败
    s = [src(2, "HT-A", amount=100000, ctype="lease"), src(3, "HT-B", amount=100000, ctype="service")]
    l = [led(2, 100100, ctype="lease"), led(3, 99900, ctype="service")]
    r = check_amount_sum("amount_sum", "t", s, l, "amount_fen")
    assert not r.passed and r.detail["delta_fen"] == 0
    assert {x["contract_type"] for x in r.issues if x["kind"] == "type_delta"} == {"lease", "service"}


def test_amount_sum_offsetting_same_type_caught_by_row_delta():
    """两行 +100/-100 落在同一类型：总额与类型小计都平，逐行对位必须判失败。"""
    s = [src(2, "HT-A", amount=100000), src(3, "HT-B", amount=100000)]
    l = [led(2, amount=100100), led(3, amount=99900)]
    r = check_amount_sum("amount_sum", "x", s, l, "amount_fen")
    assert r.detail["source_total_fen"] == r.detail["ledger_total_fen"] == 200000
    assert r.detail["delta_fen"] == 0
    assert all(t["ok"] for t in r.detail["by_contract_type"])
    assert r.detail["row_mismatch"] == 2
    assert not r.passed
    assert [i["kind"] for i in r.issues].count("row_delta") == 2

def test_unparsed_source_amount_fails_even_when_sums_match():
    # 源金额清洗失败被当 0、台账也存 0：总额恰好相等，也必须判失败并点名行号
    s = [src(2, "HT-A", amount=None)]
    l = [led(2, 0)]
    r = check_amount_sum("amount_sum", "t", s, l, "amount_fen")
    assert not r.passed
    assert r.detail["unparsed_rows"] == [2]
    assert r.issues[0]["kind"] == "unparsed_amount"


def test_deposit_sum_blank_is_zero_not_an_error():
    s = [src(2, "HT-A", deposit=0), src(3, "HT-B", deposit=350000)]
    l = [led(2, deposit=0), led(3, deposit=350000)]
    r = check_amount_sum("deposit_sum", "t", s, l, "deposit_fen")
    assert r.passed and r.detail["source_total_fen"] == 350000


def test_unmatched_company_reports_row_and_raw_values():
    s = [src(2, "HT-A"), src(9, "HT-B", name="未登记服务有限公司（虚构）", code="91310000TEST0009XZ")]
    l = [led(2), led(9, company=None)]
    r = check_unmatched_company(s, l, ROSTER)
    assert not r.passed and len(r.issues) == 1
    iss = r.issues[0]
    assert (iss["row_no"], iss["raw_company_name"], iss["raw_credit_code"]) == (9, "未登记服务有限公司（虚构）", "91310000TEST0009XZ")


def test_company_matches_by_code_when_name_has_noise():
    # 名称带全角空格与尾随空格、代码为全角 -> 仍按代码命中，不报未匹配
    s = [src(2, "HT-A", name=" 青禾云创科技有限公司　", code="９１３１００００TEST0001XA")]
    r = check_unmatched_company(s, [led(2)], ROSTER)
    assert r.passed, r.issues


def test_company_name_and_code_disagree_is_not_guessed():
    # 名称命中 C1、代码指向 C2：企业身份自相矛盾，不能猜
    s = [src(2, "HT-A", name="青禾云创科技有限公司", code="91310000TEST0002XB")]
    r = check_unmatched_company(s, [led(2, company=None)], ROSTER)
    assert not r.passed and r.issues[0]["reason"] == "name_and_code_disagree"


def test_company_link_mismatch_when_ledger_points_elsewhere():
    s = [src(2, "HT-A")]
    r = check_unmatched_company(s, [led(2, company=C2)], ROSTER)
    assert not r.passed and r.issues[0]["kind"] == "company_link_mismatch"


def test_renewal_chain_green():
    s = [src(2, "HT-1"), src(3, "HT-2", prev="HT-1"), src(4, "HT-3", prev="HT-2")]
    r = check_renewal_chain(s)
    assert r.passed and r.detail == {"broken_links": 0, "cycles": 0, "cycle_contract_nos": []}


def test_renewal_chain_dangling():
    s = [src(2, "HT-1"), src(3, "HT-2", prev="HT-999")]
    r = check_renewal_chain(s)
    assert not r.passed and r.issues[0]["kind"] == "dangling"
    assert r.issues[0]["previous_contract_no"] == "HT-999"


def test_renewal_chain_self_link():
    r = check_renewal_chain([src(2, "HT-1", prev="HT-1")])
    assert not r.passed and r.issues[0]["kind"] == "self_link"


def test_renewal_chain_two_node_cycle():
    s = [src(2, "HT-1", prev="HT-2"), src(3, "HT-2", prev="HT-1")]
    r = check_renewal_chain(s)
    assert not r.passed and r.detail["cycles"] == 1
    assert r.detail["cycle_contract_nos"] == [["HT-1", "HT-2"]]


def test_renewal_chain_three_node_cycle():
    s = [src(2, "HT-1", prev="HT-3"), src(3, "HT-2", prev="HT-1"), src(4, "HT-3", prev="HT-2")]
    r = check_renewal_chain(s)
    assert not r.passed and r.detail["cycle_contract_nos"] == [["HT-1", "HT-2", "HT-3"]]


def test_cross_check_green():
    s = [src(2, "HT-A"), src(3, "HT-B", name="木棉空间设计工作室", code="91310000TEST0002XB")]
    r = check_cross_check(s, [led(2), led(3, company=C2)], ROSTER)
    assert r.passed, r.issues


def test_cross_check_member_without_active_contract():
    # 木棉只有已到期合同 -> 计入「有效会员无履行中合同」
    s = [src(2, "HT-A"), src(3, "HT-B", status="expired", name="木棉空间设计工作室", code="91310000TEST0002XB")]
    r = check_cross_check(s, [led(2), led(3, status="expired", company=C2)], ROSTER)
    assert not r.passed
    assert [x["name"] for x in r.detail["active_members_without_contract"]] == ["木棉空间设计工作室"]


def test_cross_check_contract_company_not_in_roster():
    s = [src(2, "HT-A"), src(9, "HT-B", name="虚环乙技术服务有限公司", code="91310000TEST0092X2")]
    r = check_cross_check(s, [led(2), led(9, company=None)], ROSTER)
    assert not r.passed
    assert r.detail["contracts_not_in_roster"][0]["contract_no"] == "HT-B"
    assert r.detail["contracts_not_in_roster"][0]["row_no"] == 9


def test_cross_check_sample_preseeded_both_lists():
    """AC2 的判据是样例本身：两类清单在 samples/ 里各至少预埋 1 条，不能只靠反例造。"""
    root = Path(__file__).resolve().parents[1]
    rows = ContractLedgerMapper().parse_source((root / "samples" / "sample_contract_ledger.csv").read_bytes())
    roster = [
        RosterEntry(uuid.uuid4(), name, code, status)
        for name, code, status in json.loads((root / "samples" / "roster.json").read_text(encoding="utf-8"))
    ]
    r = check_cross_check(rows, [], roster)
    assert not r.passed
    # 清单 1：有效会员没有任何履行中合同（雾松只有名册、没有合同）
    assert [x["name"] for x in r.detail["active_members_without_contract"]] == ["雾松商务咨询有限公司"]
    # 清单 2：合同状态为履行中，但签约主体不在会员名册（HT-2024-008）
    assert [x["contract_no"] for x in r.detail["contracts_not_in_roster"]] == ["HT-2024-008"]
    assert r.detail["contracts_not_in_roster"][0]["raw_company_name"] == "未登记服务有限公司（虚构）"
    kinds = {i["kind"] for i in r.issues}
    assert kinds == {"active_member_without_contract", "contract_company_not_in_roster"}


def test_expiring_soon_boundaries():
    # 窗口 = as_of .. as_of+90；左闭右闭，过期一天与超出一天都不算
    s = [
        src(2, "HT-IN-90", end="2026-06-13"),
        src(3, "HT-IN-1", end="2026-03-16"),
        src(4, "HT-OVER", end="2026-06-14"),
        src(5, "HT-PAST", end="2026-03-14"),
        src(6, "HT-EXPIRED-STATUS", status="expired", end="2026-04-01"),
    ]
    r = check_expiring_soon(s, AS_OF, 90)
    assert r.passed and r.severity == "info"
    assert [x["contract_no"] for x in r.detail["contracts"]] == ["HT-IN-1", "HT-IN-90"]
    assert r.detail["contracts"][0]["days_left"] == 1
    assert r.detail["horizon"] == "2026-06-13"


def test_expiring_soon_never_fails_the_run():
    # 名册只留 C1，避免交叉核对把 C2「有会员无合同」算进来干扰本用例
    s = [src(2, "HT-IN", end="2026-04-01")]
    checks = run_all_checks(s, [led(2)], ROSTER[:1], AS_OF)
    ssum = summarize(checks)
    assert ssum["status"] == "passed"
    assert ssum["checks"][-1]["detail"]["count"] == 1


def test_summary_counts_and_failure_propagation():
    s = [src(2, "HT-A"), src(3, "HT-B", name="木棉空间设计工作室", code="91310000TEST0002XB")]
    l = [led(2, 100100), led(3, company=C2)]
    ssum = summarize(run_all_checks(s, l, ROSTER, AS_OF))
    assert ssum["status"] == "failed"
    assert ssum["check_total"] == 7 and ssum["check_passed"] == 6
    assert ssum["blocking_failed"] == ["amount_sum"]