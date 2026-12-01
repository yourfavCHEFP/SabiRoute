# STAGE 2 — INDEPENDENT ASSESSMENT (dev.design / product-designer lens)

**Seat:** dev.design (factory / dev / design)
**Queue item:** `qitem-s2-design-v2-20261130`
**Date:** 2026-11-30
**Scope:** Assessment only. No implementation authorised at any stage of this document.
**Branch at time of writing:** `feat/sabiroute-routing-foundation` @ `33d1e5a`, 148 uncommitted paths — untouched. `[V]`
**Lens:** UX, interaction, design-system coherence. No judgement on effort or backend feasibility; other seats carry that.

**Independence statement.** Written blind. I did not read any other seat's Stage 2 row, any
`STAGE-2-ASSESSMENT-*` file, or coordinate with orch-lead or any other seat. A file
`STAGE-2-ASSESSMENT-ADVISOR-2026-11-30.md` appeared in `artifacts/dashboard-expansion/` during this
session at 22:50; I observed its filename in a directory listing only and did not open it.
Disagreement is intentional and is Stage 3's input.

## Evidence tags

| Tag | Meaning in this document |
|---|---|
| `[V]` | Verified against a repo file at the stated line, this session |
| `[W]` | Written authority: owner decision, accepted spec, ADR, Stage 1 doc, prior design review |
| `[I]` | Inference from verified facts. Reasoned, not observed |
| `[U]` | Unknown or unverified. Stated as a gap, never as a finding |

## 0. Evidence boundary — what I checked, what I did not

Verified this session, with paths:

- `config/config.yaml` — 14 `model_name` aliases at lines 22, 46, 72, 98, 110, 122, 134, 160, 185, 197, 209, 225, 237 (the fourteenth is `pollinations`); **no `enabled` key anywhere in the file** (a `grep` for `enabled` returned zero matches); `litellm_settings:` 267; `general_settings:` 284; `routing_scoring:` 293 with `policy_version: deterministic-v1`, `reliability_weight: 0.7`, `latency_weight: 0.3`, `minimum_samples: 5`, `max_signal_age_seconds: 3600`. Each alias carries a `capabilities:` block of 13 keys whose values are `true` or `unknown` — no `false` appears anywhere in the file. `[V]`
- `src/sabiroute/api/admin.py` — endpoint inventory: `GET /health` 80, `/metrics` 85, `/latency` 90, `/errors` 95, `/usage` 100; then api-key create/rotate/reconcile/revoke/rate-limit/budget 105–391. **No `/admin/requests/recent`.** No endpoint mutates routing enablement. `[V]`
- `src/sabiroute/routing/health.py` — `DeploymentHealth` 14 holds `healthy`, `consecutive_failures`, `total_successes`/`total_failures`, `last_success`, `last_failure`, `cooldown_until`, `scoring_events`; `HealthRegistry` declares `failure_threshold: 3`, `cooldown_seconds: 30`; `snapshot()` ~110 returns exactly eight fields including `available`. Health is **passive** — `mark_success`/`mark_failure` only, no active probe. `[V]`
- `src/sabiroute/security/store.py` — `sabiroute_request_usage` table ~66: `request_id`, `key_id`, `project_id`, `created_at` (timezone-aware), `requested_alias`, `final_deployment`, `final_status`, token columns, `failure_category`, `estimated_cost_usd`/`actual_cost_usd`, `routing_decisions` JSON, `pre_routing_features` JSON, `usage_source`; index `ix_sabiroute_request_usage_key_time` on `(key_id, created_at)` at line 88. `[V]`
- `src/sabiroute/monitoring/usage.py` — `UsageRecord` 6 has four fields (`model`, `prompt_tokens`, `completion_tokens`, `total_tokens`); **no timestamp field exists in the file at all** (grep for `timestamp` and `created_at` both empty); `UsageTracker.records` is an in-memory list; `totals()` returns `{model: token_total}`. `/admin/usage` serves exactly that. `[V]`
- `artifacts/console-v4.1-design-review-20261128.md` — read in full (357 lines). Line 30 (232px sidebar), 35 (pill + 2px rail), 42 (`data-theme` + `prefers-color-scheme`), 51 (banner not scrim), 86 (failure hue on zero), 88 (no prompt content), 102 (activity-over-time deferred), 160–357 (Fixes 1–8). `[W]`
- `artifacts/dashboard-expansion/STAGE-1-INVESTIGATION-2026-11-30.md` §4 — read verbatim, including §4.3. `[W]`

