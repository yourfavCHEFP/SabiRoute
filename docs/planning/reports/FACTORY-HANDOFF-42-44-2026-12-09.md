# Factory handoff — phases 42, 43, 44

- **Date:** 2026-12-09
- **To:** `review-r2@factory`, `orch-lead@factory`
- **From:** build session (local worktrees; nothing pushed to origin)
- **Specs:** FS-011, FS-012, FS-013 — all Accepted 2026-12-09 in
  `docs/planning/APPROVALS.md`

## Branches

| Phase | Branch | Build commit | Report commit | Base |
|---|---|---|---|---|
| 42 | `phase42-fs011-outcome-capture` | `1558009` | `8858420` | `origin/main` `820f259` |
| 43 | `phase43-fs012-shadow-eval` | `a9cc9b1` | `b484d86` | `origin/main` `820f259` |
| 44 | `phase44-fs013-offline-queue` | `86060f0` | `e0105c1` | phase-41 `3acae72` |

Phases 42 and 43 are independent of each other and of phase 41. Phase 44
builds on the phase-41 branch because the queue is consulted after the local
fallback, which phase 41 introduced.

## Gate evidence

| Phase | `pytest -q` | `ruff check src tests` | `mypy src` |
|---|---|---|---|
| 42 | 2649 passed, 17 skipped | clean | clean (145 files) |
| 43 | 2664 passed, 17 skipped | clean | clean (148 files) |
| 44 | 2672 passed, 17 skipped | clean | clean (149 files) |

Phase 44's count excludes `tests/test_fs001_otel_export.py`, which fails 8
tests in this environment because `opentelemetry.sdk` is not installed. The
same 8 fail on the phase-42 branch, which does not touch that code, so the
failure is environmental and pre-existing. **This is the one gate that is not
fully green and it is not attributable to these phases.**

## What each phase claims

**Phase 42 (FS-011).** Outcome capture is append-only and content-free. A
request nobody reported is `unknown` and stays in the denominator; a
correction supersedes rather than overwrites; a body carrying prompt or
completion content is refused with the field named, not stripped. Off by
default: flag off means the routes are absent (404), not idle.

**Phase 43 (FS-012).** Shadow evaluation reads synthetic corpora only, and
refuses everything else at load — outside the corpora tree, `source` not
`synthetic`, any captured/replay/transcript/session field, a decision-record
export, an unknown assertion kind. A route that could not be evaluated reports
`null`, never `0`. Reports carry `evidence: synthetic` and never rank routes.

**Phase 44 (FS-013).** The queue is a last resort consulted only after every
route and the local fallback failed. It never turns a failure into a success:
a receipt replaces the error only when the entry was stored, and every refusal
leaves the original 502 with `queue_refusal` naming the reason. Replay is
manual, FIFO per client scope, at-least-once, and failed entries are retained
until purged.

## Known gaps the factory should weigh

1. **Phase 41 (base of 44), carried forward:** streaming fallback is not
   wired — it logs `local_fallback_streaming_unsupported` and fails closed.
   The fallback path has unit coverage of its helpers but no end-to-end HTTP
   test proving `200` + headers + `sabiroute.fallback`.
2. **Phase 42:** the aggregate is computed at read time over decision records
   (a scan at volume); `sweep_expired()` is caller-driven with no scheduler.
3. **Phase 43:** `json_schema` uses a built-in validator and refuses keywords
   it does not implement rather than under-validating; the live executor has
   no test against a real gateway; `timeout_s` is checked between cases, not
   inside a call.
4. **Phase 44:** `queue drain` replays through `LiteLLMClient` with no test
   against a real gateway; deduplication depends on the provider honouring
   `idempotency_key` (stated in `queue status` as `duplicate_risk`);
   `auto_drain` is a config field with no scheduler behind it.

## Not done, deliberately

- Nothing was pushed to origin. No PR was opened. Both need explicit owner
  authorisation.
- Phases 45–48 and PL-1..PL-8 remain PROPOSED and were not built.
