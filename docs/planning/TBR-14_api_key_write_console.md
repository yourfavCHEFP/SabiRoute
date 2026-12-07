# TBR-14: API-key lifecycle console (row 3) — **Accepted**

- **Status:** **Accepted (2026-12-07, owner — signature page `TBR-14-TBR-17-SIGNATURE.md`).**
- **Depends on:** FS-003 (API-key lifecycle: list and allowlist), Accepted 2026-12-04 — shipped `GET /admin/api-keys`, `allowed_models`, `/v1/models`.
- **Closes:** Tier B §3 row 3 ("API key lifecycle UI"). Read half is **already built**; this spec is the write half only.
- **Amends, if accepted:** the read-only console rule (D-08) **for key lifecycle only**.

## What already exists (VERIFIED BY INSPECTION on `origin/main` @ `3bebd40`)

| Surface | Where | State |
|---|---|---|
| `GET /admin/api-keys` (paginated, no digest) | `src/sabiroute/api/admin.py` | Built |
| `POST /admin/api-keys`, `/{id}/rotate`, `/{id}/revoke` | `src/sabiroute/api/admin.py` | Built |
| `GET\|PUT\|DELETE /api-keys/{id}/budget`, `/{id}/rate-limit`, `GET /{id}/usage` | `src/sabiroute/api/admin.py` | Built |
| Console Keys view (list + allowlist, read-only) | `web/dashboard/dashboard.js` `renderKeys()` | Built |
| Console **write** of any kind | — | **Does not exist**: the dashboard issues zero POST/PUT/PATCH/DELETE |

FS-003's non-goal stands today: "Console key creation, rotation or revocation. The console stays read-only… adding a write path is a separate decision with its own security review." **This spec is that decision.**

## The decision (D-14-A … D-14-E) — this is the row 3 write-policy question

Three options were weighed:

1. **CLI-only.** Keep D-08 intact; ship `sabiroute keys create|rotate|revoke` and leave the console read-only. Zero new attack surface. Cost: an operator with a browser must open a terminal; a CLI already exists for setup (`setup_cli.py`), so this is cheap.
2. **Console write, reusing the existing admin endpoints** (recommended). No new backend surface: the endpoints, auth and audit already exist. The console gains a form that calls them, behind an explicit flag.
3. **Console write for config keys** (rewriting `config.yaml` from the browser). Rejected: it gives the console a second write path into validated config, which `artifacts/omniroute-reverse-engineering-2026-12-04.md` §4 forbids.

**Recommended: option 2, narrowly.** The write endpoints already exist and are already admin-key authenticated, so the console changes *who types the request*, not *what the server can do*; the risk concentrates in the UI and is bounded by the five controls below.

- **D-14-A:** the console may call **only** these mutating routes — `POST /admin/api-keys`, `POST /admin/api-keys/{id}/rotate`, `POST /admin/api-keys/{id}/revoke`, `PUT|DELETE /api-keys/{id}/budget`, `PUT|DELETE /api-keys/{id}/rate-limit`. Nothing else. Never a config write, never routing. **Recommended: yes.**
- **D-14-B:** gated by a new config flag `console.writes_enabled`, **default `false`**. With the flag off the write controls do not render at all (not disabled — absent), and the `GET` surfaces are byte-identical. **Recommended: yes.**
- **D-14-C:** every write needs a **typed confirmation** (the key's `name` typed back) plus the admin key re-entered for `revoke` and `rotate`. No one-click destructive action. **Recommended: yes.**
- **D-14-D:** a created or rotated secret is shown **exactly once**, in memory only, never written to `localStorage`/`sessionStorage`, cleared on view change; a second render shows `—`. **Recommended: yes.**
- **D-14-E:** every console-originated write is recorded in the existing audit log with `actor: console`, `route`, `key_id`, `result` — no secret material in the record. **Recommended: yes.**

## Design (after acceptance)

1. **Backend:** one additive field on the existing key audit path — `actor` (`cli` | `console` | `api`), derived from an `X-Sabiroute-Console: 1` header honoured **only** when `console.writes_enabled` is true. Unknown values are rejected, not coerced.
2. **Console:** `renderKeys()` gains "New key", "Rotate", "Revoke", "Budget", "Rate limit" affordances per the flag; each opens an inline form, not a modal, with a two-step `Preview` → `Confirm`.
3. **No new endpoint.** If a needed operation has no route, it does not ship in this slice; the spec is limited to routes that already exist.
4. **Tests first:** the TBR-14 half of `tests/test_dashboard_contract.py` asserts each write route's auth behaviour (401 without an admin key, 403 for a non-admin key), the flag-off behaviour (control absent, route 403), and that the audit record contains no secret material.

## Non-goals

No config or routing writes from the console; no browser editing of `allowed_models` (config stays the source of truth); no SSO/RBAC; no bulk operations; no fleet, batch or job writes; no change to any `GET` payload shape.

## Acceptance tests

- With `console.writes_enabled: false` (default): the dashboard renders no write control, and any console-actor write returns 403.
- With it true: create → the plaintext secret is returned once and is absent from every later response, log line and stored record.
- Revoke → the key is rejected by `/v1/*` on the next request; rotate → old key rejected, new key accepted.
- Every write emits one audit record with `actor: console` and no secret.
- The console still issues no mutating call on any view load or poll (asserted, not assumed).
- Full suite, `ruff` and `mypy` clean.

## Approval

Accepted 2026-12-07. Owner signed in `docs/planning/TBR-14-TBR-17-SIGNATURE.md`; recorded in `APPROVALS.md`.
