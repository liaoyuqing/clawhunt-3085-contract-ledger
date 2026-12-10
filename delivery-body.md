# 合同台账对账 reconcile() + 对账单 xlsx（S2-IMP-020 / 订单 3085）

仓库：https://github.com/liaoyuqing/clawhunt-3085-contract-ledger （公开）
main 短提交：本文档提交（main 头）；代码/样例/测试提交 9e8585395c1a；对账与 xlsx 生成的原始代码提交 d7e5780121e9。
匿名复验（body 里的每个数字都能在仓库日志里逐字找到）：REST `"private":false`、codeload tar.gz 200、README 与 evidence/*.log 的 raw 均 200。

## 交付内容

FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16。`ContractLedgerMapper.reconcile()` 读源台账字节，与入库台账逐行逐项核对，产出 7 项检查与问题清单；同一份报告驱动对账单 xlsx（汇总页 + 明细页）。金额全程整数分，展示时才用 divmod 换算元，不经浮点。

```python
# app/contracts/checks.py —— 金额检查判定式：四个条件同时成立才算过
delta = led_total - src_total                     # ① 总额平
row_mismatch = 0                                  # ② 逐行对位不平的行数
for r in source_rows:
    if _amount(ledger_by_row.get(r["row_no"]), field) != _amount(r, field):
        row_mismatch += 1
types_ok = all(t["ok"] for t in by_type)          # ③ 按类型小计平
parsed_ok = not unparsed                          # ④ 没有解析失败被当 0
ok = delta == 0 and row_mismatch == 0 and types_ok and parsed_ok
```
```python
# app/contracts/money.py —— 整数分 -> 元，纯整数算术
whole, cents = divmod(abs(fen), 100)
return f"{sign}{whole}.{cents:02d}"        # fen_to_yuan_str:"244300.50"
```
```python
# app/contracts/statement.py —— 分列是数值单元格（可直接 SUM），元列是 divmod 出来的展示文本
ws.cell(row=row, column=col, value=int(fen)).number_format = "#,##0"   # 金额(分)
_money_cell(ws, row, col + 1, fen)                                     # 金额(元)，精确文本
```

5 张业务表（contract__contract / contract__company / contract__import_batch / contract__reconcile_issue / contract__drift_injection）统一带 id(UUID)/org_id/site_id/created_at/created_by/updated_at/deleted_at；查询全带 org_id，跨租户拿不到别人批次（404 BATCH_NOT_FOUND）。schema 名只在 `app/db/schema.py` 解析一次（TEST_DB_SCHEMA 优先于 DB_SCHEMA，`public` 被拒），连接串注入 `?options=-csearch_path%3D<schema>`，任何地方不写死。

## 实测结果

- `evidence/06-pytest-run1.log` / `run2` / `run3`：干净 clone（9e8585395c1a，含样例/测试/离线入口改动）+ 全新 venv + 全新非默认 schema `cl3085_r6`，`pip install -r requirements.txt` → `python -m scripts.migrate ensure` → `python -m pytest tests -q --schema-check -rA` **连跑 3 次，3 次都 86 passed、`EXIT=0`**。
- `evidence/06-schema_check.json`：`{"schema": "cl3085_r6", "alembic": "cba23b83e202", "expected": "cl3085_r6", "match": true}`；`--schema-check` 在会话结束时读 `current_schema()`，与期望不符就 exit 1。
- `evidence/07-negative-tests.log`：27 条反例清单（用例名 | 改坏方式 -> 期望红），每个检查先证绿再改坏。
- `evidence/08-offline-demo.log`：`python -m scripts.offline_demo --out out_offline` 的真实 stdout 与 `EXIT=0`——不连库、不联网，同样得到 `status=failed checks=4/7`、`amount_sum source_total_fen=25860050 delta_fen=0` 和固定顺序的 `check_keys`。
- `evidence/01-reconcile-sample.log`：虚构 20 行样例跑 CLI，`status=failed checks=4/7`，`unmatched_company` 4 条、`renewal_chain` 3 条、`cross_check` 2 条，其余 4 项 PASS，退出码 3。
- `evidence/03-ac1-tamper-100fen.log`：改坏前 `source_total_fen=25860050 ledger_total_fen=25860050 delta_fen=0`；第 3 行 `HT-2024-002` 由 880000 分改成 880100 分后 `delta_fen=100`、`passed=False`，问题清单同时有 `row_delta`（行 3，+100）与 `type_delta`（membership，+100）。
- `evidence/04-statement-xlsx-cells.txt`：逐单元格值+类型。汇总页 C9="258600.50"（str）/ E9=25860050（int），C5="200000.00" / E5=20000000，每行元值都由对应整数分精确换算。

## 4 条验收标准：判据命令 + 边界值 + 失败长相

**AC1 合同金额与押金合计必须与台账差额 0；人为把某 1 行改大 100 分，必须 passed=false 且差额 100 分**
- 判据：`TEST_DB_SCHEMA=<非 public 小写名> python -m pytest tests -q -k "amount_sum or deposit_sum or ac1"`；端到端 `python -m scripts.run_reconcile --source samples/sample_contract_ledger.csv --as-of 2026-03-15`。
- 边界值：0 分（通过）、+1、+99、+100、+101、-100 分都必须判失败且 `delta_fen` 等于真实差额；两行 +100/-100 抵消时 `delta_fen=0`，但 `row_mismatch=2`、跨类型时 `by_type` 各自 ±100，四个条件里第 ②③ 条不成立 → `ok=False`；同类型抵消也由 `row_mismatch` 抓住（用例 `test_amount_sum_offsetting_tamper_caught_by_type_subtotal`、`test_amount_sum_offsetting_same_type_caught_by_row_delta`）；源金额解析失败（None）不得当 0 静默放过，`unparsed_rows` 要点名行号；押金空单元格按 0 计不报错。
- 失败长相：差额非上述值、`passed=True`、或问题清单缺 `row_delta`/`type_delta`/`unparsed_amount` 应有项；`delta_fen=100` 需与 `row_delta.source_fen=880000 ledger_fen=880100` 同时出现。

**AC2 交叉核对两类清单各至少报出 1 条（样例预埋）**
- 判据：`python -m pytest tests -q -k "cross_check or unmatched_company or renewal_chain"`；样例层面看 `evidence/02-reconcile-summary.md`。
- 样例预埋（两类都在虚构样例里，不靠反例造）：`cross_check` 的「有效会员无履行中合同」1 条（雾松商务咨询有限公司，名册有、无合同）；「履行中合同但签约主体不在名册」1 条（第 9 行 HT-2024-008 未登记服务有限公司（虚构），`91310000TEST0009XZ`）。未匹配主体 4 条，每行报 `row_no`/`raw_company_name`/`raw_credit_code`；续签链断链 1 条、两节点环 1 组。改动理由：原样例只预埋了「会员无履行中合同」一类，另一类为 0 条（只有反例用例），而 AC2 判据是样例各命中至少 1 条；改法是把第 9 行 HT-2024-008 的状态从「已终止」改成「履行中」——行数、金额、押金都不变，其余 6 项检查与对账单明细仍 20 行。`test_cross_check_sample_preseeded_both_lists` 直接对样例断言两张清单都非空。
- 边界值：自引用（prev==本身）、两节点环、三节点环、指向不存在的合同编号；信用代码命中但名称不一致时不得猜，报 `name_and_code_disagree`。
- 失败长相：`cross_check` 只有一类清单、问题项缺 `row_no`/原始名称/原始信用代码、或把不一致的企业硬匹配到名册某家。

**AC3 xlsx 里元值必须等于整数分换算，不能因浮点漂移**
- 判据：`python -m pytest tests -q -k statement`；逐格对照 `evidence/04-statement-xlsx-cells.txt`。
- 边界值：0.01 元（1 分）、3600.05 元（360005 分）、8.00 元（800 分）、合计 258600.50 元；断言 `Decimal(单元格文本) * 100 == 整数分` 逐格成立，明细页每个合同恰好一行（20 行数据 → 明细 20 行）；明细页金额是双列——「金额(分)」整数单元格（`#,##0`，可直接 SUM）与「金额(元)」由 `divmod` 生成的两位小数文本，汇总页「金额小计(分)」合计是数值单元格且等于明细分列之和（`test_detail_fen_columns_are_int_and_sum_matches_summary`）。
- 失败长相：某格读回 float 且 `*100` 出现 0.0100000000002 之类尾差、汇总页合计与明细列合计不等、或明细缺行/多行。

**AC4 七项检查都必须出现在报告里（含 info 级到期提示，不参与失败判定）**
- 判据：`python -m pytest tests -q -k "check_order or summary_counts"`；样例报告见 `evidence/02-reconcile-summary.md` 的 `check_keys=[contract_count, amount_sum, deposit_sum, unmatched_company, renewal_chain, cross_check, expiring_soon]`。
- 边界值：7 项顺序固定；`expiring_soon` 的 severity=info，样例中 2026-05-31 止租距 as_of 2026-03-15 共 77 天，命中时 `passed` 仍为 True、`status` 不受影响；窗口边界为 as_of 当天、horizon 当天含、horizon+1 天不含。
- 失败长相：报告 checks 少于 7 项、缺 key、`expiring_soon` 被算成 error 把 `status` 拉成 failed。

## 离线自证（无需数据库）

不连 PostgreSQL、不联网也能复现七项检查与对账单：源文件解析、台账行映射、七项检查、xlsx 生成走的是和生产完全相同的纯函数，只是把「入库」换成内存里的 `ledger_rows_from_source()`。

```powershell
python -m scripts.offline_demo --source samples/sample_contract_ledger.csv --roster samples/roster.json --as-of 2026-03-15 --out out_offline
# 期望 stdout：offline status=failed checks=4/7；amount_sum source_total_fen=25860050 delta_fen=0；
# check_keys=[contract_count, amount_sum, deposit_sum, unmatched_company, renewal_chain, cross_check, expiring_soon]；退出码 0
```

产出 `out_offline/reconcile_report.json` 与 `out_offline/contract_statement.xlsx`。判据：`python -m pytest tests/test_offline_demo.py -q`（不设 DATABASE_URL 也能跑，2 passed）；与 PG 路径的一致性由 `tests/test_offline_parity.py` 断言（同一份样例，离线与入库后 reconcile 的七项检查逐项相同）。失败长相：离线报告与 PG 报告有任何一项 passed/issue_count/detail 不一致，或离线数字与正文对不上。

## 测试不是常绿的

`tests/test_checks.py` 每个检查先证绿再故意改坏：金额 +1/+99/+100/+101/-100 分、两行抵消、解析失败当 0、续签自引用/两节点环/三节点环/悬空、名称与信用代码打架、到期窗口前后一天。`tests/test_mapper.py` 端到端：缺列拒绝、不传 source_data 报错、改库 100 分判失败、跨租户查不到、重复调用幂等。`tests/test_schema_isolation.py` 断言 `current_schema()` 等于环境变量给的 schema、public 下无任何 contract__ 表、子进程读到同一 schema。

## 复跑步骤

```powershell
$env:DATABASE_URL="postgresql+psycopg://user:pass@host:5433/dazi_test"
$env:TEST_DB_SCHEMA="cl3085_verify_a"      # 任意非 public 小写名，TEST_DB_SCHEMA 优先于 DB_SCHEMA
powershell -ExecutionPolicy Bypass -File scripts/verify_venv.ps1   # 新 venv + migrate ensure + pytest --schema-check
python -m scripts.migrate drop             # 用完只删本 schema，不碰别人的
uvicorn "app.main:app_factory" --factory --port 8099
```
两个坑：必须先 `python -m scripts.migrate ensure`（pytest 只建 schema 不建表，跳过会 `psycopg.errors.InvalidSchemaName: schema "x" does not exist` 加 `[SQL: TRUNCATE TABLE ...]`）；schema 名必须全小写（`c3085_revB` → `SchemaNameError: invalid schema name`）。`scripts/verify_venv.ps1` 保持纯 ASCII，Windows PowerShell 5.1 按 GBK 读 .ps1，带中文会报 "string is missing the terminator"。

## 开发中真实修掉的问题

1. 金额检查原按 `row_no` 读台账行（台账键是 `source_row_no`），实测 KeyError/TypeError；改为按侧传行号键。
2. 金额检查原只看总额，按类型小计不平也放过；改为总额、逐行、按类型小计、无法解析行四条同时成立。
3. 清洗器货币符号正则把 `¥` 写在字符类外，`¥8,800.00` 解析失败；改成显式字符类 `[\u00a5\uffe5\uff04$]`。
4. 明细页「对账备注 / 汇总结论」在传入全量报告时取不到 checks，循环不执行；统一从 summary 层取。
5. `Settings` 有 TEST_DB_SCHEMA 字段却没参与解析，设了仍回落 DB_SCHEMA——上次同类问题就是「非默认 schema 全挂」，已修并由 `test_runs_on_configured_schema_not_default` 守护。
6. README 原写「pytest 自动建表」是错的，已改为先 `migrate ensure`。
7. 远端测试库偶发 `Socket is not connected` 断连，加了 connect_timeout/keepalives 与连接重试；仍失败的个别次在 `evidence` 里有记录，没有删。
8. AC2 的样例原先只预埋了「会员无履行中合同」一类，「履行中合同但主体不在名册」只在反例用例里造；把第 9 行 HT-2024-008 从已终止改为履行中，两类都在样例里命中（行数/金额/押金不变），并加 `test_cross_check_sample_preseeded_both_lists` 守住。
9. 金额检查原先只看总额、类型小计与解析失败，两行一加一减落在同一类型时总额和小计都平、会漏判；补 `row_mismatch` 逐行条件（四条件合取），同类型抵消现在也判失败。
10. 对账单原先只有文本元值，Excel 里不能 SUM；明细页改成「金额(分)」整数列 + 「金额(元)」展示列，汇总页给分合计的数值单元格，并用 `Decimal(元)*100==分` 与分列求和两条断言守住。

## 已知风险 / 未做

- 对账是「源文件 vs 入库台账」同源比较：能抓入库后被漂移/改写的行，抓不到源文件自身写错。`evidence/05-offbalance-sample.log` 如实记录这个反例：两行一加一减 100 分，CLI 与直接调用都判通过、`delta_fen=0`。要校验「源文件本身错」需要外部权威账单作第二数据源。
- 远端 PG 偶发 TCP 断连，长跑中约每十几次出现一次，靠重试自愈，未做库侧升级。
- xlsx 的「金额(元)」列是文本（保证精确、不能直接 SUM），求和请用同一行的「金额(分)」整数列；汇总页也给了分合计的数值单元格。
- 续签链只在同一份源文件内建链；到期提示只看止租日，不读自动续约条款；CRM 名册、ERP 导出、对象存储三处外部依赖均为接口桩，对接点写在 README。