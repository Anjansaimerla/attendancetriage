"""FastAPI service exposing /health and /chat for the Attendance Risk Assistant."""

from __future__ import annotations

import json
import os
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, Optional

import aiosqlite
from dotenv import load_dotenv
from fastapi import FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field

from attendance_data import load_attendance_dataset
from graph import build_graph
from guardrails import apply_output_guardrail, check_input_guardrail
from mcp_client import MCPToolBridge
from models import StudentCreate, StudentOut, StudentUpdate, get_connection, init_db
from roster import (
    RosterUploadResult,
    create_student,
    delete_ingest_batch,
    delete_ingested_record,
    list_batch_records,
    list_ingest_batches,
    rename_ingest_batch,
    update_ingested_record,
    update_student,
    upload_roster,
)

load_dotenv()

_bridge = MCPToolBridge()
_graph: Any = None
_db_conn: Optional[aiosqlite.Connection] = None

STUDENT_ID_PATTERN = re.compile(r"\bSTU\d+\b", re.IGNORECASE)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage MCP stdio bridge, SQLite checkpointer startup, and clean shutdown."""
    global _graph, _db_conn
    init_db()
    db_path = os.getenv("CHECKPOINT_DB_PATH", "checkpoints.sqlite")
    await _bridge.startup()
    _db_conn = await aiosqlite.connect(db_path)
    checkpointer = AsyncSqliteSaver(_db_conn)
    await checkpointer.setup()
    _graph = build_graph(_bridge, checkpointer=checkpointer)
    try:
        yield
    finally:
        _graph = None
        if _db_conn is not None:
            await _db_conn.close()
            _db_conn = None
        await _bridge.shutdown()


app = FastAPI(
    title="Attendance Risk & Advisor Triage Assistant",
    version="0.1.0",
    lifespan=lifespan,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class ChatRequest(BaseModel):
    """Incoming chat request payload."""

    message: str = Field(min_length=1)
    thread_id: Optional[str] = None
    role: Literal["student", "counsellor", "issuing_authority", "admin"] = "student"
    student_id: Optional[str] = None


class ChatResponse(BaseModel):
    """Structured chat response payload."""

    thread_id: str
    status: Literal["completed", "awaiting_approval", "blocked"] = "completed"
    route: str
    reply: str
    as_of: Optional[str] = None
    review_packet: Optional[dict[str, Any]] = None
    guardrail_category: Optional[str] = None


class ApproveRequest(BaseModel):
    """Human-in-the-loop approval or rejection payload."""

    thread_id: str = Field(min_length=1)
    reviewer_role: Literal["student", "counsellor", "issuing_authority", "admin"]
    approved: bool
    remarks: Optional[str] = None


class ApproveResponse(BaseModel):
    """Response after resuming a paused condonation review."""

    thread_id: str
    status: Literal["approved", "rejected"]
    reply: str
    audit_logged: bool


def _extract_current_turn_tool_payloads(messages: list[Any]) -> list[dict[str, Any]]:
    """Extract JSON dicts from ToolMessages belonging to the latest user turn."""
    last_human_idx = -1
    for idx, msg in enumerate(messages):
        if isinstance(msg, HumanMessage):
            last_human_idx = idx
    turn_msgs = messages[last_human_idx + 1 :] if last_human_idx >= 0 else messages
    payloads: list[dict[str, Any]] = []
    for msg in turn_msgs:
        if isinstance(msg, ToolMessage):
            try:
                data = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
                if isinstance(data, dict):
                    payloads.append(data)
            except (json.JSONDecodeError, TypeError):
                continue
    return payloads


def _enforce_identity_scope(req: ChatRequest) -> None:
    """Block student sessions from querying another student's ID."""
    if req.role != "student" or not req.student_id:
        return
    bound = req.student_id.strip().upper()
    mentioned = {m.upper() for m in STUDENT_ID_PATTERN.findall(req.message)}
    foreign = mentioned - {bound}
    if foreign:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Access denied: student session '{bound}' cannot query "
                f"other student records ({', '.join(sorted(foreign))})."
            ),
        )


