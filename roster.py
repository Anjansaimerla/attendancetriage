"""CSV/Excel roster upload and student CRUD with Gmail-first email validation."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, ValidationError

from models import StudentCreate, StudentOut, StudentUpdate

LEGACY_IGNORED_FIELDS = {
    "phone",
    "phone_number",
    "mobile",
    "mobile_number",
    "whatsapp",
    "whatsapp_number",
    "sms_opt_in",
    "whatsapp_opt_in",
    "dlt_template_id",
    "dlt_entity_id",
}


class RowValidationError(BaseModel):
    """Row-level error reported during roster upload."""

    row: int
    regno: Optional[str] = None
    error: str


class RosterUploadResult(BaseModel):
    """Structured summary of a CSV/Excel roster upload."""

    batch_id: Optional[int] = None
    label: Optional[str] = None
    total_rows: int
    processed: int
    inserted: int
    updated: int
    failed: int
    strict: bool
    errors: list[RowValidationError] = []


def _row_to_student_out(row: sqlite3.Row) -> StudentOut:
    return StudentOut(
        id=row["id"],
        regno=row["regno"],
        name=row["name"],
        email=row["email"],
        section_id=row["section_id"],
        department=row["department"],
        semester=row["semester"],
        active=bool(row["active"]),
    )


def _resolve_section_id(
    conn: sqlite3.Connection,
    section_code: Optional[str],
    department: Optional[str],
    semester: Optional[int],
) -> Optional[int]:
    if not section_code or not section_code.strip():
        return None
    code = section_code.strip().upper()
    row = conn.execute(
        "SELECT id FROM sections WHERE section_code = ?",
        (code,),
    ).fetchone()
    if row is not None:
        return int(row["id"])
    cur = conn.execute(
        "INSERT INTO sections (section_code, department, semester) VALUES (?, ?, ?)",
        (code, (department or "GENERAL").strip(), semester or 1),
    )
    return int(cur.lastrowid)


def get_student(conn: sqlite3.Connection, regno: str) -> Optional[StudentOut]:
    """Fetch a single student by registration number."""
    row = conn.execute(
        "SELECT * FROM students WHERE regno = ?",
        (regno.strip().upper(),),
    ).fetchone()
    return _row_to_student_out(row) if row else None


def create_student(
    conn: sqlite3.Connection, payload: StudentCreate | dict[str, Any]
) -> StudentOut:
    """Validate and insert a new student record."""
    data = (
        payload
        if isinstance(payload, StudentCreate)
        else StudentCreate.model_validate(payload)
    )
    section_id = _resolve_section_id(
        conn, data.section_code, data.department, data.semester
    )
    conn.execute(
        """
        INSERT INTO students (regno, name, email, section_id, department, semester, active)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data.regno,
            data.name,
            data.email,
            section_id,
            data.department,
            data.semester,
            1 if data.active else 0,
        ),
    )
    conn.commit()
    created = get_student(conn, data.regno)
    assert created is not None
    return created


def update_student(
    conn: sqlite3.Connection,
    regno: str,
    payload: StudentUpdate | dict[str, Any],
) -> StudentOut:
    """Validate and update an existing student record."""
    norm_regno = regno.strip().upper()
    existing = conn.execute(
        "SELECT * FROM students WHERE regno = ?", (norm_regno,)
    ).fetchone()
    if existing is None:
        raise KeyError(f"Student {norm_regno!r} not found")

    data = (
        payload
        if isinstance(payload, StudentUpdate)
        else StudentUpdate.model_validate(payload)
    )
    updates: dict[str, Any] = {}
    if data.name is not None:
        updates["name"] = data.name
    if data.email is not None:
        updates["email"] = data.email
    if data.department is not None:
        updates["department"] = data.department
    if data.semester is not None:
        updates["semester"] = data.semester
    if data.active is not None:
        updates["active"] = 1 if data.active else 0
    if data.section_code is not None:
        updates["section_id"] = _resolve_section_id(
            conn,
            data.section_code,
            data.department or existing["department"],
            data.semester or existing["semester"],
        )

    if updates:
        set_clause = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [norm_regno]
        conn.execute(
            f"UPDATE students SET {set_clause}, updated_at = datetime('now') WHERE regno = ?",
            params,
        )
        conn.commit()

    updated = get_student(conn, norm_regno)
    assert updated is not None
    return updated


