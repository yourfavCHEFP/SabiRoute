# Phase 15 — closure record, 2026-12-02

**Scope.** What closed on this pass, on what evidence, and the one item that
cannot be closed by code. This record is additive: `SCORECARD-2026-12-02.md`
in the working tree carries an uncommitted 49-phase expansion that is outside
Phase 15 and was deliberately **not** committed or reverted.

Evidence labels follow CLAUDE.md §3: [R] runtime, [I] inspection, [S] static
analysis, [U] unverified.

---

## 1. Stat triad removed — §10 item 2 [R]

`STAGE-5-UI-SPEC-2026-11-30.md:232` fixes Region 1 as "A sentence, never a
triad of numerals", and `:661` lists "No greeting hero, no slogan, no stat
triad" under what the page must not contain, prefaced as *decisions rather than
gaps*. Two tests previously pinned the triad's **presence** on the reading that
§3 "only argues for the sentence". That reading is contradicted by §11, and the
scorecard's own §10 item 2 already concluded the triad "is ordered out".

Removed together, because leaving any of them behind makes a silent re-wire
possible: `buildStats()`, `statTile()`, `kpiResonate()` (reached only from
`statTile`), `parseMetric()` (reached only from `kpiResonate`), `state.kpiPrev`
(read only by `kpiResonate`), and the `.stat*` stylesheet block. `countUpTo`
and `motionOnce` stay: they have other callers.

`buildVerdict` is untouched — §11 forbids a triad, not the verdict bar, which
reports this cycle's reachability rather than a row of numerals.

## 2. Accessibility checks A-A1, A-A2, A-A3, A-A4, A-A6, A-A8, A-A13 [R]

Each is now pinned by a contract that asserts the mechanism, not the intent.

- **A-A2 [R]** Four focus rings drew themselves in `--lime` — the *healthy*
  state colour on this page — so keyboard focus and "this route is up" were the
  same signal. `.btn`, `.node`, `.hub-hit` and `.spine-row` now take
  `--focus-ring`. The global rule was already `2px` / `offset 2px`.
- **A-A6 [R]** `freshHead` set only `data-freshness`, which is invisible to
  assistive tech, so staleness was a fact only the stylesheet knew. A data
  panel is now named by its own `.panel-title` and, while stale, described by
  the sentence "Stale. This panel is showing the last reading it received, not
  a current one." The description is `visually-hidden`, so it never becomes a
  second visible claim, and is removed when the panel is fresh.
- **A-A1 [R]** Already implemented: the document `keydown` clears `sel`,
  `hover` and `filter` on `Esc`. Now pinned, including that it re-renders.
- **A-A3 [R]** Already implemented: `topoAriaLabel` is route + state +
  latency, and says "no latency sample" rather than rounding an unmeasured
  route. Now pinned.
- **A-A4 [R]** Already implemented: four drawn marks (`.mk-fill`,
  `.mk-hollow`, `.mk-arc`, `.mk-bar`), a 45-degree hatch on `unfinished`, and
  `STALE` as DOM text. Now pinned.
- **A-A8 [R]** Already implemented by three `prefers-reduced-motion` blocks
  including a universal `1ms !important` cap, plus SMIL layers that refuse to
  build. Now pinned.
- **A-A13 [R]** Left edge, `unknown` and token coverage are all stated in
  words. Now pinned.

## 3. C13 `ThemeToggle` — built [R]

§2:194 defines C13 as a three-way System / Light / Dark control, and
§theming (`:79–:108`) fixes the mechanism: `data-theme` on `<html>`, an inline
non-deferred script in `<head>` before any stylesheet, and `sabiroute.theme` in
localStorage behind `try/catch`. "No place in §3's diagram" concerned layout,
not existence.

Implemented without duplicating the palette: the inline bootstrap resolves the
stored choice **before first paint** and always writes an explicit
`data-theme`, so the two existing `@media (prefers-color-scheme: light)` blocks
became `:root[data-theme="light"]` scopes. One definition of the light tokens,
no second copy to keep in step. Dark remains the `:root` default.

The control is a radio group, not a cycling button: the current choice is then
part of the control's state and is announced, rather than inferred from a label
that changes underfoot. Targets are 44px (A-A11); the ring is `--focus-ring`
(A-A2). It is client-side only, so it stays operable under D-08.

*Known trade-off:* a no-JS load now renders dark only. The page was already
JS-rendered end to end, so no-JS was already a blank shell.

## 4. §10 truncation contract — the footer already existed, and under-fired [R]

The footer was not missing; it watched only the server page bound. The panel
asks the server for 10 rows and draws 6, so between 7 and 9 rows the footer was
silent while hiding fetched rows — the same false claim one level down. It now
fires on either bound and names whichever one hid a row.

---

## Open items and dispositions

1. **Closed by owner acceptance, 2026-12-03 — a human screen-reader pass was
   not performed.**
   Keyboard, focus, DOM and accessibility-tree evidence is not NVDA or
   VoiceOver, and no person has listened to this page. The substitute does not
   discharge that limitation; the owner accepted it. The substitutable half —
   the accessibility tree a screen reader actually reads — is verified
   mechanically against the running console: `PHASE-15-A11Y-TREE-2026-12-03.md`,
   14/14 checks, three defects found and fixed. The owner accepted that stated
   substitute on 2026-12-03 (session reply: "Accept substitute"), which is the
   closing condition this record named. Phase 15 therefore stands at
   **Complete** on implementation + tests + runtime accessibility-tree evidence
   + documentation, with the human-listening gap recorded rather than claimed
   away.
2. `docs/planning/APPROVALS.md` still reads `Proposed`. Owner-only.
3. Nothing is pushed. A push needs fresh owner authorization.
4. `SCORECARD-2026-12-02.md` has an uncommitted 49-phase expansion in the
   working tree that is outside Phase 15. Left untouched, deliberately.

## Evidence

`pytest tests/ -q` → 1626 passed, 15 skipped (Redis/PostgreSQL env-gated).
`ruff check src tests scripts config` → clean. `mypy src` → clean, 66 files.
`git diff --check` → clean.

## Follow-up, 2026-12-03

`PHASE-15-A11Y-TREE-2026-12-03.md` records the automated accessibility-tree
run: 14/14 checks, three defects found and fixed, and a precise statement of
what the run does not prove.

`PHASE-15-STATUS-2026-12-03.md` reconciles the Phase 15 record after PR #31
merged as `2072dbf`, marks which scorecard lines are superseded, and lists the
four items that remain genuinely open.
