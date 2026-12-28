# Attendance Risk & Advisor Triage Assistant (FDP 2026)

A multi-agent **Attendance Risk & Advisor Triage Assistant** built with **LangGraph**, **Model Context Protocol (MCP)**, **Groq**, and **FastAPI**. It provides tool-verified attendance lookups, exact denominator-shift recovery math for the 75% threshold, worst-case miss-$k$ risk forecasting, hybrid input/output guardrails, and a human-in-the-loop (HITL) Issuing Authority approval gate for condonation requests.

## Team Details
> **Action Required Before Submission:** Fill in your team details and rename the final archive to `FDP2026_<TeamName>_<ShortTitle>.zip`.

- **Team Name:** `<TeamName>`
- **Project Short Title:** `<ShortTitle>`
- **Team Members & Departments:**
  - `<Member 1 Name>` — `<Department>`
  - `<Member 2 Name>` — `<Department>`

---

## Architecture Overview

1. **FastAPI Service (`app.py`):** Exposes `/health`, `/chat`, and `/approve`, managing the stdio MCP bridge and `AsyncSqliteSaver` checkpointer lifecycle.
2. **Hybrid Guardrails (`guardrails.py`):**
   - **Input:** Deterministic rules + low-temperature Groq semantic intent check to block prompt injections, secret/env probing, and mutation requests while allowing benign phrasing (e.g., *"What is the latest update on my attendance?"*).
   - **Identity Scoping:** Student sessions (`role="student"`, bound `student_id`) are blocked (`403`) from querying other students' records.
   - **Output:** Masks accidental PII patterns and performs scoped numeric grounding against current-turn tool outputs (falling back to a deterministic tool-grounded summary if ungrounded attendance figures appear).
3. **LangGraph Orchestration (`graph.py`):**
   - **Supervisor / Router** classifies queries between:
     - **Attendance & Risk Analyst** (`get_attendance_status`, `simulate_attendance_scenario`)
     - **Advisor & Condonation Drafter** (`check_condonation_eligibility`)
   - **HITL Approval Gate:** Uses LangGraph `interrupt()` to pause eligible condonation requests and return a structured `review_packet` + `thread_id`. `POST /approve` enforces `reviewer_role == "issuing_authority"` before resuming and logging to the condonation audit log (`CONDONATION_LOG_PATH`).
4. **Custom stdio MCP Server (`mcp_server.py`) & Data Layer (`attendance_data.py`, `attendance_math.py`):**
   - Reads fictional anonymized records (`data/attendance_records.json`) fresh on every tool call (no startup cache), returning `as_of` timestamps and exact integer recovery math ($x = \max(0, 3H - 4A)$).
   - Routes all MCP server logs strictly to `stderr` so `stdout` stays pure JSON-RPC.

---

## Local Setup & Run

```bash
# 1. Create virtual environment & install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure environment variables (never commit .env)
cp .env.example .env
# Edit .env and set your GROQ_API_KEY and GROQ_MODEL (default: openai/gpt-oss-120b)

# 3. Start the FastAPI server
uvicorn app:app --host 127.0.0.1 --port 8000
```

### API Endpoints
- `GET /health` — Service readiness, active `GROQ_MODEL`, MCP connection, and checkpointer status.
- `POST /chat` — Conversational lookup, worst-case simulation, or condonation drafting (`message`, optional `thread_id`, `role`, `student_id`).
- `POST /approve` — Resumes a paused condonation `thread_id` (`reviewer_role="issuing_authority"`, `approved`, optional `remarks`).

---

## Testing & Evaluation

- **Unit & Guardrail Tests:**
  ```bash
  pytest -v
  ```
  Covers denominator-shift math, boundaries (`75.0%`, `0` remaining, `<65%`), missing IDs, `simulate_attendance_scenario`, `check_condonation_eligibility`, hybrid input guardrails, PII redaction, and scoped numeric grounding (**27/27 passing**).
- **13-Case Live Evaluation Suite:**
  ```bash
  python eval_suite.py
  ```
  Executes 13 end-to-end cases against a live `uvicorn` instance and writes recorded results to `eval_results.json` (**13/13 passing**).
- **Google Colab:** Open `attendance_risk_colab.ipynb` and run top-to-bottom using only your `GROQ_API_KEY`.

---

## FDP 2026 Submission Checklist

- [x] `app.py`, `mcp_server.py`, `requirements.txt`, `README.md`, and supporting modules
- [x] `attendance_risk_colab.ipynb` (runs top-to-bottom on a fresh runtime with only `GROQ_API_KEY`)
- [x] `eval_suite.py` + `eval_results.json` (13/13 recorded passing cases)
- [x] Zero API keys or real personal data in tracked files (`.env` is gitignored)
- [ ] Fill in Team Name, Short Title, and Team Members/Departments above
- [ ] Prepare 2–4 page report, 5–6 slides, and 3–5 minute demo video (featuring ≥ 1 blocked request)
- [ ] Package as `FDP2026_<TeamName>_<ShortTitle>.zip` (excluding `.env`, `.venv/`, and `*.sqlite`)
