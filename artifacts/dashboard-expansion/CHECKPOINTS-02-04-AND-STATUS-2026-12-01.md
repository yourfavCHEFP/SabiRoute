# Checkpoints 02–04 and the stage/slice status

Date: 2026-12-01. Branch: `console-merge-20261201` (worktree
`agent-a1f397062bf2300b7`), based on the merge `485459a`.

## 1. What "topology checkpoints 02–04" means — and what it does not

`[V]` The phrase occurs **exactly once on disk**: the subject line of commit
`f5f745d`, *"wip(console): checkpoint topology 01/04, lifecycle gating, A15
focus fix"*. No document enumerates checkpoints 02, 03 or 04. A search for
`02/04`, `03/04`, `04/04` across `*.md`, `*.js` and `*.py` returns nothing.

`[V]` `ffa6a49` ("restore v4.1") is a direct child of `f5f745d` and carries the
full console surface — Quick start, Recent requests, topology, lifecycle. The
`01/04` number was a planned commit cadence, not four separable feature
increments. Whatever 02–04 were going to contain is either already in the tree
or was never specified.

`[I]` Rather than invent three checkpoints, this pass implemented the three
blocks that **are** specified and **were** absent from the shipped console:

| Mapping | Block | Spec |
|---|---|---|
| 02 | D-07 count-bearing map filter | STAGE-5 §4 |
| 03 | Daily column strip | STAGE-5 §5 |
| 04 | Freshness / Stale contract | STAGE-5 §6 |

`[V]` Before this pass, `dashboard.js` contained none of: `map-filter`, `Stale`,
`as of`, `usage/daily`, `ledger first recorded`, or the count-bearing filter
labels. The four UI blocks above were the spec's unbuilt remainder.

## 2. What changed

`[V]` `web/dashboard/dashboard.js`
- `FILTER_KEY`, `MAP_FILTERS`, `STALE_AFTER_MS`, `USAGE_WINDOW_DAYS`,
  `USAGE_FETCH_DAYS` constants.
- `freshnessAt()` / `headFreshness()` — "As of" plus a text `STALE` badge,
  always visible, never hover-revealed.
- `readMapFilter()` / `writeMapFilter()` — localStorage for the filter only.
- `servingNow()`, `needsAttention()`, `mapCounts()`, `matchesMapFilter()`,
  `buildMapFilter()` — `serving = healthy === true`; unknown counts render `—`.
- `usageWindow()`, `usageBuckets()`, `firstLedgerDay()`, `usageTotals()`,
  `historyDaysBetween()`, `buildUsageChart()`, `buildUsagePanel()`.
- Recent requests rewritten to the **shipped** fields (`created_at`,
  `requested_alias`, `final_deployment`, `final_status`, `total_tokens`,
  `failure_category`, `request_id`); `final_status === null` renders
  "unfinished"; the footer names the bound.
- `load()` fetches `/admin/usage/daily` as its own job, so a 422 there cannot
  flip the whole console to "poll failing".
- Two honesty defects found in the render and fixed: a 401 was described as a
  bad usage window; an unanswerable request list said "No requests since start".

`[V]` `web/dashboard/dashboard.css` — chart tokens in both schemes; stale
dimming; map-filter, usage and request-footer styles.

`[V]` `web/dashboard/index.html` — `?v=9` → `?v=10`, so a browser cannot serve
the pre-fix assets.

`[V]` Tests: `localStorage` assertion narrowed to the credential (the property
it protects), two new tests for the filter/strip and for unknown-count honesty,
and the served-asset test now matches a version-agnostic query.

## 3b. Contract fixes (same day, follow-up)

Two defects in the blocks above were found by inspecting them, and fixed
before more panels could copy the pattern.

**Freshness now has an owner on the server.** `src/sabiroute/api/freshness.py`
stamps each response with `X-Snapshot-At` (ISO 8601, timezone-aware) and
`X-Snapshot-Max-Age` (seconds). The client displays the stated instant and
measures elapsed time from receipt — it never subtracts one clock from
another, so a skewed browser cannot turn a fresh panel stale. Max ages are
per endpoint because one shared value had to be wrong for two of them:

