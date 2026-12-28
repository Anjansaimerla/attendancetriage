"""Red-Green-Refactor tests exposing codebase anomalies."""

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import app as app_module
import graph as graph_module
from graph import _build_review_packet
from guardrails import apply_output_guardrail


def test_condonation_fallback_is_human_readable_not_raw_json():
    """Anomaly 1: Condonation output fallback should not dump raw JSON braces."""
    condonation_payload = [
        {
            "found": True,
            "student_id": "STU003",
            "scope": "overall",
            "as_of": "2026-12-20T18:00:00+05:30",
            "eligible_for_condonation": True,
            "eligibility_tier": "SPECIAL_DEAN_COMMITTEE_EXCEPTION",
            "special_dean_committee_exception": True,
            "reason": "Attendance is below 65.0%.",
            "overall_snapshot": {
                "attended": 50,
                "held": 96,
                "percentage": 52.08,
                "risk_status": "CRITICAL_UNRECOVERABLE",
            },
        }
    ]
    hallucinated = "Your attendance is 71.0%, STANDARD_CONDONATION."
    res = apply_output_guardrail(hallucinated, condonation_payload, "Check condonation")
    assert res.fallback_triggered is True
    assert "{" not in res.text and "}" not in res.text
    assert "SPECIAL_DEAN_COMMITTEE_EXCEPTION" in res.text
    assert "52.08%" in res.text


def test_build_review_packet_ignores_stale_prior_turn_tool_message():
    """Anomaly 2: _build_review_packet must only inspect the current turn's ToolMessages."""
    messages = [
        HumanMessage(content="Check condonation for STU006"),
        ToolMessage(
            content='{"found": true, "student_id": "STU006", "as_of": "2026-12-20T18:00:00+05:30", "eligible_for_condonation": true, "eligibility_tier": "STANDARD_CONDONATION", "special_dean_committee_exception": false}',
            name="check_condonation_eligibility",
            tool_call_id="tc1",
        ),
        AIMessage(content="Drafted packet for STU006."),
        HumanMessage(content="Thanks, what is my attendance in CS501?"),
        ToolMessage(
            content='{"found": true, "student_id": "STU006", "as_of": "2026-12-20T18:00:00+05:30"}',
            name="get_attendance_status",
            tool_call_id="tc2",
        ),
    ]
    pkt = _build_review_packet(messages, "Summary")
    assert pkt is None


def test_thread_id_student_lock_persists_across_restarts(tmp_path, monkeypatch):
    """thread_id bound to STU001 rejects STU002 with 403 even after app restart."""

    class _FakeLLM:
        def bind_tools(self, _tools):
            return self

        async def ainvoke(self, _messages):
            return AIMessage(content="Attendance checked.")

    monkeypatch.setenv("CHECKPOINT_DB_PATH", str(tmp_path / "cp.sqlite"))
    monkeypatch.setattr(graph_module, "get_groq_llm", lambda: _FakeLLM())

    # First server lifecycle: bind thread_id to STU001
    with TestClient(app_module.app) as client:
        r1 = client.post(
            "/chat",
            json={"message": "Hello", "role": "student", "student_id": "STU001"},
        )
        assert r1.status_code == 200
        tid = r1.json()["thread_id"]

    # Simulated restart: new TestClient against same SQLite DB
    with TestClient(app_module.app) as client2:
        bad = client2.post(
            "/chat",
            json={
                "message": "Hello",
                "thread_id": tid,
                "role": "student",
                "student_id": "STU002",
            },
        )
        assert bad.status_code == 403
        assert "STU001" in bad.json()["detail"]

        # Same student on the same thread_id still succeeds
        ok = client2.post(
            "/chat",
            json={
                "message": "Hello again",
                "thread_id": tid,
                "role": "student",
                "student_id": "STU001",
            },
        )
        assert ok.status_code == 200
