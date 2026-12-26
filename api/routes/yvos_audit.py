"""YourVoiceOS audit log (fork, add-only): who did what in the workspace.

Read-only for everyone: entries are written by ``api/services/yvos/audit.py``
and there is no route that changes or removes one. Owners and admins only, and
always limited to the caller's selected workspace.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from api.db.models import UserModel
from api.db.yvos_audit_client import yvos_audit_db
from api.routes.yvos_analytics import _range
from api.services.authz.context import AuthContext, get_auth_context, require
from api.services.authz.permissions import Perm
from api.services.yvos.audit import record_export
from api.services.yvos.audit_rules import ACTIONS, MODULES

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])

MAX_EXPORT_ROWS = 20_000
PLATFORM_ADMIN = "platform_admin"
SOURCES = {
    "dashboard": "Dashboard",
    "api_key": "API key",
    "mcp": "AI assistant (MCP)",
    "ai_builder": "AI builder",
    "support_login": "Support login",
    PLATFORM_ADMIN: "Platform admin",
}


class AuditOption(BaseModel):
    value: str
    label: str


class AuditFilters(BaseModel):
    users: list[AuditOption]
    modules: list[AuditOption]
    actions: list[AuditOption]


class AuditEntry(BaseModel):
    id: int
    created_at: datetime
    module: str
    module_label: str
    action: str
    action_label: str
    resource_id: str | None
    resource_name: str | None
    # None for something a platform admin did, unless you are one yourself.
    user_id: int | None
    user_email: str | None
    source: str
    source_label: str
    api_key_prefix: str | None


class AuditPage(BaseModel):
    items: list[AuditEntry]
    total: int
    page: int
    page_size: int


class AuditChange(BaseModel):
    field: str
    before: str | None = None
    after: str | None = None
    secret: bool = False


class AuditEntryDetail(AuditEntry):
    ip_address: str | None
    user_agent: str | None
    changes: list[AuditChange]


class AuditExport(BaseModel):
    id: int
    created_at: datetime
    user_email: str | None
    rows: int
    filters: dict


class AuditExports(BaseModel):
    items: list[AuditExport]


def _entry_fields(row, viewer: UserModel) -> dict:
    hidden = row.source == PLATFORM_ADMIN and not viewer.is_superuser
    return {
        "id": row.id,
        "created_at": row.created_at,
        "module": row.module,
        "module_label": MODULES.get(row.module, row.module),
        "action": row.action,
        "action_label": ACTIONS.get(row.action, row.action),
        "resource_id": row.resource_id,
        "resource_name": row.resource_name,
        "user_id": None if hidden else row.user_id,
        "user_email": None if hidden else row.user_email,
        "source": row.source,
        "source_label": SOURCES.get(row.source, row.source),
        "api_key_prefix": row.api_key_prefix,
    }


class _Query:
    """The filters shared by the list and the export."""

    def __init__(
        self,
        start: str = Query(..., description="First day, YYYY-MM-DD (inclusive)"),
        end: str = Query(..., description="Last day, YYYY-MM-DD (inclusive)"),
        timezone: str = Query("UTC", description="IANA timezone, e.g. Asia/Kolkata"),
        search: str | None = Query(None, max_length=200, description="Name or ID"),
        user_id: int | None = Query(None, ge=1, le=2**31 - 1),
        module: str | None = Query(None),
        action: str | None = Query(None),
    ):
        start_at, end_at, self.timezone = _range(start, end, timezone)
        if module and module not in MODULES:
            raise HTTPException(status_code=400, detail="Unknown module")
        if action and action not in ACTIONS:
            raise HTTPException(status_code=400, detail="Unknown action")
        self.where = {
            "start": start_at,
            "end": end_at,
            "search": search,
            "user_id": user_id,
            "module": module,
            "action": action,
        }
        self.typed = {
            "start": start,
            "end": end,
            "timezone": timezone,
            "search": search,
            "user_id": user_id,
            "module": module,
            "action": action,
        }


@router.get("", response_model=AuditPage)
async def list_audit_logs(
    query: _Query = Depends(),
    page: int = Query(1, ge=1, le=100_000),
    page_size: int = Query(20, ge=1, le=100),
    context: AuthContext = Depends(get_auth_context),
    user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> AuditPage:
    rows, total = await yvos_audit_db.page(
        context.organization_id,
        limit=page_size,
        offset=(page - 1) * page_size,
        hide_platform_admins=not user.is_superuser,
        **query.where,
    )
    return AuditPage(
        items=[AuditEntry(**_entry_fields(r, user)) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/filters", response_model=AuditFilters)
async def audit_log_filters(
    context: AuthContext = Depends(get_auth_context),
    user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> AuditFilters:
    people = await yvos_audit_db.people(
        context.organization_id, include_platform_admins=bool(user.is_superuser)
    )
    modules = {k: v for k, v in MODULES.items() if k != "platform" or user.is_superuser}
    return AuditFilters(
        users=[AuditOption(value=str(i), label=e or f"User {i}") for i, e in people],
        modules=[AuditOption(value=k, label=v) for k, v in modules.items()],
        actions=[AuditOption(value=k, label=v) for k, v in ACTIONS.items()],
    )


@router.get("/exports", response_model=AuditExports)
async def list_audit_exports(
    context: AuthContext = Depends(get_auth_context),
    user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> AuditExports:
    """The last 50 downloads of the log: who, when and with which filters."""
    rows, _ = await yvos_audit_db.page(
        context.organization_id,
        limit=50,
        offset=0,
        module="audit_logs",
        action="exported",
    )
    return AuditExports(
        items=[
            AuditExport(
                id=r.id,
                created_at=r.created_at,
                user_email=r.user_email,
                rows=int((r.meta or {}).get("rows") or 0),
                filters=(r.meta or {}).get("filters") or {},
            )
            for r in rows
        ]
    )


def _cell(value) -> str:
    """Spreadsheet-safe text: a leading = + - @ would run as a formula."""
    value = "" if value is None else str(value)
    return f"'{value}" if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


@router.get("/export.csv", response_class=StreamingResponse)
async def export_audit_logs(
    query: _Query = Depends(),
    context: AuthContext = Depends(get_auth_context),
    user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> StreamingResponse:
    """The filtered log as a spreadsheet file, newest first."""
    rows, _ = await yvos_audit_db.page(
        context.organization_id,
        limit=MAX_EXPORT_ROWS,
        offset=0,
        hide_platform_admins=not user.is_superuser,
        **query.where,
    )
    zone = ZoneInfo(query.timezone)
    out = io.StringIO()
    out.write("\ufeff")  # So Excel reads names in Indian languages correctly.
    writer = csv.writer(out)
    writer.writerow(
        ["Date & time", "Name", "ID", "Module", "Action", "Done by", "Via", "Changes"]
    )
    for row in rows:
        entry = _entry_fields(row, user)
        writer.writerow(
            _cell(v)
            for v in (
                row.created_at.astimezone(zone).strftime("%Y-%m-%d %H:%M:%S"),
                row.resource_name,
                row.resource_id,
                entry["module_label"],
                entry["action_label"],
                entry["user_email"] or entry["source_label"],
                entry["source_label"],
                "; ".join(c["field"] for c in row.changes or []),
            )
        )
    await record_export(user, context.organization_id, query.typed, len(rows))
    name = f"audit-logs-{query.typed['start']}-to-{query.typed['end']}.csv"
    return StreamingResponse(
        iter([out.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/{log_id}", response_model=AuditEntryDetail)
async def get_audit_log(
    log_id: int,
    context: AuthContext = Depends(get_auth_context),
    user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> AuditEntryDetail:
    row = (
        await yvos_audit_db.get(context.organization_id, log_id)
        if 0 < log_id < 2**63
        else None
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    entry = _entry_fields(row, user)
    hidden = row.source == PLATFORM_ADMIN and not user.is_superuser
    return AuditEntryDetail(
        **entry,
        ip_address=None if hidden else row.ip_address,
        user_agent=None if hidden else row.user_agent,
        changes=[AuditChange(**c) for c in row.changes or []],
    )
