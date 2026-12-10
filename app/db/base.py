"""基类与统一业务字段：id(UUID)/org_id/site_id/created_at/created_by/updated_at/deleted_at。"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import DateTime, MetaData, String, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Base(DeclarativeBase):
    # schema 由连接级 search_path 决定（app/db/schema.py），模型层不写死任何 schema
    metadata = MetaData()


class OrgScopedMixin:
    """统一业务字段 + 软删除。org_id 是租户隔离键，查询一律带它。"""

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=utcnow
    )
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_label: Mapped[str | None] = mapped_column(String(64), nullable=True)


def org_filter(model, org_id: uuid.UUID):
    """租户隔离 + 软删除过滤，所有业务查询都必须经过它。"""
    return (model.org_id == org_id, model.deleted_at.is_(None))
