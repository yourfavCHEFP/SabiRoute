# STAGE 5 — SLICE B: IMPLEMENTABLE UI SPECIFICATION

**Seat:** dev.design (factory / dev / design)
**Queue item:** `qitem-s5-design-spec-20261130`
**Date:** 2026-11-30
**Branch:** `feat/sabiroute-routing-foundation` @ `33d1e5a`. No commit, no branch switch, no `src/`/`web/`/`config/` edit by this seat. The working tree held 148 uncommitted paths when Slice B was written and 155 at Revision 1 — the increase is Slice A's concurrent `src/` work, not mine (see the boundary note in §11).
**Status:** Specification only. No application code written, no `src/`/`web/`/`config/` file touched, nothing committed.

---

## Revision 1 — contract reconciliation

Source of these rulings: `artifacts/dashboard-expansion/STAGE-5-QA-2026-11-30.md` §4–§6. Slice A
implemented the wire contract before this spec was finalised; where the two disagreed, the
**implementation is authoritative for the wire contract** and this document is corrected to match it.
This is the precedence §0 already set. **No UI rule changes.** The `unknown` renderings, the
six-field allowlist, the `truncated` footer, the `Stale` contract, the count filter and the
accessibility table all stand as written.

Eight corrections, each with its reason:

1. **Query params are `from` and `to`, not `start` and `end`** — matches the parameter naming the rest of the admin API already uses.
2. **Left edge is `first_recorded_at`, a timestamp, not `first_recorded_day`** — a day is timezone-dependent; returning the instant lets the client derive the day in the zone it requested. Strictly more information, and the mandatory left-edge caption is unchanged.
3. **Attempt count is `requests`, not `attempts`** — acceptable *only* because the endpoint ships a `definitions` block stating exactly what it counts. That block is the answer to the objection that `requests` reads as successes; if it is ever removed, the field must be renamed.
4. **Token total is `total_tokens`, not `tokens_total`** — matches the existing `/admin/usage` payload; two names for one number across two admin endpoints would be worse than either.
5. **Token coverage is `requests_with_token_usage`, not `attempts_without_tokens`** — a coverage denominator is more useful than its complement, and it is the quantity the SQL already computes. The rendered copy is unchanged; only the arithmetic source changes (§5.2).
6. **There is no `attribution` parameter.** Recorded as **out of scope for this slice, not a defect** — it was absent from the Slice A brief. The dashboard renders one attribution and states which. Revisit when the UI needs to compare intent against outcome.
7. **Zero-day rule amended (§5.3, §9.1).** The endpoint does not zero-fill: days with no rows are absent, with a top-level `empty` boolean. The **client densifies**, bounded on the left by `first_recorded_at`. This is stronger than the original requirement, not a concession: the client can draw a zero-length column for a day *inside* the ledger's life and a visible gap for a day *before* the ledger existed. An endpoint-side zero-fill cannot make that distinction and would silently draw zeros for days the gateway was not yet recording — the precise dishonesty D-08 forbids. §5.4's empty-state copy already reads correctly under this rule and is unchanged.
8. **The recent-request row is seven fields, including `request_id` (§9.2).** The implementation sorts by `(created_at, request_id)` descending so the order stays stable when timestamps collide, but was not emitting `request_id`, so the tie-break was invisible to the only party that needs it. `failure_category` is retained because CLAUDE.md §7 requires every failure to be classified. The six-field rule was never a literal count: it forbids content classes, and neither identity nor a classification token is content. §9.2 is restated as "seven fields, none of them content" so the constraint stays legible to a reviewer who counts fields.

One further correction, from §6 of the same source: `/admin/requests/recent` defaults to `limit=20`
with `ge=1, le=100`, not default 50 max 50 (§9.2). The `truncated` footer is retained unchanged in
shape; only its hardcoded `50` becomes `{limit}`, since the default moved. Flagged rather than made
silently, because the footer is on the do-not-touch list.

## 0. Authority and precedence

Binding inputs, in precedence order per `docs/planning/README.md`:

1. **Owner decisions D-07 and D-08** (`docs/planning/SCOPE_v1.md:23-31`). D-08 requires: `unknown` is a first-class state rendered as `unknown` (never `0`, never a pass); Quick Start shows a real ✓/✗/`unknown` checklist; every panel carries an "as of" time and a `Stale` state; every time-series states its visible left edge; **the surface is read-only — no mutating endpoints, no lifecycle/exit/restart controls in this slice.** `[V]`
2. **Stage 3 agreement** (`artifacts/dashboard-expansion/STAGE-3-AGREEMENT-2026-11-30.md`), including its two chart amendments and its recorded consequences. `[W]`
3. **dev.build's Stage 2 assessment** (`STAGE-2-ASSESSMENT-BUILD-2026-11-30.md`) — its endpoint shape and its correctness definitions are adopted here as binding, not advisory. Where I extend its contract, §9 says so explicitly. `[W]`
4. This document, which resolves everything the above left open.

**Read against, not into.** I specify against the contract §9, not against `dev.build`'s in-progress implementation. I did not read its code. `[V]`

### 0.1 Where I changed my Stage 2 position

Recorded because the row requires it, and because a spec that silently reverses an assessment is untrustworthy.