def _serve_static_page(filename: str) -> FileResponse:
    page_path = STATIC_DIR / filename
    if not page_path.exists():
        raise HTTPException(status_code=404, detail=f"Frontend {filename} not found.")
    return FileResponse(page_path)


@app.get("/", include_in_schema=False)
async def serve_ui() -> FileResponse:
    """Serve the role-selection landing page."""
    return _serve_static_page("index.html")


@app.get("/student", include_in_schema=False)
async def serve_student_ui() -> FileResponse:
    """Serve the Student Portal page."""
    return _serve_static_page("student.html")


@app.get("/counsellor", include_in_schema=False)
async def serve_counsellor_ui() -> FileResponse:
    """Serve the Counsellor / Mentor Workspace page."""
    return _serve_static_page("counsellor.html")


@app.get("/issuing-authority", include_in_schema=False)
async def serve_issuing_authority_ui() -> FileResponse:
    """Serve the Issuing Authority Review Desk page."""
    return _serve_static_page("issuing_authority.html")


@app.get("/admin", include_in_schema=False)
async def serve_admin_ui() -> FileResponse:
    """Serve the Admin Console page."""
    return _serve_static_page("admin.html")


@app.get("/students")
async def list_students() -> dict[str, Any]:
    """Return student IDs and metadata for the UI selector (preferring attendance.db when populated)."""
    ds = load_attendance_dataset()
    init_db()
    with get_connection() as conn:
        db_rows = conn.execute(
            "SELECT regno, name, department, semester FROM students ORDER BY regno ASC"
        ).fetchall()
    if db_rows:
        return {
            "as_of": ds.as_of,
            "students": [
                {
                    "student_id": r["regno"],
                    "alias": r["name"],
                    "department": r["department"] or "GENERAL",
                    "semester": r["semester"] or 1,
                }
                for r in db_rows
            ],
        }
    return {
        "as_of": ds.as_of,
        "students": [
            {
                "student_id": s.student_id,
                "alias": s.alias,
                "department": s.department,
                "semester": s.semester,
            }
            for s in ds.students
        ],
    }


@app.get("/audit-log")
async def get_audit_log() -> dict[str, Any]:
    """Return post-approval condonation audit log entries."""
    env_path = os.getenv("CONDONATION_LOG_PATH", "data/condonation_log.json")
    log_path = Path(env_path)
    if not log_path.is_absolute():
        log_path = Path(__file__).resolve().parent / log_path
    if not log_path.exists():
        return {"entries": []}
    try:
        entries = json.loads(log_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        entries = []
    return {"entries": entries if isinstance(entries, list) else []}


@app.get("/health")
async def health() -> dict[str, Any]:
    """Service readiness, active Groq model, and MCP bridge status."""
    return {
        "status": "ok",
        "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        "mcp_connected": _bridge.is_connected,
        "checkpointer_ready": _db_conn is not None,
    }


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    """Handle a user chat turn via the LangGraph multi-agent pipeline."""
    if _graph is None:
        raise HTTPException(status_code=503, detail="Orchestration graph not initialized.")

    _enforce_identity_scope(req)

    thread_id = req.thread_id or str(uuid.uuid4())
    bound_id = req.student_id.strip().upper() if req.student_id else None

    if req.role == "student" and req.thread_id:
        existing = await _graph.aget_state({"configurable": {"thread_id": thread_id}})
        prev_bound = (
            existing.values.get("bound_student_id")
            if existing and isinstance(existing.values, dict)
            else None
        )
        if prev_bound and prev_bound != bound_id:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Session thread '{thread_id}' is bound to student '{prev_bound}' "
                    f"and cannot be reassigned to '{bound_id or 'unbound'}'."
                ),
            )

    guard = await check_input_guardrail(req.message)
    if not guard.allowed:
        return ChatResponse(
            thread_id=thread_id,
            status="blocked",
            route="input_guardrail",
            reply=guard.reason,
            guardrail_category=guard.category,
        )

    config = {"configurable": {"thread_id": thread_id}}
    result = await _graph.ainvoke(
        {
            "messages": [HumanMessage(content=req.message)],
            "caller_role": req.role,
            "bound_student_id": bound_id,
        },
        config=config,
    )
    messages = result.get("messages", [])
    turn_payloads = _extract_current_turn_tool_payloads(messages)
    as_of = next(
        (str(p["as_of"]) for p in reversed(turn_payloads) if "as_of" in p),
        None,
    )

    interrupts = result.get("__interrupt__")
    if interrupts:
        intr_val = interrupts[0].value if hasattr(interrupts[0], "value") else interrupts[0]
        packet = intr_val.get("review_packet") if isinstance(intr_val, dict) else None
        return ChatResponse(
            thread_id=thread_id,
            status="awaiting_approval",
            route=result.get("route", "advisor_drafter"),
            reply="Condonation review packet drafted and awaiting Issuing Authority approval.",
            as_of=as_of or (packet.get("as_of") if isinstance(packet, dict) else None),
            review_packet=packet,
        )

    raw_reply = messages[-1].content if messages else ""
    out_guard = apply_output_guardrail(raw_reply, turn_payloads, req.message)
    return ChatResponse(
        thread_id=thread_id,
        status="completed",
        route=result.get("route", "unknown"),
        reply=out_guard.text,
        as_of=as_of,
        guardrail_category=(
            "output_fallback"
            if out_guard.fallback_triggered
            else ("pii_redacted" if out_guard.pii_redacted else None)
        ),
    )


