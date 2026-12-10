# 合同台账对账 reconcile() + 对账单 xlsx（S2-IMP-020 / 订单 3085）

会员空间平台合同台账的**对账钩子**与**对账单导出**。核心是一个纯计算的对账引擎（7 项检查）+ 一个 mapper 钩子 + xlsx 生成器；金额全程整数分。

## 能力

| 项 | 说明 | 代码 |
|----|------|------|
| reconcile() 钩子 | 读源文件字节，重放清洗后的金额与入库台账逐行逐项核对，落库成问题清单 | app/contracts/mapper.py |
| 7 项检查 | 合同份数守恒 / 合同金额合计(按类型小计) / 押金合计 / 未匹配签约主体 / 续签链断链与成环 / 交叉核对 / 到期提示(info) | app/contracts/checks.py |
| 通用金额清洗器 | 千分位/货币符号/全角/括号负/超两位小数拒绝 | app/contracts/amounts.py |
| 签约主体匹配 | 信用代码优先、名称兜底；两者指向不同企业时不猜，报 name_and_code_disagree | app/contracts/companies.py |
| 对账单 xlsx | 汇总页（各类型份数/金额小计/押金小计/合计 + 对账结论）+ 明细页（一合同一行） | app/contracts/statement.py |
| HTTP | POST /api/v1/contract-ledger/reconcile，GET .../batches/{id}/statement.xlsx | app/routers/ledger.py |

## 目录

    app/contracts/   领域逻辑（money/amounts/companies/checks/reconcile/mapper/statement/models）
    app/db/          引擎、schema 名解析、迁移版本（全部从环境变量读）
    app/services/    用例层
    app/routers/     FastAPI 路由
    migrations/      Alembic（版本号落在业务 schema 内的 alembic_version 表）
    samples/         虚构样例：20 行台账 CSV + 6 家会员名册（cross_check 两类清单各预埋 1 条）
    scripts/         run_reconcile.py（命令行跑一次对账并出 xlsx）
    evidence/        真实运行日志与报告快照
    tests/           pytest

## 环境变量

| 变量 | 默认 | 说明 |
|------|------|------|
| DATABASE_URL | 无（必填） | PostgreSQL 16 连接串，例如 postgresql+psycopg://user:pass@host:5433/db |
| DB_SCHEMA | contract_ledger | 业务 schema；测试里默认 cl3085_test；`public` 被显式拒绝 |
| TEST_DB_SCHEMA | 空 | 设置后**优先于** DB_SCHEMA，被 pytest 与 conftest 共用 |
| DUE_SOON_DAYS | 90 | 到期提示窗口（天） |
| SCHEMA_ISOLATE | 1 | 保留位（连接串里统一注入 search_path） |

schema 名只在 app/db/schema.py 的 Settings 里解析一次，连接串通过 `?options=-csearch_path%3D<schema>` 注入；模型层、迁移、测试、脚本都不写死 schema。迁移版本号在 schema 内的 alembic_version 表，多 schema 共存互不干扰。

## 安装与运行

    python -m venv .venv && .venv/Scripts/activate      # Windows
    pip install -r requirements.txt

    # 命令行跑一次对账（自动建 schema、跑迁移、灌虚构名册）
    # 先建 schema + 迁移（幂等；public 会被拒绝）
    export DATABASE_URL='postgresql+psycopg://user:pass@host:5433/db'
    export TEST_DB_SCHEMA=cl3085_demo
    python -m scripts.migrate ensure
    python -m scripts.run_reconcile --source samples/sample_contract_ledger.csv --as-of 2026-03-15 --out out

    # HTTP
    uvicorn "app.main:app_factory" --factory --port 8085
    curl -X POST "http://127.0.0.1:8085/api/v1/contract-ledger/reconcile?source_file=ledger.csv&as_of=2026-03-15" \
         -H "X-Org-Id: 11111111-1111-4111-8111-111111111111" --data-binary @samples/sample_contract_ledger.csv

端口、schema、DATABASE_URL 都可以随便换：引擎和迁移每次都按当前环境变量重建。

## 离线自证（无需数据库、无需 clone 其它文件）

样例台账与名册都内嵌在 `scripts/offline_selfcheck.py` 里，七项检查与 xlsx 复用 `app/contracts` 的生产纯函数：

    python scripts/offline_selfcheck.py --out out_offline

期望 stdout 含 `offline_selfcheck status=failed checks=4/7`、`amount_sum source_total_fen=25860050 delta_fen=0`、`cross_check active_members_without_contract=1 contracts_not_in_roster=1`、固定顺序的 `check_keys`，退出码 0；产出 `out_offline/reconcile_report.json` 与 `out_offline/contract_statement.xlsx`。

    python -m pytest tests/test_offline_demo.py -q      # 不设 DATABASE_URL 也能跑

`tests/test_offline_demo.py` 断言内嵌样例与 `samples/` 逐字一致；`tests/test_offline_parity.py`（需要库）断言内嵌数据与 PG 路径逐项一致。把本文件拷到仓库任意目录（或连同 `app/` 一起拷走）即可运行，样例数据不再依赖 `samples/`。

## 测试

    export DATABASE_URL='postgresql+psycopg://user:pass@host:5433/dazi_test'
    export TEST_DB_SCHEMA=cl3085_check      # 任意非 public 的小写名
    python -m scripts.migrate ensure         # 必须先建 schema；pytest 自己不会建
    python -m pytest tests --no-header --schema-check # 结束时写 evidence/06-schema_check.json，schema 不匹配即 exit 1