**Not verified, and I make no claim about it:** whether a gateway is running; whether `/admin/health`
reports 14 deployments at runtime; whether the ledger has any rows or how far back; the rendered
appearance of anything; whether `dev.build` would find a daily-aggregate query cheap. `[U]`

**One thing I learned that changes a prior written position.** The v4.1 review deferred
activity-over-time because "the gateway keeps no time series" `[W review:102]`. That is now false for
any future window: `sabiroute_request_usage` has a timezone-aware `created_at` per request
`[V store.py:70]`. The data exists. It has a **hard left edge** — the moment the ledger started
recording — and that edge is the single most important design fact about every chart in this
programme.

---

## 1. Q1 — The four topology modes (Models / On / Auto / Off)

This is the highest-risk item and my answer is the most direct one in this document.

### 1.1 Verdict

**Not safe to ship in any form, and not rescuable by copy. Do not build it in v1.**

Stage 1 §4.3 proposed that these are view-state selectors and that "Off must mean *hidden from the
view*" `[W]`. I agree with the finding and reject the remedy. The reason is not the legend, it is the
vocabulary.

### 1.2 Why: three of the four words already mean something in this product

| Word | What it already means here | Source |
|---|---|---|
| **Models** | The 14 aliases in `model_list` — which the map is already drawing | `[V config.yaml:22..237]` |
| **On** | Enablement/availability — which the map already encodes per node via `available` | `[V health.py:110]` |
| **Auto** | Nothing selectable. Routing is already automatic and deterministic; there is no manual alternative to toggle | `[V config.yaml:293, policy_version: deterministic-v1]` |
| **Off** | Disablement. In every gateway console, "Off" beside a route means the route is out | `[W]` — the exact position Stage 1 §4.3 is trying to avoid |

A control cannot be disambiguated from its own option labels by a caption underneath. Users read the
four words; the caption is what they read *after* they have already formed the belief. **The
vocabulary is the contract.** That is the whole finding.

Specific impossibilities, each independent of the others:

- **"Auto" is unusable.** It implies a manual mode exists. It does not: `routing_scoring` is
  `deterministic-v1` with a reliability/latency weighting and `minimum_samples: 5` `[V]`. A user who
  selects "Auto" and expects a change will conclude the product is broken, because the only
  available state was already Auto.
- **"Models" is a tautology.** The topology draws models. A mode called Models on a map of models
  changes no pixel. There is a real and separate idea underneath — `model_name` (the public alias,
  line 22) versus `litellm_params.model` (the provider route, line 24) are genuinely two
  vocabularies `[V]` — but the review already established they are 1:1 today: "13 providers, 1:1
  alias to deployment" `[W review:15]`. So even that idea changes nothing visible in v1. Cut it.
- **"On" and "Off" as a pair on a per-route surface are a destructive claim with no backing.** There
  is no per-alias `enabled` field in the config `[V]` and no endpoint that mutates routing
  enablement `[V admin.py:80–391]`. Health is passive cooldown only `[V health.py]`, so a route
  leaves service only after `failure_threshold: 3` failures and returns after `cooldown_seconds: 30`
  `[V]`. A front-end "Off" chip would therefore be a switch wired to nothing, or wired to something
  invented in the browser. Either way the console asserts a capability the gateway does not have.

### 1.3 Why "hidden from the view" is not enough either

Even granting the pure view-filter reading, **there is nothing for it to do.** With 14 nodes:

- "All" and "On" are the same picture.
- "Off" hides nodes — and hiding a route from a 14-node map destroys the ring the user is learning to
  read, in order to remove the one node they most need to see. `[I]`
- The map already differentiates serving from non-serving per node through `available` and
  `cooldown_until` `[V health.py:110]`. A filter duplicates an encoding that already exists and gives
  the user a second way to be wrong.

Four options, none of which changes an outcome the map does not already show, on the control with
the most dangerous possible misreading. That is not a shipping decision to tidy — it is a feature to
delete.

### 1.4 If the owner insists on a view control — the safe minimum

Replace the four modes with one count-bearing filter. A label that carries a live number cannot be
misread as a switch.

