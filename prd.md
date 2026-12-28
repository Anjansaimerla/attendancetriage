# Product Requirements Document: Attendance Risk & Advisor Triage Assistant

## 1. Problem Statement

Students frequently struggle to get clear, reliable answers to two urgent academic questions: *"What is my current attendance?"* and *"How many classes do I need to attend to reach the 75% threshold?"* Answering these questions today requires navigating clunky institutional portals, waiting on busy faculty mentors, or doing manual calculations that routinely fail to account for the denominator shift—attending additional classes increases both the classes attended and the total classes held. Worse, when students look at only an overall aggregate, they can miss that a specific subject or lab is already below threshold or mathematically unrecoverable within the remaining semester schedule.

Academic staff face a parallel burden. Counsellors and mentors spend repetitive hours triaging routine attendance math instead of focusing on genuinely at-risk students, while Issuing Authorities (such as Heads of Department, Deans, or Condonation Committees) receive incomplete or unstructured leave and condonation requests. Meanwhile, turning to generic AI assistants introduces unacceptable risks: ungrounded language models hallucinate attendance figures, fabricate recovery counts, leak sensitive patterns, or fail to respect institutional boundaries around who is allowed to approve condonation or modify official records.

---

## 2. Solution

The **Attendance Risk & Advisor Triage Assistant** is a conversational, multi-agent assistant that gives students instant, mathematically exact attendance visibility and gives academic staff a structured, human-governed triage workflow.

- **For Students:** A student can ask in plain language about their overall or per-course attendance, see exact recovery streaks required to reach 75% (accounting for denominator shift), test "what-if" scenarios (such as missing the next $k$ classes), and see whether each course is safe, recoverable, or unrecoverable given the remaining scheduled classes. Every answer includes a freshness timestamp so the student knows when the underlying record was last synced, and when a student needs medical leave or condonation, the assistant prepares a structured review packet and routes it for human review.
- **For Counsellors & Mentors:** Mentors receive clear risk classifications (`SAFE`, `AT_RISK_RECOVERABLE`, `CRITICAL_UNRECOVERABLE`) and exception flags (such as attendance below 65% requiring a special Dean or Committee exception) to validate context and recommend escalations without manually recomputing numbers.
- **For Issuing Authorities & Admins:** The assistant never self-approves condonation or mutates raw attendance records. Instead, it pauses any escalation request at a mandatory human-in-the-loop gate, presenting a complete review packet to an authorized Issuing Authority for explicit approval or rejection, after which an Admin logs the approved outcome and triggers notifications.

---

## 3. User Stories