一次性从零复现（Windows）：`$env:TEST_DB_SCHEMA=cl3085_verify_a; powershell -ExecutionPolicy Bypass -File scripts/verify_venv.ps1`
—— 新 venv → pip install -r requirements.txt → migrate ensure → pytest --schema-check。
（脚本里变量名就是 TEST_DB_SCHEMA；.ps1 保持纯 ASCII，因为 Windows PowerShell 5.1 按 GBK 读脚本。）

    python -m scripts.migrate drop           # 用完只删本 schema，不碰别人

- 纯函数用例（金额清洗、7 项检查）不连库，DATABASE_URL 没配也照常跑。
- 需要库的用例打了 `@pytest.mark.use_db`，conftest 会自动 CREATE SCHEMA IF NOT EXISTS、跑 alembic upgrade head、每个用例 TRUNCATE 本单 5 张表。**只建不删**，不会碰别的 schema。
- 测试包含故意改坏的反例：AC1 把台账第 3 行金额改大 100 分必须差额 100 分且 passed=false；1/99/101/-100 分边界；两行一加一减掩盖总额时按类型小计必须报出；金额清洗失败被当 0 时仍要判失败。
- 远端数据库长跑若断连会自动重连：引擎是 QueuePool + `pool_pre_ping=True`（取连接前先探活，池里被服务端掐断的旧连接直接丢弃重建）+ 建连阶段断连类错误退避重试（最多 3 次），`pool_recycle=180` 秒回收旧连接；不需要手动重启进程或重跑。
- 样例预埋（AC2 的判据在样例层）：`samples/sample_contract_ledger.csv` + `samples/roster.json` 里 cross_check 两类清单各至少 1 条——「有效会员无履行中合同」是雾松商务咨询有限公司（名册有、无合同）；「履行中合同但签约主体不在名册」是 HT-2024-008（未登记服务有限公司（虚构），`91310000TEST0009XZ`）。`tests/test_checks.py::test_cross_check_sample_preseeded_both_lists` 直接断言两张清单都非空，防止以后被改回 0 条。

## 复跑踩过的坑（真实报错，先看再跑）

1. **必须先 `python -m scripts.migrate ensure`，再 pytest**。跳过迁移直接跑，用例会在 `TRUNCATE TABLE` 处报 `sqlalchemy.exc.ProgrammingError (psycopg.errors.InvalidSchemaName) schema "..." does not exist`——pytest 的 conftest 只 `CREATE SCHEMA IF NOT EXISTS`，不建表。
2. **schema 名必须全小写**。`c3085_revB`、`cl3085-demo` 之类会被 `normalize_schema()` 直接拒绝：`SchemaNameError: invalid schema name 'c3085_revB': use lowercase letters, digits and underscore, <=63 chars`；`public` 同样被拒绝。
3. **看不到最后一行 `80 passed` 时先查上层目录的 pytest.ini**。pytest 会向上找配置；若上层目录的 `pytest.ini` 里有 `addopts = -q`，命令行再加 `-q` 就叠成 `-qq`，汇总行会被省略（本机 `E:\pytest.ini` 就是这种情况）。仓库自带 `pytest.ini`（只设 testpaths，不带 addopts）覆盖它，按上面的命令跑即可看到汇总行。

## 样例数据里的预埋问题（samples/）

| 行号 | 内容 | 预期结果 |
|------|------|----------|
| 3 | HT-2024-002 金额写作 ¥8,800.00（货币符号 + 千分位） | 清洗器必须能解析成 880000 分（回归：曾因货币符号正则把 ¥ 写在字符类外而解析失败） |
| 9 | HT-2024-008 签约主体不在名册 | unmatched_company 1 条（行号/原始名称/原始信用代码） |
| 13/14 | HT-2026-900 <-> 901 互为续签原合同 | renewal_chain 成环 1 组 |
| 15 | HT-2026-902 续签原合同 HT-2026-777 不存在 | renewal_chain 断链 1 条 |
| 17 | HT-2025-003 止租 2026-05-31 | 以 --as-of 2026-03-15 计，到期提示 77 天（info） |
| 名册 | 雾松商务咨询有限公司无履行中合同 | cross_check 1 条 active_member_without_contract |
| 16 | HT-2025-002 企业未在名册但有履行中合同 | 计入 unmatched_company（reason=name_and_code_disagree）；cross_check 的 contract_company_not_in_roster 在 samples 下为 0，该分支由 tests/test_checks.py 的反例覆盖 |

## 对接点（外部依赖未就绪，均为接口桩）

1. **会员名册（CRM / 会员中心）**：`app/contracts/companies.py` 的 `RosterSource` Protocol 只有一个方法 `list_roster(org_id) -> list[RosterEntry]`；当前实现 `DbRosterSource` 读本单的镜像表 `contract__company`。接真实 CRM 时新写一个实现并替换 `ContractLedgerMapper(roster_source_factory=...)`。返回字段：company_id / name / credit_code / status(active|inactive|deregistered)。
2. **源台账导出**：当前吃 CSV/TSV 字节（UTF-8，表头第 1 行，列名见 app/contracts/mapper.py 的 COLUMN_MAP / REQUIRED_COLUMNS）。接 ERP 导出时只需把同一份字节交给 POST 请求体；若导出为 xlsx，在 parse_source 前加一个 xlsx->rows 的适配器，列名契约不变。
3. **对象存储**：对账单 xlsx 现在由接口直接以附件返回；接 OSS 时把 `write_statement()` 的字节上传并返回签名 URL 即可，本单未调用任何境外服务。

## 已知边界

- 续签链只在同一源文件内建链；跨批次的续签关系需要先合批再对账。
- 交叉核对以「会员状态 active」为口径；已注销会员的历史合同不参与。
- 到期提示只看履行中合同的止租日，不看自动续约条款（源文件没有该字段）。
