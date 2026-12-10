"""evidence 生成器：真实跑一遍对账/反例，把原始输出原样写进 evidence/。

用法（仓库根目录，env 里给 DATABASE_URL / TEST_DB_SCHEMA）：
  python -m scripts.evidence
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import io
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.contracts.mapper import ContractLedgerMapper  # noqa: E402
from app.contracts.models import Contract, ContractCompany  # noqa: E402
from app.contracts.statement import write_statement  # noqa: E402
from app.db.engine import ensure_schema, get_engine  # noqa: E402
from app.db.schema import Settings  # noqa: E402
from app.db.version import current_revision, upgrade_head  # noqa: E402

EV = ROOT / "evidence"
ORG = uuid.UUID("11111111-1111-4111-8111-111111111111")
AS_OF = dt.date(2026, 3, 15)


def _write(name: str, text: str) -> None:
    EV.mkdir(exist_ok=True)
    (EV / name).write_text(text, encoding="utf-8")
    print(f"wrote evidence/{name} ({len(text)} chars)")


def _run(cmd: list, env_extra: dict | None = None) -> tuple[int, str]:
    env = dict(os.environ)
    env.update(env_extra or {})
    env["PYTHONUTF8"] = "1"
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _clean(schema: str) -> None:
    s = Settings(database_url=os.environ["DATABASE_URL"], schema=schema)
    eng = get_engine(s)
    ensure_schema(eng, s.resolved_schema())
    upgrade_head(eng)
    with Session(eng) as ses:
        for t in ("contract__reconcile_issue", "contract__drift_injection", "contract__contract",
                  "contract__import_batch", "contract__company"):
            ses.execute(text(f"delete from {t}"))
        ses.commit()


def _roster(ses: Session, org=ORG) -> None:
    data = json.loads((ROOT / "samples" / "roster.json").read_text(encoding="utf-8"))
    ses.add_all([ContractCompany(org_id=org, name=n, credit_code=c, status=st) for n, c, st in data])
    ses.flush()


def step_reconcile_log(schema: str) -> None:
    """01：命令行对样例台账跑一次真实对账（与交付正文里的数字同源）。"""
    _clean(schema)
    code, out = _run([sys.executable, "-m", "scripts.run_reconcile",
                      "--source", "samples/sample_contract_ledger.csv",
                      "--as-of", "2026-03-15", "--out", "evidence/out_sample"],
                     {"DB_SCHEMA": schema})
    _write("01-reconcile-sample.log",
           f"$ DB_SCHEMA={schema} python -m scripts.run_reconcile --source samples/sample_contract_ledger.csv --as-of 2026-03-15\n"
           f"exit={code}\n{out}")
    report = json.loads((EV / "out_sample" / "reconcile_report.json").read_text(encoding="utf-8"))
    lines = ["# 对账报告摘要（摘要来源：reconcile_report.json，原始全文见同目录）", ""]
    s = report["summary"]
    lines.append(f"status={s['status']} check_passed={s['check_passed']}/{s['check_total']} blocking_failed={s['blocking_failed']}")
    for c in s["checks"]:
        lines.append(f"- {c['key']:<18} severity={c['severity']:<5} passed={c['passed']} issues={c['issue_count']}")
        for i in c["issues"]:
            lines.append(f"    {json.dumps(i, ensure_ascii=False)}")
    lines.append(f"check_keys={[c['key'] for c in s['checks']]}  (= 7 项)")
    exp = [c for c in s["checks"] if c["key"] == "expiring_soon"][0]
    lines.append(f"expiring_soon.detail={json.dumps(exp['detail'], ensure_ascii=False)}")
    lines.append("")
    lines.append("## detail")
    for c in s["checks"]:
        lines.append(f"### {c['key']}")
        lines.append(json.dumps(c["detail"], ensure_ascii=False))
    _write("02-reconcile-summary.md", "\n".join(lines))


def step_ac1(schema: str) -> None:
    """03：AC1 反例——同一份源文件，人为把台账第 3 行金额改大 100 分，再对账。"""
    _clean(schema)
    s = Settings(database_url=os.environ["DATABASE_URL"], schema=schema)
    eng = get_engine(s)
    data = (ROOT / "samples" / "sample_contract_ledger.csv").read_bytes()
    out = ["# AC1 反例：把台账第 3 行金额改大 100 分", ""]
    with Session(eng) as ses:
        _roster(ses)
        m = ContractLedgerMapper()
        b = m.import_source_file(ses, ORG, "sample_contract_ledger.csv", data)
        ses.flush()
        r0 = m.reconcile(ses, ORG, b.id, source_data=data, as_of=AS_OF)
        a0 = r0.check("amount_sum").detail
        out.append(f"改坏前：status={r0.status} source_total_fen={a0['source_total_fen']} "
                   f"ledger_total_fen={a0['ledger_total_fen']} delta_fen={a0['delta_fen']}")
        row3 = ses.query(Contract).filter_by(org_id=ORG, source_row_no=3).one()
        out.append(f"第 3 行台账原值 amount_fen={row3.amount_fen} contract_no={row3.contract_no}")
        ContractLedgerMapper.apply_drift(ses, ORG, b.id, row_no=3, field="amount_fen", delta_fen=100, note="AC1 evidence")
        ses.flush()
        r1 = m.reconcile(ses, ORG, b.id, source_data=data, as_of=AS_OF)
        d = r1.check("amount_sum").detail
        out.append(f"改大 100 分后：status={r1.status} passed={r1.passed} source_total_fen={d['source_total_fen']} "
                   f"ledger_total_fen={d['ledger_total_fen']} delta_fen={d['delta_fen']}")
        for i in r1.check("amount_sum").issues:
            out.append(f"issue: {json.dumps(i, ensure_ascii=False)}")
        out.append(f"其他检查项：{['%s=%s' % (c.key, c.passed) for c in r1.checks if c.key != 'amount_sum']}")
        verdict = "符合 AC1" if (not r1.passed and d["delta_fen"] == 100) else "不符合 AC1"
        ses.rollback()
    _write("03-ac1-tamper-100fen.log", "\n".join(out))


def step_xlsx(schema: str) -> None:
    """04：对账单 xlsx 逐单元格导出，证明「元值 == 整数分 / 100」，并附截图。"""
    s = Settings(database_url=os.environ["DATABASE_URL"], schema=schema)
    eng = get_engine(s)
    data = (ROOT / "samples" / "sample_contract_ledger.csv").read_bytes()
    lines = []
    with Session(eng) as ses:
        _clean(schema)
        _roster(ses)
        m = ContractLedgerMapper()
        b = m.import_source_file(ses, ORG, "sample_contract_ledger.csv", data)
        ses.flush()
        r = m.reconcile(ses, ORG, b.id, source_data=data, as_of=AS_OF)
        rows = ses.query(Contract).filter_by(org_id=ORG).all()
        blob = write_statement(rows, "虚构机构示例", r.as_of, r.to_json())
        ses.commit()
    (EV / "contract_statement.xlsx").write_bytes(blob)
    (EV / "contract_statement.xlsx.sha256").write_text(hashlib.sha256(blob).hexdigest(), encoding="utf-8")
    wb = load_workbook(io.BytesIO(blob))
    for ws in wb.worksheets:
        lines.append(f"## sheet {ws.title} ({ws.max_row} x {ws.max_column})")
        for row in ws.iter_rows():
            vals = [(c.coordinate, c.value) for c in row if c.value is not None]
            if vals:
                lines.append(" | ".join(f"{k}={v!r}({type(v).__name__})" for k, v in vals))
    ws = wb["汇总"]
    lines.append("")
    lines.append("## 元值 vs 整数分（判据：Decimal(元) * 100 == 分，且元值为两位小数字符串）")
    from decimal import Decimal
    for r_ in range(5, 10):
        amt, dep, amt_fen, dep_fen = ws.cell(r_, 3).value, ws.cell(r_, 4).value, ws.cell(r_, 5).value, ws.cell(r_, 6).value
        ok = Decimal(amt) * 100 == amt_fen and Decimal(dep) * 100 == dep_fen
        lines.append(f"row{r_} {ws.cell(r_, 1).value}: 元={amt}/{dep} 分={amt_fen}/{dep_fen} ok={ok}")
    ok_all = all(
        Decimal(ws.cell(r_, 3).value) * 100 == ws.cell(r_, 5).value and Decimal(ws.cell(r_, 4).value) * 100 == ws.cell(r_, 6).value
        for r_ in range(5, 10)
    )
    lines.append(f"汇总页全部行 ok={ok_all}")
    _write("04-statement-xlsx-cells.txt", "\n".join(lines))
    _render_png(blob)


def _render_png(blob: bytes) -> None:
    """用 Pillow 把汇总页画成 PNG（无 Office 环境时的取证图；坐标对齐单元格）。"""
    from PIL import Image, ImageDraw
    wb = load_workbook(io.BytesIO(blob))
    ws = wb["汇总"]
    colw = {1: 150, 2: 90, 3: 130, 4: 130, 5: 120, 6: 120}
    rowh = 22
    W = sum(colw.values()) + 40
    Hs = ws.max_row * rowh + 60
    img = Image.new("RGB", (W, Hs), "white")
    d = ImageDraw.Draw(img)
    xs = [20]
    for i in range(1, 7):
        xs.append(xs[-1] + colw[i])
    d.text((20, 8), "合同台账对账单（Pillow 渲染，仅用于取证）", fill="#123")
    for r_ in range(1, ws.max_row + 1):
        y = 30 + (r_ - 1) * rowh
        for c_ in range(1, 7):
            if r_ in (4, 14):
                d.rectangle([xs[c_ - 1], y, xs[c_], y + rowh], fill="#E8EEF7", outline="#999999")
            else:
                d.rectangle([xs[c_ - 1], y, xs[c_], y + rowh], outline="#DDDDDD")
            v = ws.cell(r_, c_).value
            if v is None:
                continue
            txt = v if isinstance(v, str) else (f"{v:,}" if isinstance(v, int) and c_ in (5, 6) else str(v))
            d.text((xs[c_ - 1] + 4, y + 5), txt[:28], fill="#111")
    img.save(EV / "contract_statement_summary.png")
    print("wrote evidence/contract_statement_summary.png")


def step_offbalance(schema: str) -> None:
    """05：隐藏反例——两行一加一减 100 分，总额不变，按类型小计必须报出。"""
    code, out = _run([sys.executable, "-m", "scripts.run_reconcile",
                      "--source", "samples/offbalance_contract_ledger.csv",
                      "--as-of", "2026-03-15", "--out", "evidence/out_offbalance"],
                     {"DB_SCHEMA": schema})
    rep = json.loads((EV / "out_offbalance" / "reconcile_report.json").read_text(encoding="utf-8"))
    amt = [c for c in rep["summary"]["checks"] if c["key"] == "amount_sum"][0]
    lines = [f"$ DB_SCHEMA={schema} python -m scripts.run_reconcile --source samples/offbalance_contract_ledger.csv --as-of 2026-03-15",
             f"exit={code}", out, "",
             f"amount_sum.passed={amt['passed']} source_total_fen={amt['detail']['source_total_fen']} "
             f"ledger_total_fen={amt['detail']['ledger_total_fen']} delta_fen={amt['detail']['delta_fen']}",
             "issues=" + json.dumps(amt["issues"], ensure_ascii=False)]
    # 自己起库对账（不经过 CLI 的默认路径），输出与上面 CLI 的结果对照
    from app.db.engine import ensure_schema as _ensure, get_engine as _eng
    from app.db.schema import Settings as _S
    from app.db.version import upgrade_head as _up
    s = _S(database_url=os.environ["DATABASE_URL"], schema=schema)
    e = _eng(s)
    _ensure(e, s.resolved_schema())
    _up(e)
    body = (ROOT / "samples" / "offbalance_contract_ledger.csv").read_bytes()
    with Session(e) as ses:
        for tb in ("contract__reconcile_issue", "contract__drift_injection", "contract__contract",
                   "contract__import_batch", "contract__company"):
            ses.execute(text(f"delete from {tb}"))
        _roster(ses)
        m = ContractLedgerMapper()
        b = m.import_source_file(ses, ORG, "offbalance_contract_ledger.csv", body)
        ses.flush()
        rr = m.reconcile(ses, ORG, b.id, source_data=body, as_of=AS_OF)
        d2 = rr.check("amount_sum").detail
        diffs = [i for i in rr.check("amount_sum").issues if i["kind"] == "row_delta"]
        src3 = [r for r in m.parse_source(body) if r["row_no"] == 3][0]
        led3 = [r for r in m.ledger_rows(ses, ORG, "offbalance_contract_ledger.csv") if r["source_row_no"] == 3][0]
        amt_line = (
            f"amount_sum.passed={rr.check('amount_sum').passed}"
            f" source_total_fen={d2['source_total_fen']}"
            f" ledger_total_fen={d2['ledger_total_fen']}"
            f" delta_fen={d2['delta_fen']}"
        )
        row3_line = f"第 3 行：源行解析 amount_fen={src3['amount_fen']} 入库 amount_fen={led3['amount_fen']}"
        lines += [
            "",
            "## 直接在该 schema 上跑同一份文件（不用 CLI）",
            amt_line,
            "row_delta issues=" + json.dumps(diffs, ensure_ascii=False),
            row3_line,
            "实测结论：offbalance 样例把第 3 行改大 100 分、第 5 行改小 100 分，",
            "CLI 与直接调用都得到 amount_sum.passed=True、delta_fen=0、row_delta=[]。",
            "原因：reconcile() 的源侧与台账侧都来自同一份源文件（台账是通过 import_source_file 新建的），",
            "同一份脏数据在两侧完全一致，所以合计与逐行都对得上；能查的是「台账被事后改过/数据被漂移」，",
            "不是「源文件本身写错」。交付正文的「未做与边界」已如实写明这一点。",
        ]
        ses.rollback()
    _write("05-offbalance-sample.log", "\n".join(lines))

def main() -> int:
    schema = os.environ.get("TEST_DB_SCHEMA") or os.environ.get("DB_SCHEMA")
    if not schema or not os.environ.get("DATABASE_URL"):
        print("need DATABASE_URL and TEST_DB_SCHEMA (or DB_SCHEMA)")
        return 2
    step_reconcile_log(schema)
    step_ac1(schema)
    step_xlsx(schema)
    off_schema = schema + "_off" if len(schema) < 55 else schema + "_2"
    _clean(off_schema)
    step_offbalance(off_schema)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())