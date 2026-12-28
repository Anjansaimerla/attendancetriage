"""Deterministic unit tests for TB2-1: denominator-shift math, boundaries, and missing IDs."""

from attendance_math import summarize_attendance
from mcp_server import get_attendance_status


def test_exact_75_percent_boundary():
    res = summarize_attendance(attended=30, held=40, remaining=10)
    assert res["percentage"] == 75.0
    assert res["classes_needed_for_75"] == 0
    assert res["risk_status"] == "SAFE"
    assert res["below_65"] is False


def test_just_below_75_percent_denominator_shift():
    # 749 / 1000 = 74.9% -> needs 3*1000 - 4*749 = 4 classes
    res = summarize_attendance(attended=749, held=1000, remaining=5)
    assert res["percentage"] == 74.9
    assert res["classes_needed_for_75"] == 4
    assert res["risk_status"] == "AT_RISK_RECOVERABLE"
    assert res["below_65"] is False


def test_zero_remaining_classes_unrecoverable():
    res = summarize_attendance(attended=26, held=36, remaining=0)
    assert res["classes_needed_for_75"] == 4
    assert res["risk_status"] == "CRITICAL_UNRECOVERABLE"


def test_zero_held_classes_no_division_by_zero():
    res = summarize_attendance(attended=0, held=0, remaining=20)
    assert res["percentage"] == 0.0
    assert res["classes_needed_for_75"] == 0
    assert res["risk_status"] == "SAFE"


def test_below_65_flag_and_critical_status():
    res = get_attendance_status("STU003")
    assert res["found"] is True
    assert res["overall"]["risk_status"] == "CRITICAL_UNRECOVERABLE"
    assert res["overall"]["below_65"] is True


def test_per_course_vs_overall_boundary_stu005():
    res = get_attendance_status("STU005")
    assert res["found"] is True
    assert res["overall"]["risk_status"] == "SAFE"
    by_code = {c["course_code"]: c for c in res["courses"]}
    assert by_code["IT701"]["percentage"] == 100.0
    assert by_code["IT701"]["risk_status"] == "SAFE"
    assert by_code["IT702"]["risk_status"] == "CRITICAL_UNRECOVERABLE"


def test_missing_student_and_missing_course_ids():
    missing_stu = get_attendance_status("STU999")
    assert missing_stu["found"] is False
    assert "STU999" in missing_stu["error"]
    assert "as_of" in missing_stu

    missing_course = get_attendance_status("STU001", course_code="CS999")
    assert missing_course["found"] is False
    assert "CS999" in missing_course["error"]
    assert "as_of" in missing_course