| # | Stage 2 position | Now | Why |
|---|---|---|---|
| 1 | "Do not render the strip at all until 7 days of ledger history" (§3.3) | **Claim-gate, not render-gate.** Columns render from day one; only the comparison sentence is withheld. | Amendment 1, Stage 3 Decision 3. The owner is right that rendering data and claiming a trend are separable. My gate conflated them, and the separation is the better design: it lets the surface exist *and* keeps the console from claiming a direction it cannot support. Adopted without reservation. |
| 2 | "Carried: bottom-anchored process actions" in the sidebar (§4.2) | **Not carried. Lifecycle, exit, restart and shutdown are out of this slice entirely.** | D-08 and Stage 3 Decision 2 make the surface read-only. My Stage 2 carried them over from the v4.1 review without noting that they are the most destructive controls in the product; D-08 is the stronger position, and my own §7 row 5 argued they need their own reviewed slice. That slice is not this one. |
| 3 | "Cut Quick Start from Home's prime slot" (§2.2) | **Quick Start stays on Home as a compact panel with a three-state checklist.** | D-08 and Stage 3 Decision 2 require the real checklist. My objection was to it occupying 60% width above the fold, not to its existence; that objection stands and is honoured in the layout (§3) — full width, but below the map. |
| 4 | "If the aggregate cannot answer in one round trip at interactive latency, ship the number and the sentence only and defer the strip" (§3.3) | **Withdrawn as a blocking condition.** Shipped regardless. | D-08 says build it now. dev.build's §2.2–2.3 estimated a windowed aggregate over 100k rows at tens of milliseconds, so the premise of my condition does not bite at plausible volume. I record the withdrawal rather than quietly dropping it. |
| 5 | Column strip showed "requests / tokens / failures" (§3.3) | **Three-bucket decomposition required: `attempts = succeeded + failed + unfinished`**, with token coverage always adjacent. | dev.build §3.1–3.2 and §3.7. My Stage 2 labels were the exact misleading shape it names: "requests" is ambiguous between attempts and successes, and NULL `final_status` may be folded into neither neighbour. Corrected throughout §5. |

### 0.2 One thing I am not specifying, and why

**No latency panel.** The ledger has no duration column and `/admin/latency` is in-memory only, so a latency history cannot be built without a schema change `[W build §6]`. A panel that cannot be honest does not go on the page; it is not deferred, it is absent, and its absence is recorded here so it reads as a decision.

---

## 1. Token layer

### 1.1 Precedence rule

Three-state preference — `system | light | dark`, default `system`. A two-state toggle is rejected: the first click severs the OS setting with no route back.

Exactly two rules define each dark token, and an explicit attribute always wins:

```css
/* 1. Light is the root default */
:root { /* light values */ }

/* 2. System dark, suppressed by an explicit light choice */
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) { /* dark values */ }
}

/* 3. Explicit dark, wins over everything */
:root[data-theme="dark"] { /* dark values */ }
```

`data-theme` is set on `<html>`. `:root:not([data-theme="light"])` is what makes an explicit light preference survive a dark OS; without it, rule 2 overrides the user.

### 1.2 Pre-paint inline script (mandatory)

Placed in `<head>`, before any stylesheet, as a literal inline `<script>` — not a module, not deferred, not in `app.js`. Without it the page paints the wrong theme and then corrects, on every load.

```html
<script>
(function () {
  try {
    var v = localStorage.getItem('sabiroute.theme');
    if (v === 'light' || v === 'dark') {
      document.documentElement.setAttribute('data-theme', v);
    }
    /* 'system' or null: set nothing. CSS rules 1 and 2 decide. */
  } catch (e) {
    /* Private mode / blocked storage: fall through to system with no attribute. */
  }
})();
</script>
```

Every read and write of `sabiroute.theme` must be wrapped in `try/catch`. The page must render correctly when storage throws — that is the normal case in a private window, not an edge case.

### 1.3 The no-literal rule

**No colour literal may appear outside `:root`, `@media (prefers-color-scheme: dark)`, and `:root[data-theme="dark"]`.** This is an acceptance check (§8, A-T1), not a style preference. The v4.1 mock contains two violations — a `#0d0d0f` node fill and a `#A98BF5` hub halo `[W review Fix 2, Fix 6.5]` — and both are unfixable by the toggle, which is precisely why the rule exists.

**Alpha is forbidden in component CSS.** Every translucent value in the map (spokes at 22%/14%, node fills at 7%, hairline at 20% `[W review Fix 7]`) becomes a solid composite token defined per theme. An `rgba()` value composites against whatever is beneath it, so the same source can mean `held` on a dark panel and nothing on a light one. State that changes meaning when a user flips a toggle is the worst available outcome for the one component that must be honest.

### 1.4 The token set

Values below are the spec. `--state-*` pairs are the ones that carry semantic meaning; a builder may adjust a hue for taste but not a state pair's luminance ratio.

**Surfaces and text**

| Token | Light | Dark | Used for |
|---|---|---|---|
| `--bg` | `#ffffff` | `#0d0d0f` | Page surface |
| `--panel` | `#f7f7f8` | `#16161a` | Panel background |
| `--panel-2` | `#efeff1` | `#1e1e24` | Inset, node fill base, table stripe |
| `--panel-3` | `#e6e6e9` | `#26262e` | Hover surface |
| `--border` | `#dcdce1` | `#2a2a31` | Decorative divider only — never the sole delineator of a control |
| `--border-control` | `#949499` | `#6a6a74` | Control boundaries; must hold ≥3:1 against its adjacent surface |
| `--text` | `#14151a` | `#ececf0` | Body and headings |
| `--text-muted` | `#5a5c66` | `#a3a3ad` | Secondary labels, captions at ≥14px |
| `--text-faint` | `#74767f` | `#7d7d88` | Large text and non-essential marks only. Never body copy |
| `--focus-ring` | `#1c4fd8` | `#8ab4ff` | `:focus-visible` outline, 2px, 2px offset |

**State — always paired with a shape channel, never colour alone (§8 A-A4)**

| Token | Light | Dark |
|---|---|---|
| `--state-up-stroke` | `#1c7a4a` | `#4ac97e` |
| `--state-up-fill` | `#e6f4ec` | `#12281c` |
| `--state-held-stroke` | `#8a5a00` | `#e2a63c` |
| `--state-held-fill` | `#fdf3e0` | `#2a2110` |
| `--state-down-stroke` | `#b3261e` | `#ef6b62` |
| `--state-down-fill` | `#fbe9e7` | `#2c1414` |
| `--state-unknown-stroke` | `#5a5c66` | `#a3a3ad` |
| `--state-unknown-fill` | `transparent` | `transparent` |
| `--state-stale-stroke` | `#74767f` | `#7d7d88` |

`--state-unknown-fill` is deliberately `transparent` in both themes: `unknown` is drawn as a hollow shape (§7.2) and must never acquire a fill that could be read as a verdict.

**Accent** (acid-lime discipline; never text on light, never a data fill on light)

| Token | Light | Dark |
|---|---|---|
| `--accent` | `#b8e600` | `#b8e600` |
| `--accent-ink` | `#14151a` | `#14151a` |
| `--accent-rail` | `#5f7a00` | `#b8e600` |

