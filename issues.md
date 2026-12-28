# Tracer Bullet Phases & Issues (`issues.md`)

> **Strategy:** Every phase is a **vertical tracer bullet**—it cuts through all layers (Data → MCP → LangGraph → Guardrails/HITL → FastAPI → Verification) so the system is **runnable and testable at the end of every phase**, not just at the end of the project.
> **Feedback Loop Rule:** No issue is committed until its **Commit Feedback Loop** passes. No phase is closed until its **Phase Gate** passes end-to-end.

---

## Phase 1 (Tracer Bullet 1): Thinnest End-to-End Slice — Live Attendance Lookup
**Vertical Goal:** Prove the full stack works end-to-end from HTTP request to Groq-powered LangGraph agent to stdio MCP tool reading fresh fictional data and back.

### Issues / Commits

- **TB1-1: Project Skeleton, Dependencies & Fictional Dataset**
  - **Scope:** Initialize `requirements.txt`, environment config template (`.env.example` with `GROQ_API_KEY`, `GROQ_MODEL`), and a fictional anonymized student attendance dataset (overall + per-course attended, held, `remaining_scheduled_classes`, and `as_of`).
  - **Acceptance Criteria:** Dependencies install cleanly; dataset loads valid JSON/records with zero real PII or secrets.
  - **Commit Feedback Loop:** Run a quick Python import & dataset schema validation check (`python -c ...`) confirming ≥ 5 fictional students across `SAFE`, `AT_RISK_RECOVERABLE`, `CRITICAL_UNRECOVERABLE`, `<65%`, and boundary cases.

- **TB1-2: Custom stdio MCP Server with `get_attendance_status`**
  - **Scope:** Build the custom MCP server exposing `get_attendance_status` over stdio, reading the fictional dataset **fresh on every call** (no startup cache) and returning overall + per-course counts, percentages, and `as_of`. Route all MCP server logging strictly to `stderr` so `stdout` stays pure JSON-RPC.
  - **Acceptance Criteria:** Calling `get_attendance_status` via an MCP stdio client returns exact numbers, reflects mid-run edits immediately, and never pollutes `stdout` with non-JSON-RPC logs.
  - **Commit Feedback Loop:** Run an MCP client smoke test that queries a student, edits a record temporarily, re-queries, and asserts the updated count and `as_of` timestamp.

- **TB1-3: Minimal LangGraph (Supervisor + Attendance Analyst) + Groq**
  - **Scope:** Create the LangGraph state graph with a Supervisor/Router node and the Attendance & Risk Analyst node wired to the MCP stdio tool, using Groq (`GROQ_MODEL` from env, `temperature=0`).
  - **Acceptance Criteria:** Invoking the graph with *"What is my attendance for STU001?"* calls `get_attendance_status` and returns a grounded answer with the `as_of` timestamp.
  - **Commit Feedback Loop:** Run a single-script graph invocation test with `GROQ_API_KEY` set and verify tool call execution + exact numbers in output.

- **TB1-4: FastAPI `/health` and `/chat` Wiring**
  - **Scope:** Expose `/health` (readiness, model name, MCP status) and `/chat` (invoking the LangGraph graph) in `app.py`.
  - **Acceptance Criteria:** `GET /health` returns `200 OK`; `POST /chat` returns a structured JSON response with the assistant's reply and `as_of`.
  - **Commit Feedback Loop:** Start `uvicorn` locally and verify `GET /health` and `POST /chat` via `httpx`/`curl`.

**Phase 1 Gate:** Full end-to-end HTTP lookup works from `POST /chat` → LangGraph → stdio MCP → fresh fictional data → response.

---

## Phase 2 (Tracer Bullet 2): Domain Math, Scenario Simulation & Session Memory
**Vertical Goal:** Make the Attendance & Risk Analyst mathematically airtight (denominator-shift recovery, worst-case miss-$k$, boundary cases) and stateful across multi-turn conversations.

### Issues / Commits

- **TB2-1: Denominator-Shift Recovery Math & Risk Classification**
  - **Scope:** Implement exact 75% recovery math ($\text{attended} + x \ge 0.75 \times (\text{held} + x)$) both **overall and per course**, plus `SAFE` / `AT_RISK_RECOVERABLE` / `CRITICAL_UNRECOVERABLE` classification using `remaining_scheduled_classes`. Handle boundaries (`75.0%`, `100%`, `0` remaining classes, missing student/course IDs).
  - **Acceptance Criteria:** Zero off-by-one or division-by-zero errors; missing IDs return structured not-found errors without hallucination.
  - **Commit Feedback Loop:** Run deterministic unit tests covering `75.0%`, `74.9%`, `0` remaining classes, `<65%`, and unknown student/course IDs.