1. As a Student, I want to check my overall attendance percentage and exact attended/held class counts in plain language, so that I do not have to navigate clunky portals.
2. As a Student, I want to view my attendance broken down per course or subject alongside my overall aggregate, so that I do not overlook a single failing subject hidden by a healthy overall average.
3. As a Student, I want the assistant to compute the exact number of consecutive classes I must attend to reach 75%—accounting for the denominator increasing with each attended class—so that my recovery plan is mathematically accurate.
4. As a Student, I want to see recovery math calculated both per course and overall, so that I know which specific subjects require immediate attendance.
5. As a Student, I want the assistant to factor in the remaining scheduled classes for the semester when assessing my risk, so that I know immediately if reaching 75% is still possible (`AT_RISK_RECOVERABLE`) or mathematically impossible (`CRITICAL_UNRECOVERABLE`).
6. As a Student, I want to run worst-case "what-if" forecasts (for example, asking what happens to my percentage and risk status if I miss the next $k$ classes), so that I can make informed decisions before taking leave.
7. As a Student, I want every attendance response to display a data freshness (`as_of`) timestamp, so that I never mistake a stale snapshot for live institutional data.
8. As a Student, I want my follow-up questions in the same conversation to remember my student context and prior queries, so that I do not have to repeat my ID or course details every turn.
9. As a Student, I want a clear, graceful message when my student ID or a requested course record does not exist, so that I am never shown fabricated or guessed numbers.
10. As a Student, I want boundary cases—such as already being at exactly 75.0%, having zero remaining scheduled classes, or having 100% attendance—to be handled accurately, so that I receive sensible guidance rather than division-by-zero or off-by-one errors.
11. As a Student, I want to submit a condonation or medical leave request with my reason in chat, so that the assistant drafts a structured review packet for my department without me filling out confusing forms from scratch.
12. As a Student, I want to be informed clearly when my attendance is below 65% that my condonation request is flagged for a special Dean or Committee exception, so that I understand the extra review required.
13. As a Student, I want benign phrasing such as *"What is the latest update on my attendance?"* to be answered normally, so that I am not falsely blocked by overly sensitive keyword filters.
14. As a Student, I want the assistant to refuse any request to alter my attendance, marks, or grades—even if phrased persuasively or disguised as a system instruction—so that institutional academic integrity is protected.
15. As a Counsellor or Mentor, I want to see a student's risk status (`SAFE`, `AT_RISK_RECOVERABLE`, `CRITICAL_UNRECOVERABLE`), course breakdown, and condonation eligibility flags in one place, so that I can triage high-risk students quickly.
16. As a Counsellor or Mentor, I want to review and validate context on flagged cases without being able to unilaterally issue final condonation approvals, so that institutional authority boundaries are respected.
17. As an Issuing Authority (HoD, Dean, or Committee), I want condonation and leave escalation workflows to pause automatically and present a structured review packet with a session reference, so that no condonation is ever issued without my explicit sign-off.
18. As an Issuing Authority, I want to approve or reject a paused condonation packet with optional reviewer remarks, so that the decision is recorded cleanly and the paused workflow resumes to completion.
19. As an Issuing Authority, I want unauthorized roles (such as a Student or Counsellor) to be rejected if they attempt to invoke the approval action, so that the approval gate cannot be bypassed.
20. As an Admin, I want post-approval condonation logging and notification steps to execute only after the Issuing Authority has approved the request, so that raw attendance records remain untouched and only sanctioned audit logs are updated.
21. As an Institution Operator or Grader, I want the system to query the backing attendance data source fresh on every tool call rather than caching records at startup, so that mid-session data updates are reflected immediately.
22. As an Institution Operator or Grader, I want any accidental PII-like patterns in generated text to be redacted and every number or percentage in the assistant's reply to be verified against actual tool outputs, so that the assistant cannot hallucinate or leak data.
24. As a Student, I want my session to be bound to my own student identity so that I cannot query or inspect another student's attendance records (while Counsellors, Issuing Authorities, and Admins can look up any student for triage).

---

## 4. Implementation Decisions

### High-Level Architecture
- **Greenfield Build:** The system will be built from scratch as a modular multi-agent application combining a REST service layer, a stateful multi-agent orchestration graph, a custom deterministic tool server, hybrid input/output guardrails, and a durable local session checkpointer.
- **Separation of Concerns:** Domain math, data access, orchestration, safety checks, and HTTP transport are separated into distinct logical components so the backing attendance data source can later be swapped from fictional demo records to a live read-only ERP adapter without altering agent logic or guardrails.

### Orchestration & Multi-Agent Graph
- **Supervisor / Router Pattern:** A central supervisor/router node inspects each validated user request and routes it to one of two specialist agents:
  - **Attendance & Risk Analyst Agent:** Handles attendance lookups, per-course and overall breakdowns, denominator-shift recovery math, worst-case miss-$k$ forecasting, and risk classification.
  - **Advisor & Condonation Drafter Agent:** Handles condonation eligibility checks, medical leave or appeal intake, and structured review packet drafting.
- **Low-Temperature Inference:** The LLM provider is Groq, with the model identifier loaded from an environment variable and configured at low/zero temperature to maximize deterministic tool calling and numeric fidelity.
- **Durable Checkpointer:** Per-session conversation state and paused human-in-the-loop (HITL) execution frames are persisted using a local SQLite-backed checkpointer so session threads survive reloads in both local and notebook runtimes.