def _normalize_row_dict(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize header keys, map common aliases, and strip legacy SMS/WhatsApp fields."""
    cleaned: dict[str, Any] = {}
    for k, v in raw.items():
        if k is None:
            continue
        key = str(k).strip().lower().replace(" ", "_")
        if key in LEGACY_IGNORED_FIELDS:
            continue
        if isinstance(v, str):
            val = v.strip()
            cleaned[key] = val if val != "" else None
        else:
            cleaned[key] = v

    if "regno" not in cleaned or cleaned.get("regno") is None:
        for alias in ("student_id", "roll_no", "roll_number", "reg_no", "id"):
            if cleaned.get(alias):
                cleaned["regno"] = cleaned[alias]
                break
    if "name" not in cleaned or cleaned.get("name") is None:
        for alias in ("student_name", "full_name", "alias"):
            if cleaned.get(alias):
                cleaned["name"] = cleaned[alias]
                break
    if "email" not in cleaned or cleaned.get("email") is None:
        for alias in ("email_id", "email_address", "mail"):
            if cleaned.get(alias):
                cleaned["email"] = cleaned[alias]
                break
    return cleaned


STANDARD_STUDENT_KEYS = {"regno", "name", "email", "section_code", "department", "semester", "active"}


def _extract_variable_and_attendance_fields(raw: dict[str, Any]) -> dict[str, Any]:
    """Extract attendance columns and any variable/custom columns from a normalized row."""
    extra: dict[str, Any] = {}
    alias_map = {
        "attended_hours": "attended",
        "classes_attended": "attended",
        "held_hours": "held",
        "total_classes": "held",
        "classes_held": "held",
        "remaining_scheduled_classes": "remaining",
        "remaining_classes": "remaining",
        "attendance_pct": "overall_pct",
        "percentage": "overall_pct",
        "pct": "overall_pct",
    }
    for k, v in raw.items():
        if k in STANDARD_STUDENT_KEYS or k in ("s.no", "sno", "sl_no"):
            continue
        target_k = alias_map.get(k, k)
        if v is None:
            continue
        if target_k in ("attended", "held", "remaining", "missed_periods"):
            try:
                num = int(float(str(v).strip()))
                if num < 0:
                    raise ValueError(f"{target_k} cannot be negative")
                extra[target_k] = num
            except ValueError as exc:
                raise ValueError(f"invalid integer for {target_k}: {v!r}") from exc
        elif target_k == "overall_pct":
            try:
                extra[target_k] = round(float(str(v).strip().rstrip("%")), 2)
            except ValueError as exc:
                raise ValueError(f"invalid percentage for {target_k}: {v!r}") from exc
        else:
            extra[target_k] = v

    if "attended" in extra and "held" in extra:
        if extra["attended"] > extra["held"]:
            raise ValueError(f"attended ({extra['attended']}) cannot exceed held ({extra['held']})")
        if "overall_pct" not in extra and extra["held"] > 0:
            extra["overall_pct"] = round((extra["attended"] / extra["held"]) * 100.0, 2)
    return extra


def parse_csv_rows(content: bytes | str) -> list[dict[str, Any]]:
    """Parse CSV bytes or text into normalized row dicts."""
    text = content.decode("utf-8-sig") if isinstance(content, bytes) else content
    reader = csv.DictReader(io.StringIO(text))
    return [_normalize_row_dict(row) for row in reader]


def parse_xlsx_rows(content: bytes) -> list[dict[str, Any]]:
    """Parse the first worksheet of an .xlsx file using stdlib zipfile + XML."""
    ns = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sst_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sst_root.findall("main:si", ns):
                parts = [t.text or "" for t in si.findall(".//main:t", ns)]
                shared_strings.append("".join(parts))

        sheet_name = "xl/worksheets/sheet1.xml"
        if sheet_name not in zf.namelist():
            candidates = sorted(
                n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
            )
            if not candidates:
                return []
            sheet_name = candidates[0]

        sheet_root = ET.fromstring(zf.read(sheet_name))
        table: list[list[str]] = []
        for row_el in sheet_root.findall(".//main:sheetData/main:row", ns):
            row_vals: list[str] = []
            for cell in row_el.findall("main:c", ns):
                cell_type = cell.attrib.get("t", "")
                if cell_type == "inlineStr":
                    is_el = cell.find("main:is", ns)
                    val = "".join(t.text or "" for t in is_el.findall(".//main:t", ns)) if is_el is not None else ""
                else:
                    v_el = cell.find("main:v", ns)
                    raw_val = v_el.text if v_el is not None and v_el.text is not None else ""
                    if cell_type == "s" and raw_val.isdigit():
                        idx = int(raw_val)
                        val = shared_strings[idx] if idx < len(shared_strings) else ""
                    else:
                        val = raw_val
                row_vals.append(val)
            if any(v.strip() for v in row_vals):
                table.append(row_vals)

    if len(table) < 2:
        return []
    headers = [h.strip() for h in table[0]]
    rows: list[dict[str, Any]] = []
    for raw_row in table[1:]:
        padded = raw_row + [""] * max(0, len(headers) - len(raw_row))
        row_dict = {headers[i]: padded[i] for i in range(len(headers))}
        rows.append(_normalize_row_dict(row_dict))
    return rows


def upload_roster(
    conn: sqlite3.Connection,
    file_bytes: bytes,
    filename: str,
    strict: bool = False,
    label: Optional[str] = None,
    created_by_role: str = "counsellor",
) -> RosterUploadResult:
    """Validate and upsert students from a CSV or Excel (.xlsx) roster under a saved label."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        raw_rows = parse_csv_rows(file_bytes)
    elif suffix == ".xlsx":
        raw_rows = parse_xlsx_rows(file_bytes)
    else:
        raise ValueError(f"Unsupported roster file format: {suffix!r}. Use .csv or .xlsx.")

    batch_label = (label or "").strip() or Path(filename).stem or "untitled-roster"
    errors: list[RowValidationError] = []
    valid_items: list[tuple[int, StudentCreate, dict[str, Any]]] = []

    for idx, raw in enumerate(raw_rows, start=2):
        raw_regno = raw.get("regno")
        try:
            student = StudentCreate.model_validate(raw)
            if not student.name:
                student.name = student.regno
            extra = _extract_variable_and_attendance_fields(raw)
            valid_items.append((idx, student, extra))
        except (ValidationError, ValueError) as exc:
            if isinstance(exc, ValidationError):
                msg = "; ".join(
                    f"{'.'.join(str(p) for p in err['loc']) or 'row'}: {err['msg']}"
                    for err in exc.errors()
                )
            else:
                msg = str(exc)
            errors.append(
                RowValidationError(
                    row=idx,
                    regno=str(raw_regno).strip().upper() if raw_regno else None,
                    error=msg,
                )
            )

    if strict and errors:
        return RosterUploadResult(
            label=batch_label,
            total_rows=len(raw_rows),
            processed=0,
            inserted=0,
            updated=0,
            failed=len(errors),
            strict=True,
            errors=errors,
        )

    existing_batch = conn.execute(
        "SELECT id FROM ingest_batches WHERE label = ?",
        (batch_label,),
    ).fetchone()
    if existing_batch is not None:
        batch_id = int(existing_batch["id"])
        conn.execute(
            "UPDATE ingest_batches SET filename = ?, created_by_role = ?, updated_at = datetime('now') WHERE id = ?",
            (filename, created_by_role, batch_id),
        )
    else:
        cur = conn.execute(
            "INSERT INTO ingest_batches (label, filename, created_by_role) VALUES (?, ?, ?)",
            (batch_label, filename, created_by_role),
        )
        batch_id = int(cur.lastrowid)

    inserted = 0
    updated = 0
    for _, student, extra in valid_items:
        existing = conn.execute(
            "SELECT id, department, semester FROM students WHERE regno = ?",
            (student.regno,),
        ).fetchone()
        section_id = _resolve_section_id(
            conn, student.section_code, student.department, student.semester
        )
        email_val = student.email or ""
        name_val = student.name or student.regno
        if existing is None:
            conn.execute(
                """
                INSERT INTO students (regno, name, email, section_id, department, semester, active)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student.regno,
                    name_val,
                    email_val,
                    section_id,
                    student.department,
                    student.semester,
                    1 if student.active else 0,
                ),
            )
            inserted += 1
        else:
            conn.execute(
                """
                UPDATE students
                SET name = ?,
                    email = CASE WHEN ? != '' THEN ? ELSE email END,
                    section_id = COALESCE(?, section_id),
                    department = COALESCE(?, department),
                    semester = COALESCE(?, semester),
                    active = ?,
                    updated_at = datetime('now')
                WHERE regno = ?
                """,
                (
                    name_val,
                    email_val,
                    email_val,
                    section_id,
                    student.department,
                    student.semester,
                    1 if student.active else 0,
                    student.regno,
                ),
            )
            updated += 1

        conn.execute(
            """
            INSERT INTO ingested_records (batch_id, regno, name, email, section_code, department, semester, active, extra_data)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(batch_id, regno) DO UPDATE SET
                name = excluded.name,
                email = excluded.email,
                section_code = excluded.section_code,
                department = excluded.department,
                semester = excluded.semester,
                active = excluded.active,
                extra_data = excluded.extra_data,
                updated_at = datetime('now')
            """,
            (
                batch_id,
                student.regno,
                name_val,
                email_val,
                student.section_code,
                student.department,
                student.semester,
                1 if student.active else 0,
                json.dumps(extra),
            ),
        )

    conn.commit()
    return RosterUploadResult(
        batch_id=batch_id,
        label=batch_label,
        total_rows=len(raw_rows),
        processed=inserted + updated,
        inserted=inserted,
        updated=updated,
        failed=len(errors),
        strict=strict,
        errors=errors,
    )


def list_ingest_batches(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """List all saved ingestion batches with their record counts."""
    rows = conn.execute(
        """
        SELECT b.id, b.label, b.filename, b.created_by_role, b.created_at, b.updated_at,
               COUNT(r.id) AS record_count
        FROM ingest_batches b
        LEFT JOIN ingested_records r ON r.batch_id = b.id
        GROUP BY b.id
        ORDER BY b.updated_at DESC, b.id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def rename_ingest_batch(conn: sqlite3.Connection, batch_id: int, new_label: str) -> dict[str, Any]:
    """Rename an existing ingestion batch label."""
    cleaned = new_label.strip()
    if not cleaned:
        raise ValueError("label cannot be empty")
    existing = conn.execute("SELECT id FROM ingest_batches WHERE id = ?", (batch_id,)).fetchone()
    if existing is None:
        raise KeyError(f"Ingest batch {batch_id} not found")
    conn.execute(
        "UPDATE ingest_batches SET label = ?, updated_at = datetime('now') WHERE id = ?",
        (cleaned, batch_id),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM ingest_batches WHERE id = ?", (batch_id,)).fetchone()
    assert row is not None
    return dict(row)


def delete_ingest_batch(conn: sqlite3.Connection, batch_id: int) -> None:
    """Delete an ingestion batch and its records."""
    cur = conn.execute("DELETE FROM ingest_batches WHERE id = ?", (batch_id,))
    if cur.rowcount == 0:
        raise KeyError(f"Ingest batch {batch_id} not found")
    conn.commit()


def list_batch_records(conn: sqlite3.Connection, batch_id: int) -> dict[str, Any]:
    """List all ingested records and dynamic columns saved under a batch label."""
    existing = conn.execute("SELECT id FROM ingest_batches WHERE id = ?", (batch_id,)).fetchone()
    if existing is None:
        raise KeyError(f"Ingest batch {batch_id} not found")
    rows = conn.execute(
        """
        SELECT id, batch_id, regno, name, email, section_code, department, semester, active, extra_data, updated_at
        FROM ingested_records
        WHERE batch_id = ?
        ORDER BY id ASC
        """,
        (batch_id,),
    ).fetchall()
    extra_keys: list[str] = []
    seen_extra: set[str] = set()
    records: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d["active"] = bool(d["active"])
        raw_extra = d.pop("extra_data", "{}") or "{}"
        try:
            extra_obj = json.loads(raw_extra)
        except json.JSONDecodeError:
            extra_obj = {}
        if isinstance(extra_obj, dict):
            for k, v in extra_obj.items():
                if k not in seen_extra:
                    seen_extra.add(k)
                    extra_keys.append(k)
                d[k] = v
        records.append(d)

    base_cols = ["regno", "name", "email", "section_code", "department", "semester", "active"]
    return {
        "columns": base_cols + extra_keys,
        "records": records,
    }


def update_ingested_record(
    conn: sqlite3.Connection, record_id: int, payload: dict[str, Any]
) -> dict[str, Any]:
    """Validate and update an ingested record (including attendance/variable fields), syncing to students."""
    existing = conn.execute(
        "SELECT * FROM ingested_records WHERE id = ?", (record_id,)
    ).fetchone()
    if existing is None:
        raise KeyError(f"Ingested record {record_id} not found")

    try:
        current_extra = json.loads(existing["extra_data"] or "{}")
    except json.JSONDecodeError:
        current_extra = {}
    if not isinstance(current_extra, dict):
        current_extra = {}

    merged = {
        "regno": payload.get("regno", existing["regno"]),
        "name": payload.get("name", existing["name"]),
        "email": payload.get("email", existing["email"]),
        "section_code": payload.get("section_code", existing["section_code"]),
        "department": payload.get("department", existing["department"]),
        "semester": payload.get("semester", existing["semester"]),
        "active": payload.get("active", bool(existing["active"])),
    }
    validated = StudentCreate.model_validate(merged)
    name_val = validated.name or validated.regno
    email_val = validated.email or ""

    extra_updates = {
        k: v
        for k, v in payload.items()
        if k not in STANDARD_STUDENT_KEYS and k not in ("id", "batch_id", "updated_at")
    }
    merged_extra = {**current_extra, **extra_updates}
    validated_extra = _extract_variable_and_attendance_fields(merged_extra)

    conn.execute(
        """
        UPDATE ingested_records
        SET regno = ?, name = ?, email = ?, section_code = ?, department = ?, semester = ?, active = ?, extra_data = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (
            validated.regno,
            name_val,
            email_val,
            validated.section_code,
            validated.department,
            validated.semester,
            1 if validated.active else 0,
            json.dumps(validated_extra),
            record_id,
        ),
    )

    section_id = _resolve_section_id(
        conn, validated.section_code, validated.department, validated.semester
    )
    old_regno = existing["regno"]
    if conn.execute("SELECT id FROM students WHERE regno = ?", (old_regno,)).fetchone() is not None:
        conn.execute(
            """
            UPDATE students
            SET regno = ?, name = ?, email = ?, section_id = ?, department = ?, semester = ?, active = ?, updated_at = datetime('now')
            WHERE regno = ?
            """,
            (
                validated.regno,
                name_val,
                email_val,
                section_id,
                validated.department,
                validated.semester,
                1 if validated.active else 0,
                old_regno,
            ),
        )
    conn.commit()
    updated = conn.execute("SELECT * FROM ingested_records WHERE id = ?", (record_id,)).fetchone()
    assert updated is not None
    d = dict(updated)
    d["active"] = bool(d["active"])
    d.pop("extra_data", None)
    d.update(validated_extra)
    return d


def delete_ingested_record(conn: sqlite3.Connection, record_id: int) -> None:
    """Delete an ingested record by ID."""
    cur = conn.execute("DELETE FROM ingested_records WHERE id = ?", (record_id,))
    if cur.rowcount == 0:
        raise KeyError(f"Ingested record {record_id} not found")
    conn.commit()