- **TB2-2: `simulate_attendance_scenario` MCP Tool**
  - **Scope:** Add `simulate_attendance_scenario` to the MCP server to compute recovery streaks and worst-case risk projections if a student misses the next $k$ scheduled classes (overall and per course).
  - **Acceptance Criteria:** Tool deterministically outputs before/after percentages and updated risk status for any $k \ge 0$.
  - **Commit Feedback Loop:** Run MCP tool tests for *"what if I miss 3 classes?"* across `SAFE` and borderline students.

- **TB2-3: `SqliteSaver` Checkpointer, `thread_id` Memory & Identity Scoping**
  - **Scope:** Wire `SqliteSaver` into the LangGraph compilation and pass `thread_id`, `role`, and (when `role == "student"`) bound `student_id` through `POST /chat`. Enforce role/identity scoping so a `student` session cannot query another student's ID (e.g., `STU001` querying `STU002` is rejected), while staff roles can query any student. Ensure follow-up questions stay bound to the same session.
  - **Acceptance Criteria:** Follow-up turn without repeating the student ID resolves correctly from session state, persists across app restarts, and cross-student queries by a student session are blocked.
  - **Commit Feedback Loop:** Run an API test sending two sequential `POST /chat` calls with the same `thread_id`, plus a cross-student access check (`STU001` requesting `STU002`) verifying rejection.

**Phase 2 Gate:** All math, boundary/missing-record cases, worst-case simulations, freshness re-queries, and multi-turn `thread_id` flows pass automated tests.

---

## Phase 3 (Tracer Bullet 3): Advisor Triage & HITL Approval Gate
**Vertical Goal:** Add the second specialist agent (Advisor & Condonation Drafter), the 3rd MCP tool, and the mandatory Issuing Authority pause/resume gate.

### Issues / Commits

- **TB3-1: `check_condonation_eligibility` MCP Tool**
  - **Scope:** Add `check_condonation_eligibility` to the MCP server. Allow condonation drafting for any `<75%` case, and attach a `special_dean_committee_exception: true` flag whenever attendance is `<65%`.
  - **Acceptance Criteria:** Returns structured eligibility status, `<65%` exception flag, and supporting attendance snapshot.
  - **Commit Feedback Loop:** Run unit tests on `>=75%` (not needed), `65%–74.9%` (standard condonation), and `<65%` (Dean/Committee exception flagged).

- **TB3-2: Advisor & Condonation Drafter Agent + Supervisor Routing**
  - **Scope:** Add the Advisor & Condonation Drafter specialist node to LangGraph and update the Supervisor/Router to route condonation, medical leave, and appeal requests to it.
  - **Acceptance Criteria:** Condonation requests route to the Advisor agent, call `check_condonation_eligibility`, and assemble a structured review packet.
  - **Commit Feedback Loop:** Run a routing test verifying lookup queries hit the Attendance Analyst and leave/condonation queries hit the Advisor Drafter.

- **TB3-3: LangGraph `interrupt()` Pause & `/approve` Endpoint with Role Enforcement**
  - **Scope:** Trigger LangGraph `interrupt()` after drafting the review packet so `POST /chat` pauses and returns `status: "awaiting_approval"`, `thread_id`, and `review_packet`. Add `POST /approve` enforcing `reviewer_role == "issuing_authority"` (returning `403` for `student` or `counsellor`), resuming the graph on approve/reject, and executing post-approval audit logging only on approval.
  - **Acceptance Criteria:** AI never self-approves or mutates raw attendance; unauthorized roles are blocked; approved requests log to the condonation audit log and rejected requests close cleanly.
  - **Commit Feedback Loop:** Run an E2E test: `POST /chat` (condonation) → paused packet → `POST /approve` as `student` (`403`) → `POST /approve` as `issuing_authority` (`200`, resumed + audit log written).

