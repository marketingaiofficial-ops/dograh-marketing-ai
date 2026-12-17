"""YourVoiceOS analytics add-on: aggregation, database query and route guards."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from api.db.models import OrganizationModel, UserModel, WorkflowModel, WorkflowRunModel
from api.enums import WorkflowRunMode
from api.routes.yvos_analytics import _range, _success_rule
from api.services.yvos_analytics.compute import (
    RunRow,
    SuccessRule,
    bucket_keys,
    build_report,
    extracted_fields,
    is_connected,
    is_transferred,
    is_voicemail,
    peak_concurrency,
    percentile,
    pick_bucket,
    qa_result,
    runs_csv_rows,
)
from api.services.yvos_analytics.service import analytics_report, to_run_row

T0 = datetime(2026, 12, 10, 6, 0, tzinfo=UTC)


def row(i=1, **kw):
    base = dict(
        id=i,
        workflow_id=kw.pop("workflow_id", 1),
        workflow_name=kw.pop("workflow_name", "Aria"),
        definition_id=kw.pop("definition_id", 11),
        created_at=kw.pop("created_at", T0),
        call_type=kw.pop("call_type", "outbound"),
        mode=kw.pop("mode", "vobiz"),
    )
    base.update(kw)
    return RunRow(**base)


# ---------------------------------------------------------------------------
# classification
# ---------------------------------------------------------------------------


def test_connected_needs_duration_and_a_connected_status():
    assert is_connected(row(duration=12, context={"call_disposition": "user_hangup"}))
    assert not is_connected(row(duration=0))
    assert not is_connected(row(duration=None))
    assert not is_connected(row(duration=5, context={"call_status": "no-answer"})), (
        "a no-answer call is not connected even if a duration was stored"
    )
    assert not is_connected(row(duration=5, context={"call_disposition": "busy"}))


def test_transfer_and_voicemail_detection():
    assert is_transferred(row(context={"call_disposition": "call_transferred"}))
    assert is_transferred(row(context={"mapped_call_disposition": "XFER"}))
    assert is_transferred(row(context={"external_pbx_transferred": True}))
    assert not is_transferred(row(context={"call_disposition": "end_call"}))
    assert is_voicemail(row(context={"call_disposition": "voicemail_detected"}))
    assert is_voicemail(row(context={"mapped_call_disposition": "VOICEMAIL"}))


def test_default_success_rule():
    rule = SuccessRule()
    assert rule(row(duration=45, context={"call_disposition": "end_call"}))
    assert not rule(row(duration=10, context={"call_disposition": "end_call"}))
    assert not rule(
        row(duration=60, context={"call_disposition": "voicemail_detected"})
    )
    assert not rule(row(duration=60, context={"call_disposition": "pipeline_error"}))


def test_disposition_and_field_success_rules():
    by_disp = SuccessRule(mode="dispositions", values=("BOOKED", "xfer"))
    assert by_disp(row(context={"mapped_call_disposition": "BOOKED"}))
    assert by_disp(row(context={"mapped_call_disposition": "XFER"}))
    assert not by_disp(row(context={"mapped_call_disposition": "NI"}))

    by_field = SuccessRule(mode="field", field="appointment_booked")
    assert by_field(row(context={"appointment_booked": True}))
    assert by_field(row(context={"appointment_booked": "Yes"}))
    assert by_field(
        row(context={"extracted_variables": {"appointment_booked": "true"}})
    )
    assert not by_field(row(context={"appointment_booked": "no"}))
    assert not by_field(row(context={}))


def test_qa_result_reads_score_and_sentiment():
    annotations = {
        "qa_node1": {
            "node_results": {
                "a": {"score": 8, "overall_sentiment": "positive"},
                "b": {"score": "6", "overall_sentiment": "negative"},
            }
        },
        "integration_x": {"node_results": {"z": {"score": 1}}},
        "qa_broken": {"error": "no_api_key", "node_results": {}},
    }
    score, sentiment = qa_result(row(annotations=annotations))
    assert score == 7.0
    assert sentiment == "negative"
    assert qa_result(row()) == (None, None)


def test_extracted_fields_skip_dograh_bookkeeping():
    ctx = {
        "call_disposition": "end_call",
        "mapped_call_disposition": "BOOKED",
        "nodes_visited": ["Start"],
        "call_tags": ["x"],
        "tag_hot": "hot",
        "telephony_sip_code": 200,
        "customer_name": "Asha",
        "budget": 25000,
        "interested": True,
        "notes": "x" * 600,
        "empty": "",
        "extracted_variables": {"city": "Pune"},
    }
    assert extracted_fields(row(context=ctx)) == {
        "customer_name": "Asha",
        "budget": 25000,
        "interested": True,
        "city": "Pune",
    }


# ---------------------------------------------------------------------------
# statistics
# ---------------------------------------------------------------------------


def test_percentile_interpolates():
    assert percentile([], 50) is None
    assert percentile([2.0], 90) == 2.0
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == pytest.approx(9.1)


def test_peak_concurrency_counts_overlaps_only():
    rows = [
        row(1, created_at=T0, duration=60),
        row(2, created_at=T0 + timedelta(seconds=30), duration=60),
        row(3, created_at=T0 + timedelta(seconds=60), duration=10),  # starts as 1 ends
        row(4, created_at=T0 + timedelta(hours=1), duration=5),
        row(5, created_at=T0, duration=0),
    ]
    assert peak_concurrency(rows) == 2


def test_bucket_choice_and_keys_follow_the_timezone():
    start = datetime(2026, 12, 1, tzinfo=ZoneInfo("Asia/Kolkata"))
    assert pick_bucket(start, start + timedelta(days=1)) == "hour"
    assert pick_bucket(start, start + timedelta(days=30)) == "day"
    assert pick_bucket(start, start + timedelta(days=120)) == "week"
    assert pick_bucket(start, start + timedelta(days=500)) == "month"
    keys = bucket_keys(
        start, start + timedelta(days=3), "day", ZoneInfo("Asia/Kolkata")
    )
    assert keys == [
        "2026-12-01T00:00:00+05:30",
        "2026-12-02T00:00:00+05:30",
        "2026-12-03T00:00:00+05:30",
    ]


# ---------------------------------------------------------------------------
# full report
# ---------------------------------------------------------------------------


def _sample_rows():
    ist = ZoneInfo("Asia/Kolkata")
    day1 = datetime(2026, 12, 1, 10, tzinfo=ist).astimezone(UTC)
    day2 = datetime(2026, 12, 2, 18, tzinfo=ist).astimezone(UTC)
    return [
        row(
            1,
            created_at=day1,
            duration=90,
            context={
                "call_disposition": "end_call",
                "mapped_call_disposition": "BOOKED",
                "nodes_visited": ["Greeting", "Book"],
                "call_tags": ["booked"],
                "appointment_booked": True,
            },
            annotations={
                "qa_1": {
                    "node_results": {
                        "whole_call": {"score": 9, "overall_sentiment": "positive"}
                    }
                }
            },
            latencies=[0.8, 1.2],
            llm_ttfb=[0.4],
            tts_ttfb=[0.2],
            stt_ttfb=[0.1],
            tools=[("book_appointment", False)],
        ),
        row(
            2,
            created_at=day1 + timedelta(seconds=30),
            duration=20,
            context={
                "call_disposition": "user_hangup",
                "mapped_call_disposition": "NI",
                "nodes_visited": ["Greeting"],
                "appointment_booked": False,
            },
            latencies=[2.0],
            tools=[("book_appointment", True)],
        ),
        row(
            3,
            created_at=day2,
            duration=0,
            call_type="inbound",
            context={"call_status": "no-answer", "call_disposition": "no-answer"},
        ),
        row(
            4,
            workflow_id=2,
            workflow_name="Support",
            created_at=day2,
            mode="webrtc",
            duration=40,
            context={"call_disposition": "call_transferred"},
            errors=1,
        ),
    ]


def test_build_report_numbers():
    ist = ZoneInfo("Asia/Kolkata")
    start = datetime(2026, 12, 1, tzinfo=ist)
    end = datetime(2026, 12, 4, tzinfo=ist)
    report = build_report(
        _sample_rows(),
        start=start,
        end=end,
        tz_name="Asia/Kolkata",
        previous_rows=[row(9, duration=50, context={"call_disposition": "end_call"})],
    )
    k = report["kpis"]
    assert k["total_calls"] == 4
    assert k["connected_calls"] == 3
    assert k["connect_rate"] == 75.0
    # Call 1 (90s) and call 4 (40s, transferred). The default rule judges the
    # end reason, so call 4's non-fatal pipeline error counts in "errors" only.
    assert k["successful_calls"] == 2
    assert k["total_minutes"] == 2.5
    assert k["transfers"] == 1
    assert k["errors"] == 1
    assert k["latency_p50_ms"] == 1200
    assert k["avg_qa_score"] == 9.0
    assert k["positive_sentiment_rate"] == 100.0
    assert k["tool_calls"] == 2 and k["tool_failures"] == 1
    assert k["peak_concurrency"] == 2
    assert report["previous"]["total_calls"] == 1

    assert report["range"]["bucket"] == "day"
    assert [p["calls"] for p in report["timeseries"]] == [2, 2, 0]

    reasons = {r["key"]: r["count"] for r in report["end_reasons"]}
    assert reasons == {
        "end_call": 1,
        "user_hangup": 1,
        "no-answer": 1,
        "call_transferred": 1,
    }
    kinds = {r["key"]: r["count"] for r in report["call_kinds"]}
    assert kinds == {"outbound": 2, "inbound": 1, "web": 1}

    agents = {a["name"]: a for a in report["agents"]}
    assert agents["Aria"]["calls"] == 3 and agents["Support"]["calls"] == 1

    assert report["latency"]["llm"]["p50_ms"] == 400
    tools = report["tools"][0]
    assert tools == {
        "name": "book_appointment",
        "calls": 2,
        "failures": 1,
        "failure_rate": 50.0,
    }
    nodes = {n["node"]: n for n in report["nodes"]}
    assert nodes["Greeting"]["reached"] == 2
    assert nodes["Greeting"]["hangups_here"] == 1
    assert nodes["Book"]["ended_here"] == 1

    booked = next(f for f in report["fields"] if f["name"] == "appointment_booked")
    assert booked["type"] == "boolean"
    assert {v["value"]: v["count"] for v in booked["top_values"]} == {
        "Yes": 1,
        "No": 1,
    }
    # Heatmap: weekday x hour in local time. 1 Dec 2026 is a Tuesday (1).
    cell = next(c for c in report["heatmap"] if c["weekday"] == 1 and c["hour"] == 10)
    assert cell["count"] == 2


def test_build_report_empty_range():
    start = datetime(2026, 12, 1, tzinfo=UTC)
    report = build_report([], start=start, end=start + timedelta(days=7), tz_name="UTC")
    assert report["kpis"]["total_calls"] == 0
    assert report["kpis"]["success_rate"] is None
    assert len(report["timeseries"]) == 7
    assert report["previous"] is None


def test_csv_rows_escape_formulas():
    rows = [row(1, duration=30, context={"note": "=HYPERLINK(1)", "city": "Pune"})]
    out = list(runs_csv_rows(rows, "UTC", SuccessRule()))
    header, first = out
    assert header[-2:] == ["note", "city"]
    assert first[-2:] == ["'=HYPERLINK(1)", "Pune"]


def test_to_run_row_parses_database_values():
    r = to_run_row(
        {
            "id": 5,
            "workflow_id": 2,
            "workflow_name": None,
            "definition_id": None,
            "created_at": T0,
            "call_type": None,
            "mode": "vobiz",
            "duration": "42",
            "tokens": "bad",
            "context": None,
            "annotations": [],
            "latencies": [0.5, None],
            "tools": ["a|b|1", "x|0"],
            "errors": None,
        }
    )
    assert r.workflow_name == "Agent 2"
    assert r.duration == 42.0 and r.tokens is None
    assert r.context == {} and r.annotations == {}
    assert r.latencies == [0.5]
    assert r.tools == [("a|b", True), ("x", False)]
    assert r.errors == 0


# ---------------------------------------------------------------------------
# route helpers
# ---------------------------------------------------------------------------


def test_range_is_inclusive_and_validated():
    start, end, tz = _range("2026-12-01", "2026-12-01", "Asia/Kolkata")
    assert end - start == timedelta(days=1)
    assert start.utcoffset() == timedelta(hours=5, minutes=30)
    for bad in [
        ("2026-12-02", "2026-12-01", "UTC"),
        ("12/01/2026", "2026-12-01", "UTC"),
        ("2026-12-01", "2026-12-02", "Mars/Base"),
        ("2024-01-01", "2026-12-01", "UTC"),
    ]:
        with pytest.raises(HTTPException) as err:
            _range(*bad)
        assert err.value.status_code == 400


def test_success_rule_parsing():
    rule = _success_rule("dispositions", " BOOKED, XFER ,,", None, 30)
    assert rule.values == ("BOOKED", "XFER")
    assert _success_rule("auto", None, None, -5).min_seconds == 0
    with pytest.raises(HTTPException):
        _success_rule("magic", None, None, 30)


# ---------------------------------------------------------------------------
# database
# ---------------------------------------------------------------------------


def _events(latency, ttfb_llm, tool_result):
    return {
        "realtime_feedback_events": [
            {"type": "rtf-latency-measured", "payload": {"latency_seconds": latency}},
            {
                "type": "rtf-ttfb-metric",
                "payload": {"ttfb_seconds": ttfb_llm, "kind": "llm"},
            },
            # Old runs carry no kind: counted as LLM.
            {"type": "rtf-ttfb-metric", "payload": {"ttfb_seconds": ttfb_llm}},
            {
                "type": "rtf-ttfb-metric",
                "payload": {"ttfb_seconds": 0.3, "kind": "tts"},
            },
            {
                "type": "rtf-function-call-end",
                "payload": {"function_name": "lookup", "result": tool_result},
            },
            {"type": "rtf-pipeline-error", "payload": {"error": "x", "fatal": False}},
            {"type": "rtf-user-transcription", "payload": {"text": "hello"}},
        ]
    }


@pytest.mark.asyncio
@pytest.mark.usefixtures("db_session")
async def test_report_from_database_is_scoped_and_reads_logs(async_session):
    org = OrganizationModel(provider_id="yvos-analytics-org")
    other = OrganizationModel(provider_id="yvos-analytics-other")
    user = UserModel(provider_id="yvos-analytics-user")
    async_session.add_all([org, other, user])
    await async_session.flush()
    mine = WorkflowModel(name="Aria", user_id=user.id, organization_id=org.id)
    theirs = WorkflowModel(name="Other", user_id=user.id, organization_id=other.id)
    async_session.add_all([mine, theirs])
    await async_session.flush()
    when = datetime(2026, 12, 5, 9, tzinfo=UTC)
    async_session.add_all(
        [
            WorkflowRunModel(
                name="r1",
                workflow_id=mine.id,
                mode=WorkflowRunMode.VOBIZ.value,
                created_at=when,
                usage_info={"call_duration_seconds": 75},
                gathered_context={
                    "call_disposition": "end_call",
                    "mapped_call_disposition": "BOOKED",
                    "lead_score": 8,
                },
                logs=_events(1.5, 0.6, "{'status': 'ok'}"),
            ),
            WorkflowRunModel(
                name="r2",
                workflow_id=mine.id,
                mode=WorkflowRunMode.VOBIZ.value,
                created_at=when + timedelta(minutes=5),
                usage_info={"call_duration_seconds": 15},
                gathered_context={"call_disposition": "user_hangup"},
                logs={"realtime_feedback_events": "not-a-list"},
            ),
            # A text chat: excluded from the call dashboard.
            WorkflowRunModel(
                name="chat",
                workflow_id=mine.id,
                mode=WorkflowRunMode.TEXTCHAT.value,
                created_at=when,
                usage_info={"call_duration_seconds": 300},
                gathered_context={},
            ),
            # Another workspace's call: never counted.
            WorkflowRunModel(
                name="other",
                workflow_id=theirs.id,
                mode=WorkflowRunMode.VOBIZ.value,
                created_at=when,
                usage_info={"call_duration_seconds": 500},
                gathered_context={"call_disposition": "end_call"},
            ),
            # Outside the range.
            WorkflowRunModel(
                name="old",
                workflow_id=mine.id,
                mode=WorkflowRunMode.VOBIZ.value,
                created_at=when - timedelta(days=30),
                usage_info={"call_duration_seconds": 500},
                gathered_context={},
            ),
        ]
    )
    await async_session.flush()

    start = datetime(2026, 12, 1, tzinfo=UTC)
    end = datetime(2026, 12, 8, tzinfo=UTC)
    report = await analytics_report(org.id, start, end, tz_name="UTC")
    k = report["kpis"]
    assert k["total_calls"] == 2
    assert k["total_minutes"] == 1.5
    assert k["successful_calls"] == 1
    assert k["latency_p50_ms"] == 1500
    assert k["tool_calls"] == 1 and k["tool_failures"] == 0
    assert k["errors"] == 1
    assert report["latency"]["llm"]["samples"] == 2
    assert report["latency"]["tts"]["p50_ms"] == 300
    assert report["previous"]["total_calls"] == 0
    assert [f["name"] for f in report["fields"]] == ["lead_score"]
    assert report["truncated"] is False

    chats = await analytics_report(org.id, start, end, tz_name="UTC", scope="chats")
    assert chats["kpis"]["total_calls"] == 1

    filtered = await analytics_report(
        org.id, start, end, tz_name="UTC", call_type="inbound"
    )
    assert filtered["kpis"]["total_calls"] == 0

    hidden = await analytics_report(
        org.id, start, end, tz_name="UTC", can_read_content=False
    )
    assert hidden["content_hidden"] is True
    assert hidden["fields"] == [] and hidden["tools"] == []
    assert hidden["kpis"]["tool_calls"] is None
    assert hidden["kpis"]["total_calls"] == 2
