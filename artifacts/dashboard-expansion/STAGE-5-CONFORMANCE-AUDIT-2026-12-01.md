# STAGE-5 UI — Conformance Audit (2026-12-01)

Read-only audit of the shipped console against `STAGE-5-UI-SPEC-2026-11-30.md` §1–§10,
run on branch `console-merge-20261201` at `cd859ec`.

This document records what does not conform. It does not authorise the fixes;
Stage 4 owner approval is still NOT STARTED, and nothing here signs anything in
`docs/planning/APPROVALS.md`.

Evidence labels: **[V]** verified by grep/read this session · **[W]** reported by
audit, spot-checked · **[I]** inference · **[U]** unknown.

---

## 1. Verdicts

| § | Area | Verdict |
|---|---|---|
| 1 | Token layer | PARTIAL |
| 2 | Component inventory | PARTIAL |
| 3 | Home layout | **ABSENT** |
| 4 | Count-bearing map filter | SATISFIED |
| 5 | Daily column strip | PARTIAL |
| 6 | Freshness / Stale | **PARTIAL — see §2** |
| 7 | Detail strip / unreachable | PARTIAL |
| 8 | Accessibility | PARTIAL |
| 9 | API contract | SATISFIED |
| 10 | Open items | IN PROGRESS |

Tally: 2 satisfied, 6 partial, 1 absent, 1 open.

---

## 2. The one finding that matters

**§6's freshness contract is wired to 2 of 11 panels.** [V]

`headFreshness()` is called at exactly two sites — `dashboard.js:2378` (daily) and
`dashboard.js:2522` (recent). It is not called by any other panel.

The consequence is not a missing edge case. Nine panels render data with no
"as of" time and no STALE badge, which is precisely the failure §6 and D-08
exist to prevent: an operator cannot tell a current reading from a
fifteen-minute-old one. The comment above `freshnessAt()` already claims the
rule is "applied to every panel" — the code does not do that, so the comment is
currently false.

Root cause [V]: `state.snap` and `state.failed` are keyed for only three
sources (`health`, `recent`, `daily`) — `dashboard.js:263,266` — while
`ENDPOINTS` fetches seven (`dashboard.js:32-40`). Four endpoints are polled and
their snapshots thrown away.

---

## 3. Two corrections to the audit's own report

Recorded because both were acted on as if true and are not:

1. **`POLL_MS` is not absent.** The audit listed it under §10 as undocumented.
   It exists at `dashboard.js:11` (`POLL_MS = 15000`) and is already consumed by
   `STALE_AFTER_MS = POLL_MS * 2` at line 27. [V]

2. **There is no `truncated` field to swap to in the §5 footer.** The audit
   called the fix "a one-line predicate swap" to `payload.truncated`. The
   string `truncated` appears nowhere in `dashboard.js` [V], and the daily
   payload carries `window` / `first_recorded_at` / `empty` / `days` /
   `definitions` — no truncation flag. Honouring §5's footer therefore needs
   either a new backend field or a client-side derivation from `days.length`
   against the requested range. It is a contract change, not a one-liner, and
   goes to §10 as an open item rather than being invented here.

---

## 4. Panel → source map (the basis for the freshness fix)

Every data panel builds an identical `div.panel-head` [V], so the wiring is
mechanical and carries no layout risk.

| Panel | Line | Primary source | Freshness today |
|---|---|---|---|
| Provider topology | 970 | `health` | none |
| Routes (preview) | 1657 | `health` | none |
| Deployments | 1787 | `health` | none |
| Latency | 1806 | `latency` | none |
| Errors | 1845 | `errors` | none |
| Tokens by model | 1909 | `usage` | none |
| Quick start | 2074 | *static copy* | correctly none |
| Requests per day | 2369 | `daily` | present |
| Recent requests | 2514 | `recent` | present |

Quick start is static prose and must stay without a freshness head; a timestamp
on content that was never fetched would itself be a false claim.

---

## 5. Dependency-ordered build list

1. Wire freshness into every data panel (§6) — highest conformance gained per
   line touched, and it makes nine honest panels out of nine.
2. C11 Unreachable panel (§7.3) — `freshnessAt()` already returns
   `unreachable`, but nothing consumes it.
3. C12 AlertBadge in topbar (§3) — §3 cannot leave ABSENT without it.
4. §5 footer — needs the contract decision in §3 above, not a predicate swap.
5. §1 token pass — 31 stray hex outside `:root`, 61 `rgba()`, no `--focus-ring`,
   no `--chart-axis`/`--chart-grid`. One mechanical pass, not piecemeal.
6. §7.2 `aria-atomic` + PINNED caption.
7. §3 layout — 1180 page / 236 rail / 60-40 token / 900·1024·640 breaks.
   Highest risk: it moves every panel, so it lands after panel-level work.
8. §8 — `prefers-contrast`, target-size floor, live-region reconciliation.
9. §10 — truncation contract, `serving=healthy` vs `available`, ledger empty state.

---

## 6. What this audit does not cover

- **No authenticated render with real data has ever been captured.** No
  Playwright module is installed. Every verdict above is static reading, not
  observation of the console running. [V] for the absence, [U] for behaviour
  under live data.
- Backend work (fallback engine, health checker, PostgreSQL CI, Phase 13.1 docs)
  is out of scope and unchanged.
- The branch is DIVERGED. Nothing here proposes a merge or a rebase.
