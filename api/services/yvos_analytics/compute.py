"""Pure aggregation for the analytics report: rows in, JSON-ready dict out.

Kept free of database and web code so every number can be unit-tested.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional
from zoneinfo import ZoneInfo

# ---------------------------------------------------------------------------
# Row
# ---------------------------------------------------------------------------


@dataclass
class RunRow:
    id: int
    workflow_id: int
    workflow_name: str
    definition_id: Optional[int]
    created_at: datetime
    call_type: str
    mode: str
    campaign_id: Optional[int] = None
    duration: Optional[float] = None
    tokens: Optional[float] = None
    context: dict = field(default_factory=dict)
    annotations: dict = field(default_factory=dict)
    latencies: list = field(default_factory=list)  # seconds, one per turn
    stt_ttfb: list = field(default_factory=list)
    llm_ttfb: list = field(default_factory=list)
    tts_ttfb: list = field(default_factory=list)
    tools: list = field(default_factory=list)  # (name, failed)
    errors: int = 0


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

NOT_CONNECTED_STATUSES = {"failed", "busy", "no-answer", "canceled", "error"}
VOICEMAIL_REASONS = {"voicemail_detected", "voicemail"}
TRANSFER_REASONS = {"call_transferred", "transfer_call"}
ERROR_REASONS = {"pipeline_error", "unexpected_error", "error", "failed"}
WEB_MODES = {"webrtc", "smallwebrtc"}

REASON_LABELS = {
    "user_hangup": "Caller hung up",
    "end_call": "Agent ended call",
    "call_transferred": "Transferred",
    "transfer_call": "Transferred",
    "voicemail_detected": "Voicemail",
    "user_idle_max_duration_exceeded": "Caller silent (idle)",
    "call_duration_exceeded": "Max duration reached",
    "system_cancelled": "Cancelled by system",
    "unexpected_error": "Error",
    "pipeline_error": "Error",
    "no-answer": "No answer",
    "busy": "Busy",
    "failed": "Failed to connect",
    "canceled": "Cancelled",
    "error": "Error",
    "completed": "Completed",
    "unknown": "Unknown",
}

CHANNEL_LABELS = {
    "vobiz": "Vobiz",
    "twilio": "Twilio",
    "plivo": "Plivo",
    "vonage": "Vonage",
    "exotel": "Exotel",
    "telnyx": "Telnyx",
    "cloudonix": "Cloudonix",
    "ari": "Asterisk (ARI)",
    "whatsapp": "WhatsApp",
    "dial": "Dial",
    "webrtc": "Web call",
    "smallwebrtc": "Web call",
    "textchat": "Text chat",
}

# gathered_context keys Dograh writes for its own bookkeeping. Everything else
# that is a short scalar is treated as a field the agent extracted.
SYSTEM_CONTEXT_KEYS = {
    "call_disposition",
    "mapped_call_disposition",
    "call_status",
    "call_tags",
    "nodes_visited",
    "agent_visits",
    "tool_results",
    "answer_supervisor",
    "extracted_variables",
    "final_extraction",
    "call_id",
    "sip_call_id",
    "trace_url",
    "trigger_uuid",
    "error",
    "provider",
    "call_recovery_token",
    "call_initiation_uncertain",
    "llm_fallback_metrics",
    "greeting_override",
    "model_configuration_override",
    "customer_phone_number",
    "caller_number",
    "called_number",
    "phone_number",
    "external_pbx_transferred",
    "transfer_result",
    "transfer_state",
    "campaign_id",
    "workflow_run_id",
    "organization_id",
}
SYSTEM_CONTEXT_PREFIXES = ("tag_", "telephony_", "transfer_", "ext_", "sip_", "_")

SENTIMENTS = ("positive", "neutral", "negative")


def _lower(value: Any) -> str:
    return str(value).strip().lower() if value not in (None, "") else ""


def end_reason(row: RunRow) -> str:
    ctx = row.context
    raw = _lower(ctx.get("call_disposition"))
    status = _lower(ctx.get("call_status"))
    if raw:
        return raw
    if status:
        return status
    return "unknown"


def is_transferred(row: RunRow) -> bool:
    ctx = row.context
    return (
        end_reason(row) in TRANSFER_REASONS
        or _lower(ctx.get("mapped_call_disposition")) == "xfer"
        or bool(ctx.get("external_pbx_transferred"))
    )


def is_voicemail(row: RunRow) -> bool:
    mapped = _lower(row.context.get("mapped_call_disposition"))
    return end_reason(row) in VOICEMAIL_REASONS or "voicemail" in mapped


def is_error(row: RunRow) -> bool:
    return end_reason(row) in ERROR_REASONS or _lower(
        row.context.get("call_status")
    ) in {"failed", "error"}


def is_connected(row: RunRow) -> bool:
    if _lower(row.context.get("call_status")) in NOT_CONNECTED_STATUSES:
        return False
    if end_reason(row) in NOT_CONNECTED_STATUSES:
        return False
    return (row.duration or 0) > 0


def call_kind(row: RunRow) -> str:
    if row.mode in WEB_MODES:
        return "web"
    if row.mode == "textchat":
        return "chat"
    return row.call_type if row.call_type in ("inbound", "outbound") else "outbound"


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value > 0
    return _lower(value) in {"true", "yes", "y", "1", "success", "successful", "booked"}


@dataclass
class SuccessRule:
    """How a call is judged successful.

    auto: connected, lasted at least ``min_seconds``, not voicemail, not an error.
    dispositions: the call's disposition is one of ``values``.
    field: the extracted field ``field`` is truthy (yes/true/1/booked).
    """

    mode: str = "auto"
    values: tuple = ()
    field: str = ""
    min_seconds: int = 30

    def describe(self) -> str:
        if self.mode == "dispositions" and self.values:
            return "Disposition is " + ", ".join(self.values)
        if self.mode == "field" and self.field:
            return f'Extracted field "{self.field}" is yes/true'
        return (
            f"Connected, lasted at least {self.min_seconds}s, "
            "not voicemail and no error"
        )

    def __call__(self, row: RunRow) -> bool:
        if self.mode == "dispositions" and self.values:
            wanted = {v.lower() for v in self.values}
            return (
                _lower(row.context.get("mapped_call_disposition")) in wanted
                or end_reason(row) in wanted
            )
        if self.mode == "field" and self.field:
            value = extracted_fields(row).get(self.field)
            return value is not None and _truthy(value)
        return (
            is_connected(row)
            and not is_voicemail(row)
            and not is_error(row)
            and (row.duration or 0) >= self.min_seconds
        )


def qa_result(row: RunRow) -> tuple[Optional[float], Optional[str]]:
    """(score 1-10, sentiment) from the QA node's annotations, if QA ran."""
    scores: list[float] = []
    sentiment: Optional[str] = None
    for key, value in (row.annotations or {}).items():
        if not str(key).startswith("qa_") or not isinstance(value, dict):
            continue
        for node in (value.get("node_results") or {}).values():
            if not isinstance(node, dict):
                continue
            score = node.get("score")
            if isinstance(score, (int, float)) and not isinstance(score, bool):
                scores.append(float(score))
            else:
                try:
                    scores.append(float(str(score)))
                except (TypeError, ValueError):
                    pass
            s = _lower(node.get("overall_sentiment"))
            if s in SENTIMENTS:
                # A negative anywhere in the call wins; otherwise keep the first.
                if sentiment is None or s == "negative":
                    sentiment = s
    score = round(sum(scores) / len(scores), 2) if scores else None
    return score, sentiment


