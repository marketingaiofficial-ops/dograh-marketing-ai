"""YourVoiceOS analytics (add-on): call metrics for the Analytics page.

Read-only. Every query is filtered to the caller's selected workspace.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, time, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from api.db.models import UserModel
from api.services.authz.context import AuthContext, get_auth_context, require
from api.services.authz.permissions import Perm
from api.services.yvos_analytics.compute import SuccessRule
from api.services.yvos_analytics.service import analytics_csv, analytics_report

router = APIRouter(prefix="/analytics", tags=["analytics"])

MAX_RANGE_DAYS = 400


def _range(start: str, end: str, tz_name: str) -> tuple[datetime, datetime, str]:
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(status_code=400, detail="Unknown timezone")
    try:
        start_day = date.fromisoformat(start)
        end_day = date.fromisoformat(end)
    except ValueError:
        raise HTTPException(status_code=400, detail="Dates must be YYYY-MM-DD")
    if end_day < start_day:
        raise HTTPException(status_code=400, detail="End date is before start date")
    if (end_day - start_day).days > MAX_RANGE_DAYS:
        raise HTTPException(
            status_code=400, detail=f"Pick a range of at most {MAX_RANGE_DAYS} days"
        )
    # End date is inclusive: the range runs to the start of the next day.
    start_dt = datetime.combine(start_day, time.min, tzinfo=tz)
    end_dt = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=tz)
    return start_dt, end_dt, tz_name


def _success_rule(
    mode: str, values: Optional[str], field: Optional[str], min_seconds: int
) -> SuccessRule:
    if mode not in ("auto", "dispositions", "field"):
        raise HTTPException(status_code=400, detail="Unknown success rule")
    parsed = tuple(v.strip() for v in (values or "").split(",") if v.strip())[:50]
    return SuccessRule(
        mode=mode,
        values=parsed,
        field=(field or "").strip()[:200],
        min_seconds=max(0, min(min_seconds, 3600)),
    )


def _scope(scope: str) -> str:
    if scope not in ("calls", "chats"):
        raise HTTPException(status_code=400, detail="scope must be calls or chats")
    return scope


@router.get("/report")
async def get_analytics_report(
    start: str = Query(..., description="First day, YYYY-MM-DD (inclusive)"),
    end: str = Query(..., description="Last day, YYYY-MM-DD (inclusive)"),
    timezone: str = Query("UTC", description="IANA timezone, e.g. Asia/Kolkata"),
    workflow_id: Optional[int] = Query(None),
    scope: str = Query("calls"),
    call_type: Optional[str] = Query(None, description="inbound or outbound"),
    bucket: Optional[str] = Query(None, description="hour, day, week or month"),
    compare: bool = Query(True, description="Also compute the previous period"),
    success_mode: str = Query("auto"),
    success_values: Optional[str] = Query(None, description="Comma separated"),
    success_field: Optional[str] = Query(None),
    success_min_seconds: int = Query(30),
    user: UserModel = Depends(require(Perm.CALLS_READ)),
    context: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    if not user.selected_organization_id:
        raise HTTPException(status_code=400, detail="No organization selected")
    if bucket is not None and bucket not in ("hour", "day", "week", "month"):
        raise HTTPException(status_code=400, detail="Unknown bucket")
    start_dt, end_dt, tz_name = _range(start, end, timezone)
    if bucket == "hour" and (end_dt - start_dt) > timedelta(days=31):
        bucket = "day"
    return await analytics_report(
        user.selected_organization_id,
        start_dt,
        end_dt,
        tz_name=tz_name,
        workflow_id=workflow_id,
        scope=_scope(scope),
        call_type=call_type,
        bucket=bucket,
        success=_success_rule(
            success_mode, success_values, success_field, success_min_seconds
        ),
        compare=compare,
        can_read_content=context.can_read_call_content,
    )


@router.get("/export.csv")
async def export_analytics_csv(
    start: str = Query(...),
    end: str = Query(...),
    timezone: str = Query("UTC"),
    workflow_id: Optional[int] = Query(None),
    scope: str = Query("calls"),
    call_type: Optional[str] = Query(None),
    success_mode: str = Query("auto"),
    success_values: Optional[str] = Query(None),
    success_field: Optional[str] = Query(None),
    success_min_seconds: int = Query(30),
    # The export carries extracted values and QA results: call content.
    user: UserModel = Depends(require(Perm.CALLS_READ, Perm.CALLS_CONTENT_READ)),
):
    if not user.selected_organization_id:
        raise HTTPException(status_code=400, detail="No organization selected")
    start_dt, end_dt, tz_name = _range(start, end, timezone)
    rows = await analytics_csv(
        user.selected_organization_id,
        start_dt,
        end_dt,
        tz_name=tz_name,
        workflow_id=workflow_id,
        scope=_scope(scope),
        call_type=call_type,
        success=_success_rule(
            success_mode, success_values, success_field, success_min_seconds
        ),
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for row in rows:
        writer.writerow(row)
    filename = f"voice-os-calls-{start}-to-{end}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