`--accent-ink` is text and marks placed *on* `--accent`. `--accent-rail` is for lines, rails and 2px indicators — where the accent sits on a panel, not on white. Lime text never appears on light, and lime never fills a data mark on light.

**Chart** (per theme; adjacent-step contrast, not step-to-background)

| Token | Light | Dark | Meaning |
|---|---|---|---|
| `--chart-ok` | `#2c6e4f` | `#4ac97e` | `succeeded` segment |
| `--chart-failed` | `#b3261e` | `#ef6b62` | `failed` segment |
| `--chart-unfinished` | `#5a5c66` | `#a3a3ad` | `unfinished` — **also carries a 45° hatch (§5.3)** |
| `--chart-track` | `#ececef` | `#232329` | Empty day column track |
| `--chart-axis` | `#74767f` | `#7d7d88` | Baseline and day labels |
| `--chart-grid` | `#f0f0f3` | `#1b1b21` | Horizontal guides |

Never define `--chart-*` as `--state-*` aliases by reference alone. They may share values today; the day a chart needs a different failure hue than the map, aliasing forces either a wrong colour or a second scope.

---

## 2. Component inventory

Every component below must render all five states. A component that cannot express `unknown` or `Stale` fails D-08.

| # | Component | Default | Empty | `unknown` | `Stale` | Unreachable |
|---|---|---|---|---|---|---|
| C1 | `StatusLine` | One sentence + `AsOf` | Sentence states zero explicitly | Sentence states "no runtime evidence" | Sentence prefixed `Last known —` | Sentence replaced by C11 copy |
| C2 | `TopologyMap` | 14 nodes on the ellipse (spine <900px) | Not applicable — always 14 configured | Node drawn hollow, `unknown` in name | Whole map dimmed, `StaleBadge` on panel | C11 replaces the body |
| C3 | `MapFilter` (D-07) | Three options, live counts | Counts show `0` — a real zero | Option count shows `—`, `unknown` in name | Counts frozen, `StaleBadge`; **remains operable** | Control hidden with its panel |
| C4 | `DetailStrip` | Selected/focused route name + state + metrics | `No route selected. Tab into the map, or click a node.` | State word `unknown`, metrics `—` | Metrics marked `Stale`, name retained | Panel unreachable |
| C5 | `DailyStrip` | Columns + number + comparison | `No requests recorded in this window.` + left edge | Comparison `unknown`; columns still render | Columns dimmed, `StaleBadge`, left edge retained | Panel unreachable |
| C6 | `RecentRequests` | Table of ≤50 rows | `No requests recorded yet.` | NULL `final_status` renders `unfinished`, never blank | Rows dimmed, `StaleBadge`, absolute times retained | Panel unreachable |
| C7 | `QuickStart` | 14 aliases + three-state checklist | Not applicable | `unknown` third state, with reason | `StaleBadge` | Renders config-derived facts, `unknown` for runtime |
| C8 | `AsOf` | `As of 14:32:07` | — | `As of —` when never fetched | `Last updated 14:32:07` | Last successful time, or `As of —` |
| C9 | `StaleBadge` | Hidden | — | — | Visible: `STALE` | — |
| C10 | `PanelShell` | Header, C8, C9 slot, body | Body renders its own empty copy | — | Dims body, keeps it readable | Body replaced by C11 |
| C11 | `UnreachablePanel` | — | — | — | — | `The gateway is not responding. Nothing on this page is current.` + `Retry` |
| C12 | `AlertBadge` | Number + word: `2 need attention` | `0 need attention` | `— need attention` | — | Hidden |
| C13 | `ThemeToggle` | Three-way: System / Light / Dark | — | — | — | Still operable (client-side only) |

Two inventory rules:

- **C9 is always visible, never a hover reveal.** A `Stale` state that requires interaction to discover is not a warning.
- **C11 replaces a panel's body inside `PanelShell`.** The panel keeps its header and its last-known `AsOf` so the user can see *how old* the stale reading is. A page-wide scrim is rejected `[W review:51]`: it destroys the last good reading rather than labelling it.

---

## 3. Home layout

Fresh build on this branch. Four regions, top to bottom, one question each. No greeting hero and no slogan: the most valuable rectangle on the page is not spent on a sentence a returning operator has read a hundred times.

```
┌──────────────────────────────────────────────────────────────┐
│ SIDEBAR 232px   │  TOPBAR: Home · subtitle      [AlertBadge]  │
│                 ├────────────────────────────────────────────┤
│ Home       ●    │  REGION 1 — C1 StatusLine + C8 AsOf        │
│ Routes          ├────────────────────────────────────────────┤
│ Requests        │  REGION 2 — C10 PanelShell                 │
│ Usage           │             C2 TopologyMap (hero)          │
│ Setup           │             C3 MapFilter                   │
│                 │             C4 DetailStrip                 │
│                 ├────────────────────────────────────────────┤
│                 │  REGION 3 — C10 PanelShell: C6 Recent…     │
│                 │             full width, 10 rows visible    │
│                 ├────────────────────────────────────────────┤
│                 │  REGION 4 — two panels, side by side ≥1024px
│                 │   C5 DailyStrip (2fr) │ C7 QuickStart (1fr)│
│                 ├────────────────────────────────────────────┤
│ (no process actions — read-only slice, D-08)                  │
└──────────────────────────────────────────────────────────────┘
```

**Grid.** Single column, `max-width: 1180px`, `padding: 0 24px` (16px below 640px). Region 4 becomes one column below 1024px, `C5` above `C7`. The sidebar is a fixed 232px column above 900px; below that it collapses to an icon rail and the topology switches to its vertical spine (§7.2).

**Region weights.** Region 2 is the hero and takes the largest share of vertical space. Region 3 is second: the map says *what state*, the request list says *what actually happened*, and the only useful move is from one to the other, which is why they are adjacent. Region 4 is supporting detail and must not push either above the fold at 900px viewport height.

**Region 1 — `StatusLine`, exact copy shapes.** A sentence, never a triad of numerals. Three large numbers make the user do the reading and cannot say "nothing has happened", which is the most important thing this console must be able to say.