def extracted_fields(row: RunRow) -> dict[str, Any]:
    out: dict[str, Any] = {}
    ctx = row.context or {}
    nested = ctx.get("extracted_variables")
    sources: list[dict] = [ctx]
    if isinstance(nested, dict):
        sources.append(nested)
    for source in sources:
        for key, value in source.items():
            key = str(key)
            if key in SYSTEM_CONTEXT_KEYS or key.startswith(SYSTEM_CONTEXT_PREFIXES):
                continue
            if value is None or value == "":
                continue
            if isinstance(value, (bool, int, float)) or (
                isinstance(value, str) and len(value) <= 500
            ):
                out[key] = value
    return out


# ---------------------------------------------------------------------------
# Statistics helpers
# ---------------------------------------------------------------------------


def percentile(values: list[float], pct: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * pct / 100.0
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def _ms(seconds: Optional[float]) -> Optional[int]:
    return None if seconds is None else int(round(seconds * 1000))


def _rate(part: int, whole: int) -> Optional[float]:
    return round(part * 100.0 / whole, 1) if whole else None


def _avg(values: list[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def peak_concurrency(rows: Iterable[RunRow]) -> int:
    events: list[tuple[datetime, int]] = []
    for row in rows:
        if not row.duration or row.duration <= 0:
            continue
        start = row.created_at
        events.append((start, 1))
        events.append((start + timedelta(seconds=row.duration), -1))
    # Ends sort before starts at the same instant.
    events.sort(key=lambda e: (e[0], e[1]))
    peak = current = 0
    for _, delta in events:
        current += delta
        peak = max(peak, current)
    return peak


# ---------------------------------------------------------------------------
# Buckets
# ---------------------------------------------------------------------------


def _bucket_start(local: datetime, bucket: str) -> datetime:
    if bucket == "hour":
        return local.replace(minute=0, second=0, microsecond=0)
    day = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if bucket == "week":
        return day - timedelta(days=day.weekday())
    if bucket == "month":
        return day.replace(day=1)
    return day


def _next_bucket(value: datetime, bucket: str, tz: ZoneInfo) -> datetime:
    if bucket == "hour":
        # Step in UTC so DST changes neither skip nor repeat an hour.
        return (value.astimezone(timezone.utc) + timedelta(hours=1)).astimezone(tz)
    if bucket == "week":
        nxt = value.replace(tzinfo=None) + timedelta(days=7)
    elif bucket == "month":
        year = value.year + (1 if value.month == 12 else 0)
        month = 1 if value.month == 12 else value.month + 1
        nxt = value.replace(tzinfo=None, year=year, month=month, day=1)
    else:
        nxt = value.replace(tzinfo=None) + timedelta(days=1)
    return nxt.replace(tzinfo=tz)


def pick_bucket(start: datetime, end: datetime) -> str:
    span = end - start
    if span <= timedelta(days=2):
        return "hour"
    if span <= timedelta(days=62):
        return "day"
    if span <= timedelta(days=400):
        return "week"
    return "month"


def bucket_keys(start: datetime, end: datetime, bucket: str, tz: ZoneInfo) -> list[str]:
    keys: list[str] = []
    cursor = _bucket_start(start.astimezone(tz), bucket)
    end_local = end.astimezone(tz)
    while cursor < end_local and len(keys) < 2000:
        keys.append(cursor.isoformat())
        cursor = _next_bucket(cursor, bucket, tz)
    return keys


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def kpis(rows: list[RunRow], success: SuccessRule) -> dict[str, Any]:
    total = len(rows)
    connected = [r for r in rows if is_connected(r)]
    successful = sum(1 for r in rows if success(r))
    durations = [r.duration for r in connected if r.duration]
    latencies = [x for r in rows for x in r.latencies]
    qa = [qa_result(r) for r in rows]
    scores = [s for s, _ in qa if s is not None]
    sentiments = Counter(s for _, s in qa if s)
    rated = sum(sentiments.values())
    tool_calls = sum(len(r.tools) for r in rows)
    tool_failures = sum(1 for r in rows for _, failed in r.tools if failed)
    transfers = sum(1 for r in rows if is_transferred(r))
    voicemails = sum(1 for r in rows if is_voicemail(r))
    errors = sum(1 for r in rows if is_error(r) or r.errors > 0)
    tokens = [r.tokens for r in rows if r.tokens is not None]
    total_seconds = sum(r.duration or 0 for r in rows)
    return {
        "total_calls": total,
        "connected_calls": len(connected),
        "connect_rate": _rate(len(connected), total),
        "successful_calls": successful,
        "success_rate": _rate(successful, total),
        "total_minutes": round(total_seconds / 60.0, 1),
        "avg_duration_seconds": (round(_avg(durations), 1) if durations else None),
        "median_duration_seconds": (
            round(percentile(durations, 50), 1) if durations else None
        ),
        "transfers": transfers,
        "transfer_rate": _rate(transfers, total),
        "voicemails": voicemails,
        "voicemail_rate": _rate(voicemails, total),
        "errors": errors,
        "error_rate": _rate(errors, total),
        "latency_avg_ms": _ms(_avg(latencies)),
        "latency_p50_ms": _ms(percentile(latencies, 50)),
        "latency_p90_ms": _ms(percentile(latencies, 90)),
        "latency_p99_ms": _ms(percentile(latencies, 99)),
        "peak_concurrency": peak_concurrency(rows),
        "qa_scored_calls": len(scores),
        "avg_qa_score": round(_avg(scores), 2) if scores else None,
        "sentiment_rated_calls": rated,
        "positive_sentiment_rate": _rate(sentiments.get("positive", 0), rated),
        "negative_sentiment_rate": _rate(sentiments.get("negative", 0), rated),
        "tool_calls": tool_calls,
        "tool_failures": tool_failures,
        "dograh_tokens": round(sum(tokens), 2) if tokens else None,
    }


def _distribution(counter: Counter, total: int, label=None, limit: int = 0):
    items = counter.most_common(limit or None)
    return [
        {
            "key": key,
            "label": label(key) if label else key,
            "count": count,
            "percentage": _rate(count, total) or 0.0,
        }
        for key, count in items
    ]


DURATION_BUCKETS = [
    ("0-10s", 0, 10),
    ("10-30s", 10, 30),
    ("30s-1m", 30, 60),
    ("1-2m", 60, 120),
    ("2-5m", 120, 300),
    ("5m+", 300, None),
]


def build_report(
    rows: list[RunRow],
    *,
    start: datetime,
    end: datetime,
    tz_name: str,
    bucket: Optional[str] = None,
    success: Optional[SuccessRule] = None,
    previous_rows: Optional[list[RunRow]] = None,
) -> dict[str, Any]:
    tz = ZoneInfo(tz_name)
    success = success or SuccessRule()
    bucket = bucket or pick_bucket(start, end)
    total = len(rows)

    # ---- time series --------------------------------------------------
    series_keys = bucket_keys(start, end, bucket, tz)
    grouped: dict[str, list[RunRow]] = defaultdict(list)
    for row in rows:
        key = _bucket_start(row.created_at.astimezone(tz), bucket).isoformat()
        grouped[key].append(row)
    for key in grouped:
        if key not in series_keys:
            series_keys.append(key)
    series_keys.sort()
    timeseries = []
    for key in series_keys:
        items = grouped.get(key, [])
        lats = [x for r in items for x in r.latencies]
        durations = [r.duration for r in items if r.duration and is_connected(r)]
        ok = sum(1 for r in items if success(r))
        timeseries.append(
            {
                "bucket_start": key,
                "calls": len(items),
                "connected": sum(1 for r in items if is_connected(r)),
                "successful": ok,
                "unsuccessful": len(items) - ok,
                "success_rate": _rate(ok, len(items)),
                "minutes": round(sum(r.duration or 0 for r in items) / 60.0, 2),
                "avg_duration_seconds": (
                    round(_avg(durations), 1) if durations else None
                ),
                "latency_p50_ms": _ms(percentile(lats, 50)),
                "latency_p90_ms": _ms(percentile(lats, 90)),
                "transfers": sum(1 for r in items if is_transferred(r)),
                "voicemails": sum(1 for r in items if is_voicemail(r)),
                "errors": sum(1 for r in items if is_error(r) or r.errors > 0),
            }
        )

    # ---- distributions ------------------------------------------------
    reasons = Counter(end_reason(r) for r in rows)
    dispositions = Counter(
        str(r.context.get("mapped_call_disposition") or "UNKNOWN") for r in rows
    )
    kinds = Counter(call_kind(r) for r in rows)
    channels = Counter(r.mode or "unknown" for r in rows)
    sentiments = Counter(qa_result(r)[1] or "not rated" for r in rows)
    tags = Counter(
        str(tag)
        for r in rows
        for tag in (r.context.get("call_tags") or [])
        if isinstance(r.context.get("call_tags"), list)
    )

    dur_counts = Counter()
    for r in rows:
        if not r.duration:
            continue
        for label, low, high in DURATION_BUCKETS:
            if r.duration >= low and (high is None or r.duration < high):
                dur_counts[label] += 1
                break
    with_duration = sum(dur_counts.values())
    duration_distribution = [
        {
            "key": label,
            "label": label,
            "count": dur_counts.get(label, 0),
            "percentage": _rate(dur_counts.get(label, 0), with_duration) or 0.0,
        }
        for label, _, _ in DURATION_BUCKETS
    ]

    # ---- heatmap (weekday x hour, local time) ---------------------------
    heat = Counter()
    for r in rows:
        local = r.created_at.astimezone(tz)
        heat[(local.weekday(), local.hour)] += 1
    heatmap = [
        {"weekday": d, "hour": h, "count": heat.get((d, h), 0)}
        for d in range(7)
        for h in range(24)
    ]

    # ---- per agent ------------------------------------------------------
    by_agent: dict[int, list[RunRow]] = defaultdict(list)
    for r in rows:
        by_agent[r.workflow_id].append(r)
    agents = []
    for workflow_id, items in by_agent.items():
        k = kpis(items, success)
        agents.append(
            {
                "workflow_id": workflow_id,
                "name": items[0].workflow_name,
                "calls": k["total_calls"],
                "connected": k["connected_calls"],
                "successful": k["successful_calls"],
                "success_rate": k["success_rate"],
                "minutes": k["total_minutes"],
                "avg_duration_seconds": k["avg_duration_seconds"],
                "latency_p50_ms": k["latency_p50_ms"],
                "latency_p90_ms": k["latency_p90_ms"],
                "transfers": k["transfers"],
                "voicemails": k["voicemails"],
                "errors": k["errors"],
                "avg_qa_score": k["avg_qa_score"],
                "versions": len({i.definition_id for i in items if i.definition_id}),
            }
        )
    agents.sort(key=lambda a: a["calls"], reverse=True)

    # ---- latency breakdown -------------------------------------------
    def stats(values: list[float]) -> dict[str, Any]:
        return {
            "samples": len(values),
            "avg_ms": _ms(_avg(values)),
            "p50_ms": _ms(percentile(values, 50)),
            "p90_ms": _ms(percentile(values, 90)),
        }

    latency = {
        "end_to_end": stats([x for r in rows for x in r.latencies]),
        "stt": stats([x for r in rows for x in r.stt_ttfb]),
        "llm": stats([x for r in rows for x in r.llm_ttfb]),
        "tts": stats([x for r in rows for x in r.tts_ttfb]),
    }

    # ---- tools ----------------------------------------------------------
    tool_calls = Counter()
    tool_fail = Counter()
    for r in rows:
        for name, failed in r.tools:
            tool_calls[name] += 1
            if failed:
                tool_fail[name] += 1
    tools = [
        {
            "name": name,
            "calls": count,
            "failures": tool_fail.get(name, 0),
            "failure_rate": _rate(tool_fail.get(name, 0), count),
        }
        for name, count in tool_calls.most_common(25)
    ]

    # ---- where calls end (flow drop-off) --------------------------------
    reached = Counter()
    ended = Counter()
    hangups = Counter()
    for r in rows:
        visited = r.context.get("nodes_visited")
        if not isinstance(visited, list) or not visited:
            continue
        for node in visited:
            reached[str(node)] += 1
        last = str(visited[-1])
        ended[last] += 1
        if end_reason(r) == "user_hangup":
            hangups[last] += 1
    nodes = [
        {
            "node": node,
            "reached": count,
            "ended_here": ended.get(node, 0),
            "hangups_here": hangups.get(node, 0),
            "hangup_rate": _rate(hangups.get(node, 0), count),
        }
        for node, count in reached.most_common(30)
    ]

    # ---- extracted fields (post-call data) ------------------------------
    field_values: dict[str, list[Any]] = defaultdict(list)
    for r in rows:
        for key, value in extracted_fields(r).items():
            field_values[key].append(value)
    fields = []
    for name, values in sorted(
        field_values.items(), key=lambda kv: len(kv[1]), reverse=True
    )[:30]:
        numbers = [
            float(v)
            for v in values
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        ]
        bools = [v for v in values if isinstance(v, bool)]
        if bools and len(bools) == len(values):
            kind = "boolean"
        elif numbers and len(numbers) == len(values):
            kind = "number"
        else:
            kind = "text"
        counter = Counter(
            ("Yes" if v else "No") if isinstance(v, bool) else str(v).strip()[:80]
            for v in values
        )
        distinct = len(counter)
        fields.append(
            {
                "name": name,
                "type": kind,
                "filled": len(values),
                "fill_rate": _rate(len(values), total),
                "distinct_values": distinct,
                "top_values": [
                    {"value": value, "count": count}
                    for value, count in counter.most_common(8)
                ],
                "number_stats": (
                    {
                        "avg": round(_avg(numbers), 2),
                        "min": min(numbers),
                        "max": max(numbers),
                        "sum": round(sum(numbers), 2),
                    }
                    if kind == "number"
                    else None
                ),
            }
        )

    report = {
        "range": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "timezone": tz_name,
            "bucket": bucket,
        },
        "success_rule": {
            "mode": success.mode,
            "description": success.describe(),
            "values": list(success.values),
            "field": success.field,
        },
        "kpis": kpis(rows, success),
        "previous": (
            kpis(previous_rows, success) if previous_rows is not None else None
        ),
        "timeseries": timeseries,
        "end_reasons": _distribution(
            reasons, total, lambda k: REASON_LABELS.get(k, k.replace("_", " "))
        ),
        "dispositions": _distribution(dispositions, total),
        "call_kinds": _distribution(
            kinds,
            total,
            lambda k: {
                "inbound": "Inbound",
                "outbound": "Outbound",
                "web": "Web call",
                "chat": "Text chat",
            }.get(k, k),
        ),
        "channels": _distribution(channels, total, lambda k: CHANNEL_LABELS.get(k, k)),
        "sentiment": _distribution(sentiments, total, lambda k: k.capitalize()),
        "tags": _distribution(tags, total, limit=20),
        "duration_distribution": duration_distribution,
        "heatmap": heatmap,
        "agents": agents,
        "latency": latency,
        "tools": tools,
        "nodes": nodes,
        "fields": fields,
    }
    return report


def runs_csv_rows(rows: list[RunRow], tz_name: str, success: SuccessRule):
    """Rows for the CSV export, one per call, header first."""
    tz = ZoneInfo(tz_name)
    field_names: list[str] = []
    seen = set()
    extracted = []
    for r in rows:
        values = extracted_fields(r)
        extracted.append(values)
        for key in values:
            if key not in seen:
                seen.add(key)
                field_names.append(key)
    field_names = field_names[:40]
    header = [
        "run_id",
        "started_at",
        "agent",
        "call_type",
        "channel",
        "duration_seconds",
        "end_reason",
        "disposition",
        "connected",
        "successful",
        "transferred",
        "voicemail",
        "latency_p50_ms",
        "latency_p90_ms",
        "qa_score",
        "sentiment",
        "tool_calls",
        "errors",
        *field_names,
    ]
    yield header
    for r, values in zip(rows, extracted):
        score, sentiment = qa_result(r)
        yield [
            r.id,
            r.created_at.astimezone(tz).isoformat(),
            r.workflow_name,
            call_kind(r),
            CHANNEL_LABELS.get(r.mode, r.mode),
            r.duration if r.duration is not None else "",
            end_reason(r),
            r.context.get("mapped_call_disposition") or "",
            "yes" if is_connected(r) else "no",
            "yes" if success(r) else "no",
            "yes" if is_transferred(r) else "no",
            "yes" if is_voicemail(r) else "no",
            _ms(percentile(r.latencies, 50)) or "",
            _ms(percentile(r.latencies, 90)) or "",
            score if score is not None else "",
            sentiment or "",
            len(r.tools),
            r.errors,
            *[_csv_safe(values.get(name, "")) for name in field_names],
        ]


def _csv_safe(value: Any) -> Any:
    """Stop spreadsheet apps from running a value as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value