```
Map filter                                    (fieldset legend)
  (•) All routes (14)
  ( ) Serving now (9)
  ( ) Needs attention (2)

  This filters what the map draws. It does not start, stop,
  or reroute traffic.
```

- Counts come from `/admin/health` `[V admin.py:80]`, which `snapshot()` already populates per
  deployment `[V health.py:110]`. No new endpoint.
- "Needs attention" = the same set the sidebar alert badge counts (`healthy: false` or in cooldown)
  `[W review:41]`. One definition, two places.
- Caption is a permanent, visible line in the fieldset — **not** a tooltip and not a hidden hint.
  Tooltips are retired on this console for integrity reasons `[W review Fix 1]`.
- Persist the selection in `localStorage` as a per-viewer convenience, wrapped in try/catch
  `[W review:31 sets the precedent for sidebar collapse]`.
- **The filter must never gate polling.** Hidden nodes stay in the poll, or a route can fail while
  the badge and the map disagree. Filtering is a draw-time decision only. `[I]`
- No option may be named after a state the system also controls. So: no On, no Off, no Auto, no
  Models.

And, because the absence must be deliberate rather than forgotten: **there must be a real place where
routing is changed, and Home is not it.** If the owner wants route enablement as a product capability
later, it needs its own surface and its own ADR — not a fourth option on a map filter. Minimum shape
of that future surface, so Stage 3 has a target:

1. A separate administration route, not an overlay on the map.
2. Diff preview before apply ("this will change where new requests go").
3. Typed-alias confirmation, not a checkbox.
4. Readback of the applied state after write.
5. An audit record. Note: per-request `routing_decisions` JSON exists `[V store.py]`, but there is no
   admin-action audit table — so this does not exist yet.
6. Gated by the same three-way pattern as lifecycle controls `[W v4.1 §5: env flag, admin key, CIDR
   allowlist]`.

Any of that is out of scope for this programme. The point of writing it down is so that "we did not
build the mode control" does not later become "we forgot the mode control."

---

## 2. Q2 — Home composition and hierarchy (fresh build)

Owner-settled: Home is a fresh build on this branch; console-v3 is inspiration only and is not
merged or ported wholesale `[W owner decision B2, not to be re-litigated]`.

### 2.1 The ordering rule I would impose

Every panel on Home must answer exactly one of three questions, and must answer it at 2am without a
mouse:

1. **What is broken?**
2. **What actually happened?**
3. **What did it cost?**

A panel that answers none of these is not Home material. That rule alone removes three of the seven
panels v4.1 specifies for Home.

### 2.2 What I would cut from v4.1's Home

**The greeting hero.** v4.1 Home opens with a slogan ("Every request has a path.") plus a stat triad
`[W v4.1 spec]`. That is the most valuable rectangle on the page spent on a sentence the user has read
a hundred times. A returning operator learns nothing from it, and it pushes the instrument below the
fold on a laptop. Cut it. The map is the identity of this console; the map goes first. `[I]`

**Quick Start at 60% width.** A quick start answers a first-run question, once. Giving it the dominant
slot above the fold on every subsequent visit is the clearest case of first-run furniture outliving
its purpose in this spec. `[I]` It belongs as a dismissible first-run card, or on a Setup section —
note Stage 1 §4.1 already adopts "Setup page as Home section" `[W]`, which is the contradiction: Setup
is both a page and Home's largest panel.

**The deployment card grid.** The map already draws the same 14 entities from the same `/admin/health`
payload `[V admin.py:80, health.py:110]`. Two renderings of one dataset on one page is two things to
keep in sync and two mental models of the same object. My call: **map on Home; the card grid becomes
the Routes page**, where there is width for columns (alias, provider route, availability, consecutive
failures, cooldown remaining, last success) that a card grid cannot show.

### 2.3 Home, as I would compose it

| # | Panel | Answers | Weight |
|---|---|---|---|
| 1 | **Status line** — one plain sentence + a freshness timestamp | What is broken | Small text, top, full width |
| 2 | **Topology** — ring (or spine) + the fixed detail strip below it | What is broken | Hero. The page. |
| 3 | **Recent requests** — absolute times, not relative ages | What actually happened | Full width, directly under the map |
| 4 | **Today** — requests / tokens / failures, with the window named | What did it cost | One compact row |