| Condition | Copy |
|---|---|
| Requests in the window | `14 configured. {N} requests in the last {W}.` |
| Zero requests, providers unverified | `14 configured. No requests recorded yet, and no route has runtime evidence.` |
| Zero requests, provider verified | `14 configured. No requests recorded yet.` |
| Routes need attention | `{N} of 14 configured routes need attention.` (the problem leads) |
| Stale | `Last known — {previous sentence}, as of {time}.` |

`14 configured` — never `14 routes` alone. Fourteen is a count of *configured* aliases; pairing a bare "14 routes" with a health colour implies all fourteen answer `[W build §5.3.2]`.

**Region 4 and the source rule.** `C5 DailyStrip` reads **only** `/admin/usage/daily` (persisted ledger). Any figure from `/admin/usage` (in-memory) must carry the literal caption **"since process start"** in the UI, never in a tooltip; the two must never be summed, ratioed, deltaed or tiled side by side `[W build §6, reconciliation rule]`. In this layout no `/admin/usage` figure appears on Home at all — the rule is stated so a later panel cannot quietly violate it.

---

## 4. The count-bearing map filter (D-07)

**Replaces the Models/On/Auto/Off selector, which is not shipped in any form.** Exact markup:

```html
<fieldset class="map-filter" aria-describedby="map-filter-note">
  <legend>Map filter</legend>

  <label><input type="radio" name="map-filter" value="all" checked>
    All routes (<span data-count="all">14</span>)</label>

  <label><input type="radio" name="map-filter" value="serving">
    Serving now (<span data-count="serving">14</span>)</label>

  <label><input type="radio" name="map-filter" value="attention">
    Needs attention (<span data-count="attention">0</span>)</label>

  <p id="map-filter-note" class="map-filter-note">
    This filters what the map draws. It does not start, stop, or reroute traffic.
  </p>
</fieldset>
```

**Caption text is verbatim and permanent.** Not a tooltip, not a `title`, not a hover hint, not collapsible. Tooltips are retired on this console `[W review Fix 1]`, and a caption that can be dismissed cannot do the job it exists for.

**Counts** come from `/admin/health` `[V admin.py:80]`, whose `snapshot()` already returns `healthy`, `available`, `consecutive_failures`, `total_successes`, `total_failures`, `last_success`, `last_failure`, `cooldown_until` per deployment `[V health.py:~110]`. No new endpoint.

- `all` = number of configured aliases (14 today).
- `serving` = deployments with `healthy === true`.
- `attention` = `healthy !== true` **or** `cooldown_until` set and in the future.

`attention` must be **the same predicate** the sidebar `AlertBadge` (C12) uses. One definition, two renderings: a user must never see "2 need attention" in the topbar and "Needs attention (3)" in the filter.

**Behavioural requirements, all mandatory:**

1. **The filter never gates polling.** Hidden nodes remain in the poll. A filter is a draw-time decision only. Otherwise a route can fail while hidden and the badge and the map disagree — the exact confusion the control exists to prevent.
2. **Counts update on every poll**, including while a filter is active. A count that freezes when you filter makes the filter look like a snapshot.
3. **Filtering never hides a failure silently.** If `attention > 0` while `serving` is selected, render a one-line notice: `2 routes need attention and are hidden by this filter.` Silence here is the failure mode of every filter on every dashboard.
4. **`localStorage` persistence, wrapped in try/catch:**

```js
var FILTER_KEY = 'sabiroute.mapFilter';   // 'all' | 'serving' | 'attention'

function readFilter() {
  try {
    var v = localStorage.getItem(FILTER_KEY);
    if (v === 'serving' || v === 'attention') return v;
  } catch (e) { /* blocked storage */ }
  return 'all';
}

function writeFilter(v) {
  try { localStorage.setItem(FILTER_KEY, v); } catch (e) { /* blocked storage */ }
}
```

5. **Not a mutation, and must not look like one.** A radio group, not a segmented switch; no toggle-knob affordance anywhere near the map.
6. **`unknown` counts render as `—`, not `0`.** If `/admin/health` has not answered, the counts are unknown; a `0` would be a fabricated verdict (D-08).

**No option may be named after a state the system also controls.** No On, no Off, no Auto, no Models. That was the defect, and it is not reintroduced in a shorter form.

---

## 5. The daily column strip

Four elements in this fixed reading order: number first, comparison second, columns third, window caption fourth.

### 5.1 Structure

```html
<section class="panel" aria-labelledby="usage-h">
  <header class="panel-head">
    <h2 id="usage-h">Requests per day</h2>
    <span class="as-of">As of <time datetime="2026-11-30T14:32:07Z">14:32:07</time></span>
    <!-- StaleBadge slot -->
  </header>

  <!-- 1. NUMBER -->
  <div class="usage-number">
    <p class="usage-primary"><strong>0</strong> <span>requests</span></p>
    <p class="usage-breakdown">
      <span>0 succeeded</span> · <span>0 failed</span> · <span>0 unfinished</span>
    </p>
  </div>

  <!-- 2. COMPARISON — claim-gated -->
  <p class="usage-comparison">
    Comparison needs 7 days of history — 3 so far.
  </p>

  <!-- 3. COLUMNS -->
  <div class="usage-chart" role="group"
       aria-label="Requests per day, 14 days, starting 2026-11-24">
    <!-- one element per day; see 5.3 -->
  </div>

  <!-- 4. LEFT EDGE — mandatory, D-08 -->
  <p class="usage-window">
    Last 14 days · ledger first recorded 2026-11-24
  </p>
</section>
```

### 5.2 The number

