# 合同台账对账 reconcile() + 对账单 xlsx（S2-IMP-020 / 订单 3085）

仓库：https://github.com/liaoyuqing/clawhunt-3085-contract-ledger （公开）
提交：代码/样例/测试 `f0b423889dee`；正文/证据随 main 头提交；对账与 xlsx 生成的基线代码 `d7e5780121e9`。
匿名复验：codeload 200、README 与 evidence/*.log 的 raw 200、REST `"private":false`。

## 交付内容

FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16。`ContractLedgerMapper.reconcile()` 读源台账字节，与入库台账逐行核对，产出 7 项检查并驱动对账单 xlsx。金额全程整数分，展示才 `divmod`，不经浮点。

- `app/contracts/checks.py`：份数守恒 / 金额合计 / 押金合计 / 未匹配主体 / 续签链 / 交叉核对 / 到期提示（info）。
- `app/contracts/statement.py`：汇总页按类型小计；明细页一合同一行，金额双列——「金额(分)」int（可 SUM）+「金额(元)」divmod 文本。
- `app/contracts/offline.py` + `scripts/offline_selfcheck.py`：零库零网的离线自证（样例内嵌，见下节）。
- 5 张业务表统一带 org_id/软删/时间戳；schema 名只在 `app/db/schema.py` 解析一次（TEST_DB_SCHEMA 优先，`public` 被拒）。

## 实测结果（原始日志在仓库 evidence/，正文数字都能逐字找到）

- `06-pytest-run1.log`/`run2`/`run3`：干净 clone `f0b423889dee` + 全新 venv + 全新非默认 schema `cl3085_r7`，`pip install -r requirements.txt` → `python -m scripts.migrate ensure` → `python -m pytest tests -q --schema-check -rA` **连跑 3 次，3 次都 89 passed、`EXIT=0`**。
- `06-schema_check.json`：`{"schema": "cl3085_r7", "alembic": "cba23b83e202", "expected": "cl3085_r7", "match": true}`。
- `01-reconcile-sample.log`：20 行样例 `checks=4/7`，unmatched 4、renewal 3、cross_check 2，退出码 3。
- `02-reconcile-summary.md`：cross_check 两类各 1 条——雾松商务咨询有限公司（无履行中合同）；HT-2024-008 未登记服务有限公司（虚构，履行中但不在名册）。amount_sum source=ledger=25860050、delta=0；deposit 4570000；contract_count 20/20。
- `03-ac1-tamper-100fen.log`：第 3 行 +100 分 → `delta_fen=100`、`passed=false`，row_delta 与 type_delta 同现。
- `04-statement-xlsx-cells.txt`：汇总 C9="258600.50"/E9=25860050、D9="45700.00"/F9=4570000；明细 20 行，I=金额(分) int、J=金额(元) 文本，逐行 `Decimal(元)*100==分`。
- `07-negative-tests.log`：27 条反例（先证绿再改坏）；`08-offline-demo.log`：离线自证命令、stdout、`EXIT=0`。

## 4 条验收标准：判据命令 + 边界值 + 失败长相

**AC1 合同金额与押金合计必须与台账差额 0；人为把某 1 行改大 100 分，必须 passed=false 且差额 100 分**
- 判据：`TEST_DB_SCHEMA=<小写名> python -m pytest tests -q -k "amount_sum or deposit_sum or ac1"`；端到端 `python -m scripts.run_reconcile --source samples/sample_contract_ledger.csv --as-of 2026-03-15`。
- 边界值：0 分通过；+1/+99/+100/+101/-100 分都判失败且 `delta_fen` 为真实差额；两行 +100/-100 跨类型靠 `type_delta`、同类型靠 `row_mismatch` 抓住（用例 `test_amount_sum_offsetting_tamper_caught_by_type_subtotal`、`test_amount_sum_offsetting_same_type_caught_by_row_delta`）；解析失败不得当 0 静默放过；押金空按 0 计。
- 失败长相：差额不对、`passed=True`、或问题清单缺 `row_delta`/`type_delta`/`unparsed_amount`；`delta_fen=100` 需与 `row_delta.source_fen=880000 ledger_fen=880100` 同时出现。

**AC2 交叉核对两类清单各至少报出 1 条（样例预埋）**
- 判据：`python -m pytest tests -q -k "cross_check or unmatched_company or renewal_chain"`；样例看 `evidence/02-reconcile-summary.md`。
- 边界值：自引用、两节点环、三节点环、悬空编号；信用代码命中但名称不一致时报 `name_and_code_disagree`。样例两类各 1 条，`test_cross_check_sample_preseeded_both_lists` 断言两张清单都非空。
- 失败长相：只有一类清单、问题项缺原始名称/信用代码、或把不一致的企业硬匹配。

**AC3 xlsx 里元值必须等于整数分换算，不能因浮点漂移**
- 判据：`python -m pytest tests -q -k statement`；逐格对照 `evidence/04-statement-xlsx-cells.txt`。
- 边界值：0.01 元（1 分）、3600.05 元（360005 分）、8.00 元（800 分）、合计 258600.50 元；`Decimal(单元格文本)*100==整数分` 逐格成立；明细「金额(分)」是 int 且整列求和等于汇总 E9；明细 20 行。
- 失败长相：`*100` 出现 0.0100000000002 尾差、汇总与明细分列合计不等、明细缺/多行。

**AC4 七项检查都必须出现在报告里（含 info 级到期提示，不参与失败判定）**
- 判据：`python -m pytest tests -q -k "check_order or summary_counts"`；样例 `check_keys` 见 02 报告。
- 边界值：7 项顺序固定；`expiring_soon` severity=info，样例 2026-05-31 止租距 as_of 2026-03-15 共 77 天，命中时 `passed` 仍 True、不影响 `status`；窗口左闭右闭。
- 失败长相：checks 少于 7 项、缺 key、或 info 项把 `status` 拉成 failed。

## 离线自证（无需数据库、无需 samples/、无需联网）

`scripts/offline_selfcheck.py` 把 20 行样例与 6 家名册内嵌在文件里，连同 `app/` 包拷走即可单跑；七项检查与 xlsx 复用生产纯函数，没有第二套算法。

```powershell
python scripts/offline_selfcheck.py --out out_offline
# 期望 stdout：offline_selfcheck status=failed checks=4/7；每项 PASS/FAIL 与 issues；
# amount_sum source_total_fen=25860050 delta_fen=0；
# cross_check active_members_without_contract=1 contracts_not_in_roster=1；
# check_keys=[contract_count, amount_sum, deposit_sum, unmatched_company, renewal_chain, cross_check, expiring_soon]；EXIT=0
```

失败长相：某行金额改大 100 分 → `amount_sum` FAIL、`delta_fen=100`；删第 9 行 → `contract_count` FAIL、cross_check 只剩一类；「履行中」改「已终止」→ cross_check 第二类归零（`test_offline_selfcheck_embedded_matches_samples` 与 `test_offline_parity.py` 守数据不漂移、离线与 PG 一致）。

完整源码（与仓库文件逐字一致）：

```python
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
```

## 复跑步骤

```powershell
$env:DATABASE_URL="postgresql+psycopg://user:pass@host:5433/dazi_test"
$env:TEST_DB_SCHEMA="cl3085_verify"      # 任意非 public 小写名，TEST_DB_SCHEMA 优先
python -m scripts.migrate ensure          # 必须先跑，否则 TRUNCATE 处报 InvalidSchemaName
python -m pytest tests -q --schema-check
python -m scripts.migrate drop            # 只删本 schema
```

两个坑：schema 名必须全小写（`c3085_revB` → `SchemaNameError`）；`.ps1` 保持纯 ASCII。远端库长跑断连会自动重连。

## 已知风险 / 未做

- 对账是「源文件 vs 入库台账」同源比较：抓得到入库后被改写，抓不到源文件自身写错（`05-offbalance-sample.log` 两行一加一减、`delta_fen=0` 仍通过）。
- xlsx「金额(元)」是文本（精确、不能 SUM），求和用同行「金额(分)」整数列；汇总页也有分合计数值格。
- 续签链只在同一份源文件内建链；到期提示只看止租日；CRM/ERP/对象存储为接口桩。

## 开发中真实修掉的问题（节选）

1. 金额检查原按 `row_no` 读台账行（台账键是 `source_row_no`），实测 KeyError；改为按侧传行号键。
2. 金额检查原只看总额，按类型小计与逐行不平会放过；改为「总额平 + 逐行平（row_mismatch）+ 类型小计平 + 无解析失败行」四条件合取。
3. 货币符号正则把 `¥` 写在字符类外，`¥8,800.00` 解析失败；改成显式字符类。
4. `Settings` 有 TEST_DB_SCHEMA 却没参与解析，设了仍回落 DB_SCHEMA；已修并加用例守护。
5. 对账单原只有文本元值、不能 SUM；改为「金额(分)」int +「金额(元)」文本双列，并加分列求和断言。
