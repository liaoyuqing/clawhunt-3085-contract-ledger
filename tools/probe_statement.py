import sys, io, uuid, datetime as dt
sys.path.insert(0, ".")
from sqlalchemy import text
from sqlalchemy.orm import Session
from openpyxl import load_workbook
from app.db.engine import ensure_schema, get_engine
from app.db.schema import Settings
from app.db.version import upgrade_head
from app.contracts.models import Contract, ContractCompany
from app.contracts.mapper import ContractLedgerMapper
from app.contracts.statement import write_statement
from tests.test_statement import CSV

_s = Settings()
e = get_engine(_s)
ensure_schema(e, _s.resolved_schema())
upgrade_head(e)
org = uuid.UUID("11111111-1111-4111-8111-111111111111")
with Session(e) as s:
    for t in ("contract__reconcile_issue", "contract__contract", "contract__import_batch", "contract__company"):
        s.execute(text(f"delete from {t}"))
    s.add_all([ContractCompany(org_id=org, name=n, credit_code=c, status="active") for n, c in [
        ("青禾云创科技有限公司", "91310000TEST0001XA"), ("木棉空间设计工作室", "91310000TEST0002XB"),
        ("远帆数据服务有限公司", "91310000TEST0003XC"), ("雾松商务咨询有限公司", "91310000TEST0006XF")]])
    s.flush()
    m = ContractLedgerMapper(); b = m.import_source_file(s, org, "s.csv", CSV); s.flush()
    r = m.reconcile(s, org, b.id, source_data=CSV, as_of=dt.date(2026, 3, 15))
    rep = r.to_json()
    print("top keys", list(rep.keys()))
    rows = s.query(Contract).filter_by(org_id=org).all()
    wb = load_workbook(io.BytesIO(write_statement(rows, "x", "2026-03-15", rep)))
    for row in wb["汇总"].iter_rows(min_row=1, max_row=15):
        v = [(c.coordinate, c.value) for c in row if c.value is not None]
        if v: print(v)
    s.rollback()