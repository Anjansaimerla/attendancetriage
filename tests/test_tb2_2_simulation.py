"""Tests for TB2-2: simulate_attendance_scenario across SAFE and borderline students."""

from mcp_server import simulate_attendance_scenario


def test_safe_student_miss_3_classes():
    res = simulate_attendance_scenario("STU001", miss_classes=3)
    assert res["found"] is True
    assert res["overall"]["before"]["percentage"] == 85.42
    # 82 / (96 + 3) = 82 / 99 = 82.83%
    assert res["overall"]["after"]["attended"] == 82
    assert res["overall"]["after"]["held"] == 99
    assert res["overall"]["after"]["percentage"] == 82.83
    assert res["overall"]["after"]["risk_status"] == "SAFE"


def test_borderline_student_miss_3_classes_drops_to_at_risk():
    # STU004 is exactly 57/76 = 75.0% overall
    res = simulate_attendance_scenario("STU004", miss_classes=3)
    assert res["found"] is True
    assert res["overall"]["before"]["risk_status"] == "SAFE"
    # 57 / 79 = 72.15%, needs 3*79 - 4*57 = 237 - 228 = 9 classes
    assert res["overall"]["after"]["percentage"] == 72.15
    assert res["overall"]["after"]["classes_needed_for_75"] == 9
    assert res["overall"]["after"]["risk_status"] == "AT_RISK_RECOVERABLE"


def test_negative_counts_rejected():
    res = simulate_attendance_scenario("STU001", miss_classes=-1)
    assert res["found"] is False
    assert "non-negative" in res["error"]
