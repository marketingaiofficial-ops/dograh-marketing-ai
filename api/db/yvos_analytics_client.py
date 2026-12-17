"""YourVoiceOS analytics (add-on): read the per-call rows a report is built from.

One SQL statement per period. JSON fields are picked out in Postgres so the
large columns (`logs`, `usage_info`) never leave the database whole: only the
per-turn latency numbers, TTFB numbers, tool-call names and error count are
returned for each call.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import text

from api.db import db_client

# A hard ceiling so a very wide range cannot load an unbounded result set.
MAX_ROWS = 50_000

_SQL = """
SELECT
    wr.id,
    wr.workflow_id,
    w.name AS workflow_name,
    wr.definition_id,
    wr.created_at,
    wr.call_type::text AS call_type,
    wr.mode,
    wr.campaign_id,
    wr.usage_info ->> 'call_duration_seconds' AS duration,
    wr.cost_info ->> 'dograh_token_usage' AS tokens,
    wr.gathered_context AS context,
    wr.annotations AS annotations,
    ev.latencies,
    ev.stt_ttfb,
    ev.llm_ttfb,
    ev.tts_ttfb,
    ev.tools,
    ev.errors
FROM workflow_runs wr
JOIN workflows w ON w.id = wr.workflow_id
LEFT JOIN LATERAL (
    SELECT
        array_agg((e -> 'payload' ->> 'latency_seconds')::float)
            FILTER (WHERE e ->> 'type' = 'rtf-latency-measured'
                    AND e -> 'payload' ->> 'latency_seconds' IS NOT NULL) AS latencies,
        array_agg((e -> 'payload' ->> 'ttfb_seconds')::float)
            FILTER (WHERE e ->> 'type' = 'rtf-ttfb-metric'
                    AND e -> 'payload' ->> 'kind' = 'stt'
                    AND e -> 'payload' ->> 'ttfb_seconds' IS NOT NULL) AS stt_ttfb,
        array_agg((e -> 'payload' ->> 'ttfb_seconds')::float)
            FILTER (WHERE e ->> 'type' = 'rtf-ttfb-metric'
                    AND coalesce(e -> 'payload' ->> 'kind', 'llm') = 'llm'
                    AND e -> 'payload' ->> 'ttfb_seconds' IS NOT NULL) AS llm_ttfb,
        array_agg((e -> 'payload' ->> 'ttfb_seconds')::float)
            FILTER (WHERE e ->> 'type' = 'rtf-ttfb-metric'
                    AND e -> 'payload' ->> 'kind' = 'tts'
                    AND e -> 'payload' ->> 'ttfb_seconds' IS NOT NULL) AS tts_ttfb,
        array_agg(
            coalesce(e -> 'payload' ->> 'function_name', 'unknown') || '|' ||
            CASE WHEN lower(left(coalesce(e -> 'payload' ->> 'result', ''), 300))
                      LIKE '%error%' THEN '1' ELSE '0' END
        ) FILTER (WHERE e ->> 'type' = 'rtf-function-call-end') AS tools,
        count(*) FILTER (WHERE e ->> 'type' = 'rtf-pipeline-error') AS errors
    FROM json_array_elements(
        CASE WHEN json_typeof(wr.logs -> 'realtime_feedback_events') = 'array'
             THEN wr.logs -> 'realtime_feedback_events'
             ELSE '[]'::json END
    ) AS e
) ev ON TRUE
WHERE w.organization_id = :org_id
  AND wr.created_at >= :start_utc
  AND wr.created_at < :end_utc
  {extra}
ORDER BY wr.created_at
LIMIT :limit
"""


async def fetch_analytics_rows(
    *,
    organization_id: int,
    start_utc: datetime,
    end_utc: datetime,
    workflow_id: Optional[int] = None,
    scope: str = "calls",
    call_type: Optional[str] = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Return (rows, truncated), always filtered to ``organization_id``.

    ``scope`` is "calls" (every voice channel) or "chats" (text chats).
    """
    extra: list[str] = []
    params: dict[str, Any] = {
        "org_id": organization_id,
        "start_utc": start_utc,
        "end_utc": end_utc,
        "limit": MAX_ROWS + 1,
    }
    if scope == "chats":
        extra.append("AND wr.mode = 'textchat'")
    else:
        extra.append("AND wr.mode <> 'textchat'")
    if workflow_id is not None:
        extra.append("AND wr.workflow_id = :workflow_id")
        params["workflow_id"] = workflow_id
    if call_type in ("inbound", "outbound"):
        extra.append("AND wr.call_type::text = :call_type")
        params["call_type"] = call_type

    sql = text(_SQL.replace("{extra}", "\n  ".join(extra)))
    async with db_client.async_session() as session:
        result = await session.execute(sql, params)
        raw = [dict(r) for r in result.mappings().all()]
    return raw[:MAX_ROWS], len(raw) > MAX_ROWS