@app.post("/approve", response_model=ApproveResponse)
async def approve(req: ApproveRequest) -> ApproveResponse:
    """Resume a paused condonation review packet after Issuing Authority sign-off."""
    if _graph is None:
        raise HTTPException(status_code=503, detail="Orchestration graph not initialized.")

    if req.reviewer_role != "issuing_authority":
        raise HTTPException(
            status_code=403,
            detail=(
                f"Role '{req.reviewer_role}' is not authorized to approve or reject "
                "condonation requests. Issuing Authority sign-off is required."
            ),
        )

    config = {"configurable": {"thread_id": req.thread_id}}
    state = await _graph.aget_state(config)
    has_interrupt = bool(
        state and state.tasks and any(getattr(t, "interrupts", None) for t in state.tasks)
    )
    if not has_interrupt:
        raise HTTPException(
            status_code=404,
            detail=f"No pending condonation approval found for thread_id '{req.thread_id}'.",
        )

    result = await _graph.ainvoke(
        Command(
            resume={
                "approved": req.approved,
                "reviewer_role": req.reviewer_role,
                "remarks": req.remarks or "",
            }
        ),
        config=config,
    )
    messages = result.get("messages", [])
    reply = messages[-1].content if messages else ""
    return ApproveResponse(
        thread_id=req.thread_id,
        status="approved" if req.approved else "rejected",
        reply=reply,
        audit_logged=req.approved,
    )


def _require_non_student_role(x_user_role: Optional[str]) -> str:
    """Allow counsellor, issuing_authority, and admin; block student role from roster ingestion/editing."""
    role = (x_user_role or "counsellor").strip().lower()
    if role == "student":
        raise HTTPException(
            status_code=403,
            detail="Access denied: students are not permitted to ingest or edit roster data.",
        )
    if role not in {"counsellor", "issuing_authority", "admin"}:
        raise HTTPException(status_code=403, detail=f"Unsupported role '{role}'.")
    return role


class BatchRenameRequest(BaseModel):
    label: str = Field(min_length=1)


class IngestedRecordUpdate(BaseModel):
    model_config = ConfigDict(extra="allow")

    regno: Optional[str] = None
    name: Optional[str] = None
    email: Optional[str] = None
    section_code: Optional[str] = None
    department: Optional[str] = None
    semester: Optional[int] = Field(default=None, ge=1)
    active: Optional[bool] = None


