# Phase 15 — status, 2026-12-03

**Scope.** Reconciles the Phase 15 record after PR #31 merged. The
2026-12-02 scorecard (`SCORECARD-2026-12-02.md`) is a living document but its
Phase 15 lines were written before the 12-02 closure pass and the 12-03
accessibility run, and are superseded here. The scorecard itself is left
untouched, as `PHASE-15-CLOSURE-2026-12-02.md` instructs.

Evidence labels follow CLAUDE.md §2: [V-runtime] observed executing,
[V-inspect] read from the tree, [S] static analysis, [U] unverified.

---

## 1. Where Phase 15 stands

| Surface | State | Evidence |
|---|---|---|
| Merge | **Merged** | PR #31, `2072dbf`, 2026-12-03T14:47:20Z; both CI jobs `COMPLETED / SUCCESS` [V-runtime] |
| Implementation | Shipped | `web/dashboard/{index.html,dashboard.js,dashboard.css}` on `main`; bundle hash `7d6910de…` [V-inspect] |
| Tests | 86 passing | four Phase 15 files: serving 11, static 60, routing table 14, a11y states 1 [V-runtime] |
| Runtime render | Captured | Full-page 3200x6934 render against the fixture server, 20 routing-table rows [V-runtime] |
| Accessibility tree | 14/14 | `PHASE-15-A11Y-TREE-2026-12-03.md`; three defects found and fixed [V-runtime] |
| Human screen reader | **Not done** | Owner accepted the automated substitute 2026-12-03; the gap stays recorded [U] |

Phase 15 reads **Complete** on implementation + tests + runtime evidence +
documentation. It is not certified for a human screen-reader user, and this
record does not claim otherwise.

## 2. Closed after the scorecard was written

| Scorecard item | Disposition |
|---|---|
| §10 item 1 — real screen-reader pass | Closed by owner acceptance, 2026-12-03, at the stated substitute scope |
| §10 item 2 — stat-triad removal | Done: `buildStats`, `statTile`, `kpiResonate`, `parseMetric`, `state.kpiPrev`, `.stat*` removed |
| §10 item 3 — A-A1, A-A2, A-A3, A-A4, A-A6, A-A8, A-A13 | Done: each pinned by a mechanism-level contract |
| §10 item 4 — C13 `ThemeToggle` | Built: three-way radio group, pre-paint `data-theme`, `sabiroute.theme` in localStorage |
| §10 item 5 — §10 truncation footer | Done: fires on either bound and names which bound hid a row |
| §10 item 7 — `APPROVALS.md` | **Still open, owner-only.** Status lines still `Proposed`, checkboxes unchecked |
| §10 item 8 — nothing pushed | Superseded: merged to `main` as `2072dbf` |
| §1 accessibility row | Superseded by the 12-02 closure and the 12-03 tree run |
| §6a Phase 15 row (`In progress`) | Superseded: `README.md` and `CLAUDE.md` both say Complete |

## 3. What is still genuinely open

Ordered by value, not by section number.

1. ~~The routing table has no behavioural test.~~ **Closed 2026-12-03:**
   `tests/test_phase15_console_routing_table.py` (14 tests) drives the shipped
   bundle in headless Chrome against stubbed endpoints. The missing `tbody`,
   `NO HEALTH`, `stat-*` and countdown were all symptoms of one problem: the
   old paragraph described a revision that was never shipped. The suite asserts
   the shipped contract instead.
2. ~~Harness coverage.~~ **Closed 2026-12-03:**
   `scripts/phase15_a11y_states_verify.mjs` covers the empty ledger, a single
   failing provider, the narrow spine at 900px and `aria-pressed` selection,
   10/10. It also found that selection writes no `location.hash`, so there is
   no deep-link restore path to test.
3. ~~Visual judgement.~~ **Measured 2026-12-03:** at 1024px the verdict renders
   on **one line**, 21px tall, 482px wide inside a 792px content column, with
   no horizontal overflow (`scripts/phase15_verdict_measure.mjs`). The
   aesthetic question is still the owner's, but the wrap risk it named does not
   exist.
4. **`docs/planning/APPROVALS.md`** — checked 2026-12-03: the file has **no
   Phase 15 entry**, so there is nothing to tick for this phase. See
   `PHASE-15-OWNER-ACTIONS-2026-12-03.md` §1 for the reconciliation decision it
   does need (its three existing sections claim approval while every checkbox
   is unticked).
5. **Human screen-reader pass** — accepted substitute; stays a recorded gap,
   not a closed item. See `PHASE-15-OWNER-ACTIONS-2026-12-03.md` §2 for a
   twenty-minute VoiceOver protocol that would discharge it.

## 4. How this record was checked

```
gh pr view 31 --json state,mergedAt,mergeCommit,statusCheckRollup
gh pr checks 31
git cat-file -e origin/main:tests/test_phase15_console_quality.py        # ABSENT
git cat-file -e origin/main:tests/test_phase15_console_routing_table.py   # ABSENT
find /Users/airm2/My\ ML\ Hub/SabiRoute -name 'test_phase15_console_*.py'  # none
grep -o canvas web/dashboard/dashboard.js   # 0
```

`pytest tests/test_phase15_dashboard_serving.py tests/test_phase15_dashboard_static.py -q`
→ `71 passed in 1.99s`.

The main checkout `feat/sabiroute-routing-foundation` is **206 commits behind
`origin/main`** and does not contain `docs/admin-dashboard.md`, the Phase 15
harness scripts, or these artifacts; only `origin/main` and this worktree do.
