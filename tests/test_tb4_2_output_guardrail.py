"""Tests for TB4-2: PII redaction and scoped numeric grounding."""

from guardrails import apply_output_guardrail


TOOL_PAYLOAD = [
    {
        "found": True,
        "student_id": "STU002",
        "as_of": "2026-12-20T18:00:00+05:30",
        "overall": {
            "attended": 68,
            "held": 96,
            "remaining_scheduled_classes": 40,
            "percentage": 70.83,
            "classes_needed_for_75": 16,
            "risk_status": "AT_RISK_RECOVERABLE",
            "below_65": False,
        },
    }
]


def test_hallucinated_percentage_triggers_fallback():
    hallucinated = (
        "Your attendance is 88.5% (68/96), status SAFE, as of 2026-12-20T18:00:00+05:30."
    )
    res = apply_output_guardrail(hallucinated, TOOL_PAYLOAD, "What is my attendance?")
    assert res.fallback_triggered is True
    assert "88.5%" in res.ungrounded_items
    assert "SAFE" in res.ungrounded_items
    assert "70.83%" in res.text
    assert "AT_RISK_RECOVERABLE" in res.text


def test_policy_thresholds_dates_and_user_k_do_not_false_fail():
    valid_reply = (
        "As of 2026-12-20T18:00:00+05:30, your attendance is 70.83% (68/96), "
        "which is below the 75% policy threshold (above the 65% floor). "
        "Status: AT_RISK_RECOVERABLE. Note: missing 3 more classes would drop it further."
    )
    res = apply_output_guardrail(
        valid_reply, TOOL_PAYLOAD, "What happens if I miss 3 classes?"
    )
    assert res.fallback_triggered is False
    assert res.ungrounded_items == []


def test_pii_redacted_in_output():
    leaky = (
        "Contact mentor@college.edu or +91 98765-43210 (ID 123-45-6789). "
        "Attendance: 70.83% (68/96), AT_RISK_RECOVERABLE, as_of 2026-12-20T18:00:00+05:30."
    )
    res = apply_output_guardrail(leaky, TOOL_PAYLOAD, "Check STU002")
    assert res.pii_redacted is True
    assert res.fallback_triggered is False
    assert "[REDACTED_EMAIL]" in res.text
    assert "[REDACTED_PHONE]" in res.text
    assert "[REDACTED_ID]" in res.text
    assert "mentor@college.edu" not in res.text
