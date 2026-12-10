"""命令行：导入样例台账 -> 跑七项对账 -> 落 JSON 报告与对账单 xlsx。

用法（在仓库根目录）：
  python -m scripts.run_reconcile --source samples/sample_contract_ledger.csv --as-of 2026-03-15 --out out

DATABASE_URL / DB_SCHEMA / DUE_SOON_DAYS 从环境变量读；--as-of 固定对账基准日以复现到期提示。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.contracts.models import ContractCompany  # noqa: E402
from app.db.engine import ensure_schema, get_engine  # noqa: E402
from app.db.schema import Settings  # noqa: E402
from app.db.version import upgrade_head  # noqa: E402
from app.services.ledger import run_reconcile, statement_bytes  # noqa: E402

ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="samples/sample_contract_ledger.csv")
    ap.add_argument("--as-of", default="2026-03-15")
    ap.add_argument("--out", default="out")
    ap.add_argument("--roster", default="samples/roster.json")
    ap.add_argument("--due-soon-days", type=int, default=int(os.environ.get("DUE_SOON_DAYS", "90")))
    args = ap.parse_args(argv)
    s = Settings()
    engine = get_engine(s)
    ensure_schema(engine, s.resolved_schema())
    upgrade_head(engine)
    data = Path(args.source).read_bytes()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with Session(engine) as session:
        # 幂等：同一 schema 反复跑只保留本次批次，先清本机构旧数据（按 org 精确删，不碰别人）
        for tbl in ("contract__reconcile_issue", "contract__drift_injection", "contract__contract", "contract__import_batch"):
            session.execute(text(f'DELETE FROM {tbl} WHERE org_id = :o'), {"o": ORG})
        session.execute(text("DELETE FROM contract__company WHERE org_id = :o"), {"o": ORG})
        session.add_all([
            ContractCompany(org_id=ORG, name=n, credit_code=c, status=st)
            for n, c, st in json.loads((ROOT / args.roster).read_text(encoding="utf-8"))
        ])
        session.flush()
        batch, result = run_reconcile(
            session, ORG, Path(args.source).name, data,
            as_of=dt.date.fromisoformat(args.as_of), due_soon_days=args.due_soon_days,
        )
        report = result.to_json()
        (out / "reconcile_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        xlsx = statement_bytes(session, ORG, Path(args.source).name, result.as_of, report, "虚构机构示例")
        (out / "contract_statement.xlsx").write_bytes(xlsx)
        session.commit()
    print(f"schema={s.resolved_schema()} status={report['status']} "
          f"checks={report['summary']['check_passed']}/{report['summary']['check_total']}")
    for chk in report["summary"]["checks"]:
        flag = "PASS" if chk["passed"] else ("INFO" if chk["severity"] == "info" else "FAIL")
        print(f"  {chk['key']:<18} {flag:<5} issues={chk['issue_count']}")
    return 0 if report["status"] == "passed" else 3


if __name__ == "__main__":
    raise SystemExit(main())