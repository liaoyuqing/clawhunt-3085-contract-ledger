"""HTTP 接口冒烟：POST /reconcile 吃源文件字节，GET 下载对账单 xlsx；租户头必填。"""

import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app_factory
from tests.test_statement import CSV

pytestmark = pytest.mark.use_db
ORG = "11111111-1111-4111-8111-111111111111"


def _client(session, org_id):
    """session 级引擎已按 DB_SCHEMA 建好 schema 并迁移，路由里 get_engine() 走同一套 env。"""
    from app.contracts.models import ContractCompany
    for n, c in [("青禾云创科技有限公司", "91310000TEST0001XA"), ("木棉空间设计工作室", "91310000TEST0002XB"),
                 ("远帆数据服务有限公司", "91310000TEST0003XC"), ("雾松商务咨询有限公司", "91310000TEST0006XF")]:
        session.add(ContractCompany(org_id=org_id, name=n, credit_code=c, status="active"))
    session.commit()
    return TestClient(app_factory())


def test_reconcile_and_download_statement(session, org_id):
    c = _client(session, org_id)
    r = c.post(f"/api/v1/contract-ledger/reconcile?source_file=api.csv&as_of=2026-03-15",
               content=CSV.encode("utf-8"), headers={"X-Org-Id": ORG})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["report"]["status"] == "passed"
    assert len(body["report"]["checks"]) == 7
    dl = c.get(body["statement_url"], headers={"X-Org-Id": ORG})
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(dl.content))
    assert wb.sheetnames == ["汇总", "明细"]
    assert wb["汇总"]["C9"].value == "37400.06" and wb["汇总"]["E9"].value == 3740006


def test_missing_org_header_rejected(session, org_id):
    c = _client(session, org_id)
    r = c.post("/api/v1/contract-ledger/reconcile?source_file=api.csv", content=CSV.encode("utf-8"))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ORG_REQUIRED"


def test_other_org_cannot_download(session, org_id):
    c = _client(session, org_id)
    r = c.post("/api/v1/contract-ledger/reconcile?source_file=api.csv&as_of=2026-03-15",
               content=CSV.encode("utf-8"), headers={"X-Org-Id": ORG})
    url = r.json()["statement_url"]
    other = c.get(url, headers={"X-Org-Id": "99999999-9999-4999-8999-999999999999"})
    assert other.status_code == 404 and other.json()["detail"]["code"] == "BATCH_NOT_FOUND"


def test_bad_source_format(session, org_id):
    c = _client(session, org_id)
    r = c.post("/api/v1/contract-ledger/reconcile?source_file=bad.csv", content=b"a,b\n1,2\n",
               headers={"X-Org-Id": ORG})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "SOURCE_FORMAT"


def test_empty_body_rejected(session, org_id):
    c = _client(session, org_id)
    r = c.post("/api/v1/contract-ledger/reconcile?source_file=bad.csv", content=b"", headers={"X-Org-Id": ORG})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "SOURCE_EMPTY"


def test_health(session, org_id):
    c = _client(session, org_id)
    assert c.get("/api/v1/contract-ledger/health").json()["money_text_sample"] == "1,234,567.89"