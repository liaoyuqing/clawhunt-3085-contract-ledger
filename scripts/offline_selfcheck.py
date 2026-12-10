#!/usr/bin/env python3
"""单文件离线自证：样例台账与名册内嵌在本文件，不读 samples/、不连库、不联网。

用法：python scripts/offline_selfcheck.py --out out_offline
只依赖标准库 + openpyxl；七项检查与 xlsx 复用 app/contracts 的生产纯函数。
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.contracts.offline import roster_from_pairs, run_offline_data  # noqa: E402

# 内嵌样例台账：与 samples/sample_contract_ledger.csv 逐字一致（测试会断言，防止漂移）
SAMPLE_CSV = """合同编号,合同类型,合同状态,合同金额,押金,签订日期,起租日,止租日,签约主体,统一社会信用代码,续签原合同
HT-2024-001,租赁,履行中,"12,000.00",3000.00,2024-01-02,2024-01-01,2024-12-31,青禾云创科技有限公司,91310000TEST0001XA,
HT-2024-002,会员,履行中,"¥8,800.00","1,000.00",2024-01-03,2024-01-01,2024-12-31,木棉空间设计工作室,91310000TEST0002XB,
HT-2024-003,服务,履行中,"5,000.50",,2024-02-01,2024-02-01,2027-01-31,远帆数据服务有限公司,91310000TEST0003XC,
HT-2024-004,租赁,已到期,"36,000",6000,2024-01-01,2024-01-01,2024-12-31,拾光文化传媒有限公司,91310000TEST0004XD,
HT-2024-005,场地,履行中,"1,200.00",,2024-03-01,2024-03-01,2025-02-28,青禾云创科技有限公司,91310000TEST0001XA,
HT-2024-006,会员,已到期,2400.00,200.00,2023-12-20,2024-01-01,2024-12-31,常青藤管理咨询有限公司,91310000TEST0005XE,
HT-2024-007,租赁,已到期,"30,000.00",5000.00,2023-12-11,2024-01-01,2024-12-31,拾光文化传媒有限公司,91310000TEST0004XD,
HT-2024-008,租赁,履行中,"48,000.00",8000.00,2024-04-01,2024-04-01,2025-03-31,未登记服务有限公司（虚构）,91310000TEST0009XZ,
HT-2025-001,租赁,履行中,"13,200.00",3300.00,2024-12-20,2025-01-01,2025-12-31,青禾云创科技有限公司,91310000TEST0001XA,HT-2024-001
HT-2025-002,租赁,履行中,"19,200.00",5000.00,2025-01-05,2025-01-01,2025-12-31,拾光文化传媒有限公司,91310000TEST0004XD,HT-2024-007
HT-2025-001A,租赁,履行中,"3,600.00",900.00,2025-07-01,2025-07-01,2026-06-30,青禾云创科技有限公司,91310000TEST0001XA,HT-2025-001
HT-2026-900,租赁,草稿,"2,000.00",500.00,2026-03-01,2026-03-01,2027-02-28,虚环甲商业服务有限公司,91310000TEST0091X1,HT-2026-901
HT-2026-901,租赁,草稿,"2,000.00",500.00,2026-03-01,2026-03-01,2027-02-28,虚环甲商业服务有限公司,91310000TEST0091X1,HT-2026-900
HT-2026-902,服务,草稿,"1,000.00",,2026-03-02,2026-03-02,2026-12-01,虚环乙技术服务有限公司,91310000TEST0092X2,HT-2026-777
HT-2026-001,会员,履行中,"15,000.00",1500.00,2026-01-02,2026-01-01,2026-12-31,常青藤管理咨询有限公司,91310000TEST0005XE,HT-2024-006
HT-2025-003,租赁,履行中,"24,000.00",6000.00,2024-06-01,2024-06-01,2026-05-31,青禾云创科技有限公司,91310000TEST0001XA,
HT-2024-009,租赁,已终止,"10,000.00",2000.00,2024-05-01,2024-05-01,2025-04-30,木棉空间设计工作室,91310000TEST0002XB,
HT-2025-004,会员,已到期,"7,200.00",800.00,2024-07-01,2024-07-01,2026-08-15,远帆数据服务有限公司,91310000TEST0003XC,
HT-2025-005,场地,已终止,"9,000.00",1000.00,2024-08-01,2024-08-01,2025-07-31,青禾云创科技有限公司,91310000TEST0001XA,
HT-2025-005,场地,已终止,"9,000.00",1000.00,2024-08-01,2024-08-01,2025-07-31,青禾云创科技有限公司,91310000TEST0001XA,
"""

# 内嵌名册：与 samples/roster.json 一致
ROSTER = [
    ("青禾云创科技有限公司", "91310000TEST0001XA", "active"),
    ("木棉空间设计工作室", "91310000TEST0002XB", "active"),
    ("远帆数据服务有限公司", "91310000TEST0003XC", "active"),
    ("拾光文化传媒有限公司", "91310000TEST0004XD", "inactive"),
    ("常青藤管理咨询有限公司", "91310000TEST0005XE", "active"),
    ("雾松商务咨询有限公司", "91310000TEST0006XF", "active"),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default="2026-03-15")
    ap.add_argument("--out", default="out_offline")
    args = ap.parse_args(argv)
    report = run_offline_data(
        SAMPLE_CSV, roster_from_pairs(ROSTER), dt.date.fromisoformat(args.as_of), Path(args.out)
    )
    s = report["summary"]
    print(f"offline_selfcheck status={s['status']} checks={s['check_passed']}/{s['check_total']} out={args.out}")
    for c in s["checks"]:
        flag = "PASS" if c["passed"] else ("INFO" if c["severity"] == "info" else "FAIL")
        print(f"  {c['key']:<18} {flag:<5} issues={c['issue_count']}")
    amt = next(c for c in s["checks"] if c["key"] == "amount_sum")["detail"]
    cc = next(c for c in s["checks"] if c["key"] == "cross_check")["detail"]
    print(f"amount_sum source_total_fen={amt['source_total_fen']} delta_fen={amt['delta_fen']}")
    print(
        "cross_check active_members_without_contract="
        f"{len(cc['active_members_without_contract'])} contracts_not_in_roster={len(cc['contracts_not_in_roster'])}"
    )
    print(f"check_keys={[c['key'] for c in s['checks']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