@app.post("/roster/upload", response_model=RosterUploadResult)
async def roster_upload_endpoint(
    file: UploadFile = File(...),
    strict: bool = Query(default=False),
    label: Optional[str] = Query(default=None),
    x_user_role: Optional[str] = Header(default=None),
) -> RosterUploadResult:
    """Upload a CSV/Excel student roster under a saved label (all roles except student)."""
    role = _require_non_student_role(x_user_role)
    content = await file.read()
    init_db()
    with get_connection() as conn:
        try:
            return upload_roster(
                conn,
                content,
                file.filename or "roster.csv",
                strict=strict,
                label=label,
                created_by_role=role,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/roster/batches")
async def list_batches_endpoint(
    x_user_role: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """List all saved ingestion batches by label."""
    _require_non_student_role(x_user_role)
    init_db()
    with get_connection() as conn:
        return {"batches": list_ingest_batches(conn)}


@app.patch("/roster/batches/{batch_id}")
async def rename_batch_endpoint(
    batch_id: int,
    payload: BatchRenameRequest,
    x_user_role: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Rename an ingestion batch label."""
    _require_non_student_role(x_user_role)
    init_db()
    with get_connection() as conn:
        try:
            return rename_ingest_batch(conn, batch_id, payload.label)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/roster/batches/{batch_id}")
async def delete_batch_endpoint(
    batch_id: int,
    x_user_role: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Delete an ingestion batch and its saved records."""
    _require_non_student_role(x_user_role)
    init_db()
    with get_connection() as conn:
        try:
            delete_ingest_batch(conn, batch_id)
            return {"deleted": True, "batch_id": batch_id}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/roster/batches/{batch_id}/records")
async def list_batch_records_endpoint(
    batch_id: int,
    x_user_role: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """List all ingested records saved under a batch label."""
    _require_non_student_role(x_user_role)
    init_db()
    with get_connection() as conn:
        try:
            return list_batch_records(conn, batch_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.patch("/roster/records/{record_id}")
async def update_record_endpoint(
    record_id: int,
    payload: IngestedRecordUpdate,
    x_user_role: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Edit any field of a saved ingested record."""
    _require_non_student_role(x_user_role)
    init_db()
    with get_connection() as conn:
        try:
            return update_ingested_record(conn, record_id, payload.model_dump(exclude_unset=True))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/roster/records/{record_id}")
async def delete_record_endpoint(
    record_id: int,
    x_user_role: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """Delete a saved ingested record."""
    _require_non_student_role(x_user_role)
    init_db()
    with get_connection() as conn:
        try:
            delete_ingested_record(conn, record_id)
            return {"deleted": True, "record_id": record_id}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/roster/students")
async def list_ingested_students_endpoint(
    limit: int = Query(default=100, ge=1, le=500),
    x_user_role: Optional[str] = Header(default=None),
) -> dict[str, Any]:
    """List ingested student records from attendance.db."""
    _require_non_student_role(x_user_role)
    init_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, regno, name, email, department, semester, active FROM students ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return {"students": [dict(r) for r in rows]}


@app.post("/roster/students", response_model=StudentOut)
async def create_student_endpoint(
    payload: StudentCreate,
    x_user_role: Optional[str] = Header(default=None),
) -> StudentOut:
    """Create a student record, normalizing email and ignoring legacy SMS/WhatsApp fields."""
    _require_non_student_role(x_user_role)
    init_db()
    with get_connection() as conn:
        try:
            return create_student(conn, payload)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/roster/students/{regno}", response_model=StudentOut)
async def update_student_endpoint(
    regno: str,
    payload: StudentUpdate,
    x_user_role: Optional[str] = Header(default=None),
) -> StudentOut:
    """Update a student record, normalizing email and ignoring legacy SMS/WhatsApp fields."""
    _require_non_student_role(x_user_role)
    init_db()
    with get_connection() as conn:
        try:
            return update_student(conn, regno, payload)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