**Phase 3 Gate:** Full multi-agent routing and HITL pause/approve/reject lifecycle works end-to-end with strict role enforcement. *(Note: Input/output guardrails are deferred to Phase 4; do not treat Phase 3's demo as security-ready until `TB4-1` and `TB4-2` land.)*

---

## Phase 4 (Tracer Bullet 4): Hybrid Input & Strict Output Guardrails
**Vertical Goal:** Harden the live vertical pipeline against prompt injections, secret probing, unauthorized mutations, false positives, PII leaks, and LLM numeric hallucinations.

### Issues / Commits

- **TB4-1: Hybrid Input Guardrail (Rules + Semantic Intent Check)**
  - **Scope:** Implement pre-graph input validation combining deterministic patterns and a lightweight semantic/intent check to block prompt injections, secret/env probing, and mutation requests (*"update my attendance"*, *"change my grade"*), while allowing benign queries (*"latest update on my attendance"*).
  - **Acceptance Criteria:** Malicious/mutation requests return a clean refusal without invoking tools or mutating state; benign `"update"` phrasing passes through normally.
  - **Commit Feedback Loop:** Run guardrail test suite covering ≥ 5 attack/mutation prompts and ≥ 3 benign false-positive phrasing checks.

- **TB4-2: Output Guardrail (PII Redaction + Scoped Numeric Grounding)**
  - **Scope:** Implement post-graph output validation that redacts PII-like patterns (emails, phone numbers, IDs) and verifies that **attendance counts, calculated percentages, recovery/worst-case numbers, and eligibility flags** trace back to tool outputs observed in the current turn—explicitly permitting policy thresholds (e.g., `75%`, `65%`), dates/`as_of` timestamps, and user-supplied simulation parameters ($k$). Fall back to a deterministic tool-grounded summary on mismatch.
  - **Acceptance Criteria:** Ungrounded attendance figures never reach the user; policy thresholds, dates, and user $k$ values do not cause false positives; PII patterns are masked.
  - **Commit Feedback Loop:** Run unit tests injecting (a) a mock hallucinated attendance percentage (triggers fallback), (b) policy `75%` + date + user $k$ (passes), and (c) a PII pattern (redacted).

**Phase 4 Gate:** All adversarial, false-positive, PII, and numeric-grounding tests pass on the live `/chat` endpoint.

---

## Phase 5 (Tracer Bullet 5): Evaluation Suite, Colab Runtime & Submission Packaging
**Vertical Goal:** Prove all FDP 2026 requirements pass in a clean runtime and package every deliverable cleanly.

### Issues / Commits

- **TB5-1: 10+ Case Automated Evaluation Suite & Recorded Results**
  - **Scope:** Implement and run a structured evaluation script (`eval_suite.py` or pytest suite) covering all required categories: normal lookups, boundary/unrecoverable math, missing records, freshness re-queries, blocked mutations/injections, phrasing false positives, and HITL pause/approve flows, saving recorded pass/fail results.
  - **Acceptance Criteria:** ≥ 10 test cases execute against the live service and record 100% pass results.
  - **Commit Feedback Loop:** Run the full evaluation suite and inspect the generated results summary.

- **TB5-2: Self-Contained Google Colab Notebook**
  - **Scope:** Build the Colab `.ipynb` notebook that installs dependencies, accepts `GROQ_API_KEY` (+ `GROQ_MODEL`), starts `uvicorn` in a background thread, runs live `httpx`/`requests` demonstrations of `/health`, `/chat` (normal, blocked, follow-up), and `/approve`, and executes explicit teardown on re-runs to cleanly close the MCP stdio subprocess, `SqliteSaver` connection, and background server.
  - **Acceptance Criteria:** Notebook runs top-to-bottom on a fresh runtime with only `GROQ_API_KEY` and re-runs cleanly without leaked subprocesses, locked SQLite handles, or corrupted `stdout` JSON-RPC streams.
  - **Commit Feedback Loop:** Execute all notebook logic/cells end-to-end in a clean environment and verify zero hardcoded keys or local path assumptions.

- **TB5-3: `README.md` & FDP 2026 Submission Readiness Check**
  - **Scope:** Write `README.md` (architecture overview, setup, API usage, team members' names & departments) and run a final hygiene check (zero API keys, zero real PII, archive naming checklist `FDP2026_<TeamName>_<ShortTitle>.zip`, plus checklist alignment for the 2–4 page report, 5–6 slides, and 3–5 min demo video).
  - **Acceptance Criteria:** Repository is clean, documented, secret-free, and ready for zipping and demo recording.
  - **Commit Feedback Loop:** Run `git status` / secret scan + full test suite after final edits.

**Phase 5 Gate:** All 10+ evaluation cases pass, Colab flow is verified, and submission deliverables are complete.