- **The headline number is the `requests` field** — the honest denominator, every admitted request `[W build §3.5]`. The field is safe to render as "requests" *only* because the endpoint ships a `definitions` block stating exactly what it counts (§9.1). **If that block is ever removed, this field must be renamed** before it is rendered again; an unlabelled `requests` is indistinguishable from successes, which is the defect dev.build named `[W build §3.7.2]`.
- The breakdown is **always present**, not revealed on interaction: `{n} succeeded · {n} failed · {n} unfinished`.
- `attempts = succeeded + failed + unfinished` must hold exactly `[W build §3.2]`. If it does not, render `unknown` with the reason rather than the breakdown. A breakdown that does not add up is worse than none.
- **Token total is adjacent to its coverage, always.** Never `total_tokens` alone `[W build §3.1, §3.7.3]`: render `{N} tokens on {M} of {A} requests`, where `N = total_tokens`, `M = requests_with_token_usage` and `A = requests` (§9.1), and when `M < A` append `({A−M} reported no usage)`. If coverage is zero, render `tokens unknown` and **omit the number entirely**. `coalesce(total_tokens, 0)` is forbidden. The rendered copy is unchanged by Revision 1; only the field the arithmetic reads from changed.
- **Never** `coalesce(actual_cost_usd, estimated_cost_usd)` summed and captioned "cost" `[W build §3.7.7]`. If cost appears: `{X} estimated cost ({n} of {m} requests measured)`.
- `unfinished` is never folded into success or failure. Folding NULL into success overstates health; into failure invents errors `[W build §3.2]`.

### 5.3 The columns

One column per day in the window, stacked bottom-to-top as `succeeded` / `failed` / `unfinished`, drawn against `--chart-track`.

- **Length is the primary channel**, colour secondary. That is why columns were chosen over a heatmap: a bar survives greyscale and any colour-vision deficiency by construction.
- **`unfinished` carries a 45° hatch pattern** as well as a colour, so it is not colour-only. Implement as an SVG `<pattern>` using `--chart-unfinished`; no inline literal.
- **The client densifies; the endpoint does not zero-fill.** The response contains only days that have rows (§9.1), so the client fills the window from `from` to `to` itself. Two cases, drawn differently, and the distinction is the whole reason densification moved to the client:
  - **A day inside the ledger's life with no rows** → draw the **track only**: a zero-length column. A zero-attempt day is a measurement, and it is drawn as one.
  - **A day before `first_recorded_at`** → draw a **visible gap**: no column, no track, and a hatched or empty span that reads as "not yet recording". The gateway was not measuring then, and a zero-length column would claim it was.
  Densification is bounded on the left by `first_recorded_at`, never by the window start. If `first_recorded_at` is absent, the whole window renders as gap — visibly incomplete rather than falsely complete.
- **Each column carries a full accessible name**: `2026-11-24: 41 requests, 38 succeeded, 2 failed, 1 unfinished`.
- **Keyboard**: the chart is one tab stop; arrow keys move day-to-day focus; the focused day's figures render as **text in a fixed line below the chart**, never a floating tooltip `[W review Fix 1]`.
- **No animation.** No draw-on, no stagger, no hover grow. Nothing here that motion would improve, and every animated chart on a polling page reads as activity that is not happening.
- **Y-scale**: linear from zero to the window maximum, never truncated. A truncated axis on a volume chart manufactures drama. If the maximum is zero, the chart is still the track grid — not hidden.

### 5.4 Exact copy — every state

| State | Exact copy |
|---|---|
| **Happy path, ≥7 days** | Number + `{+/-}{n}% vs the previous {W} days` |
| **Happy path, <7 days** | Number + `Comparison needs 7 days of history — {N} so far.` |
| **Under 1 full day of history** | Number + `Comparison needs 7 days of history — less than one so far.` |
| **Zero in window, ledger has history** | Number `0` + `No requests recorded in this window.` + full window caption |
| **Ledger empty** | `No requests recorded yet. The ledger begins with the first request.` + `Last 14 days · ledger not yet started` |
| **`unknown`, last good reading exists** | Numbers `—`, comparison `—`, columns dimmed + `StaleBadge`, caption retained, `As of` = last good poll |
| **`unknown`, never answered** | `Usage is unavailable.` + `As of —` + no columns + no caption claiming a left edge |
| **Unreachable** | C11 body: `The gateway is not responding. Nothing on this page is current.` |
| **Partial token coverage** | `{N} tokens on {M} of {A} requests ({K} reported no usage)` |
| **Zero token coverage** | `tokens unknown` (no number) |
| **Comparison withheld otherwise** | `Comparison unavailable.` — never a silent omission |

**The left-edge caption is mandatory in every state that renders a column**, including the stale state. A chart whose left edge is unstated is a lie about its own completeness `[W D-08, Stage 3 Amendment 2]`.

**Timezone.** Days are bucketed in **viewer-local** time: the client computes local midnight boundaries and sends `start`/`end`; the server uses `tz` for day naming only `[W build §3.4]`. If a UTC-labelled figure ever appears, it may not share a caption with a local one. The caption therefore says `Last 14 days`, never `Last 14 days (UTC)` unless it truly is.

**No completion-time series, no latency series.** Neither is buildable, and neither may be implied by a label `[W build §6]`.

---

## 6. Freshness and the `Stale` contract

Applied as a rule to **every** panel, not as a per-panel feature. D-08 makes it binding.

### 6.1 Markup

Every panel is wrapped in `PanelShell`:

```html
<section class="panel" aria-labelledby="{id}-h"
         data-freshness="fresh|stale|unreachable">
  <header class="panel-head">
    <h2 id="{id}-h">{Title}</h2>
    <span class="as-of">
      As of <time datetime="{ISO8601 of last successful poll}">{HH:MM:SS}</time>
    </span>
    <span class="stale-badge" hidden>STALE</span>
  </header>
  <div class="panel-body">{content}</div>
</section>
```

### 6.2 Rules

1. **`AsOf` is always rendered when a poll has succeeded**, in every panel, and it is a real `<time datetime>` with an ISO value — not a formatted string only.
2. **`Stale` is set when the last successful poll is older than 2× the panel's poll interval**, or when the most recent poll failed and a previous success exists.
3. **`Stale` never blanks a panel.** It dims the body, shows the badge, and preserves the last good data. Blanking destroys the information the user came for.
4. **`Stale` is in the accessible name**, not only visual. `STALE` is real text in the DOM and the panel's accessible description includes it, so a screen-reader user is never handed stale numbers presented as live. This is the most important accessibility requirement in this document: a visual user at least sees the dimming.
5. **`Unreachable` is a distinct state from `Stale`.** Unreachable means no successful poll this session; there is no last-known value to preserve and the body becomes C11. `Stale` means there is a last-known value and it is old.
6. **`AsOf` never lies about its own frame.** A value from a poll 40 seconds ago says 40 seconds ago, not "now".
7. **The badge is text, not colour.** `STALE` in `--state-stale-stroke` with a border, plus the dimming as a redundant second channel.

