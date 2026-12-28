"""Read-only attendance data models and fresh-read loader."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List, Optional

from pydantic import BaseModel, Field, model_validator

DEFAULT_DATA_PATH = Path(__file__).resolve().parent / "data" / "attendance_records.json"


class CourseRecord(BaseModel):
    """Attendance record for a single course."""

    course_code: str
    course_name: str
    attended: int = Field(ge=0)
    held: int = Field(ge=0)
    remaining_scheduled_classes: int = Field(ge=0)

    @model_validator(mode="after")
    def _validate_counts(self) -> "CourseRecord":
        if self.attended > self.held:
            raise ValueError(
                f"attended ({self.attended}) cannot exceed held ({self.held}) for {self.course_code}"
            )
        return self


class StudentRecord(BaseModel):
    """Anonymized student attendance record across courses."""

    student_id: str
    alias: str
    department: str
    semester: int = Field(ge=1)
    courses: List[CourseRecord] = Field(min_length=1)


class AttendanceDataset(BaseModel):
    """Top-level attendance snapshot with freshness timestamp."""

    as_of: str
    students: List[StudentRecord]


def get_data_path() -> Path:
    """Resolve the attendance data file path from environment or default."""
    env_path = os.getenv("ATTENDANCE_DATA_PATH")
    if env_path:
        p = Path(env_path)
        return p if p.is_absolute() else Path(__file__).resolve().parent / p
    return DEFAULT_DATA_PATH


def load_attendance_dataset() -> AttendanceDataset:
    """Load and validate the attendance dataset fresh from disk on every call."""
    path = get_data_path()
    raw = json.loads(path.read_text(encoding="utf-8"))
    return AttendanceDataset.model_validate(raw)


def get_student_record(student_id: str) -> tuple[Optional[StudentRecord], str]:
    """Fetch a single student record fresh, returning (record_or_none, as_of)."""
    dataset = load_attendance_dataset()
    normalized = student_id.strip().upper()
    for student in dataset.students:
        if student.student_id.upper() == normalized:
            return student, dataset.as_of
    return None, dataset.as_of
