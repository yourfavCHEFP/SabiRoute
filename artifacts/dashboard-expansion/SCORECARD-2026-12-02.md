# SabiRoute scorecard — 2026-12-02

Living status document. Update it whenever a slice changes state; do not let it
drift from the tree.

Evidence labels: [V] verified in the tree or by command output this session ·
[W] reported elsewhere, spot-checked · [I] inference · [U] unknown.

Branch of record for the console: `console-merge-20261201` at `38dd272`
(`review/dashboard-expansion-20261201`, pushed). Planning tree: main checkout
`feat/sabiroute-routing-foundation` at `fd78413`.

---

## 0. The one-line picture

The console renders in the spec's region order, with the map directly above the
request list. It is not certified: no live authenticated render exists, and §2,
part of §8, and §10 remain open. Nothing is merged. `main` is untouched.

---

## 1. Scorecard

| Track | Done | Partial | Not started | Blocked |
|---|---|---|---|---|
| Dashboard expansion (register 1) | Stages 1–4 | Stage 5 Build | — | — |
| Planning slices (register 2) | — | — | S0, D1, A, Kit, B | Later (deferred) |
| Stage-5 UI conformance | §1, §3, §4, §5, §6, §7, §9 | §2, §8, §10 | — | — |
| Accessibility (§8 A-A checks) | A-A7, A-A9, A-A10 | A-A11 partial; A-A1–A-A6, A-A8, A-A12, A-A13 open | — | — |

---

## 2. Register 1 — dashboard expansion stages

| Stage | Status | Evidence |
|---|---|---|
| 1 Investigation | DONE | `STAGE-1-INVESTIGATION-2026-11-30.md` |
| 2 Three blind assessments | DONE | `STAGE-2-ASSESSMENT-{DESIGN,ADVISOR,BUILD}` |
| 3 Joint agreement | DONE | `STAGE-3-AGREEMENT`, Decisions 1–3, D-07/D-08 |
| 4 Owner approval | DONE | D-07/D-08 recorded in `SCOPE_v1.md` |
| 5 Build | PARTIAL | backend landed `fd78413`; UI in progress |

Stage 5 splits into:

| Part | Status |
|---|---|
| Slice A backend (read-only usage analytics) | DONE — `fd78413`, endpoint tests |
| Slice B UI, D-07 map filter (§4) | DONE |
| Slice B UI, daily column strip (§5) | DONE (static) — keyboard nav and echo landed `5150cfe`; truncation footer still open (§10) |
| Slice B UI, freshness/Stale (§6) | DONE — every data panel dated since `fe1..38dd272`; Unreachable panel open |
| Slice B UI, detail strip / unreachable (§7) | PARTIAL |
| Slice B UI, accessibility (§8) | PARTIAL — A-A7, A-A9, A-A10 landed; A-A11 partial (nav + `.btn` only) |
| Slice B UI, home layout (§3) | DONE (static) — Region 1 built and the panel order restructured to the spec; stat-triad removal still open |
| Slice B UI, token layer (§1) | PARTIAL |
| Slice B UI, component inventory (§2) | PARTIAL |
| Slice B UI, API contract (§9) | DONE |

---

## 3. Register 2 — planning slices

`docs/planning/APPROVALS.md` carries **owner signatures dated 2026-12-02** on
all three documents [V, main checkout]. Two mechanical steps are still open:
the checkboxes are unchecked, and the document status lines still read
`Proposed` [V]. Agents may not edit either, so these wait on the owner.

| Document | Signature | Status line | Checkboxes |
|---|---|---|---|
| `SCOPE_v1.md` | signed 2026-12-02 | still `Proposed` | unchecked |
| `ADR-001` | signed 2026-12-02 | still `Proposed` | unchecked |
| `FS-001` | signed 2026-12-02, condition: re-estimate after discovery | still `Proposed` | unchecked |