---

## 7. Detail strip, the map, and Home's unreachable state

### 7.1 The detail strip (`C4`)

A **fixed** text region directly beneath the map. Fixed means it occupies its space at all times and does not reflow, resize or overlay when a node is selected. Never a tooltip, never a popover, never a glass panel `[W review Fix 1]`.

```html
<div class="detail-strip" aria-live="polite" aria-atomic="true">
  <!-- default -->
  <p class="detail-empty">No route selected. Tab into the map, or click a node.</p>

  <!-- selected / focused -->
  <p class="detail-line">
    <strong>sabiroute-openai</strong> · <span class="state">up</span> ·
    620 ms average · 2,101 ok · 14 failed · no cooldown
  </p>
</div>
```

- **Focus populates it exactly as hover does.** One surface, two input methods. A map where focus reveals nothing is not keyboard usable, however the tab order behaves `[W review Fix 5]`.
- **Selection is not filtering.** Enter selects and draws a 2px `--focus-ring` ring plus a `PINNED` caption on the node; it changes nothing else.
- **`Esc` clears**, and the clear control lives in the strip, not only on the hub.
- **The state word is spelled out** — `up`, `held`, `down`, `unknown` — beside the shape and the colour. Three channels, one meaning.
- `unknown` renders metrics as `—`, never `0`.

### 7.2 The map

- **Geometry above 900px**: ellipse per v4.1 with `ry` fixed to ≤243 (or viewBox height ≥570) so the bottom node clears the frame — the mock clips it by 7 units at every width `[W review Fix 4]`.
- **Below 900px**: **vertical spine** — hub at top, 14 routes in a single column, spokes implied by a left rail. Same component, same state language, same selection behaviour. Not a second widget. Do not shrink the ellipse: at 760 the labels collide with node borders.
- **`role="group"` on the SVG, `role="button"` per node.** Not `role="img"`, which flattens the tabbable subtree and makes the nodes unreachable `[W review Fix 1]`.
- **Node accessible name** carries route, state and one metric: `sabiroute-openai, up, 620 milliseconds`.
- **A shape channel per state**, since `up` and `held` differ only in luminance in the mock and `down` borrowed the dash reserved for `unknown` `[W review Fix 2]`: `up` filled circle; `held` quarter-ring; `down` bar through the glyph; `unknown` hollow circle. Colour is redundant.
- **No free-running packet dots.** Motion, if any, is gated on the **poll delta** — one 200ms pulse per poll per route with `delta_ok > 0` — not on a window total, and `prefers-reduced-motion` simply does not fire it `[W review Fix 3]`.
- **Hub sub-label reads `14 configured`**, never `14 routes` beside a health colour `[W build §5.3.2]`.
- **`unknown` is never derived from `ok > 0`.** A freshly restarted healthy gateway shows `ok = 0` for every route; rendering that as `down` invents an outage and rendering it as `up` invents health `[W build §5.3.5]`.
- **Hub sub-label also carries the `unknown` count** where non-zero: `14 configured · 14 unverified`. With zero verified providers this is the honest headline, and it is the opposite of the "beautiful frame of zeros" the Stage 3 agreement accepted as a risk `[W Stage 3 Decision 2]`.

### 7.3 Home's unreachable state

When the gateway does not answer:

- **The page is not replaced by a scrim.** The shell, the sidebar and each panel's header survive.
- **Each panel body becomes C11**: `The gateway is not responding. Nothing on this page is current.` plus a `Retry` control.
- **Region 1 keeps its function**: `The gateway is not responding.` — one sentence, no hedging.
- **`AsOf` shows the last successful time** where one exists, or `As of —`.
- **`AlertBadge` (C12) hides** — a count of unknown state is not a count.
- **`QuickStart` (C7) still renders config-derived facts**, marked `unknown` for every runtime one, rather than disappearing. Static truth survives a dead gateway and is worth showing.
- **No auto-reload loop.** A page that refreshes itself while the operator is reading a stale number is hostile. `Retry` is deliberate.

---

## 8. Accessibility — acceptance-checkable

Each item is pass/fail, written so a reviewer can run it rather than judge it.

| ID | Requirement | Check |
|---|---|---|
| A-A1 | Keyboard reachability | Tab reaches every interactive element in reading order; no focus trap except deliberate modals; `Esc` returns from map selection |
| A-A2 | Focus visible | Every focusable element has a `:focus-visible` outline using `--focus-ring`, ≥2px, ≥2px offset, visible in both themes |
| A-A3 | Accessible names | No `<title>`-only tooltips; no icon-only control without `aria-label`; map node names include route + state + one metric |
| A-A4 | Non-colour encoding | Every state distinguishable in a full-greyscale screenshot: four map shapes, hatch on `unfinished`, `STALE` as text, no meaning carried by hue alone |
| A-A5 | Contrast, both themes | Body text ≥4.5:1; large text and control boundaries ≥3:1; verified in light and dark independently, not by inheritance |
| A-A6 | Stale announced | `STALE` is DOM text and in the panel's accessible description; a screen reader reading a stale panel is told it is stale |
| A-A7 | Live region restraint | Exactly one `aria-live="polite"` region per map — the detail strip; state-change summaries announced; no per-number announcements |
| A-A8 | Reduced motion | Under `prefers-reduced-motion: reduce`, no pulses and no state-change transitions; nothing strands mid-animation |
| A-A9 | Reduced transparency / more contrast | Under `prefers-reduced-transparency` and `prefers-contrast: more`, composite fills go solid and contrast increases; no channel disappears |
| A-A10 | Reflow | At 200% zoom and 320px width, no horizontal page scroll; the map is the spine, not the shrunk ellipse |
| A-A11 | Target size | Interactive targets ≥44px; the drawn node may stay 34px with a padded hit area |
| A-A12 | No-literal rule | `A-T1` passes; no `rgba(` or hex outside the three token scopes for any value that expresses state or meaning |
| A-A13 | Honesty is accessibility | Left edge, `unknown` and token coverage are in text, not only in colour, position or tooltip |

