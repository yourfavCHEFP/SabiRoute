# Phase 15 Admin Dashboard — §2 component inventory

**Date:** 2026-12-02 (read 03:39–03:52Z)
**Task:** Row A, `qitem-20261202032804-a470350137f5d371` — build the §2 inventory the Stage 5 spec asks for.
**Spec under inventory:** `artifacts/dashboard-expansion/STAGE-5-UI-SPEC-2026-11-30.md` §2 (component table C1–C13, six columns: Default / Empty / `unknown` / `Stale` / Unreachable).
**Scorecard claim being tested:** `SCORECARD-2026-12-02.md` §2 reads PARTIAL, "incomplete inventory".

## Snapshot and method

**Tree:** `/Users/airm2/My ML Hub/SabiRoute/.claude/worktrees/agent-a1f397062bf2300b7`, branch `console-merge-20261201`, HEAD `53a035c`.

**Files read directly** (no inference from the spec):

| File | State at read time |
|---|---|
| `web/dashboard/dashboard.js` (3,315 lines) | Unmodified vs HEAD `[Verified: git status --porcelain web/dashboard/` returned only ` M web/dashboard/dashboard.css`]` |
| `web/dashboard/dashboard.css` (1,569 lines) | **Carries uncommitted edits by another seat** (mtime ≈ 03:08Z). Selector names below are present in that working copy; line numbers may move under that seat's next save. |
| `web/dashboard/index.html` (21 lines) | Loads `dashboard.css?v=10`, `dashboard.js?v=10` |

**Method.** Enumerated by (a) every `function build*` / `render*` render entry point in `dashboard.js`, (b) every literal class token passed to `el()`/`svgEl()`/`setAttribute("class")`, and (c) every top-level selector in `dashboard.css`. Every row below quotes a function name or selector so it is checkable. **No page was rendered and no gateway was contacted** — anything about on-screen behaviour is deduced from control flow and tagged `[Inference]`.

**Tags.** `[Verified]` = read in the file at this commit. `[Inference]` = deduced from code paths, not observed. `[Unverified]` = not checked, stated as unknown.

**Re-verify with:**

```
grep -nE "^  function (build|render)" web/dashboard/dashboard.js
grep -n "freshHead(" web/dashboard/dashboard.js
grep -nE "^\.(panel|topo|usage|req-|ts-|qs-|alert|stale|unreachable|empty)" web/dashboard/dashboard.css
```

## 1. Counts

**§2 names 13 components.** Status against the §2 table:

| Status | Count | Components |
|---|---|---|
| Complete as specified | 3 | C3 MapFilter, C9 StaleBadge, C10 PanelShell |
| Partial — renders, with a named §2 gap | 8 | C2 TopologyMap, C4 DetailStrip, C5 DailyStrip, C6 RecentRequests, C7 QuickStart, C8 AsOf, C11 UnreachablePanel, C12 AlertBadge |
| Not built | 2 | C1 StatusLine, C13 ThemeToggle |

**Inventory rows: 28.** 15 rows cover §2 components and their named sub-parts; 13 rows cover components the console renders that §2 never names (rail, verdict bar, stat tiles, lifecycle controls, etc.). Both sets are inventory because the row asked for "every UI component the console renders", and because several §2 rows (panel-head, freshness chip, echo line, number/breakdown/token lines, comparison line) are sub-parts that deserve their own row.

**Named in §2, not built:** 2 whole components, plus 4 states missing inside otherwise-built components (details in §4).

## 2. §2 map

| §2 | Component | Status | Primary definition |
|---|---|---|---|
| C1 | `StatusLine` | **Not built** | no implementation; nearest surface is `.verdict` (`buildVerdict`, dashboard.js:704) |
| C2 | `TopologyMap` | Partial | `buildTopologyPanel` :1138, `buildTopoSvg` :1184, `buildTopoSpine` :1329 |
| C3 | `MapFilter` | Complete | `buildMapFilter` :1082, `mapCounts` :1057 |
| C4 | `DetailStrip` | Partial | `buildTopoStrip` :1729, `renderIntoStrip` :1746 |
| C5 | `DailyStrip` | Partial | `buildUsagePanel` :2621, `buildUsageChart` :2490 |
| C6 | `RecentRequests` | Partial | `buildRecentRequests` :2766 |
| C7 | `QuickStart` | Partial | `buildQuickStart` :2252, `buildPrereqs` :2311 |
| C8 | `AsOf` | Partial | `headFreshness` :990, `.as-of` (css:1474) |
| C9 | `StaleBadge` | Complete | `headFreshness` :1006–1009, `.stale-badge` (css:1485) |
| C10 | `PanelShell` | Complete | `.panel` (css:560), `freshHead` :1018, `applyUnreachable` :650 |
| C11 | `UnreachablePanel` | Partial | `buildUnreachable` :630 |
| C12 | `AlertBadge` | Partial | `buildAlertBadge` :670 |
| C13 | `ThemeToggle` | **Not built** | zero occurrences of `theme` in dashboard.js; CSS has only `prefers-color-scheme` (css:124, 686) |

## 3. Component inventory

Column meanings: **Definition** = file:line, function, and/or selector in the working copy. **§2 states required** = what the spec's §2 row demands. **Supported** / **Not supported** = what the code does today, from reading it.

### 3.1 §2 components and their named sub-parts

| ID | Component | Definition | §2 states required | Supported | Not supported |
|---|---|---|---|---|---|
| INV-01 | **PanelShell** (C10) | `.panel` (css:560), `.panel-body` (css:583), `.panel-body.flush` (css:584); attribute set by `freshHead` (dashboard.js:1018); body replacement by `applyUnreachable` (:650) | Header, AsOf, Stale slot, body; body renders own empty copy; Stale dims body but keeps it readable; body replaced by C11 when unreachable | All four `[Verified: data-freshness` set per panel at :1021; dim rules css:1497–1499; `applyUnreachable` keeps `children[0]` (the head) and replaces the rest, :658–663]` | Nothing at shell level. Empty copy is deliberately owned by each body (matches §2's note). Only panels that call `freshHead` participate — see INV-15 and D14 |
| INV-02 | **Panel head** | `.panel-head` (css:567), `.panel-title` (css:575), `.panel-sub` (css:582), `.panel-head-side` (css:1214); built inline in every `build*Panel` (e.g. :1139–1160) | Header carries C8 + C9 slot | Title, sub, side slot with legend/chip; head survives unreachable replacement | `data-freshness` lives on `.panel`, not the head, so head state must be read from the parent `[Verified: :1021]`. No empty/unknown form of its own exists — not required by §2 |
| INV-03 | **Freshness chip / AsOf** (C8) | `headFreshness` (dashboard.js:990–1011); `.as-of` (css:1474), `.as-of time` (css:1481) | Default `As of 14:32:07`; `As of —` when never fetched; Stale `Last updated 14:32:07`; Unreachable keeps last successful time or `As of —` | Default with `<time datetime>`; `As of —` when no snapshot; last successful time retained on failure `[Verified: snap retained in state.snap, :3209–3225]` | **Stale copy is not §2's**: the chip keeps `As of HH:MM:SS` and relies on the STALE badge instead of switching to `Last updated …` `[Verified: :993–1001]`. `never fetched` and `fetched without timestamp` are indistinguishable — both render `As of —` `[Verified: :999–1001]` |
| INV-04 | **StaleBadge** (C9) | `headFreshness` (:1006–1009); `.stale-badge` (css:1485), `.stale-badge[hidden]` (css:1495) | Visible `STALE` only when stale; always visible text, never hover | Visible text `STALE`, `hidden` attribute toggled, always in DOM `[Verified]` | Nothing required by §2. (Unknown/hidden forms are `hidden`, not a different word — §2 has no other states for C9) |
| INV-05 | **TopologyMap** (C2) | `buildTopologyPanel` :1138; `buildTopoSvg` :1184; `buildTopoSpine` :1329; `.topo-svg` (css:823), `.topo-spine` (css:1263), `.spoke.up/.held/.down/.unknown` (css:830–847), `.is-cold` (css:910) | 14 nodes on the ellipse, spine <900px; empty N/A ("always 14 configured"); unknown node hollow and `unknown` in its name; whole map dimmed + StaleBadge on panel; C11 replaces body | Ellipse geometry `TOPO = {rx:419, ry:240}` (:864), spine switch at `TOPO_NARROW = "(max-width: 900px)"` (:865, :1176) — matches §2's breakpoint `[Verified]`. Cold state class `is-cold` (:1189–1196). Panel dim + badge via `freshHead(panel, head, "health", side)` (:1158). Body replaced by C11 `[Verified]` | Empty is **not** N/A in code: with zero routes it renders "No deployments reporting. The hub is shown alone." (:1146–1148). §2's fixed "14 configured" is a data assumption the code does not encode — it renders whatever `/admin/health` returns, 0..N (D13) |
| INV-06 | **Map node** (C2 sub-part) | `buildTopoNode` :1620–1700; `.node` (css:858), `.node.up/.held/.down/.unknown` (css:879–896), `.node-label` (css:870), `.node.sel` (css:1251), `.pin-cap` (css:1252), cooldown `.arc`/`.arc-num` (css:955–956) | Hollow shape + `unknown` in name | Four shapes via `stateMark` (:1601–1619: filled circle / ring arcs / X bar / hollow ring) plus colour; `unknown` is in the accessible name because `topoAriaLabel` joins `stateWord(cls)` (:934–941); `PINNED` cap and cooldown seconds rendered | **No per-node Stale mark.** Staleness is panel-level only, so an individual node cannot say its own reading is stale `[Verified: node builder takes no freshness argument; `freshHead` is panel-scoped, :1018–1023]` |
| INV-07 | **Map hub** (C2 sub-part, unnamed in §2) | `.hub-hit` / `.hub-ring` / `.hub-core` / `.hub-halo` / `.hub-echo` / `.hub-t` / `.hub-s` (css:903–951); built :1231–1290 | — (no §2 row; it is part of C2's drawing) | Button role, tabindex, click/Enter/Space clears selection (:1287–1290); route count in `.hub-s` (:1284); aggregate breath + echo ring bounded by motion budget (:1245–1280) | No state vocabulary of its own: the hub never renders `unknown`/`down`, and §2 assigns it no row |
| INV-08 | **DetailStrip** (C4) | `buildTopoStrip` :1729–1739, `renderIntoStrip` :1746–1800; `.topo-strip` (css:1272), `.ts-idle`, `.ts-row`, `.ts-name`, `.ts-state`, `.ts-facts`, `.ts-actions`, `.ts-btn` (css:1278+) | Default name+state+metrics; Empty exact copy `No route selected. Tab into the map, or click a node.`; unknown = state word `unknown` + metrics `—`; Stale = metrics marked Stale, name retained; Unreachable = panel unreachable | Empty copy matches §2 **verbatim** (:1755–1758) `[Verified]`. `unknown` state word via `stateWord` → `"unknown"` (:905–910) and every metric DASH (:1774–1778). `aria-live="polite"` + `aria-atomic="true"` (:1732–1736). Unreachable: strip lives inside the topology body, so C11 replaces it `[Inference from :1179 + :655–663]` | **Stale is panel-level only**: `ts-facts` is built unconditionally with no per-metric mark; the strip only dims with `[data-freshness="stale"] .panel-body` (css:1497) `[Verified]` |
| INV-09 | **Map filter** (C3) | `buildMapFilter` :1082–1135; `mapCounts` :1057–1075; `.map-filter` (css:1501), `.map-filter-note` (:1531), `.map-filter-warn` (:1537), `.map-filter-unknown` (:1545), `.map-filter-empty` (:1551) | Three options with live counts; `0` is a real zero; `—` when unknown with `unknown` in name; counts frozen + StaleBadge and **remains operable**; hidden with panel when unreachable | Three radios built from `MAP_FILTERS` (:23–27) with live counts (:1104–1108); `—` when `counts[id] === null` (:1105); `.map-filter-warn` when `serving` hides attention routes (:1120–1124); `.map-filter-unknown` note (:1129–1133); no freshness gate anywhere in the control, so it stays operable under Stale `[Verified]`; hidden with panel body on unreachable `[Inference from :655–663]` | No §2 gap found. (The `unknown` count is rendered as `—`; §2's "`unknown` in name" is satisfied by the adjacent `.map-filter-unknown` sentence, not by the option label itself `[Inference]`) |
| INV-10 | **DailyStrip** (C5) | `buildUsagePanel` :2621–2733; `buildUsageChart` :2490–2619; `usageTotals` :2449; `.usage-chart-block` (css:1587), `.usage-chart` (:1591), `.usage-col`/`.is-focused` (:1605) | Columns + number + comparison; empty exact copy + left edge; `unknown` = comparison `unknown`, columns still render; Stale = columns dimmed, badge, left edge retained; panel unreachable | Number, breakdown gate, token line, comparison, 14 columns + hatch for `unfinished` (:2503–2554), dashed outline before ledger start (:2540–2541), one-tab-stop keyboard nav with Left/Right/Home/End (:2598–2610), fixed echo `#usage-focus-echo` `role=status` `aria-live=polite` `aria-atomic` (:2576–2580), left edge in every drawn state (:2729–2731, :2648–2649) `[Verified]` | `unknown` copy is not §2's: comparison says `Comparison unavailable.` / `Comparison needs 7 days of history — N so far.` (:2704–2716), never the word `unknown` (D5). Two empty variants exist (`…in this window.` :2660 and `…yet. The ledger begins with the first request.` :2658–2659); §2 names only the first |
| INV-11 | **Number / breakdown / token lines** (C5 sub-parts) | `.usage-number`/`.usage-primary`/`strong`/`span` (css:1558–1568); `.usage-breakdown`/`.usage-tokens` (css:1569–1577); built :2668–2697 | C5's "number" — honest denominator | Primary count is total requests, not successes, with `(definition unavailable)` suffix when the payload lacks a definition (:2670–2673); breakdown only printed when the day rows actually sum to the total, otherwise "Breakdown unknown: the day rows do not sum to the total." (:2676–2687); token line omits zeros and reports `tokens unknown` when `requests_with_token_usage === 0` (:2689–2697) `[Verified]` | The literal word `unknown` appears only in the breakdown-sums-mismatch and zero-token cases; there is no `unknown` variant of the primary number itself (absence of the payload is handled by the panel-level branch, not here) `[Verified]` |
| INV-12 | **Comparison line** (C5 sub-part) | `.usage-comparison` (css:1578); built :2702–2722; gate `historyDaysBetween` :2470 | `unknown` when comparison cannot be made | Four gated states: `Comparison unavailable.` (no ledger start), `< 1 day`, `< 7 days`, `No requests in the previous 14 days.`, else `±N% vs the previous 14 days` (:2703–2721) `[Verified]` | Never renders the word `unknown`; the 7-day policy gate is a product decision not stated in §2 (D5). No stale mark beyond the panel dim |
| INV-13 | **RecentRequests** (C6) | `buildRecentRequests` :2766–2881; `recentRows` :2737; `statusClass` :2759; `.req-table` (css:1144–1165), `.status`/`.st-ok/.st-bad/.st-warn/.st-unfinished` (css:1173–1182, 1627), `.req-foot` (css:1628), `.empty`/`.empty-sub` (css:744–751) | Table of ≤50 rows; empty `No requests recorded yet.`; NULL `final_status` → `unfinished`, never blank; Stale = rows dimmed, badge, absolute times kept; panel unreachable | Status cell renders the word `unfinished` for NULL (:2836) with `.st-unfinished`; `.route-changed` colours a served-by that differs from requested (:2820–2828); bounded-table footer when rows reach the server limit (:2873–2878); two **distinct** empty copies: "No requests since start" and, on a failed poll, "Requests are unavailable … not a zero" (:2780–2790) `[Verified]`; panel head via `freshHead(…, "recent")` (:2774) | Renders **at most 6 rows** (`limit = rows.length < 6 ? rows.length : 6`, :2806) against §2's ≤50 and §3's "10 rows visible" (D6). Empty copy is not §2's verbatim text (D7). No pagination or "show more". Failure category only for `status >= 400` (:2859–2863) |
| INV-14 | **UnreachablePanel** (C11) | `buildUnreachable` :630–648; `.unreachable` (css:416), `.unreachable-line` (css:423); wired by `applyUnreachable` :650–665 via `[data-freshness="unreachable"]` | Exact copy `The gateway is not responding. Nothing on this page is current.` + `Retry` | Per-panel body replacement that keeps the head and its `AsOf` (:658–663); one sentence + `Retry` that simply re-runs the ordinary poll (:640–644); suppressed before the first cycle so the first paint does not accuse the gateway (:654) `[Verified]` | Copy differs from §2 (`Can't reach the gateway. This panel is unknown, not zero.`, :632–633) (D3); it is per-panel, so the page-wide claim "Nothing on this page is current" is never made; `Retry` is omitted when the credential was rejected (:637) — a deliberate, reasoned deviation §2 does not record |
| INV-15 | **QuickStart** (C7) | `buildQuickStart` :2252–2307; `buildPrereqs` :2311–2326; `keyStoreCheck` :2328; `.qs-url` (css:1051), `.qs-snippet` (:1082), `.qs-aliases`/`.alias` (:1098–1109), `.qs-checks`/`.qs-check.pass/fail/unknown` (:1111–1140), `.qs-why` (:1141) | 14 aliases + three-state checklist; N/A empty; `unknown` third state **with reason**; `StaleBadge`; Unreachable = config facts + `unknown` for runtime | `aria-pressed` chips from `/admin/health` deployment names (:2286–2299); checklist rows carry `.qs-check pass|fail|unknown` with a `?` mark and a reason line (`keyStoreCheck` :2331–2337 returns `unknown` with why) — §2's "unknown with reason" satisfied `[Verified]` | **No freshness head at all** — `buildQuickStart` never calls `freshHead` (the 8 call sites are :1158, :1841, :1968, :1988, :2028, :2093, :2630, :2774), so C7's `StaleBadge` state is unbuilt and the panel carries no `data-freshness` (D8, D14). Aliases are capped at 10 (`names.slice(0, 10)`, :2287) against §2's 14 (D8). No C11 body; on total gateway failure the checks report `unknown`, which matches §2's Unreachable row in substance but with no panel mark |

### 3.2 Components rendered but not named in §2

These exist and ship; §2 gives them no row. Inventoried because the task asked for every component the console renders.

| ID | Component | Definition | What it does | Gap / note |
|---|---|---|---|---|
| INV-16 | **Rail navigation** | `renderRail` :388–493; `.rail` (css:179), `.rail-search` (:223), `.nav-item`/`.nav-item.is-active` (:268–298), `.nav-count` (:305), `.rail-foot` (:316), `.rail-stat` (:323), `.rail-actions` (:335) | Search field (:401), grouped view items with counts, foot stats via `railStat` (:452, :519), action row | Not in §2, so no required states; nav count is DASH when `state.failed.health` (:452–453). Exact search behaviour not fully read `[Unverified]` |
| INV-17 | **Lifecycle controls + confirm modal** | `lifecycleButton` :504–517 rendered at :479–480; `confirmLifecycle` :3035; `postLifecycle` :3077; `.btn.quiet` (css:1394), `.modal-back` (css:1401), `.modal` (:1410) | Restart / Shut down buttons that POST to gateway lifecycle endpoints after a confirmation modal | **Conflicts with the read-only slice claim** — see D1. Caps-disabled buttons render their reason as `.rail-note` (:484–489) |
| INV-18 | **Verdict bar** | `buildVerdict` :704–759; `.verdict` (css:450), `.verdict-line` (:486), `.verdict-part` (:498), `.verdict-sep` (:499), `.verdict.tone-warn/.tone-bad` (:469–484) | Sentence-bar composed of `·`-separated parts with ok/warn/bad tone; cold start says "no route measured yet" (:730); unknown failure count says "failure count unknown" (:742) | Closest thing to C1 but not C1: no as-of **by explicit design** (:709–711), three parts rather than §3's single-sentence shapes (D11) |
| INV-19 | **Stat tiles** | `buildStats` :783–808, `statTile` :810–823, `kpiResonate` :831; `.stat-grid` (css:508), `.stat` (:514), `.stat-value.is-unknown` (:544), `.stat-flash` (:549), `.stat-note` (:554) | Six KPI tiles; DASH value gets `is-unknown`; in-memory metrics carry the literal caption "since process start" (:788), satisfying §3's source rule | No freshness mark of its own: `metrics unavailable` is a note, not a state; `metrics` is deliberately non-retained (§8 comment :66–71) |
| INV-20 | **Live / updated chip** | `buildTopbar` :695–699; `.live` (css:424), `.live .dot` (:435), `.live.is-stale` (:442) | "Live · 15s poll" vs "Poll failing", plus "Updated HH:MM:SS" | Not in §2. Staleness is conveyed by dot colour/animation only (:442); the text says "Poll failing", which is a different claim from `Stale` `[Inference]` |
| INV-21 | **Reconnect banner** | `buildReconnectBanner` :3143; `.banner` (css:1424), `.banner.is-bad` (:1437) | Banner shown during lifecycle reconnect polling | Not in §2; lifecycle-adjacent, so its future is tied to D1 |
| INV-22 | **Deployment cards** | `buildDeployCards` :2888, `buildDeployCard` :2907; `.grid` (css:1315), `.card` (:1316), `.card-metric` (:1335), `.pip` (:1347), `.card.down` (:1356) | Per-route cards with state pip, metric, delta; empty branch at :2890 | Not in §2. **No `freshHead` call** → no as-of, no stale mark, not selectable by `applyUnreachable` (D14) `[Verified]` |
| INV-23 | **Route data table + state badge** | `routeTable` :1857–1908; `numCell` :1910–1922; `.table-wrap` (css:644), `table.data` (:710–737), `.badge` (:713–733), `td.num.unknown` (:1912) | 8-column table (Routing/Latency/Tokens views) with `stateOf().label` badge and `is-unknown` numeric cells | Not in §2. Unknown is expressed by class + DASH (`numCell`), and a `held` word is `held in cooldown` in the strip but `held` in the badge (`stateWord` vs `stateOf().label`) — two vocabularies in one console `[Verified: :905–910 vs :278]` |
| INV-24 | **Errors panel** | `buildErrorsPanel` :2021–2085; `table.data`, `.badge.err` (css:733); empty branch :2033–2035 | Classified failure counts per category; head via `freshHead(…, "errors")` (:2028) | Not in §2 |
| INV-25 | **Tokens panel + usage bar** | `buildTokensPanel` :2086–2147, `usageBar` :2148; `.ubar`/`.ub-seg`/`.ub-prompt`/`.ub-completion` (css:697–709) | Prompt/completion split bar per model; sub-line says "cumulative since process start" (:2091), satisfying §3's source rule; head via `freshHead(…, "usage")` (:2093) | Not in §2 |
| INV-26 | **Pipeline strip** | `buildPipelineStrip` :2945, `spawnPipelineDashes` :2987; `.pl-strip` (css:1360), `.pl-node` (:1369), `.pl-link` (:1378), `.pl-dash` (:1387) | Decorative request-path strip appended after the overview panels (:778–780) | Not in §2; carries no data state `[Verified: no freshness call]` |
| INV-27 | **Toast** | `toast` :380; `.toast` (css:765); `#toast` (index.html:18, `role=status`, `aria-live=polite`) | Transient messages (credential cleared, key stored, rejected credential) | Not in §2 |
| INV-28 | **Stage foot** | `buildFoot` :3156; `.stage-foot` (css:1446–1455) | Footer summary line(s) | Not in §2; content not read in detail `[Unverified]` |

## 4. Named in §2, not built

Whole components:

1. **C1 `StatusLine`** — no implementation. §2 requires a sentence with an `AsOf` and four exact copy shapes (§3 Region 1: `14 configured. {N} requests in the last {W}.`, zero-requests variants, needs-attention variant, `Last known — …`). The `.verdict` bar (INV-18) is not it: it is a `·`-separated three-part bar with no as-of, and its comment states that omission is deliberate (:709–711). Nothing renders the string `configured`.
2. **C13 `ThemeToggle`** — no implementation. `grep -ci theme web/dashboard/dashboard.js` → `0`. CSS has `@media (prefers-color-scheme: light)` blocks only (css:124, 686); `index.html` sets `color-scheme` (:6) and nothing else. No control, no `data-theme` attribute, no persistence key.

States missing inside otherwise-built components:

3. **C5 `unknown` comparison** — §2 requires the word `unknown`; the code speaks `Comparison unavailable.` (D5).
4. **C7 `Stale`** — no freshness head, therefore no `StaleBadge` and no dimming (D8).
5. **C8 `Stale` copy** — `Last updated 14:32:07` not implemented (D4).
6. **C12 `Stale`** — no `—` state (D9).
7. **C4 per-metric `Stale` mark** — only panel-level dimming (INV-08).

Also: **`.topology-empty` is CSS-only dead code** (css:625–641). No JS reference exists `[Verified: grep "topology-empty" dashboard.js` → no hits]`. An empty state was styled and never wired — evidence that a topology empty state was removed or never landed (D12).

## 5. Where the spec and the implementation disagree

Ordered by consequence, most consequential first. Each item states spec position, code position, and evidence.

**D1 — Lifecycle actions contradict the read-only slice.** §11/D-08 and the topbar's own copy say the slice is read-only: `buildTopbar` renders `view.sub + " · read-only"` (:689) and its comment claims the old copy "advertised lifecycle actions the surface must not carry" (:687–689). But `renderRail` unconditionally appends `lifecycleButton("restart")` and `lifecycleButton("shutdown")` (:479–480), and those POST through `postLifecycle` (:3077) after a confirmation modal (:3035). Only the *disabled state* is caps-gated (:507–515). If read-only is a hard requirement, these two controls are the only write path on the page and they are still rendered. `[Verified]`

**D2 — A 422 on the daily window is rendered as gateway-unreachable.** The code states the intent plainly: "A 422 on it is a client-side window error, and must not flip the whole console to 'poll failing'" (:3197–3198), and the panel has a purpose-built message for it (`The usage window this page requested is not valid.`, :2645). But `load()` records `state.failed.daily = !item.ok` for *any* failure (:3211), so `freshnessAt(null, true)` returns `unreachable` (:984–987) on a first-cycle 422; `applyUnreachable` then keeps only the panel head and replaces the body with the gateway-unreachable box (:655–663), discarding the 422 copy. The console-level error is correctly not set; the panel-level state still is. `[Verified` mechanism; `Inference]` that the 422 body is the thing users lose, since I did not render it.**

**D3 — C11 copy and scope.** §2 specifies `The gateway is not responding. Nothing on this page is current.` plus `Retry`. Code renders `Can't reach the gateway. This panel is unknown, not zero.` (:632–633), per panel, keeping each panel's own `AsOf`. It also suppresses `Retry` when the credential was rejected (:637) — defensible, but not in §2. `[Verified]`

**D4 — C8 stale copy.** §2: `Last updated 14:32:07`. Code: `As of HH:MM:SS` plus a separate STALE badge (:993–1009). `[Verified]`

**D5 — C5 comparison "unknown".** §2 requires the word `unknown` when the comparison cannot be made. Code emits `Comparison unavailable.`, `Comparison needs 7 days of history — N so far.`, or `No requests in the previous 14 days.` (:2703–2721), and adds a 7-day policy gate §2 does not mention. `[Verified]`

**D6 — C6 row count.** §2 C6: table of ≤50 rows. §3: 10 rows visible. Code: `limit = rows.length < 6 ? rows.length : 6` (:2806), so six. `[Verified]`

**D7 — C6 empty copy.** §2: `No requests recorded yet.` Code: `No requests since start` (:2787), plus an error-specific variant (:2783–2785). The error variant is arguably better than §2; the primary copy still differs. `[Verified]`

**D8 — C7 QuickStart.** §2 wants 14 aliases and a `StaleBadge` state. Code caps aliases at 10 (:2287) and has no freshness head, so no StaleBadge and no `data-freshness` (D14). `[Verified]`

**D9 — C12 AlertBadge has no Stale state.** §2 C12 Stale: `—`. Code builds the badge from `mapCounts(mergedRoutes())` over `readDisplay("health")` (:673–676), which returns the *retained* payload on a failed cycle (:3225), so during a stale cycle the topbar shows a hard number like `2 need attention` while the topology panel is marked STALE. No stale qualification on the badge itself. `[Verified` data path; `Inference]` the rendered combination.**

**D10 — C13 ThemeToggle absent.** See §4. `[Verified]`

**D11 — C1 StatusLine absent, and the verdict deliberately rejects its as-of.** See §4 and INV-18. The verdict's comment (:709–711) argues the as-of omission is intentional because it carries no mark; §2 C1 pairs the sentence with `AsOf`. That is a design disagreement, not an oversight — someone should decide which document wins. `[Verified]`

**D12 — Dead topology empty state.** `.topology-empty` (css:625–641) has no renderer. `[Verified]`

**D13 — "Always 14 configured".** §2 C2 Empty is "Not applicable — always 14 configured" and §3 forbids bare "14 routes". Code renders 0..N from `/admin/health` and says "No deployments reporting. The hub is shown alone." (:1146–1148) and `N routes` in the hub (:1284). The implementation is more honest than the spec's assumption; the spec's copy shapes (`14 configured`) are what C1 lacks. `[Verified]`

**D14 — Two data panels carry no freshness head.** `freshHead` is called from 8 sites (:1158, :1841, :1968, :1988, :2028, :2093, :2630, :2774). `buildQuickStart` (:2252) and `buildDeployCards` (:2888) are not among them, yet both render data derived from `readDisplay()` payloads (health/latency). Consequence: neither can show a STALE badge, neither dims, and `applyUnreachable` — which selects on `[data-freshness="unreachable"]` (:655) — cannot replace either. On a total gateway failure they keep rendering retained values with no mark. §1/§6's "every panel that shows a reading is dated" does not hold for these two. `[Verified` call sites; `Inference]` the on-screen consequence.**

## 6. Uncertainty, stated plainly

- **No rendering, no gateway.** Every "supports" claim is a claim about code paths, not observed pixels. `[Inference]` tags mark deductions about what a user sees.
- **The CSS is in flight.** `dashboard.css` was modified by another seat at ≈03:08Z and is uncommitted. All CSS citations reflect that working copy at ≈03:45Z; line numbers and possibly selector names can move before this document is read.
- **Coverage.** I read every render entry point (`build*`/`render*`), every `freshHead` call site, and every class token, but not all 3,315 lines of `dashboard.js`. Helper internals (`snippetNode`, `copyButton`, `buildFoot` content, `renderRail`'s item loop) were not read line by line; the rows that depend on them say so.
- **Runtime states.** Which states actually occur depends on the gateway (`field`, `final_status`, ledger history). Not verified.
- **`hidden` attribute accessibility.** Whether `[hidden]` on `.stale-badge` is announced correctly across screen readers is `[Unverified]`.
- **`.mark` legend parity.** `stateMark` has four shapes; whether each is described to assistive tech beyond the node's `aria-label` is `[Unverified]`.
- **Two-vocabulary `held`.** `stateWord` says `held in cooldown`, `stateOf().label` says `held` (:905–910 vs :278). Which one §2 intends is not stated; I recorded both rather than picking one.

## 7. What this means for the scorecard

§2 as written is **not** satisfiable by this implementation as it stands: 2 of 13 components do not exist (C1, C13) and 8 more fall short on at least one named state or copy string. The scorecard's PARTIAL verdict is supported, and "incomplete inventory" can now be replaced with this document. §2 cannot move to DONE while C1 and C13 are unbuilt; the copy-level disagreements (D3–D7) are cheaper to settle than the two missing components and should not be bundled with them.
