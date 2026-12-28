1. Pitch & Pain Point

Students repeatedly ask mentors and check clunky portals to answer two questions: "What is my attendance?" and "How many classes do I need to reach 75%?" Manual recovery math frequently misses the denominator shift (attending $x$ more classes increases both attended and held classes), and generic LLMs hallucinate numbers if left ungrounded.

This project is a multi-agent Attendance Risk & Advisor Triage assistant that delivers tool-verified attendance lookups, exact recovery and worst-case risk forecasting, strict guardrails against unauthorized edits or injections, and a human-in-the-loop approval gate before any condonation or leave escalation is logged.

2. How It Works (Conceptual Flow)

Input & Guardrails: Every incoming request passes through input checks that block prompt injections, secret/env probing, and attempts to modify attendance, marks, or grades—while allowing normal lookups (including phrases like "latest update on my attendance").

Intent Routing: A supervisor/router classifies safe requests into either attendance checking / risk forecasting or advisor escalation / condonation drafting.

Fresh Deterministic Read: Read-only tools query the backing data source fresh on every call (never relying on a stale startup cache) and return exact counts, recovery math, risk status (SAFE, AT_RISK_RECOVERABLE, CRITICAL_UNRECOVERABLE), and a freshness timestamp (as_of).

Human-in-the-Loop Escalation Gate: For condonation, medical leave, or appeal requests, the system drafts a structured review packet and pauses until an authorized human reviewer approves or rejects it.

Output Guardrails & Session Memory: Output checks redact accidental PII-like patterns, verify numeric grounding against tool outputs, and persist per-session state so follow-up questions stay bound to the same conversation.

3. Roles & Authority Boundaries

Student: Checks own attendance, recovery streak, and risk status; submits condonation/leave requests with a reason.

Counsellor / Mentor: Reviews flagged risk cases and validates context; recommends escalations rather than self-approving final decisions.

Issuing Authority (Condonation Approver — e.g., HoD / Dean / Committee): Acts as the human-in-the-loop approval gate for final condonation decisions (institution-specific and configurable).

Admin: Executes post-approval record logging and notifications once the issuing authority signs off.

Key principle: The AI never issues condonation or mutates raw attendance records.

4. Data Freshness & ERP Strategy

Grading / Demo Mode (Default): Uses fictional, anonymized student records read fresh on every tool invocation, requiring only a Groq API key to run top-to-bottom on a fresh Colab runtime.

Real Deployment Mode (Swappable Adapter): Sits behind a read-only data-source boundary so a college ERP REST API, SQL read-replica/view, or scheduled export bridge can be swapped in via environment configuration without changing agent logic or guardrails.

Freshness Transparency: Every response surfaces its as_of / sync timestamp so users never mistake a stale snapshot for live data.

5. FDP 2026 Compliance Checklist (No Modules Named)

Orchestration: Multi-agent graph with a supervisor/router and at least two specialist agents.

Tooling: At least one custom MCP server exposing at least two deterministic tools.

Model Provider: Groq, with the model name loaded from an environment variable and low/zero temperature for numeric accuracy.

Service Layer: REST API exposing health, chat, and approval/resume capabilities.

Safety & State: Input and output guardrails, human approval for hard-to-undo actions, and per-session memory via a checkpointer.

Evaluation: At least 10 test cases covering normal lookups, boundary/unrecoverable math, missing records, freshness re-queries, blocked mutations/injections, phrasing false positives, and pause/approve flows.

Privacy & Packaging: Zero secrets or real personal data; runs cleanly in Colab with only a Groq key; paired with a 2–4 page report, 5–6 slides, and a 3–5 minute demo video (featuring at least one blocked request).

6. Sizing & Scope Assumptions

Grading / Demo: ~1–5 concurrent users (team, faculty, graders).

Pilot Rollout Assumption: Departmental scale (tens to a few hundred students, single-digit to a few dozen staff), with quiet baseline traffic and spiky exam-week/cutoff bursts.

Out of Scope for Grading Build: Live ERP credentials, production RBAC/SSO, rate limiting, and durable distributed databases (explicitly documented as limitations / future work).