# 对账报告摘要（摘要来源：reconcile_report.json，原始全文见同目录）

status=failed check_passed=4/7 blocking_failed=['unmatched_company', 'renewal_chain', 'cross_check']
- contract_count     severity=error passed=True issues=0
- amount_sum         severity=error passed=True issues=0
- deposit_sum        severity=error passed=True issues=0
- unmatched_company  severity=error passed=False issues=4
    {"row_no": 9, "contract_no": "HT-2024-008", "kind": "unmatched_company", "raw_company_name": "未登记服务有限公司（虚构）", "raw_credit_code": "91310000TEST0009XZ", "reason": "name_and_code_disagree"}
    {"row_no": 13, "contract_no": "HT-2026-900", "kind": "unmatched_company", "raw_company_name": "虚环甲商业服务有限公司", "raw_credit_code": "91310000TEST0091X1", "reason": "name_and_code_disagree"}
    {"row_no": 14, "contract_no": "HT-2026-901", "kind": "unmatched_company", "raw_company_name": "虚环甲商业服务有限公司", "raw_credit_code": "91310000TEST0091X1", "reason": "name_and_code_disagree"}
    {"row_no": 15, "contract_no": "HT-2026-902", "kind": "unmatched_company", "raw_company_name": "虚环乙技术服务有限公司", "raw_credit_code": "91310000TEST0092X2", "reason": "name_and_code_disagree"}
- renewal_chain      severity=error passed=False issues=3
    {"row_no": 15, "contract_no": "HT-2026-902", "kind": "dangling", "previous_contract_no": "HT-2026-777"}
    {"row_no": 13, "contract_no": "HT-2026-900", "kind": "cycle", "chain": ["HT-2026-900", "HT-2026-901"]}
    {"row_no": 14, "contract_no": "HT-2026-901", "kind": "cycle", "chain": ["HT-2026-900", "HT-2026-901"]}
- cross_check        severity=error passed=False issues=2
    {"row_no": null, "contract_no": null, "kind": "active_member_without_contract", "company_id": "b01312cd-a180-4011-9372-daa1fd376f0c", "name": "雾松商务咨询有限公司", "credit_code": "91310000TEST0006XF"}
    {"row_no": 9, "contract_no": "HT-2024-008", "kind": "contract_company_not_in_roster", "raw_company_name": "未登记服务有限公司（虚构）", "raw_credit_code": "91310000TEST0009XZ"}
- expiring_soon      severity=info  passed=True issues=0
check_keys=['contract_count', 'amount_sum', 'deposit_sum', 'unmatched_company', 'renewal_chain', 'cross_check', 'expiring_soon']  (= 7 项)
expiring_soon.detail={"as_of": "2026-03-15", "horizon": "2026-06-13", "days": 90, "count": 1, "contracts": [{"row_no": 17, "contract_no": "HT-2025-003", "contract_type": "lease", "company_name": "青禾云创科技有限公司", "period_end": "2026-05-31", "days_left": 77, "amount_fen": 2400000}]}

## detail
### contract_count
{"source_total": 20, "ledger_total": 20, "by_status": [{"status": "active", "source": 10, "ledger": 10, "delta": 0, "ok": true}, {"status": "draft", "source": 3, "ledger": 3, "delta": 0, "ok": true}, {"status": "expired", "source": 4, "ledger": 4, "delta": 0, "ok": true}, {"status": "terminated", "source": 3, "ledger": 3, "delta": 0, "ok": true}]}
### amount_sum
{"source_total_fen": 25860050, "ledger_total_fen": 25860050, "delta_fen": 0, "row_mismatch": 0, "by_contract_type": [{"contract_type": "lease", "source_fen": 20000000, "ledger_fen": 20000000, "delta_fen": 0, "ok": true}, {"contract_type": "membership", "source_fen": 3340000, "ledger_fen": 3340000, "delta_fen": 0, "ok": true}, {"contract_type": "service", "source_fen": 600050, "ledger_fen": 600050, "delta_fen": 0, "ok": true}, {"contract_type": "venue", "source_fen": 1920000, "ledger_fen": 1920000, "delta_fen": 0, "ok": true}], "unparsed_rows": []}
### deposit_sum
{"source_total_fen": 4570000, "ledger_total_fen": 4570000, "delta_fen": 0, "row_mismatch": 0, "by_contract_type": [{"contract_type": "lease", "source_fen": 4020000, "ledger_fen": 4020000, "delta_fen": 0, "ok": true}, {"contract_type": "membership", "source_fen": 350000, "ledger_fen": 350000, "delta_fen": 0, "ok": true}, {"contract_type": "service", "source_fen": 0, "ledger_fen": 0, "delta_fen": 0, "ok": true}, {"contract_type": "venue", "source_fen": 200000, "ledger_fen": 200000, "delta_fen": 0, "ok": true}], "unparsed_rows": []}
### unmatched_company
{"matched": 16, "unmatched": 4, "roster_size": 6}
### renewal_chain
{"broken_links": 1, "cycles": 1, "cycle_contract_nos": [["HT-2026-900", "HT-2026-901"]]}
### cross_check
{"active_members": 5, "active_members_without_contract": [{"company_id": "b01312cd-a180-4011-9372-daa1fd376f0c", "name": "雾松商务咨询有限公司", "credit_code": "91310000TEST0006XF"}], "contracts_not_in_roster": [{"row_no": 9, "contract_no": "HT-2024-008", "raw_company_name": "未登记服务有限公司（虚构）", "raw_credit_code": "91310000TEST0009XZ", "ledger_company_id": "None"}]}
### expiring_soon
{"as_of": "2026-03-15", "horizon": "2026-06-13", "days": 90, "count": 1, "contracts": [{"row_no": 17, "contract_no": "HT-2025-003", "contract_type": "lease", "company_name": "青禾云创科技有限公司", "period_end": "2026-05-31", "days_left": 77, "amount_fen": 2400000}]}