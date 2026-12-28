"""SQLite database blueprint, migrations, and Gmail-first Pydantic schemas."""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DEFAULT_DB_PATH = Path(__file__).resolve().parent / "attendance.db"


def get_db_path(db_path: Optional[Path | str] = None) -> Path:
    """Resolve the attendance SQLite database path."""
    if db_path is not None:
        p = Path(db_path)
        return p if p.is_absolute() else Path(__file__).resolve().parent / p
    env_path = os.getenv("ATTENDANCE_DB_PATH")
    if env_path:
        p = Path(env_path)
        return p if p.is_absolute() else Path(__file__).resolve().parent / p
    return DEFAULT_DB_PATH


def get_connection(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and Row factory enabled."""
    resolved = get_db_path(db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def normalize_email(value: Optional[str]) -> str:
    """Trim, lowercase, and validate an email address."""
    if value is None or not isinstance(value, str):
        raise ValueError("email is required")
    cleaned = value.strip().lower()
    if not cleaned:
        raise ValueError("email is required")
    if not EMAIL_REGEX.match(cleaned):
        raise ValueError(f"invalid email format: {value!r}")
    return cleaned


class StudentCreate(BaseModel):
    """Schema for creating a student; ignores legacy SMS/WhatsApp fields."""

    model_config = ConfigDict(extra="ignore")

    regno: str = Field(min_length=1)
    name: Optional[str] = None
    email: Optional[str] = None
    section_code: Optional[str] = None
    department: Optional[str] = None
    semester: Optional[int] = Field(default=None, ge=1)
    active: bool = True

    @field_validator("regno", mode="before")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("regno must be a non-empty string")
        return v.strip()

    @field_validator("name", mode="before")
    @classmethod
    def _strip_optional_name_create(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        return cleaned if cleaned else None

    @field_validator("regno")
    @classmethod
    def _upper_regno(cls, v: str) -> str:
        return v.upper()

    @field_validator("email", mode="before")
    @classmethod
    def _validate_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None or (isinstance(v, str) and not v.strip()):
            return ""
        return normalize_email(v)


class StudentUpdate(BaseModel):
    """Schema for updating a student; ignores legacy SMS/WhatsApp fields."""

    model_config = ConfigDict(extra="ignore")

    name: Optional[str] = None
    email: Optional[str] = None
    section_code: Optional[str] = None
    department: Optional[str] = None
    semester: Optional[int] = Field(default=None, ge=1)
    active: Optional[bool] = None

    @field_validator("name", mode="before")
    @classmethod
    def _strip_optional_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("name cannot be empty")
        return cleaned

    @field_validator("email", mode="before")
    @classmethod
    def _validate_optional_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return normalize_email(v)


class StudentOut(BaseModel):
    """Read model for a student record."""

    id: int
    regno: str
    name: str
    email: str
    section_id: Optional[int] = None
    department: Optional[str] = None
    semester: Optional[int] = None
    active: bool = True


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    section_code TEXT NOT NULL UNIQUE,
    department TEXT NOT NULL,
    semester INTEGER NOT NULL,
    advisor_email TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    regno TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    section_id INTEGER REFERENCES sections(id) ON DELETE SET NULL,
    department TEXT,
    semester INTEGER,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_students_email ON students(email);
CREATE INDEX IF NOT EXISTS idx_students_regno ON students(regno);

CREATE TABLE IF NOT EXISTS attendance_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    course_code TEXT NOT NULL,
    session_date TEXT NOT NULL,
    held_hours INTEGER NOT NULL DEFAULT 1 CHECK (held_hours >= 0),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (section_id, course_code, session_date)
);

CREATE TABLE IF NOT EXISTS attendance_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES attendance_sessions(id) ON DELETE CASCADE,
    regno TEXT NOT NULL REFERENCES students(regno) ON DELETE CASCADE,
    attended_hours INTEGER NOT NULL DEFAULT 0 CHECK (attended_hours >= 0),
    status TEXT NOT NULL DEFAULT 'PRESENT' CHECK (status IN ('PRESENT', 'ABSENT', 'LATE', 'EXCUSED')),
    recorded_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (session_id, regno)
);

CREATE TABLE IF NOT EXISTS ingest_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL UNIQUE,
    filename TEXT NOT NULL,
    created_by_role TEXT NOT NULL DEFAULT 'counsellor',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ingested_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES ingest_batches(id) ON DELETE CASCADE,
    regno TEXT NOT NULL,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    section_code TEXT,
    department TEXT,
    semester INTEGER,
    active INTEGER NOT NULL DEFAULT 1,
    extra_data TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (batch_id, regno)
);
"""


def init_db(db_path: Optional[Path | str] = None) -> Path:
    """Create or migrate the attendance SQLite schema."""
    resolved = get_db_path(db_path)
    with get_connection(resolved) as conn:
        conn.executescript(SCHEMA_SQL)
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(students)").fetchall()
        }
        if "email" not in cols:
            conn.execute("ALTER TABLE students ADD COLUMN email TEXT NOT NULL DEFAULT ''")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_students_email ON students(email)")
        rec_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(ingested_records)").fetchall()
        }
        if "extra_data" not in rec_cols:
            conn.execute("ALTER TABLE ingested_records ADD COLUMN extra_data TEXT NOT NULL DEFAULT '{}'")
        conn.commit()
    return resolved


if __name__ == "__main__":
    path = init_db()
    print(f"Initialized Gmail-first attendance database at {path}")
