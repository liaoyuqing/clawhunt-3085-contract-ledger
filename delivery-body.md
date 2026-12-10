# 合同台账对账 reconcile() + 对账单 xlsx（S2-IMP-020 / 订单 3085）

仓库：https://github.com/liaoyuqing/clawhunt-3085-contract-ledger （公开；代码提交 d7e5780121e9，其后只有正文/文档提交，main 头即本文档提交；匿名复验：REST `"private":false`、codeload tar.gz 200、README 与 evidence/*.log raw 均 200）

## 交付内容

FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16。`ContractLedgerMapper.reconcile()` 读源台账字节，与入库台账逐行逐项核对，产出 7 项检查结果与问题清单；同一份报告驱动对账单 xlsx（汇总页 + 明细页）。金额全程整数分，展示时用 divmod 换算元，不经浮点。

```python
# app/contracts/checks.py —— 金额检查判定式（总额、逐行、按类型小计、无法解析行，四条都要成立）
delta = led_total - src_total
ok = delta == 0 and not unparsed and all(t["ok"] for t in by_type)
```
```python
# app/contracts/money.py —— 整数分 -> 元，纯整数算术
whole, cents = divmod(abs(fen), 100)
return f"{sign}{whole}.{cents:02d}"        # fen_to_yuan_str:"244300.50"
```
```python
# app/contracts/statement.py —— 金额单元格写字符串，openpyxl 落盘为精确文本
cell = ws.cell(row=row, column=col, value=fen_to_yuan_str(fen)); cell.number_format = "#,##0.00"
```

数据库：5 张业务表（contract__contract / contract__company / contract__import_batch / contract__reconcile_issue / contract__drift_injection），统一 id(UUID)/org_id/site_id/created_at/created_by/updated_at/deleted_at；查询全带 org_id，跨租户拿不到别人批次（404 BATCH_NOT_FOUND）。schema 名只在 `app/db/schema.py` 解析一次并注入 `?options=-csearch_path%3D<schema>`，`public` 被显式拒绝。

## 实测结果（原始日志在仓库 evidence/，正文数字都能逐字找到）

- `evidence/06-pytest-run1.log` / `run2` / `run3`：干净 clone（2b8b796a2f2a，代码同 d7e5780121e9）+ 全新 venv + 全新 schema `cl3085_final3x`，`pip install -r requirements.txt` → `python -m scripts.migrate ensure` → `python -m pytest tests --no-header --schema-check -rA` **连跑 3 次，3 次都 80 passed、exit 0**（每个日志末行 `EXIT=0`）；`--schema-check` 写 `evidence/06-schema_check.json`：`{"schema": "cl3085_final3x", "alembic": "cba23b83e202", "match": true}`，不一致即 exit 1。
- `evidence/07-negative-tests.log`：27 条反例清单（用例名 | 改坏方式 -> 期望红），每个检查先证绿再改坏。
- `evidence/01-reconcile-sample.log`：虚构 20 行样例跑 CLI，`status=failed checks=4/7`，`unmatched_company` 4 条、`renewal_chain` 3 条、`cross_check` 1 条，其余 4 项 PASS，退出码 3（有 error 级失败）。
- `evidence/03-ac1-tamper-100fen.log`：改坏前 `source_total_fen=25860050 ledger_total_fen=25860050 delta_fen=0`；第 3 行 `HT-2024-002` 由 880000 分改成 880100 分后 `delta_fen=100`、`passed=False`，问题清单同时有 `row_delta`（行 3，+100）与 `type_delta`（membership，+100）。
- `evidence/04-statement-xlsx-cells.txt`：逐单元格值+类型。汇总页 C9="258600.50"（str）/ E9=25860050（int），C5="200000.00" / E5=20000000；每行元值都由对应整数分精确换算。

## 4 条验收标准：判据命令 + 边界值 + 失败长相

