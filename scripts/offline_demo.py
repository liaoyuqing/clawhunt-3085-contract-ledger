"""命令行：零外部依赖的离线自证（不连数据库、不联网）。

用法（仓库根目录）：
  python -m scripts.offline_demo --source samples/sample_contract_ledger.csv --roster samples/roster.json --as-of 2026-03-15 --out out_offline

输出：out_offline/reconcile_report.json 与 out_offline/contract_statement.xlsx；
stdout 打印七项检查的 PASS/FAIL 与金额合计，退出码 0（计算成功即 0，不因样例本身有失败项而变 3）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.contracts.offline import run_offline  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="samples/sample_contract_ledger.csv")
    ap.add_argument("--roster", default="samples/roster.json")
    ap.add_argument("--as-of", default="2026-03-15")
    ap.add_argument("--out", default="out_offline")
    args = ap.parse_args(argv)
    report = run_offline(
        Path(args.source), Path(args.roster), dt.date.fromisoformat(args.as_of), Path(args.out)
    )
    s = report["summary"]
    print(f"offline status={s['status']} checks={s['check_passed']}/{s['check_total']} out={args.out}")
    for c in s["checks"]:
        flag = "PASS" if c["passed"] else ("INFO" if c["severity"] == "info" else "FAIL")
        print(f"  {c['key']:<18} {flag:<5} issues={c['issue_count']}")
    amt = next(c for c in s["checks"] if c["key"] == "amount_sum")["detail"]
    print(f"amount_sum source_total_fen={amt['source_total_fen']} delta_fen={amt['delta_fen']}")
    print(f"check_keys={[c['key'] for c in s['checks']]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
