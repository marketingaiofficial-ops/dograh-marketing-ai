"""Build an analytics report for one workspace and date range."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from api.db.yvos_analytics_client import fetch_analytics_rows

from .compute import RunRow, SuccessRule, build_report, runs_csv_rows


def _float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _floats(values: Any) -> list[float]:
    return [float(x) for x in (values or []) if x is not None]


def to_run_row(r: dict[str, Any]) -> RunRow:
    tools: list[tuple[str, bool]] = []
    for item in r.get("tools") or []:
        name, _, failed = str(item).rpartition("|")
        tools.append((name or "unknown", failed == "1"))
    context = r.get("context")
    annotations = r.get("annotations")
    return RunRow(
        id=r["id"],
        workflow_id=r["workflow_id"],
        workflow_name=r.get("workflow_name") or f"Agent {r['workflow_id']}",
        definition_id=r.get("definition_id"),
        created_at=r["created_at"],
        call_type=r.get("call_type") or "outbound",
        mode=r.get("mode") or "",
        campaign_id=r.get("campaign_id"),
        duration=_float(r.get("duration")),
        tokens=_float(r.get("tokens")),
        context=context if isinstance(context, dict) else {},
        annotations=annotations if isinstance(annotations, dict) else {},
        latencies=_floats(r.get("latencies")),
        stt_ttfb=_floats(r.get("stt_ttfb")),
        llm_ttfb=_floats(r.get("llm_ttfb")),
        tts_ttfb=_floats(r.get("tts_ttfb")),
        tools=tools,
        errors=int(r.get("errors") or 0),
    )


async def load_rows(
    organization_id: int,
    start: datetime,
    end: datetime,
    *,
    workflow_id: Optional[int],
    scope: str,
    call_type: Optional[str],
) -> tuple[list[RunRow], bool]:
    raw, truncated = await fetch_analytics_rows(
        organization_id=organization_id,
        start_utc=start,
        end_utc=end,
        workflow_id=workflow_id,
        scope=scope,
        call_type=call_type,
    )
    return [to_run_row(r) for r in raw], truncated


# Sections that come from what was said on the call (extracted values, QA,
# tool use, flow path). Members without calls.content.read get them empty.
CONTENT_SECTIONS = ("fields", "tools", "nodes")


def redact_report(report: dict[str, Any]) -> dict[str, Any]:
    for key in CONTENT_SECTIONS:
        report[key] = []
    report["sentiment"] = []
    for k in (report.get("kpis"), report.get("previous")):
        if not k:
            continue
        for name in (
            "qa_scored_calls",
            "avg_qa_score",
            "sentiment_rated_calls",
            "positive_sentiment_rate",
            "negative_sentiment_rate",
            "tool_calls",
            "tool_failures",
        ):
            k[name] = None
    for agent in report.get("agents", []):
        agent["avg_qa_score"] = None
    report["content_hidden"] = True
    return report


async def analytics_report(
    organization_id: int,
    start: datetime,
    end: datetime,
    *,
    tz_name: str,
    workflow_id: Optional[int] = None,
    scope: str = "calls",
    call_type: Optional[str] = None,
    bucket: Optional[str] = None,
    success: Optional[SuccessRule] = None,
    compare: bool = True,
    can_read_content: bool = True,
) -> dict[str, Any]:
    rows, truncated = await load_rows(
        organization_id,
        start,
        end,
        workflow_id=workflow_id,
        scope=scope,
        call_type=call_type,
    )
    previous = None
    if compare:
        span = end - start
        previous, _ = await load_rows(
            organization_id,
            start - span,
            start,
            workflow_id=workflow_id,
            scope=scope,
            call_type=call_type,
        )
    report = build_report(
        rows,
        start=start,
        end=end,
        tz_name=tz_name,
        bucket=bucket,
        success=success,
        previous_rows=previous,
    )
    report["scope"] = scope
    report["truncated"] = truncated
    report["content_hidden"] = False
    if not can_read_content:
        report = redact_report(report)
    return report


async def analytics_csv(
    organization_id: int,
    start: datetime,
    end: datetime,
    *,
    tz_name: str,
    workflow_id: Optional[int] = None,
    scope: str = "calls",
    call_type: Optional[str] = None,
    success: Optional[SuccessRule] = None,
):
    rows, _ = await load_rows(
        organization_id,
        start,
        end,
        workflow_id=workflow_id,
        scope=scope,
        call_type=call_type,
    )
    return runs_csv_rows(rows, tz_name, success or SuccessRule())