**AC1 合同金额与押金合计必须与台账差额 0；人为把某 1 行改大 100 分，必须 passed=false 且差额 100 分**
- 判据：`TEST_DB_SCHEMA=<非 public 小写名> python -m pytest tests -q -k "amount_sum or deposit_sum or ac1"`；端到端 `python -m scripts.run_reconcile --source samples/sample_contract_ledger.csv --as-of 2026-03-15`。
- 边界值：0 分（通过）、+1、+99、+100、+101、-100 分都必须判失败且 `delta_fen` 等于真实差额；两行 +100/-100 抵消时总额为 0，必须靠 `type_delta` 按类型小计抓住；源金额解析失败（None）不得当 0 静默放过，`unparsed_rows` 要点名行号。
- 失败长相：差额非上述值、`passed=True`、或问题清单缺 `row_delta`/`type_delta`/`unparsed_amount` 应有项；`delta_fen=100` 需与 `row_delta.source_fen=880000 ledger_fen=880100` 同时出现。

**AC2 交叉核对两类清单各至少报出 1 条（样例预埋）**
- 判据：`python -m pytest tests -q -k "cross_check or unmatched_company or renewal_chain"`；样例层面看 `evidence/02-reconcile-summary.md`。
- 现状：`cross_check` 的「active 会员无履行中合同」样例真有 1 条（雾松商务咨询有限公司）；「有履行中合同却不在名册」样例为 0，由 `test_cross_check_contract_company_not_in_roster` 反例覆盖——不夸大。未匹配主体 4 条（每行报行号、原始名称、原始信用代码），续签链断链 1 条、成环 1 组（两节点）。
- 边界值：自引用（prev==本身）、两节点环、三节点环、指向不存在的合同编号；信用代码命中但名称不一致时不得猜（报 `name_and_code_disagree`）。
- 失败长相：`cross_check` 只有一类清单、问题项缺 `row_no`/`raw_company_name`/`raw_credit_code`、或把不一致的企业硬匹配到名册某家。

**AC3 xlsx 里元值必须等于整数分换算，不能浮点漂移**
- 判据：`python -m pytest tests -q -k statement`；逐格对照 `evidence/04-statement-xlsx-cells.txt`。
- 边界值：0.01 元（1 分）、3600.05 元（360005 分）、8.00 元（800 分）、合计 258600.50 元；断言 `Decimal(单元格文本) * 100 == 整数分` 逐格成立，且明细页每个合同恰好一行（20 行数据 → 明细 20 行）。
- 失败长相：单元格读回 float 且 `*100` 出现 0.0100000000002 之类尾差、汇总页合计与明细列合计不等、明细缺行/多行。

**AC4 七项检查都必须出现在报告里（含 info 级到期提示，不参与失败判定）**
- 判据：`python -m pytest tests -q -k "check_order or summary_counts"`；样例报告 `evidence/02-reconcile-summary.md` 里 `check_keys=['contract_count', 'amount_sum', 'deposit_sum', 'unmatched_company', 'renewal_chain', 'cross_check', 'expiring_soon']`。
- 边界值：7 项顺序固定；`expiring_soon` severity=info，命中到期合同（样例 2026-05-31 止租，距 as_of 2026-03-15 共 77 天）时 `passed` 仍 True、`status` 不受影响；窗口边界为 as_of 当天、horizon 当天含、horizon+1 天不含。
- 失败长相：报告 checks 少于 7 项、缺 key、`expiring_soon` 被算成 error 把 `status` 拉成 failed。

## 测试不是常绿的：反例清单

`tests/test_checks.py` 每个检查先证绿再故意改坏：金额 +1/+99/+100/+101/-100 分、两行抵消、解析失败当 0、续签自引用/两节点环/三节点环/悬空、名册名称与信用代码打架、到期提示窗口前后一天。`tests/test_mapper.py` 端到端：源文件缺列必须拒绝、`reconcile()` 不传 source_data 必须报错、改库 100 分必须判失败、跨租户查不到、重复调用幂等。`tests/test_schema_isolation.py` 断言 `current_schema()` 等于环境变量给的 schema、public 下没有 contract__ 表、子进程读到的 schema 与父进程一致。