`[V]` health `30` · usage/daily `60` · requests/recent `15` — confirmed on
live responses, not inferred from the code.

The metadata lives in headers, not the body, because `/admin/health` is keyed
by deployment name; a `since` field would collide with a deployment called
`since`.

**`unknown` is a state, not a failure.** The filter originally derived
`serving` from `healthy === true` and treated everything else as needing
attention. `healthy` is `bool | None`, and `None` means never measured, so
every cold-start route was counted as failing. The counts now come from
`stateOf()` — the vocabulary the map already used, which has `unknown` as a
tone. `cooldownActive()` was deleted: `stateOf` already answers it, and two
definitions of cooldown is how the two drift apart.

## 3. Spec-versus-shipped contract divergence (recorded, not hidden)

`[V]` The UI was written to the **shipped** endpoint, not the spec prose:

| Spec §9 | Shipped |
|---|---|
| top-level `from`, `to`, `tz` | `window: {from, to, timezone}` |
| `{rows, truncated}` | `{limit, items}` |
| `cost_actual`, `cost_estimated` per day | absent from `DailyUsageBucket` |

## 4. Gates

`[V]` `ruff check src tests scripts config` — clean.
`[V]` `mypy src` — clean, 65 source files.
`[V]` `pytest tests -q` — **1565 passed, 15 skipped, 0 failed** (86.9 s).
`[V]` `node --check web/dashboard/dashboard.js` — clean.
`[V]` Rendered DOM (`--dump-dom` against a live uvicorn on `:8901`) contains
`map-filter`, `All routes`, `Serving now`, `Needs attention`, the filter caption,
`Requests per day`, `usage-window`, `stale-badge`, `As of`.
`[U]` The **authenticated** render with populated data was not captured: no
Playwright module is installed here, so the session credential could not be
seeded. The chart's data path is covered by endpoint tests, not by a screenshot.

## 5. Stage status — dashboard expansion (register 1)

| Stage | Status | Evidence |
|---|---|---|
| 1 Investigation | **DONE** | `STAGE-1-INVESTIGATION-2026-11-30.md` |
| 2 Three blind assessments | **DONE** | `STAGE-2-ASSESSMENT-{DESIGN,ADVISOR,BUILD}` |
| 3 Joint agreement | **DONE** | `STAGE-3-AGREEMENT`, Decisions 1–3, D-07/D-08 |
| 4 Owner approval | **DONE** | D-07/D-08 in `SCOPE_v1.md` §"adopted later"; no separate artifact |
| 5 Build | **PARTIAL** | Slice A backend landed (`fd78413`); Slice B UI advanced, not complete |

Slice B against STAGE-5: §4 filter **done**, §5 strip **done**, §6 freshness
**done for two panels, not every panel**, §7 detail-strip/unreachable Home
**open**, §8 full accessibility pass **open**.

## 6. Slice status — planning documents (register 2)

`[V]` `docs/planning/APPROVALS.md` has **unsigned** approval blocks for
`SCOPE_v1.md`, `ADR-001` and `FS-001`. Its own rule: *"Agents may not start a
slice until its document is Accepted."*

| Slice | Contents | Status |
|---|---|---|
| 0 | A4 Phase 0 hygiene | **NOT STARTED** — document unaccepted |
| A | Features 1–4, evidence and explainability | **NOT STARTED** — document unaccepted |
| Kit | A1–A3 + feature 9 | **NOT STARTED** — document unaccepted |
| B | Features 5, 8, 6 (memory) | **NOT STARTED** — document unaccepted |
| Later | Features 10, 7, 11, 12, local models | **NOT STARTED** — deferred |

The name "Slice A"/"Slice B" collides between the two registers. Above, they
are the planning slices; in §5 they are the dashboard backend and UI.