That is four panels, one screen, one question each, and the two panels that matter most — the map and
the request list — are adjacent because they are one interaction, not two features: the map says *what
state*, the list says *what happened*, and the only useful move is from one to the other.

Hierarchy inside panel 1 is load-bearing. It must be **a sentence, not a triad of numbers.** "14 routes
configured. 0 serving traffic in the last 15 minutes." is a claim a user can act on. Three large
numerals labelled Requests / Latency / Errors is dashboard garnish: it makes the user do the reading,
and it cannot say "nothing has happened", which is the single most important thing this console must be
able to say. `[I]`

Absolute times over relative ages is already a written decision for the request table — the review
prefers `toLocaleTimeString` plus the `Stale` label "because a relative age is unreadable at 2am"
`[W review:84]`. I extend it to the status line.

### 2.4 What the fresh build carries over from v4.1

**Carried:** the topology component and its state language; the fixed detail strip under the map; the
freshness/`Stale` contract; the reconnect banner pattern (banner, not scrim, so the last good reading
survives and is labelled old) `[W review:51]`. The four-panel counts in §2.3 are mine; the panels
themselves are not.

**Not carried:** the greeting hero, the 60/40 Quick Start–Recent Requests split, the card grid on Home,
and every item in §8 below.

---

## 3. Q3 — Heatmap vs activity roadmap

Both are in Stage 1's matrix: "Activity heatmap — Adapt" §4.1 and "Requests-over-time chart — Adapt →
Activity Roadmap" §4.2 `[W]`. I am asked to argue for one. My answer is that **the framing is the
problem, and picking either word is a mistake.**

### 3.1 Against the heatmap, specifically

A "heatmap" carries a visual contract: a calendar grid in which intensity is encoded by colour alone,
read without labels, with values available only on hover. Each clause of that contract fails here.

- **Colour is the only channel.** That is the exact failure class the v4.1 review already ruled on for
  node states: "stop relying on hue anywhere… colour as a redundant second channel, never the first"
  `[W review Fix 2]`. A five-step intensity ramp in 12px cells cannot be given a shape fallback. It is
  structurally inaccessible, not incidentally so.
- **Its best case is a blank rectangle.** A GitHub-style wall is designed to look busy. On a
  self-hosted gateway with 14 routes and sparse traffic, most cells are zero — so the component's
  entire visual payload is empty, and the design spends its best surface on the absence of data. The
  review already named this failure for the reference console: "All of its polish was spent on a system
  with no data" `[W review, closing section]`.
- **Values become hover-only.** A heatmap cannot show a number without a tooltip, and native `<title>`
  tooltips are retired here as the cheapest-looking interaction available on an expensive component
  `[W review Fix 6.6]`.
- **The word promises the wrong thing.** "Heat" reads as load/throttling in a gateway. The first
  question a user will ask of a heatmap here is "am I near a limit", and there are no limits in the
  payload to answer it.

### 3.2 Against "activity roadmap"

"Roadmap" means planned future work. Naming a historical chart a roadmap invites a user to read it as
intent. If it means "activity over time", the honest name is activity over time. A word that has to be
explained in a caption has already cost more than the caption can recover. `[I]`

### 3.3 What I argue for: a labelled daily column strip

One component, one window, one explicit left edge.

**Hierarchy, in reading order:**

1. **The number.** Today: requests, tokens, failures. Largest type on the panel. This is what a user
   actually wants and it needs no chart at all.
2. **The comparison, in words.** "+18% vs the previous 14 days" — or, when it cannot be computed, "No
   comparison yet." A comparison that is silently absent is worse than one labelled absent.
3. **The strip.** Daily columns, secondary weight, non-interactive for pointer users, keyboard
   focusable per day with each day's value in its accessible name and rendered as text in a fixed label
   line — not a floating tooltip `[I, same pattern as the map's detail strip per W review Fix 1]`.
   Columns, not cells: a bar has a length channel *as well as* a colour channel, so it survives
   greyscale by construction.
4. **The window caption, always.** `"Last 14 days · since 2026-11-24 (first day the ledger recorded)"`.
   This is not decoration. It is the difference between a chart and a lie, because the ledger's left
   edge is a fact about the deployment, not about the data's shape.

**The gate:** do not render the strip at all until there are ≥ 7 days of ledger history. Before that,
show the number and the sentence "Trend needs 7 days of history — 3 so far." A three-point line is not
a trend and drawing one makes the console confident about nothing. `[I]`

