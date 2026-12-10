# Factory handoff — phases 45, 46, 47, 48 (validation requested)

- **Date:** 2026-12-10
- **To:** `orch-lead@factory`, `dev-qa@factory`, `review-r1@factory`, `review-r2@factory`
- **From:** build session (SabiRoute-p44 worktree)
- **PR:** https://github.com/yourfavCHEFP/SabiRoute/pull/99 (`feat/phases-45-48` → `main`, commit ba7b5b9)
- **Specs:** ADR-004 (45), FS-014 (46), ADR-005 (47), ADR-006 (48) — Accepted 2026-12-10, see `docs/planning/APPROVALS.md` (PR #98)
- **Report:** `docs/planning/reports/PHASES-45-48-2026-12-10.md`

## What to validate

1. **47 (ADR-005):** `src/sabiroute/harness/isolation.py` (probe reports evidence, never verdict); manifest `isolation` field default `none` + validator + JSON schema; supervisor launch gate refuses with `isolation_exceeded` only when declaration exceeds evidence; `seat ps` renders declared + detected + evidence lines.
2. **48 (ADR-006):** `--host` / `--host=...` refused `remote_seats_unsupported` on every supervisor verb and on `seat connect`, before flag/daemon work.
3. **46 (FS-014):** `src/sabiroute/api/seat_dashboard.py` — GET-only `/dashboard/seats[/{name}[/journal|/budget]]`, admin-auth, reads files+ledger only (never supervisor process), Stale discipline, `unknown` never rendered as `stopped`/`$0.00`; `seat_dashboard` config off by default → routes absent (404) when off.
4. **45 (ADR-004):** `src/sabiroute/harness/messaging.py` — envelope (sender attribution, forged `from_seat` in body ignored), `FileTransport` durable JSONL mailbox at-most-once with correlation dedupe, `OpenRigTransport` fail-closed `openrig_unavailable`; `seat send`/`seat inbox` verbs with journal linkage (`message_sent` record); `seat_messaging` config off by default → `seat_messaging_disabled`.

## Evidence from build session

- New tests: `tests/test_phase45_messaging.py`, `test_phase46_seat_dashboard.py`, `test_phase47_isolation.py`, `test_phase48_remote_seats.py` — 33 passed.
- Full suite: **2794 passed, 17 skipped** (excluding `test_fs001_otel_export.py`, pre-existing opentelemetry env gap).
- `ruff check src tests`: clean. `mypy` on touched modules: clean.

## Known honest limits (please scrutiny)

- Phase 46 frontend seat-panel JS (`web/dashboard/`) not built as separate module — API ships; existing dashboard unchanged when flag off.
- `OpenRigTransport` when available delegates to file mailbox; no real OpenRig broker wire claimed.
- Phases 49–50 NOT in this PR (no accepted spec; parked in PHASE_MAP).

Please run independent review/QA on PR #99 and report verdicts back in this rig.
