# TBR-18: Tier D — observed behaviour (§7 deep pass)

- **Status:** **Accepted (2026-12-10, owner).** The owner accepted this spec
  and D-18-A to D-18-E on 2026-12-10; the four slices may be built in order.
  Tier D is the section 7 record in
  `artifacts/omniroute-reverse-engineering-2026-12-04.md`: what the twelve
  OmniRoute pages actually render, observed in the owner's tab — as opposed to
  Tier A, which was written from route names.
- **It replaces nothing.** §7.3's six changes were consumed by Tier A (§8,
  signed off 2026-12-08). This spec covers only what the deep pass found that
  is *not yet in SabiRoute*.
- **Every item ends in a record, not just code.** Each slice states what is
  built, what is deliberately not built, and which of the §7.2 prohibitions it
  rests on — the same discipline §9/§10 applied to Tier B.

## What the deep pass observed, and the disposition of each

Every one of the twelve §7.1 pages and every one of the six §7.3 implications
carries a disposition here: **built**, **slice**, **declined by record**, or
**forbidden**. Nothing is left implicit — an agent picking this spec up should
never have to guess whether a page was considered.

### The twelve pages (§7.1)

| §7.1 page | Rendered contents | Disposition |
|---|---|---|
| `dashboard/combos` | Empty-state copy; cascade view sibling | **Built.** `GET /admin/combos`, console Routes view. §9.2 |
| `dashboard/logs/console` | Level filter (`All/Info/Warn/Error`), windows `Last 1h/24h/168h`, search, `Load More` / `Pause` / `Auto-scroll` | **Built (backend).** `/admin/requests` already accepts `level=info\|warn\|error` (`warn` means warn-and-above), `since=` over the same preset table, `q=` and `limit=` (`api/admin.py:585`). **Slice 4** is the console half: the load-more paging and pause/auto-scroll semantics, not the filter itself |
| `dashboard/resilience/cooldowns` | "Tune how long they last" | **Split.** The **bulk lift is forbidden** (§7.2, below). Per-deployment cooldown duration is **config**, validated at startup — changing it from the console would be a config write. No slice; recorded here so nobody builds it |
| `dashboard/translator` | Scenario matrix | **Built.** A5: `POST /admin/translate`, `GET /admin/translate/scenarios`, console Protocol view; `compatibility_percent` in the payload |
| `dashboard/chaos` | Run panel | **Built as A7.** `POST /admin/chaos`, console Compare view (§7.3.6 below) |
| `dashboard/costs/pricing` | Pricing table with Total/Average rows, health, **context window**, **discounted price**, limits; `Edit` affordance | **Slice 2 (read-only).** `GET /admin/pricing` and radar carry price, health and limits. **Not built and not sliced:** context-window and discounted-price columns — SabiRoute's price model is input/output per million, and adding a discount figure with no cost basis would be a fabricated number. The `Edit` affordance is forbidden by §7.2 |
| `dashboard/health` | Per-model `UP/DOWN`, success, latency, errors | **Built.** `GET /admin/health`, console Overview/Routing. Unobserved renders `null`, never `true` or `UP` |
| `dashboard/models` | 10 filters; bulk `Assign to API keys…`; `Test selected/all` | **Split.** The catalogue filters are **built** as `GET /admin/tool-catalog` (capability, provider, price-known, health). **Declined, no slice:** Type/Subtype/Visibility filters and Test-result (no such fields exist in SabiRoute's registry — inventing them would guess), bulk assign-to-keys and test-selected/all (writes from the console; §7.2). If the registry ever gains those fields, this becomes a slice of its own |
| `dashboard/providers` | Per-provider detail: channels, concurrency, price, limits | **Slice 2.** Composed from radar+pricing; not a new endpoint |
| `dashboard/webhooks` | Totals `TOTAL/ACTIVE/INACTIVE/ERRORED`; events `completion errors, model fallbacks, usage limits`; verifies `X-Webhook-Signature` as HMAC-SHA256 | **Built.** FS-002 (`monitoring/webhooks.py`); console Webhooks view renders the totals and event names. The signature check stays a property of the receiver config, not a console control |
| `dashboard/settings/routing` | Combo Defaults (retries, timeout, provider overrides) and Model Aliases; CLI Fingerprint Matching; System-block Transform | **Split.** Aliases **built** (FS-001 M0, §9.2). Combo defaults **declined by record** (§8.1 — LiteLLM owns retries/timeouts). CLI Fingerprint Matching **declined** (client-identification with no auth value; invites spoofing). System-block Transform **forbidden** (§7.2) |
| `dashboard/settings/feature-flags` | Grouped Security/Network/Policies/Runtime/CLI/Health, **Requires Restart** | **Slice 3.** Read-only register; no config field, no row |

### The six implications (§7.3)

| # | §7.3 implication | Disposition |
|---|---|---|
| 1 | A1's cascade view must derive from router state (§4.5's planned path), not a second static config snapshot | **Built.** `GET /admin/combos` derives cascades from the router's own eligibility (`api/admin.py` `combo_cascades`) |
| 2 | A2's logs need `level`/`since`/`q`/`limit`, not just `recent` | **Built** on `/admin/requests`. The console half (paging, pause/auto-scroll) is **Slice 4** |
| 3 | A3's pricing edit surface is built on the existing price model; unknown price renders `—`, never `0` | **Split.** Rendering rule **built** and restated in Slice 2. The edit surface is **forbidden** (§7.2) — pricing changes in validated config |
| 4 | A4 must not sum concurrency gates; each is a row with its own limit and count | **Built** (radar per-gate rows) and restated as an acceptance test in Slice 2 |
| 5 | A5 gains a measurable `compatibility %` criterion — the FS-001 conformance harness | **Built.** `compatibility_percent` over the fixed scenario set in `protocols/translator.py`; the same scenarios the conformance harness runs |
| 6 | A7 result shape is per-branch `{deployment, status, latency_ms, tokens, cost, output}`, parallel, metered individually | **Built.** A7 (`benchmarks/chaos.py`, console Compare) |