| Slice | Contents | Status today |
|---|---|---|
| S0 | A4 Phase 0 hygiene | **DONE — merged #62** (report `docs/planning/reports/SLICE0-2026-12-05.md`) |
| D1 | FS-001 discovery (read-only) | **DONE — merged #62** (report `docs/planning/reports/D1-PROTOCOL-DISCOVERY-2026-12-05.md`) |
| A | Features 1–4; specs FS-002/003/004 | **DONE — FS-002/003/004 accepted 2026-12-05; A-1 #55, A-2/A-3 merged #62** |
| A-2, A-3 | Cost provenance, failure drills | **DONE — merged #62** (reports `PHASE24`, `PHASE25`) |
| Kit | A1–A3 + feature 9 | **DONE — K-1..K-3 #58/#62, K-4 #61, K-5 #59+#60** (phases 26–28) |
| B | Memory (features 5, 8, 6) | **IN PROGRESS — FS-006 accepted #76; phase 33 partial (#63, #67, #71); phase 34 DONE merged #77; next 35 (B-3)** |
| Later | Features 10, 7, 11, 12, local models | DEFERRED by owner |

> **Revised 2026-12-07.** Register 2 above reflects `origin/main`: phases 21–31 merged
> (S0, D1, A-1..A-3, K-1..K-5, R-0..R-2 via #55, #58–#62, #65, #70); FS-001/002/003/004/005
> and FS-007 accepted. Harness slices R-0/R-1/R-2 also merged (#62, #65, #70); next is R-2b
> (phase 32). **Phase 34 (B-2, FS-006 lifecycle controls) merged #77 on 2026-12-07**; FS-006
> accepted #76. The approvals paragraph above (signatures 2026-12-02, status lines `Proposed`)
> is superseded — see `docs/planning/APPROVALS.md`. Live board: `docs/planning/README.md`.

The name "Slice A/B" collides between the two registers. Above it means the
planning slices; in §2 it means dashboard backend and UI.

---

## 4. Stage-5 UI conformance (§1–§10)

Source: `STAGE-5-CONFORMANCE-AUDIT-2026-12-01.md` plus the 2026-12-02 batch.

| § | Area | Verdict | What remains |
|---|---|---|---|
| 1 | Token layer | DONE (static) | the literal/alpha sweep is complete: **0** colour literals remain outside token declarations (verified by grep over `dashboard.css`). 55 `rgba()` and the stray hex were hoisted into `:root` under role names (`--lime-edge`, `--bad-node-edge`, `--scrim`, `--ink-01`…). Safe because those literals sat in *component* rules, so they were already theme-agnostic; theme-specific values such as `--lime-dim` stay per-theme |
| 2 | Component inventory | PARTIAL — inventory complete, conformance not | `COMPONENT-INVENTORY-2026-12-02.md` replaces "incomplete inventory". It finds C1 `StatusLine` and C13 `ThemeToggle` unbuilt, 8 more components short a named state, and 14 spec/code disagreements. §2 cannot close on an inventory alone |
| 3 | Home layout | DONE (static) | dimensions: 1180px page, 232px rail (the audit's "236" is wrong — the spec's diagram and prose both say 232), 24px gutter, breaks at 1024/900/640, Region 4 restacks to one column below 1024. **Order follows §3** (owner-approved 2026-12-02): Region 1 `StatusLine` + `AsOf`; Region 2 topology hero with its filter and detail strip; Region 3 recent requests full width **directly beneath the map**, requesting the spec's 10 rows explicitly rather than the server's default 20; Region 4 daily strip (2fr) beside quick start (1fr). The stale "spec section 1 order" comment is gone, and `.home-row.two` is the spec's 2fr/1fr rather than 60/40. **Residual decision:** the stat triad still renders, now below Region 4, because §3 argues for a sentence *instead of* a triad but never orders it removed; deleting it is a one-way door and stays the owner's call. **Second residual:** a tokens figure sourced from `/admin/usage` still renders on Home, in the tail; it carries the required "since process start" caption, but §3's layout says no `/admin/usage` figure appears on Home at all. Pinned by `test_home_follows_the_spec_region_order` (mutation-checked) |
| 4 | Count-bearing map filter | DONE | — |
| 5 | Daily column strip | DONE (static) | densification and the left edge match §5.3; per-column accessible names and arrow-key navigation landed in `5150cfe` (one tab stop, Left/Right/Home/End, focused day echoed in a fixed `aria-live` line). Fixes a latent defect: the old column title read a hoisted `total`, so every column announced the last day's count. Four mutation-checked contracts. Still open and tracked in §10: the left-edge truncation contract |
| 6 | Freshness / Stale | DONE (static) | all panels dated, retention split, C11 built (commit `feat(console): render unreachable panels as unknown, not zero`); no live render |
| 7 | Detail strip / unreachable | DONE (static) | `aria-atomic`, PINNED caption (`98cf064`); C11 panel (commit `feat(console): render unreachable panels as unknown, not zero`) |
| 8 | Accessibility | PARTIAL | landed: **A-A7** (`#stage` drops `aria-live` at init, so the fixed detail strip is the map's one announcer), **A-A9** (reduced-transparency and more-contrast recomposite composite fills through `color-mix`, keeping the hue channel), **A-A10** (≤380px reflow collapses both grids to one column and lets the spine fill the width), **A-A11 partial** (44px floor on `.nav-item` and `.btn`; 44px padded hit area on the 34px spine node). **A-A11 is not closed:** the map-filter radios and usage-window controls are uncovered, and the static test pins selectors, not an inventory. Also open: A-A1, A-A2, A-A3, A-A4, A-A5, A-A6, A-A8, A-A12, A-A13 |
| 9 | API contract | DONE | — |
| 10 | Open items | PARTIAL | **item 1 stated:** `POLL_MS = 15000`, `STALE_AFTER_MS = POLL_MS * 2` (30 s) — pinned by contract. **item 3 verified:** the empty ledger says "The ledger begins with the first request.", distinguishes an empty *window* from an empty *ledger*, states whether the left edge has started, and keeps unavailable / 422 / empty as three separate messages — pinned by contract. **item 2 decided and implemented** (`serving=healthy`): `stateOf()` now returns `up` only on `healthy === true` and no longer reads `available` at all, so the node label and the `serving` count are one predicate and cannot disagree. `available` is strictly weaker: `is_available()` is False only when `healthy` is False, and it is True during half-open recovery — `available: true` with `healthy: false`, the pair `test_snapshot_is_read_only` has always asserted — so availability can never stand in for health. **Still open:** the truncation contract (needs a decision) |

---

## 5. Accessibility findings

| ID | Finding | Severity | Status |
|---|---|---|---|
| P1-1 | `#stage` is a polite live region, rebuilt every poll | access-breaking | DONE — `index.html` ships no `aria-live` on `#stage`; the page announcer is `#announcer`, the map's is `#topo-strip`. The old runtime `removeAttribute` was dead code repairing a state that no longer existed, and is removed (`1179b94`) |
| P1-2 | The rebuild destroys keyboard focus | access-breaking | DONE — live-verified: on `#rail-search`, focus, typed value and selection range all survive a full 15s poll; nav-item focus survives too (`1179b94`) |
| P2-3 | Light-scheme colour literals; missing tokens | medium | DONE — §1 sweep, plus a `prefers-contrast: more` token block |
| P2-4 | Lifecycle dialog: focus on destructive action, no trap, no restore | medium | DONE — the controls are removed outright under the D-08 ruling (`b3cd116`), so the dialog cannot be reached |
| P2-5 | Chart has no text alternative; colour-only, 2.40:1 / 1.28:1 | medium | DONE — per-column names and arrow-key echo, `5150cfe` |
| P2-6 | Topology strip churns on hover | low | DONE — live-verified: 0 childList mutations hovering within one node, 4 when the route actually changes |
| P2-7 | Hub labels on the near-black `--ink-02` disc followed theme text tokens | medium | DONE — light mode measured 2.6:1 ("SABIROUTE") and 3.8:1 ("14 routes"); new scheme-invariant `--on-ink-*` pair (`1179b94`) |
| P2-8 | Active rail row's lime wash dropped its sub-label to 4.35:1 | low | DONE — dark, at 420px, where the rail is the only navigation (`1179b94`) |

---

## 6. Phase table (00–20)

Reproduced from `CLAUDE.md` §11, which is a snapshot. Where it disagrees with
the tree, the tree wins and both should be corrected.

```
00 Architecture & Environment   Complete
01 Basic LiteLLM Gateway        Complete — fallback tested only
02 Provider Expansion           In progress — 3 of 14 aliases have runtime evidence
03 Model Registry               Complete
04 Virtual Models               Complete
05 Fallback Engine              Implemented — no live failure-injection evidence
06 Health Monitoring            Implemented — passive cooldown only
07 Observability                Implemented
08 PostgreSQL                   Complete — exercised by the documented run
09 Authentication & API Keys    Complete — exercised on that run
10 Budgets & Rate Limits        Implemented — live rejection paths not exercised
11 Routing Intelligence         Implemented — capability evidence incomplete
12 Model Scoring                Implemented — benchmark evidence synthetic
13 ML Router                    BLOCKED — training not authorized
14 Benchmarking                 Planned
15 Admin Dashboard              In progress — D-08 overrides the BUILD_MAP gate
16 Remote Access / Tailscale    Planned
17 Security Hardening           Planned
18 Testing & Regression         Planned
19 CI/CD                        Implemented — hosted run unverified
20 Production Architecture      Planned
```

Phase 15 is the one row this scorecard changes relative to `CLAUDE.md`: D-08
orders the dashboard built now, and it is.

---

## 7. Running right now

| Row | Seat | State |
|---|---|---|
| `qitem-20261202043005-b6e037bed2d9882a` — C1 `StatusLine` + C8 `AsOf` | dev-design@factory | **done** — 7 contracts |
| `qitem-20261202043105-d1075202243dd598` — §8 A-A7/A-A9/A-A10/A-A11 | dev-build@factory | **done** — 4 contracts |
| `qitem-s5-a11y-qa-20261202` — verify the six fixes by keyboard + a11y tree | dev-qa@factory | **blocked** — never ran |
| `qitem-s5-a11y-build-20261202` — the original six-finding build | dev-build@factory | **blocked** on the owner's D-08 ruling |
| `qitem-slice0-hygiene-20261202` | dev-build@factory | **blocked** on external inputs the agent cannot invent |
| `qitem-d1-fs001-discovery-20261202` | orch-advisor@factory | in progress; a recovery row says it stalled |
| `qitem-sliceA-specs-20261202` | dev-design@factory | **done** — FS-002/003/004 written, status `Proposed` |

Two owner decisions now gate the accessibility line [V]:

1. **D-08 lifecycle ruling.** The console still renders Restart / Shut down,
   default-enabled, in a slice D-08 declares read-only. The build row will not
   move past it: remove the controls, or keep and secure them.
2. **Slice-0 inputs.** Target tree, the Action SHAs to pin, the uv image
   digest, and the LiteLLM version floor.

`review-r2@factory` is out of service with `provider_auth_error`; nothing is
routed to it. Every other seat is `idle` with `needsInput 0` [V].

---

## 8. How to refresh this

```bash
rig ps --nodes --rig factory
rig queue list | jq -r '.[] | "\(.state)\t\(.destinationSession)\t\(.summary)"'
git log --oneline -5
./.venv/bin/python -m pytest tests/ -q | tail -3
```

---

## 9. What remains unverified

Gate evidence at the 2026-12-02 accessibility landing: `pytest tests/ -q`
returns **1609 passed, 15 skipped, exit 0** [V]. The 15 skips are the
`SABIROUTE_TEST_REDIS_URL` / `SABIROUTE_TEST_PG_URL` environment gates, none a
contract skip.

An authenticated render of the console **has now been captured against a live
gateway**, closing the standing [U] in this section [V, `1179b94`]. The stack
was LiteLLM on :4000, SabiRoute on :8010 and the header-injecting proxy on
:8011, driven headless at 1440x1200 and 420x900 in both colour schemes; the
renders are in `artifacts/dashboard-expansion/live-render/`.

What that render settled, and how it was measured:

- **A-A5, contrast in light and dark independently** [V]. Every text node was
  measured — foreground from the specified paint (computed `color`, and computed
  `fill` for SVG text, per SVG) against the background sampled from the same
  page with all text made transparent, so gradients and the lime wash are
  painted exactly as they sit behind the glyphs. Result: 122 nodes at 1440x1200
  and 43 at 420x900, **0 below AA in either scheme, before and after the two
  fixes**. Note the two earlier readings were instrument faults, not findings:
  deriving foreground from `color` for SVG text produced a phantom 1.1:1, and
  sampling glyph *pixels* under-reads small antialiased text, which is what
  produced the phantom 4.02:1 in the QA report.
- **P1-2 focus retention** [V] and **P2-6 hover churn** [V]: see §5.
- **P3 reduced-motion** [V]. Under `prefers-reduced-motion: reduce`, zero
  animations are running anywhere in the document.

Still unverified: **a real screen-reader pass**. Keyboard, focus and DOM
evidence is not NVDA or VoiceOver, and nothing here substitutes for it.

---

## 10. What remains for Phase 15

### Closed at `1179b94` (was items 1, 3, 6-partial and 11)

- **Live authenticated render** — captured; see §9.
- **A-A5 contrast, measured in light and dark independently** — measured, 0
  nodes below AA at two widths in both schemes; two real defects found and
  fixed (§5 P2-7, P2-8). This closes the "never has been" clause, not the rest
  of item 5.
- **D-08 lifecycle ruling** — ruled and executed; the controls are removed
  (`b3cd116`), so P2-4 is unreachable rather than merely out of scope.
- **P1-2 focus destroyed on every poll** — live-verified as fixed.
- **A-A12 / A-T1 colour literals** — the formal sweep is done: 0 literals
  outside the three token scopes across `dashboard.css`, `dashboard.js` and
  `index.html`; all 97 declared literals sit inside `:root`. Now enforced by
  `test_a_a12_a_t1_no_colour_literals_outside_the_token_scopes`, which was
  checked against a deliberately strayed literal to prove it fails.
- **A-A11 target size** — completed and measured. Every interactive target is
  now ≥44x44 CSS px at 1440, 1200, 1024, 901, 900 and 420px: rail search and the
  map-filter rows take a real `min-height`, the dense `.copy`/`.alias` chips keep
  their drawn size and gain a centred 44px pseudo-element hit area, and the map's
  nodes — whose 44-*unit* rect was rendering as 22.7 CSS px at 901px because the
  viewBox scales to fit — now size their hit rect from the live `getScreenCTM`
  scale, re-derived on resize.

### Still open

Ordered by what unblocks the most, not by section number.

**Blocking the word "Complete" (CLAUDE.md §11: implemented + tested +
live-verified):**

1. **A real screen-reader pass**. Keyboard, focus and DOM evidence is not NVDA
   or VoiceOver. Nothing in this file substitutes for it.

**Build work still open:**

2. **Stat-triad removal** [D — spec-mandated, dispatch to `dev-build@factory`].
   This was tracked as an owner's call on the reading that §3 only argues for
   the sentence. §3 does more than argue: `STAGE-5-UI-SPEC-2026-11-30.md:661`
   lists **"No greeting hero, no slogan, no stat triad."** under what the page
   must not contain, and `:232` fixes Region 1 as "A sentence, never a triad of
   numerals." The triad currently renders below Region 4; it is ordered out, and
   the sentence replacing it is the remaining work.
3. **A-A1, A-A2, A-A3, A-A4, A-A6, A-A8, A-A13** [U]. Not attempted. (A-A5 is
   closed above.)
4. **§2 component conformance** [V]. The inventory exists. C1 and C8 are now
   built. C13 `ThemeToggle` is still unbuilt and still undecided — §3's diagram
   gives it no place, and A-A5 would have to be verified in both themes it
   introduces.
5. **§10 truncation contract** [V]. The left-edge contract is stated; the
   "response says truncated" footer is not decided.
6. **§10 `serving=healthy` vs `available`** [CLOSED — decided `healthy`,
   implemented]. One predicate with two labels must never disagree, and
   `available` is not a second reading of health: it is the router's
   *eligibility* test. `DeploymentHealth.is_available()` returns False only when
   `healthy` is False, and returns True during half-open recovery, i.e.
   `available: true` with `healthy: false`. So `available: true` never implies a
   deployment is serving, while `available: false` is already covered by
   `healthy === false` — the read was pure surplus, and OR-ing it into the "up"
   branch advertised an admission into green the gateway never issued. Shipped in
   `stateOf()`; pinned by `test_serving_is_one_predicate_and_never_reads_available`
   (mutation-checked: reintroducing the `available` read fails it).

**Housekeeping:**

7. `docs/planning/APPROVALS.md` status lines still read `Proposed` and the
   checkboxes are unchecked. Agents may not edit either.
8. `console-merge-20261201` is **14 commits ahead of `38dd272`** [V]; nothing
    is pushed. A push needs fresh owner authorization.
