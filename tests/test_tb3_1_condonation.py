"""Tests for TB3-1: check_condonation_eligibility tiers and <65% exception flags."""

from mcp_server import check_condonation_eligibility


def test_safe_student_not_needed():
    res = check_condonation_eligibility("STU001")
    assert res["found"] is True
    assert res["eligible_for_condonation"] is False
    assert res["eligibility_tier"] == "NOT_NEEDED"
    assert res["special_dean_committee_exception"] is False


def test_standard_condonation_band_65_to_74_9():
    # STU006 is 53/76 = 69.74% overall
    res = check_condonation_eligibility("STU006")
    assert res["found"] is True
    assert res["eligible_for_condonation"] is True
    assert res["eligibility_tier"] == "STANDARD_CONDONATION"
    assert res["special_dean_committee_exception"] is False


def test_below_65_flags_special_dean_committee_exception():
    # STU003 is 50/96 = 52.08% overall
    res = check_condonation_eligibility("STU003")
    assert res["found"] is True
    assert res["eligible_for_condonation"] is True
    assert res["eligibility_tier"] == "SPECIAL_DEAN_COMMITTEE_EXCEPTION"
    assert res["special_dean_committee_exception"] is True


def test_per_course_condonation_on_overall_safe_student():
    # STU005 is SAFE overall (86.84%), but IT702 is 72.22%
    overall_res = check_condonation_eligibility("STU005")
    assert overall_res["eligibility_tier"] == "NOT_NEEDED"
    assert len(overall_res["courses_below_75"]) == 1
    assert overall_res["courses_below_75"][0]["course_code"] == "IT702"

    course_res = check_condonation_eligibility("STU005", course_code="IT702")
    assert course_res["found"] is True
    assert course_res["eligible_for_condonation"] is True
    assert course_res["eligibility_tier"] == "STANDARD_CONDONATION"
    assert course_res["special_dean_committee_exception"] is False