### Mechanisms not to copy (§7.2) — restated, not relaxed

Key reveal after issue · pricing/config write from the console · client
fingerprint matching · system-block transform pipeline · opaque LKGP cache
(any cache we add is keyed, bounded and inspectable — TBR-12/TBR-16 comply) ·
bulk cooldown lift · the 12-mode compression menu (rejected in §4). Each is
named in Non-goals below so this spec cannot be read as authorising any of
them.

## Slices

### Slice 1 — usage windows on `/admin/usage`

1. Accept `?window=1h|24h|7d|30d|all` on `GET /admin/usage`, resolving through
   the same preset table `/admin/requests?since=` uses
   (`api/admin.py:535` — `1h`, `24h`, `7d`; `30d` to be added). `all` is
   today's behaviour and the default, so an existing caller sees no change.
2. The window is a **filter over the ledger**, never a second aggregate: the
   response states the window it applied, in the `definitions` block the
   endpoint already returns, so the console can caption honestly.
3. An unknown window is a `422`, not a silent all-time read — the same rule
   the `since=` resolver applies.
4. No `Account Split`. SabiRoute has one account per key and per project;
   splitting "the account" is a second dimension `GET /admin/usage/daily`
   already covers by date. Inventing one would be a fabrication.

### Slice 2 — Provider view (composition, read-only)

5. A console **Provider** view composed entirely from `GET /admin/radar` and
   `GET /admin/pricing`: provider, per-deployment price (`null` — never `0` —
   when unpriced), observed health (`null`, never `true`, when unobserved),
   per-gate concurrency rows with their own denominators (**never summed**,
   D-17-E).
6. No new endpoint, no new table, no cache. If a field cannot be composed from
   those two payloads, the view omits it and says why, rather than the spec
   growing a third read.
7. No pricing edit. §7.2's prohibition stands: the console reads; pricing is
   changed in validated config. An **edit surface that writes config from the
   console is out of scope** and would need its own decision, not this one.

### Slice 3 — restart-scoped flag register (read-only)

8. `GET /admin/feature-flags` (admin key) returning every config switch
   SabiRoute already has, each with: name, group (`Security / Network /
   Policies / Runtime / CLI / Health` — reusing OmniRoute's grouping is fine;
   the *names* are ours), current value, and `requires_restart: true`.
9. **Read-only.** §7.2 forbids config writes from the console, and a flag
   register that cannot change anything is the honest version of the observed
   surface: it says what is on, in what group, and that changing it needs a
   restart. A switchable register is a different design and a different spec.
10. The register is derived from the loaded config at call time. Nothing is
    persisted, nothing is invented: a switch with no config field does not
    appear.

### Slice 4 — console logs controls and empty states that say why

