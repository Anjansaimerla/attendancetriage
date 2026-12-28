Refactor the attendance management backend in this repo to use **Gmail as the primary notification channel** instead of SMS or WhatsApp, keeping the budget strictly ₹0 and preserving `NOTIFY_BACKEND=mock` as the default for tests/Colab.

### Scope & Hard Constraints
- Do NOT introduce commercial SMS gateways, Meta WhatsApp Cloud API, DLT fields, or unofficial WhatsApp wrappers.
- Keep diffs minimal and surgical; update only the relevant models, upload/sync logic, notifier, config, and tests.
- Prefer `notification_logs` in the database as the source of truth for deduplication and audit trails (keep JSONL outbox only if already expected by existing tests, otherwise consolidate).

### Required Changes
1. **Database Blueprint & Models (`models.py` / migrations)**
   - Ensure `students` has `email` (indexed, required for active notifications) and does NOT require `phone` or E.164 normalization.
   - Ensure `sections`, `attendance_sessions`, and `attendance_records` match the Gmail-first blueprint.
   - Add/update `notification_logs` with `UNIQUE (regno, alert_type, alert_date, channel)` (`uq_notif_dedup`), `channel` defaulting to `"gmail"`, `status` (`"SENT"`, `"FAILED"`, `"SKIPPED_DUP"`), `provider_ref` (SMTP Message-ID / response), and `sent_at`.

2. **Roster Upload & CRUD Validation**
   - Update CSV/Excel roster upload and student create/update schemas to validate `email` (normalize lowercase/trim) and ignore/drop SMS/WhatsApp-specific fields.
   - Return clear row-level validation errors for missing/invalid emails without failing valid rows unless strict mode is requested.

3. **Notifier & Daily ERP Sync (`notifier.py` + sync job)**
   - Support `NOTIFY_BACKEND` values: `mock` (default), `gmail` (SMTP via `smtp.gmail.com:587` + STARTTLS using `GMAIL_SENDER` and `GMAIL_APP_PASSWORD`).
   - Enforce idempotency using `(regno, alert_type, alert_date, "gmail")` before sending; handle `IntegrityError` / duplicate retries as `SKIPPED_DUP`.
   - Add a configurable per-email pacing delay (`GMAIL_SEND_DELAY_SEC`, default `0.5`) and catch/log SMTP failures to `notification_logs` with `status="FAILED"` so one bad address does not abort the batch.

4. **Config & Tests**
   - Update `.env.example` / config docs to list `NOTIFY_BACKEND`, `SMTP_HOST`, `SMTP_PORT`, `GMAIL_SENDER`, `GMAIL_APP_PASSWORD`, `GMAIL_SEND_DELAY_SEC`.
   - Add unit tests covering: (a) roster upload email validation, (b) `mock` mode outbox/DB logging, (c) `gmail` mode deduplication on retry, and (d) SMTP failure isolation.

### Output Format
- List every modified file with a 1-line summary.
- Show exact commands to run migrations/DB init and `pytest`.
- Flag any remaining manual steps (e.g., creating the dedicated Gmail App Password).