**A-T1 (token check, run before review).** Grep the built CSS for `#` and `rgba(` outside `:root`, the `prefers-color-scheme` block and `:root[data-theme="dark"]`. Any hit outside those scopes, for a value that expresses meaning, fails the slice.

**Explicitly out of scope for this slice**, stated so the floor reads as a decision: content-on-hover criteria, dragging criteria, and a formal third-party audit.

---

## 9. API contract this UI assumes

Stated so the two slices meet without a conversation. Where I extend dev.build's published shape it is marked **EXTENDS** and is a request, not an assumption.

### 9.1 `GET /admin/usage/daily` — adopted from dev.build §2.1

```
GET /admin/usage/daily
    ?from=<ISO date>             required, inclusive
    &to=<ISO date>               required, exclusive
    &tz=<IANA zone>              required
```

Window guard: `MAX_USAGE_WINDOW_DAYS = 366`, and `to <= from` is rejected with a **typed 422**, not an empty series `[V QA §3, admin.py:35,123-145]`. The UI must therefore treat an empty `days` array and a 422 as different things: the first is a real zero, the second is a request the client got wrong and must not render as "no requests recorded".

No `attribution` parameter exists in this slice — out of scope, not a defect (Revision 1, item 6). The dashboard renders one attribution and states which; the `definitions` block is where that statement lives.

Response — day rows for days that have rows. **The endpoint does not zero-fill**; the client densifies (§5.3, §9.1 closing note):

```json
{
  "from": "2026-11-17",
  "to": "2026-11-30",
  "tz": "Europe/London",
  "empty": false,
  "first_recorded_at": "2026-11-24T09:14:02.418Z",
  "definitions": {
    "requests": "Every request the gateway admitted in the window, including denied and unfinished attempts.",
    "succeeded": "Rows with a 2xx final_status.",
    "failed": "Rows with a non-2xx final_status.",
    "unfinished": "Rows with a NULL final_status: admitted, never finalized.",
    "total_tokens": "Sum of total_tokens over rows that reported usage.",
    "requests_with_token_usage": "Rows that contributed to total_tokens.",
    "first_recorded_at": "Instant the ledger recorded its first request. The series has no data before this."
  },
  "days": [
    {
      "day": "2026-11-24",
      "requests": 41,
      "succeeded": 38,
      "failed": 2,
      "unfinished": 1,
      "total_tokens": 184320,
      "requests_with_token_usage": 37,
      "cost_actual": 0.4213,
      "cost_estimated": 0.5102
    }
  ]
}
```

`empty` is `true` when the window contains no rows at all. It is **not** a substitute for rendering the empty state — it is the field that lets the client skip densification work and go straight to §5.4's empty copy. A `422` is never `empty: true`.

**Fields the UI renders directly:** `day`, `requests`, `succeeded`, `failed`, `unfinished`, `total_tokens`, `requests_with_token_usage`.

**The `definitions` block is load-bearing, not documentation.** It is the only thing that makes the `requests` field safe to render under that word (Revision 1, item 3). The UI does not render the block itself; it renders *because* the block exists. **If a response arrives without `definitions`, render the headline as `requests (definition unavailable)` and the comparison as `Comparison unavailable.` — do not render a bare "requests" number.** Renaming the field is the stronger fix and is what Slice A should do if the block is ever dropped.

**`first_recorded_at` (top level, nullable) — SETTLED.** Originally raised here as EXTENDS; the implementation returns it `[V QA §4, admin.py:171]`. It is required for the D-08-mandatory left-edge caption and for the left bound of client densification (§5.3). It is a timestamp, not a day, so the client derives the day in the zone it requested — which is the zone the caption must name.

**If a field is absent, the UI renders:**

| Absent field | UI behaviour |
|---|---|
| `first_recorded_at` | Caption degrades to `Last 14 days · first recorded day unavailable` — still honest, visibly incomplete. Not omitted. The whole window renders as gap (§5.3), never as zero-length columns. |
| `requests_with_token_usage` | Token figure falls back to `tokens unknown` with reason. Never shown bare. |
| `unfinished` | Breakdown suppressed; headline still renders; comparison unaffected. If `requests ≠ succeeded + failed`, render `unknown`. |
| `cost_actual` / `cost_estimated` | Cost line not rendered at all. No partial-cost number. |
| `definitions` | Headline renders as `requests (definition unavailable)`; comparison renders `Comparison unavailable.` No bare "requests" number. |
| `days` empty array with `empty: true` | `No requests recorded yet.` + `ledger not yet started` caption. A real zero. |
| `422` (window guard) | Treated as a client error, not as emptiness: render C11 with `The usage window this page requested is not valid.` Never `No requests recorded`. |
| Entire call fails | Stale path (§5.4), then unreachable path (§7.3). |

**Densification is the client's job (supersedes the original "the response must include zero-attempt days").** The endpoint returns only days that have rows. The client fills `from`…`to` itself, bounded on the left by `first_recorded_at`, so that a rowless day inside the ledger's life draws a zero-length column and a day before `first_recorded_at` draws a visible gap. The distinction is only available to the client, and it is why this moved here: an endpoint zero-fill would draw zeros for days the gateway was not yet recording. Full drawing rules in §5.3.

### 9.2 `GET /admin/requests/recent` — specified here

dev.build's Stage 2 assessment publishes no shape for this endpoint, so this is the contract I need. Marked **OPEN**.

```
GET /admin/requests/recent?limit=20
```
`limit` default **20**, `ge=1`, `le=100` `[V QA §6, admin.py:181]`. The in-memory deque is the real bound; the parameter only chooses how much of it to return. The UI requests the default and renders whatever it receives.

```json
{
  "rows": [
    {
      "request_id": "…",
      "created_at": "2026-11-30T14:32:07.123Z",
      "requested_alias": "sabiroute-openai",
      "final_deployment": "sabiroute-openai",
      "final_status": 200,
      "failure_category": null,
      "total_tokens": 1420
    }
  ],
  "truncated": false
}
```

UI rendering rules, which are the reason each field is required:

- **`final_status: null` renders `unfinished`** — the word, not a blank cell and not a dash. A blank reads as still-loading `[W build §3.2]`.
- **`created_at` renders as absolute local time** (`toLocaleTimeString`), per the written decision that a relative age is unreadable at 2am `[W review:84]`.
- **`total_tokens: null` renders `—`**, never `0`. NULL means no usage object was returned, which can happen on a 200 `[W build §3.1]`.
- **`requested_alias` and `final_deployment` are both shown when they differ**, with a visible row marker, because that difference is the only honest answer to "did routing change what served this". One column each.
- **`request_id` is the row's identity, and its ordering tie-break.** It is not a visible column — a UUID is not something an operator reads. It is the row's stable key, exposed as `data-request-id` for support. The client must **preserve the server's `(created_at, request_id)` descending order rather than re-sorting on `created_at` alone**: without the tie-break, same-millisecond rows are indistinguishable and will visibly swap places between polls `[W correction 8]`.
- **`failure_category` renders only on a non-2xx row.** Four cases, and the fourth is the one that matters:
  - non-2xx **with** a value → render the value verbatim as the failure reason;
  - non-2xx **with** `null` → `unclassified`, never blank;
  - 2xx → render **nothing**, even if the field is populated. A leftover category on a successful row would read as a failure that did not happen;
  - `final_status: null` (`unfinished`) → render **nothing**. An unfinished request has not failed, and giving it a failure category would invent an error `[W build §3.2]`.
  The allowed values are the repository's classification tokens `[V store.py, `failure_category` String(64)]`; this spec deliberately does not enumerate them, and the UI renders whatever the gateway recorded rather than mapping it to friendlier words it might get wrong.
- **Seven-field allowlist, none of them content.** `request_id`, `created_at`, `requested_alias`, `final_deployment`, `final_status`, `failure_category`, `total_tokens`. The rule is about **content classes, not a literal count**: no prompt text, no completion text, no request body. `request_id` is identity and `failure_category` is a classification token; neither carries content, so both belong. A future reviewer who counts seven and expects six is reading an old number, not finding a violation — and the submission of prompt or completion text would still fail this rule on any count `[W review:88, A13]`.
- **`truncated: true`** renders a footer: `Showing the most recent {limit} requests. Older requests are not retained in memory.` Without it, a bounded table silently implies that only that many requests happened. **The rule and its wording are unchanged; only the hardcoded `50` became `{limit}`**, because the default is now 20 (Revision 1). Flagged because the footer is on the do-not-touch list — the bound must follow the parameter, or the footer states a number the page did not request.

**If a field is absent:** `final_status` → `unknown`; `total_tokens` → `—`; `requested_alias` → row not rendered (it is the row's identity); `created_at` → `unknown` and the row sorted last. Never fabricate a status.

### 9.3 `GET /admin/health` — existing, adopted unchanged

The existing shape is sufficient: `healthy`, `available`, `consecutive_failures`, `total_successes`, `total_failures`, `last_success`, `last_failure`, `cooldown_until` per deployment `[V health.py:~110]`. It drives C2, the C3 counts and C12. No change requested.

---

## 10. Open items

**Closed by Revision 1** (`STAGE-5-QA-2026-11-30.md` §4, §6):

- ~~`first_recorded_day`~~ → **resolved as `first_recorded_at`**, a timestamp, implemented `[V admin.py:171]`. The left-edge caption is unblocked.
- ~~`/admin/requests/recent` shape~~ → **resolved, and it matched.** The implemented response carries exactly the six fields §9.2 proposed; the only correction was the limit default (20, max 100). No field renaming was needed — the allowlist, the `unfinished` rendering and the `truncated` footer all stand.

**Still open, and not settled by that document:**

1. **Poll interval, per panel.** The `Stale` threshold is defined as 2× the interval; the interval itself is unset. It belongs to dev.build as an implementation constant, but its value determines how often `Stale` appears, so it should be stated at review rather than discovered in use.
2. **`serving` = `healthy` or `available`?** I specified `healthy === true`, because `available` can be true during recovery from cooldown, which would overstate service. If dev.build's reading of `is_available()` differs, `serving` and `attention` must be re-derived together — they are one predicate with two labels and may never disagree.
3. **Whether the ledger has data on the day this ships.** Under D-08 it is expected to be empty, which is honest — but then the empty state is the only state anyone reviews, and it should be reviewed deliberately rather than treated as a bug.
4. **`attribution` remains out of scope** (Revision 1, item 6). Recorded here so it is not rediscovered as a defect: the endpoint does not expose it, and the slice renders one attribution. It becomes work only when the UI needs to compare intent against outcome.

---

## 11. What this spec deliberately does not contain

So the omissions read as decisions rather than gaps.

- **No lifecycle, exit, restart or shutdown control** — read-only slice, D-08. Bottom-anchored process actions are removed from the shell, not disabled.
- **No mutating endpoint of any kind.** No config write, no route enablement, no key mutation on Home.
- **No four-mode selector** in any form, D-07.
- **No heatmap**, no sparkline, no chart faked from a single poll.
- **No latency panel** — not buildable from the ledger.
- **No prompt or completion content**, in any panel, permanently.
- **No command palette, no nav search, no locale switcher.**
- **No greeting hero**, no slogan, no stat triad.
- **No packet animation** beyond the event-gated pulse.
- **No auto-refresh loop.**

**Boundary.** This is a specification against a published contract and a verified repository, not against a running system. I did not start, probe or configure the gateway; I did not read dev.build's in-progress code; and I wrote no application code. **The only file I created or edited is this one.** No commit, no branch switch.

One correction to the original boundary claim, made at Revision 1 because leaving it would have been a false statement about the tree: the working directory is shared with Slice A, which modified four paths under `src/` concurrently — `api/admin.py`, `security/keys.py`, `security/store.py` and a new `monitoring/usage_series.py`, timestamped 23:20–23:29. Those changes are **not mine** and I did not open them; I observed their paths from `git status` only, which is what reconciling a wire contract requires and is not a reading of the implementation. The tree held 148 uncommitted paths when this spec was first written and 155 at Revision 1; the seven-path delta is Slice A's, and my single contribution is this document.