11. The logs view grows the console half of §7.3.2: `Load More` paging over
    `/admin/requests?limit=`, and `Pause` / `Auto-scroll` semantics for the
    poll. The backend needs nothing — `level`, `since=`, `q=` and `limit=` are
    already there. Pausing stops the *requests view's* refresh only; the poll
    that feeds every other view keeps running, and the view says so.
12. Audit every console view's empty state against the §7.1 logs/combos
    observation: the empty panel must name the reason (no ledger rows / not
    yet polled / endpoint failed / feature off) rather than a generic
    "nothing here". Where the reason is not knowable from the payload, the
    view says so rather than guessing.
13. Where a fix is a console-only string, it is console-only. Where the reason
    is missing from the payload, the slice records the gap instead of widening
    an endpoint under a documentation task.

## Deviations recorded, not hidden

1. **`/admin/usage` returns an envelope, so `?window=all` is value-identical
   rather than byte-identical.** The acceptance test above was written before
   the endpoint was read closely: `/admin/usage` returned a bare
   `{model: tokens}` map and had no `definitions` block to state a window in.
   Stating the window is the point of the slice, so the response is now
   `{window, totals, definitions}`. `?window=all` returns exactly the numbers
   it always did, under `totals`; the console is the only consumer and was
   updated with it. The alternative — two response shapes depending on a query
   parameter — would have been worse than the break.
2. **The Provider view needed one field radar did not carry.** The acceptance
   test requires concurrency gates as separate rows, and radar had no gate
   data. `GET /admin/radar` now returns a `concurrency` list, one entry per
   bounded executor, with no total key of any kind. The view is still composed
   from radar alone; no second endpoint was added.
3. **`Load More` needed a cursor the endpoint did not have.** "Pages older
   entries without refetching the newest page" cannot be done with `limit`
   alone. `GET /admin/requests` gained `before`, an *exclusive* upper bound
   (`until` is inclusive, and a page that repeated its own boundary would
   duplicate a row on every click).
4. **The console's restart-label guard was narrowed, not deleted.** It
   asserted the string `"Restart"` appeared nowhere in the bundle, which the
   flag register's own caption ("Requires Restart") now trips. It now asserts
   what it was always about: no restart button label, no restart route, no
   restart helper. A control still fails it.

## Non-goals

No account split, no pricing write, no switchable flags, no aliases page, no
key reveal, no quotas page, no version badges, no bulk cooldown lift, no
system-block transform, no LKGP cache, no new storage, no console write beyond
the two already accepted (TBR-14 key lifecycle, TBR-17 playground). §7.2's six
prohibitions are restated here so this spec cannot be read as relaxing them.

## Owner decisions

- **D-18-A:** Tier D is built as these four slices, each off the observed
  behaviour, rather than as a fifth "tier" of new surfaces. **Recommended: yes.**
- **D-18-B:** no `Account Split`. Windows filter the ledger; there is no second
  account dimension to invent. **Recommended: yes.**
- **D-18-C:** the Provider view is read-only; pricing stays config-only. An
  edit surface needs its own decision. **Recommended: yes.**
- **D-18-D:** the flag register is read-only and restart-scoped. It reports
  switches; it does not flip them. **Recommended: yes.**
- **D-18-E:** anything in §7.2 stays forbidden, including the key-reveal
  affordance observed on `dashboard/api-manager/endpoints`. **Recommended: yes.**

## Acceptance tests

- `GET /admin/usage?window=1h` returns only ledger rows inside the hour, states
  the window in `definitions`, and `?window=all` is byte-identical to today.
- An unknown window is `422`; a windowed read writes nothing and starts no
  provider call.
- The Provider view renders one row per provider from radar+pricing payloads
  alone; an unpriced deployment renders `—`, an unobserved one renders
  `unknown`; two concurrency gates are two rows, never one summed number.
- `GET /admin/feature-flags` requires the admin key, returns only switches that
  exist in the loaded config, each with `requires_restart: true`, and persists
  nothing.
- The logs view pages older entries on `Load More` without refetching the
  newest page, and `Pause` leaves every other view's snapshot untouched.
- Every console empty state names its reason or says the reason is unknown;
  no view fabricates a cause.
- No mutating call is added to the console bundle (both `POST` helpers stay
  pinned to their single callers).
- Full suite, `ruff` and `mypy` clean.

## Approval

- [x] Accept spec `docs/planning/TBR-18_tier_d_observed_behaviour.md`.
- [x] D-18-A … D-18-E as above.

Owner: CHEF P Date: 2026-12-10 Conditions: none.
