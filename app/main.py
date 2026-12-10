"""FastAPI 入口：见 README（uvicorn 以工厂模式加载 app_factory）。"""

from __future__ import annotations

from fastapi import FastAPI

from app.routers import ledger


def app_factory() -> FastAPI:
    app = FastAPI(title="会员空间平台 · 合同台账对账", version="1.0.0")
    app.include_router(ledger.router)
    return app