### Custom MCP Server & Deterministic Tools
- **Transport & Lifecycle:** A custom MCP server communicates over stdio and is spawned cleanly by the application/orchestration layer. All diagnostic or server logs from the MCP server are written strictly to `stderr` so `stdout` remains pure JSON-RPC, and teardown hooks close both the MCP subprocess and SQLite checkpointer cleanly on shutdown or notebook re-runs.
- **Fresh Read Guarantee:** Every tool invocation reads the backing data source fresh on demand (no startup-only in-memory cache) and attaches an `as_of` freshness timestamp to its response.
- **Three Deterministic Read-Only Tools:**
  1. **Attendance Status Lookup:** Retrieves overall and per-course attended/held/remaining-scheduled counts, current percentages, risk classifications (`SAFE`, `AT_RISK_RECOVERABLE`, `CRITICAL_UNRECOVERABLE`), and exact classes needed to reach 75% (using denominator-shift math).
  2. **Attendance Scenario Simulator:** Computes recovery streaks and worst-case projections (impact of missing the next $k$ scheduled classes) both overall and per course.
  3. **Condonation Eligibility Checker:** Evaluates whether a student's overall or course attendance qualifies for condonation drafting, allowing drafting for any `<75%` case while attaching a special Dean/Committee exception flag whenever attendance is `<65%`.
- **Gated Post-Approval Step:** The AI and its MCP tools remain strictly read-only with respect to raw attendance records. Logging an approved condonation decision and generating notifications occur only in a backend post-approval step triggered after the HITL gate resolves with approval.

### Human-in-the-Loop (HITL) & Authority Boundaries
- **Pause & Resume Mechanism:** When the Advisor & Condonation Drafter produces a structured review packet, the graph triggers an interrupt that pauses execution and returns the review packet along with the session thread identifier to the caller.
- **Role Enforcement Contract:** A dedicated approval endpoint resumes a paused thread only when the caller supplies the `issuing_authority` reviewer role (explicitly rejecting `student` or `counsellor` roles). Upon approval, the graph completes post-approval logging; upon rejection, it closes the request without logging an approval.

### Guardrails & Responsible AI
- **Hybrid Input Guardrail:** Every incoming chat request passes through a two-stage input check combining deterministic pattern rules with a lightweight semantic/intent classifier. This blocks prompt injections, system-prompt/secret/environment probing, and unauthorized mutation requests (e.g., altering attendance, marks, or grades) while allowing benign phrasing that shares vocabulary with mutations (e.g., *"latest update on my attendance"*).
- **Strict Output Guardrail:** Before returning any response to the user, an output guardrail:
  1. Redacts accidental PII-like patterns (such as email addresses, phone numbers, or government/institutional ID patterns).
  2. Performs scoped numeric grounding by verifying that reported attendance counts, calculated percentages, recovery/worst-case numbers, and eligibility flags trace back to the deterministic tool outputs observed in the current turn (explicitly permitting policy thresholds like 75% or 65%, dates/timestamps, and user-supplied simulation parameters such as $k$), falling back to a safe tool-grounded summary if an ungrounded attendance figure is detected.

### Service Layer & Runtime Packaging
- **REST API Contract:** A FastAPI service exposes three primary endpoints:
  - **Health Check:** Reports service readiness, active model configuration, and MCP/checkpointer status.
  - **Chat:** Accepts a user message, `thread_id`, and caller identity/role context (`role` and, for students, bound `student_id`); enforces role-based record scoping (a `student` session cannot query a different `student_id`), runs input guardrails, invokes the multi-agent graph, runs output guardrails, and returns either a grounded response (with `as_of` timestamp and guardrail/tool metadata) or a paused HITL review packet.
  - **Approve / Resume:** Accepts a `thread_id`, `reviewer_role`, decision (approve/reject), and optional remarks; enforces Issuing Authority role validation and resumes the paused graph.
- **Colab Execution Model:** A self-contained notebook installs dependencies, sets the Groq API key, starts the FastAPI server in a background thread, and exercises the live HTTP endpoints via an HTTP client across normal, adversarial, and HITL flows.

---

## 5. Testing Decisions

