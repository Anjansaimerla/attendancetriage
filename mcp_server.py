"""Custom stdio MCP server exposing deterministic attendance tools."""

from __future__ import annotations

import logging
import sys
from typing import Any, Optional

from mcp.server.mcpserver import MCPServer

from attendance_data import StudentRecord, get_student_record
from attendance_math import simulate_counts, summarize_attendance

# Route all diagnostic logging strictly to stderr so stdout remains pure JSON-RPC.
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("attendance_mcp")

mcp = MCPServer("attendance-risk-mcp")


def _resolve_student_and_courses(
    student_id: str,
    course_code: Optional[str] = None,
) -> tuple[Optional[StudentRecord], str, list[Any], tuple[int, int, int], Optional[dict[str, Any]]]:
    """Fetch a fresh student record, compute overall totals, and filter optional course_code."""
    student, as_of = get_student_record(student_id)
    if student is None:
        return (
            None,
            as_of,
            [],
            (0, 0, 0),
            {
                "found": False,
                "student_id": student_id,
                "course_code": course_code,
                "as_of": as_of,
                "error": f"No attendance record found for student_id '{student_id}'.",
            },
        )

    totals = (
        sum(c.attended for c in student.courses),
        sum(c.held for c in student.courses),
        sum(c.remaining_scheduled_classes for c in student.courses),
    )
    courses = list(student.courses)
    if course_code:
        normalized = course_code.strip().upper()
        courses = [c for c in courses if c.course_code.upper() == normalized]
        if not courses:
            return (
                student,
                as_of,
                [],
                totals,
                {
                    "found": False,
                    "student_id": student.student_id,
                    "course_code": course_code,
                    "as_of": as_of,
                    "error": (
                        f"No course record '{course_code}' found for student '{student.student_id}'."
                    ),
                },
            )

    return student, as_of, courses, totals, None


@mcp.tool()
def get_attendance_status(
    student_id: str,
    course_code: Optional[str] = None,
) -> dict[str, Any]:
    """Query fresh overall and per-course attendance, recovery math, and risk status."""
    logger.info("get_attendance_status called for student_id=%s course_code=%s", student_id, course_code)
    student, as_of, courses, (tot_att, tot_held, tot_rem), err = _resolve_student_and_courses(
        student_id, course_code
    )
    if err is not None:
        return err
    assert student is not None

    course_summaries = [
        {
            "course_code": c.course_code,
            "course_name": c.course_name,
            **summarize_attendance(c.attended, c.held, c.remaining_scheduled_classes),
        }
        for c in courses
    ]
    return {
        "found": True,
        "student_id": student.student_id,
        "alias": student.alias,
        "department": student.department,
        "semester": student.semester,
        "as_of": as_of,
        "overall": summarize_attendance(tot_att, tot_held, tot_rem),
        "courses": course_summaries,
    }


@mcp.tool()
def simulate_attendance_scenario(
    student_id: str,
    miss_classes: int = 0,
    attend_classes: int = 0,
    course_code: Optional[str] = None,
) -> dict[str, Any]:
    """Simulate missing or attending upcoming classes overall and per course."""
    logger.info(
        "simulate_attendance_scenario called for student_id=%s miss=%s attend=%s course=%s",
        student_id,
        miss_classes,
        attend_classes,
        course_code,
    )
    if miss_classes < 0 or attend_classes < 0:
        return {
            "found": False,
            "student_id": student_id,
            "error": "miss_classes and attend_classes must be non-negative.",
        }

    student, as_of, courses, (tot_att, tot_held, tot_rem), err = _resolve_student_and_courses(
        student_id, course_code
    )
    if err is not None:
        return err
    assert student is not None

    course_sims = [
        {
            "course_code": c.course_code,
            "course_name": c.course_name,
            **simulate_counts(
                c.attended,
                c.held,
                c.remaining_scheduled_classes,
                miss_classes=miss_classes,
                attend_classes=attend_classes,
            ),
        }
        for c in courses
    ]
    return {
        "found": True,
        "student_id": student.student_id,
        "as_of": as_of,
        "miss_classes": miss_classes,
        "attend_classes": attend_classes,
        "overall": simulate_counts(
            tot_att, tot_held, tot_rem, miss_classes=miss_classes, attend_classes=attend_classes
        ),
        "courses": course_sims,
    }


def _classify_condonation(summary: dict[str, Any]) -> dict[str, Any]:
    """Classify condonation tier and special Dean/Committee exception flag."""
    if summary["risk_status"] == "SAFE":
        return {
            "eligible_for_condonation": False,
            "eligibility_tier": "NOT_NEEDED",
            "special_dean_committee_exception": False,
            "reason": "Attendance is at or above 75.0%; condonation is not required.",
        }
    if summary["below_65"]:
        return {
            "eligible_for_condonation": True,
            "eligibility_tier": "SPECIAL_DEAN_COMMITTEE_EXCEPTION",
            "special_dean_committee_exception": True,
            "reason": (
                "Attendance is below 65.0%; condonation drafting is allowed but "
                "requires a special Dean/Committee exception."
            ),
        }
    return {
        "eligible_for_condonation": True,
        "eligibility_tier": "STANDARD_CONDONATION",
        "special_dean_committee_exception": False,
        "reason": "Attendance is between 65.0% and 74.9%; eligible for standard condonation review.",
    }


@mcp.tool()
def check_condonation_eligibility(
    student_id: str,
    course_code: Optional[str] = None,
) -> dict[str, Any]:
    """Check condonation eligibility and <65% special Dean/Committee exception flags."""
    logger.info(
        "check_condonation_eligibility called for student_id=%s course_code=%s",
        student_id,
        course_code,
    )
    student, as_of, courses, (tot_att, tot_held, tot_rem), err = _resolve_student_and_courses(
        student_id, course_code
    )
    if err is not None:
        return err
    assert student is not None

    course_entries = []
    for c in courses:
        summary = summarize_attendance(c.attended, c.held, c.remaining_scheduled_classes)
        course_entries.append(
            {
                "course_code": c.course_code,
                "course_name": c.course_name,
                **summary,
                **_classify_condonation(summary),
            }
        )

    if course_code:
        target = course_entries[0]
        return {
            "found": True,
            "student_id": student.student_id,
            "scope": "course",
            "course_code": target["course_code"],
            "as_of": as_of,
            "eligible_for_condonation": target["eligible_for_condonation"],
            "eligibility_tier": target["eligibility_tier"],
            "special_dean_committee_exception": target["special_dean_committee_exception"],
            "reason": target["reason"],
            "snapshot": target,
        }

    overall_summary = summarize_attendance(tot_att, tot_held, tot_rem)
    overall_class = _classify_condonation(overall_summary)
    return {
        "found": True,
        "student_id": student.student_id,
        "scope": "overall",
        "as_of": as_of,
        **overall_class,
        "overall_snapshot": overall_summary,
        "courses_below_75": [c for c in course_entries if c["eligible_for_condonation"]],
    }


if __name__ == "__main__":
    logger.info("Starting attendance-risk-mcp over stdio")
    mcp.run(transport="stdio")