**On the endpoint question:** Stage 1 §4.1 says the heatmap needs "a new **aggregate** endpoint + a
`created_at`-leading index" `[W]`, and the existing index is `(key_id, created_at)` `[V store.py:88]` —
which is not created_at-leading. Feasibility is not my call, but there is a design consequence I will
state: **a chart that takes seconds to paint is worse than the number it replaces.** If the aggregate
cannot answer in one round trip at interactive latency, ship the number and the sentence only and defer
the strip. Do not ship a skeleton loader in its place.

---

## 4. Q4 — Sidebar shell (active pill + 2px left rail)

### 4.1 Confirm the decision, and harden it

Confirmed. The review already specifies it — filled pill from the reference, plus a 2px left rail "so
the active state survives greyscale and colour-blindness" `[W review:35]` — and Stage 1 §4.2 adopts it
`[W]`. Two cues where one is shape/position and one is fill is the right shape of answer. Five
hardenings:

1. **Make the rail primary, the pill secondary.** Position is the cue that cannot be lost to a
   re-theme, a contrast override, or a projector. The pill is the flourish.
2. **`aria-current="page"` on the active link.** Both visual cues are invisible to assistive tech; this
   attribute is what a screen reader actually consumes, and it is free. On the anchor, not a class on
   the `<li>`. `[I]`
3. **Reserve the 2px always.** Transparent when inactive. If the rail is added only on the active item,
   the entire label column shifts 2px on every navigation — a small, constant, cheap-feeling twitch
   users will not name and will feel. `[I]`