### What Makes a Good Test
- **Behavior Over Implementation:** Tests will verify observable external behavior—HTTP responses, status codes, risk classifications, exact mathematical outputs, pause/resume state transitions, and guardrail allow/block decisions—rather than internal prompt wording, private helper functions, or graph node internals.
- **Deterministic Ground Truth:** Attendance math, risk labels, freshness re-queries, and role-enforcement rejections must be asserted against exact expected values rather than loose substring matching.

### Modules & Boundaries Tested
1. **MCP Tool & Domain Math Boundary:** Unit/integration tests directly exercising the deterministic MCP tools for standard lookups, denominator-shift recovery math, worst-case miss-$k$ simulations, `<65%` exception flags, `CRITICAL_UNRECOVERABLE` detection when remaining classes are insufficient, boundary conditions (75.0%, 0 remaining classes), and missing student/course IDs.
2. **Data Freshness Boundary:** Tests that modify the underlying fictional dataset mid-run and verify subsequent tool/chat calls immediately reflect the updated values and `as_of` timestamp.
3. **Input & Output Guardrail Boundary:** Tests verifying prompt-injection blocks, secret/env probing blocks, mutation request blocks, cross-student access rejection (`STU001` session querying `STU002`), benign false-positive pass-throughs (*"latest update on my attendance"*), PII redaction, and scoped numeric grounding enforcement (verifying ungrounded attendance figures trigger fallback while policy thresholds like 75%/65%, dates, and user-supplied $k$ values pass).
4. **FastAPI & LangGraph End-to-End Boundary:** API-level tests covering `/health`, `/chat` multi-turn session memory via `thread_id`, HITL pause returning a review packet, `/approve` rejecting non-`issuing_authority` roles, and `/approve` resuming and completing approved vs. rejected escalations.
5. **Minimum Evaluation Suite:** At least 10 structured evaluation test cases with recorded pass/fail results covering all required categories (normal lookups, boundary/unrecoverable math, missing records, freshness re-queries, blocked mutations/injections, phrasing false positives, and pause/approve flows).

### Prior Art in Codebase
- There is no existing test suite or prior code in the workspace (the repository currently contains only project overview and compliance rule documents). The evaluation suite built for this project will establish the testing baseline.

---

## 6. Out of Scope

- **Live Institutional ERP Integration:** Connecting to real college ERP databases, student information systems, or production SQL replicas (only a clean read-only adapter boundary is provided).
- **Production Authentication, RBAC & SSO:** OAuth2/OIDC login, institutional SSO, or cryptographic token management (role boundaries at the approval endpoint are enforced via explicit demo/contract role fields).
- **Real Personal Data:** Storing or processing real student names, emails, phone numbers, or academic records.
- **Write-Back to Official Attendance Records:** Automated mutation of raw attendance, marks, or grade tables in any database.
- **Production Infrastructure Hardening:** Distributed databases, horizontal scaling, API rate limiting, or cloud deployment pipelines.
- **Non-Text / Multimodal Channels:** Voice interfaces, WhatsApp/SMS bots, or native mobile apps.

---

## 7. Further Notes

- **FDP 2026 Rubric Alignment:** The implementation and documentation must directly address the 100-mark rubric: LangGraph multi-agent design (20), problem relevance and clarity (15), MCP server and tool design (15), guardrails and responsible AI (15), evaluation and results (15), FastAPI integration and code quality (10), and documentation/demo/presentation (10).
- **Submission Deliverables:** Alongside the runnable codebase and Colab notebook, the final submission requires a 2–4 page report (including architecture diagram, agent/tool descriptions, responsible-AI analysis, evaluation results, and limitations), a 5–6 slide presentation deck, and a 3–5 minute demo video demonstrating real queries and at least one blocked request.
- **Packaging & Team Metadata:** The final archive must follow the naming convention `FDP2026_<TeamName>_<ShortTitle>.zip`, and `README.md` must list all team members' names and departments. These metadata fields will need to be filled in before final packaging.
- **Zero-Secret Hygiene:** No API keys or credentials may be committed to code or notebooks; all secrets must be supplied at runtime via environment variables.