## 复跑步骤（换 schema / 端口 / 环境变量只改环境变量）

```powershell
$env:DATABASE_URL="postgresql+psycopg://user:pass@host:5433/dazi_test16"
$env:TEST_DB_SCHEMA="cl3085_verify_a"      # 必须全小写；TEST_DB_SCHEMA 优先于 DB_SCHEMA
powershell -ExecutionPolicy Bypass -File scripts/verify_venv.ps1   # 新 venv + migrate ensure + pytest --schema-check
python -m scripts.migrate drop             # 用完只删本 schema
uvicorn "app.main:app_factory" --factory --port 8099   # 端口随便换
```
注意：`python -m scripts.migrate ensure` 必须先跑——跳过时 pytest 会报 `sqlalchemy.exc.ProgrammingError (psycopg.errors.InvalidSchemaName) schema ... does not exist` 并挂在 `TRUNCATE TABLE`；schema 名必须全小写，`c3085_revB` 会报 `SchemaNameError: invalid schema name`。`.ps1` 保持纯 ASCII（Windows PowerShell 5.1 按 GBK 读脚本）。远端库长跑断连会自动重连（pre_ping + 建连重试），无需手动重启或重跑。仓库自带 `pytest.ini`（testpaths=tests，不带 addopts），避免上层目录配置把 `-q` 叠成 `-qq` 而看不到 `80 passed` 汇总行。

## 开发中真实修掉的问题

1. 金额检查按 `row_no` 读台账行（键是 `source_row_no`）→ KeyError/TypeError；改为按侧传行号键。
2. 金额检查原只看总额，按类型小计不平也放过；改为总额、逐行、按类型小计、无法解析行四条同时成立。
3. 清洗器货币符号正则把 `¥` 写在字符类外，`¥8,800.00` 解析失败；改成 `[\u00a5\uffe5\uff04$]`。
4. 明细页「对账备注/汇总结论」传全量报告时取不到 checks、循环不执行；统一从 summary 层取。
5. `Settings` 有 TEST_DB_SCHEMA 字段却没参与解析，设了仍回落 DB_SCHEMA（上次复核「非默认 schema 全挂」的同类问题）；已在 `resolved_schema()` 修好并由 `test_runs_on_configured_schema_not_default` 守护。
6. pytest 不建表，README 原写「自动建表」是错的；新增 `scripts/migrate ensure` 并把文档改成先迁移。
7. 引擎原来用 NullPool：每次都是新连接，`pool_pre_ping` 对 fresh 连接直接跳过、等于没探活；远端 PG 掐连接后整轮 pytest 会挂（psycopg OperationalError）。改为 QueuePool + pre_ping + 建连重试。

## 已知风险 / 未做

- 远端测试库偶发 TCP 断连已修进代码，不再是已知风险：引擎 QueuePool + `pool_pre_ping=True`（取连接前探活，池里被服务端掐断的旧连接直接丢弃重建）+ 建连阶段断连类错误退避重试（最多 3 次）+ `pool_recycle=180`；干净 clone 连跑 3 次整套 pytest 全绿，见 `evidence/06-pytest-run1..3.log`。
- 对账是「源文件 vs 入库台账」同源比较：能抓入库后被漂移/改写的行，抓不到源文件自身写错（`evidence/05-offbalance-sample.log` 如实记录该反例：两行一加一减 100 分，CLI 与直调都判通过）。要校验「源文件本身错」需外部权威账单作第二数据源。
- xlsx 金额单元格是文本（保证精确），Excel 里不能直接 SUM，需用右侧「金额(分)」整数列。
- 续签链只在同一份源文件内建链；到期提示只看止租日，不读自动续约条款；外部依赖（CRM 名册、ERP 导出、对象存储）均为接口桩，对接点写在 README。