4. **Contrast against the pill fill, not the sidebar.** The common break is a pill filled with the
   accent and a label left at the accent's own luminance. With an acid-lime accent `[W brief accent
   discipline]`, lime-on-white fails outright: a lime pill needs near-black text, or the rail carries
   the lime and the pill stays neutral.
5. **Focus and active must be simultaneously visible.** Focus ring outside the pill (offset), active
   rail inside it. A keyboard user tabbing the nav needs to see where they are *and* which page they are
   on, which are different questions.

Plus the mechanical requirements: the whole row is the link; minimum 44px height (§6); and in the
collapsed state (232px → icon rail) every item keeps an accessible name via visually-hidden text or
`aria-label`, never `title`.

### 4.2 What a fresh build carries over from the shell

**Carried:** 232px fixed sidebar `[W review:30]`; grouped sections with collapsible headers and static
count badges `[W review:32]`; tiny tracked-caps sub-group headers `[W review:33]`; nav item as icon +
label + one-line description `[W review:34]`; the pill+rail active state; brand block — with the version
shown only if `/admin/health` reports a build, otherwise **no version string at all** `[W review:37: "Do
not invent a version string"]`; bottom-anchored process actions `[W review:38]`; topbar breadcrumb
`[W review:39]`; alert badge counting routes that are down or cooling from `/admin/health`
`[W review:41]`; sign-out `[W review:43]`.

**Not carried into v1:** the command palette (`⌘K`) — the review calls it "a nice-to-have, not a need…
second wave at most" `[W review:40]`, and with five or six sections I would cut it from the second wave
too; the sidebar nav search field — it filters a list the user can already see whole, and the review
already warns it "must not imply it searches requests" `[W review:36]`, which is a risk taken for no
benefit; the locale switcher — permanently `[W review:44]`.

**One addition not in the review:** the alert badge must be a **number plus a word**, not a bare coloured
pill. A red pill with "2" in it is a colour-only status, which is the exact defect §6 forbids elsewhere.
`[I]`

---

## 5. Q5 — Light/dark toggle: tokens, persistence, `prefers-color-scheme`, chart colour

### 5.1 The architecture is already decided; specify its precedence

The review already requires the toggle to "write the same `data-theme` the `prefers-color-scheme` block
already respects" `[W review:42]`. That is the correct architecture. What is missing is the precedence
rule, and without it implementers will produce three competing definitions of every dark token.

**Three-state preference, not two.** `system | light | dark`, defaulting to `system`. A two-state toggle
is the standard mistake: the first click permanently severs the OS setting and offers no route back. Light
and dark buttons with no "system" option means the honest default is unreachable after one interaction.

**Exactly two places define each dark token:**

```css
:root                              { --bg: …; --text: …; }      /* light */
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"])  { --bg: …; --text: …; }      /* system-dark */
}
:root[data-theme="dark"]           { --bg: …; --text: …; }      /* explicit-dark */
```

The `:not([data-theme="light"])` guard is what makes an explicit light preference survive a dark OS.
Explicit always wins. `[I]`

### 5.2 The rule that decides whether this works: no colour literals outside `:root`

Every fill, stroke, opacity and gradient stop must be `var(--token)`. If a single literal survives in
component CSS it is a hole no media query can reach — and the v4.1 mock has at least two: the `down`
node's `#0d0d0f` fill and the `#A98BF5` hub halo `[W review Fix 2, Fix 6.5]`. Under a light theme both
are wrong and neither is fixable by the toggle.

**Opacity is the trap, and it is the map's whole visual language.** Spokes sit at 22% and 14%, node fills
at 7%, the hairline at 20% `[W review Fix 7]`. Alpha composites against whatever is beneath, so **every
one of those is theme-dependent**: a 7% amber wash that reads as `held` on a dark panel reads as nothing
on a light one. These must be **composite tokens** — `--state-held-fill`, `--state-held-stroke` —
defined per theme, never `rgba(amber, .07)` inline. If this is not done, the state language silently
changes meaning when the user flips the toggle, which is the worst possible outcome for the one component
that has to be honest. `[I]`

### 5.3 Persistence

- `localStorage`, key `sabiroute.theme`, value `system|light|dark`, every read and write in try/catch —
  private windows throw, and the page must render correctly when it does.
- **A tiny inline script in `<head>` applies `data-theme` before first paint.** This is not an
  optimisation. Without it the page flashes the wrong theme on every load — the most visible theming
  defect there is, and the reason this cannot live in `app.js`.
- Per-viewer convenience only; never persisted server-side `[W — the review sets this precedent for
  sidebar collapse at line 31]`.
- **Live OS change** via `matchMedia('(prefers-color-scheme: dark)')` `change`, which takes effect
  **only** while the preference is `system`. If the user chose light and the OS flips to dark, nothing
  moves. `[I]`

### 5.4 The chart-colour failure mode

Four specific ways this breaks, in order of likelihood:

1. **One sequential ramp authored for one theme.** A five-step green picked against a dark panel collapses
   to indistinct pale greens on white. Ramps are per-theme, and the contrast to validate is
   **step-to-adjacent-step**, not step-to-background — adjacent steps are what the user must discriminate.
   `[I]`
2. **Colour as the only channel.** Every data mark needs a non-colour channel — column length, a value
   label, a signed delta. In greyscale a heatmap is a rectangle; a column strip still reads. This is the
   reason §3 chose columns.
3. **Hues borrowed across meanings.** If red means `down` on the map, red may not also mean "high volume"
   on the chart. One hue, one meaning, per page. The reference console's "red `0 up 0 down` — failure hue
   on a zero value" is the canonical violation `[W review:86]`.
4. **The accent on light.** Acid lime has near-zero contrast on white. If the accent is used for data
   marks it carries a dark outline in light theme, or it is confined to lines and rails where it sits on a
   panel rather than on the page. Never lime text, never lime fill on light. `[I]`

**And the rule above all of them:** theme preference may never be the only thing that makes two states
distinguishable. If state depends on which theme is active, one of the two themes is wrong.

---

## 6. Q6 — Accessibility baseline, scoped to a self-hosted admin console

Deliberately not full WCAG 2.2 AA for every criterion. The operator is one person on their own machine,
and a conformance programme is disproportionate. What follows is the floor I would defend, stated so it
can be tested rather than aspired to.

1. **Keyboard.** Everything reachable in a sensible order with a visible `:focus-visible` style —
   currently absent from the mock entirely `[W review Fix 8]`. The map is the hard case: `role="img"` on
   the SVG flattens the whole tabbable subtree, so `role="group"` + per-node `role="button"` + the fixed
   detail strip is the minimum `[W review Fix 1]`.
2. **Names, not titles.** No `<title>`-only tooltips, no icon-only controls without accessible names. Map
   nodes carry state and value in the name: `openai, up, 620 milliseconds` `[W review Fix 1]`.
3. **Live regions, narrowly.** The map polls. State changes must be announced — `aria-live="polite"` on
   **a diff summary line**, not on the map. Announcing every number on every poll is unusable;
   announcing "openai recovered, gemini is cooling" is the alarm. `[I]`
4. **Contrast in both themes.** 4.5:1 body text; 3:1 large text and UI component boundaries. State
   additionally must not rely on contrast alone — the shape channel from Fix 2 is what makes this
   achievable.
5. **Motion and transparency preferences.** `prefers-reduced-motion`, `prefers-reduced-transparency`,
   `prefers-contrast: more` — all three, on the map and the charts, handling **live changes**, not only
   the state at load `[W review Fix 7]`.
6. **Reflow at 200% zoom.** No horizontal scroll on content. A 1180px ellipse fails this; the vertical
   spine below 900px is the answer, and it must be the same component with the same state language, not a
   second widget `[W review Fix 4]`.
7. **Target size.** 44px for interactive targets. The drawn node may stay 34px; the hit area grows via
   padding or a pseudo-element, not by enlarging the drawing. `[I]`
8. **Forms.** Real `<label>` elements; inline errors tied by `aria-describedby`; an error summary on the
   api-key and budget forms. The destructive ones (revoke, clear budget) need confirmation copy that
   names the object, not "Are you sure?" `[I]`
9. **No colour-only status anywhere** — including the sidebar alert badge (§4.2) and the chart (§5.4).
10. **Structure.** A skip link, one `<h1>` per page, headings in order.
11. **Honesty features are accessibility features.** The `Stale` label must appear in the accessible name
    of the panel it covers. A screen-reader user receiving stale numbers presented as live is the exact
    harm this console exists to prevent — and it is worse for them, because the visual user at least sees
    the dimming. `[I]`

**Explicitly out of scope:** content-on-hover criteria, dragging criteria, and a formal audit. Say so in
the spec, so the floor above reads as a decision rather than an oversight.

---

## 7. Q7 — Where Stage 1 §4 is wrong

I am changing seven rows and adding four that are missing. Nothing here disputes Stage 1's technical
findings, which I re-verified; the disagreement is about what the findings mean for the interface.

| # | Stage 1 position | My ruling | Why |
|---|---|---|---|
| 1 | §4.3: the four modes are view-state selectors; "Off must mean hidden from the view" `[W]` | **Replace.** The modes are not shippable; the vocabulary cannot be rescued by a definition. Propose the count-bearing map filter in §1.4, or nothing. | The option words already carry three other meanings in this product `[V]`. A caption cannot outrank a label. |
| 2 | §4.1: "Activity heatmap — **Adapt**" `[W]` | **Reject as a heatmap.** Adopt as the labelled daily column strip in §3.3. | A heatmap's contract is colour-only, hover-valued, calendar-shaped. It is inaccessible by construction and its best visual case is an empty rectangle. |
| 3 | §4.1: "Daily usage statistics — **Adopt**" `[W]` | **Adopt, with two caveats.** Must be served from the ledger, not from `/admin/usage`; and the panel must name its window and its left edge. | `/admin/usage` returns `usage.totals()` — a `{model: tokens}` dict from an in-memory list with no timestamps `[V admin.py:100, usage.py:6–17]`. It cannot answer a daily question at all. "Daily" and "adopted" in one row will be read as "already supported". |
| 4 | §4.2: "Interactive topology — **Reject as 'copied'**" `[W]` | **Rename to "Native build — highest value, highest craft risk."** | The reasoning is right; the decision word is dangerous. A matrix row reading "Reject" invites a reader to de-scope the centrepiece of the product. It is not copied — and it is also not free. |
| 5 | §4.2: "Exit icon — **Adapt** → lifecycle controls" `[W]` | **Correct, but understates the risk.** Add: lifecycle stops the gateway; the three gates are necessary but not sufficient — the confirmation copy is the safety feature and needs its own spec. | The most destructive action in the product, reached from the sidebar, with no undoing it. Gating decides *who may*; copy decides *whether they meant to*. |
| 6 | §4.2: "Light/dark toggle — **Adopt** `[I]`" `[W]` | **Upgrade the tag; add the missing requirement.** The `data-theme` + `prefers-color-scheme` architecture already exists as a [W]-grade constraint, and the row omits the pre-paint inline script. | "No backend" is true and insufficient: the visible defect is the load flash, which the row's own reason does not reach. `[W review:42]` |
| 7 | §4.3: semantics "will be drafted in Stage 3 with dev.design leading" `[W]` | **Partially declined.** I will not draft semantics for a control I am arguing should not exist. My Stage 3 input is §1: delete it, or ship the count-bearing filter. | Drafting the semantics of a feature is endorsing its premise. If the owner overrules and wants the filter, §1.4 is already a complete specification. |

**Four rows missing from the matrix entirely.** Their absence is the substantive gap, because each is
load-bearing for something the matrix does adopt:

- **The detail strip.** The fixed text strip under the map carrying the selected or focused route's name,
  state and metrics. Without it the map is not usable by keyboard `[W review Fix 1, Fix 5]` — and §4.2
  adopts the topology while its adopted form is unspecified. Highest-value missing line in the matrix.
- **The freshness/`Stale` contract.** Every panel must carry an "as of" time and a `Stale` state. It is
  not a component, it is a rule about every component, and §4.1 adopts Home panels without it.
- **Home's unreachable state.** What the page looks like when the gateway does not answer. Adopting
  "banner, not scrim" `[W review:51]` is a decision about Home, not about a banner, and it needs to be in
  the matrix to survive.
- **The Route detail page.** If the card grid leaves Home per §2.2, it has to land somewhere, and that
  somewhere is where per-route columns and cooldown/remaining detail live.

---

## 8. What NOT to build

Stated as a list so the omission is on the record rather than an oversight in Stage 3.

**Never, on principle.**
- Prompt or conversation content view — contradicts the no-prompt-logging position and acceptance A13
  `[W review:88]`. This does not become acceptable later.
- Gamification, leaderboards, profile, human scoring `[W review:118]`.
- A fabricated credit/balance/providers display `[W Stage 1 §4.1 rejects it; I concur]`.

**Not in v1 — no data source, or a control with nothing to control.**
- The four topology modes in any form (§1).
- Calendar heatmap (§3).
- Free-running packet dots or any ambient perpetual animation — the single largest "cheap in motion" risk
  in the component `[W review Fix 3]`.
- Native `<title>` tooltips and glass tooltips, on the map or anywhere `[W review Fix 1, 6.6]`.
- A sparkline or chart faked from a single poll `[W review:102 — "Do not fake a sparkline from a single
  poll"]`.
- Command palette `⌘K`; sidebar nav search; locale switcher `[W review:40, 36, 44]`.
- Provider quota, cache hit rate, webhooks, log export — no source of truth, and "do not ship a zero"
  `[W review:101, 103, 106, 107]`.
- A second rendering of the same 14 routes on Home alongside the map (§2.2).

**Not until the specific prerequisite lands.**
- The daily column strip before 7 days of ledger history exist (§3.3).
- Lifecycle controls before their confirmation surface is specified, not just their endpoints (Q7 row 5).
- Any route-enablement administration surface before an ADR exists for mutating `config/config.yaml`
  (§1.4).

---

## 9. What would change my mind

Naming the falsifiers, not only the conclusions.

- **On the four modes.** If a served endpoint exists, or is specified, that returns a per-alias
  enablement the gateway acts on, the count-bearing filter becomes a legitimate control and the argument
  narrows to naming only. I searched `admin.py` and `config.yaml` and found none `[V]`, and health is
  passive `[V]`, so today the answer stands.
- **On the map filter.** If the owner's product intent is public-facing and the map will be seen once by
  strangers who cannot learn the ring, a filter that reduces it to "what matters now" earns its place.
  That is a different product from an operator console, and the argument changes with it.
- **On the daily strip.** If a running gateway's ledger already holds more than 7 days, the trend gate is
  a formality rather than a phase. I made no request to a running gateway `[U]`.
- **On the heatmap.** If the audience turns out to be month-over-month and volume is dense, a calendar
  grid stops being an empty rectangle — but it remains colour-only and hover-valued, so I would still
  require the shape channel. I do not expect this to change.
- **On the command palette.** If the sidebar grows past roughly eight sections, ⌘K stops being
  decoration. At five or six it is.

**Boundary of these claims.** Everything above is an assessment of a specification and a repository, not
of a running system. I did not start, probe, or configure the gateway; rendered the mock at no width; and
read no other seat's work. I wrote or changed no file other than this one, made no commit, and left the
148 uncommitted paths and the branch exactly as found.
