# TBR-18: Tier D — observed behaviour (§7 deep pass)

- **Status:** **Proposed.** Nothing here may be built until the owner ticks
  the boxes below. Tier D is the section 7 record in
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

| §7.1 page | Observed | Disposition |
|---|---|---|
| `/dashboard/analytics/utilization` | `Global View` vs `Account Split`; windows `1h / 24h / 7d / 30d` | **Slice 1.** The presets already exist on `/admin/requests?since=`; `/admin/usage` is all-time. Add the same vocabulary to the usage view. No `Account Split` — see D-18-B |
| `/dashboard/providers` | Provider detail: per-channel concurrency, price, limits | **Slice 2.** `GET /admin/radar` already carries price and health; per-gate rows exist. This is the Provider view, composed from radar, not a new endpoint |
| `/dashboard/providers/all-providers` | The pricing table, with an edit surface | **Slice 2, read-only.** `GET /admin/pricing` exists. The edit surface does not, and §7.2 forbids a console write on pricing — D-18-C |
| `combinations` | Cascade view: hop → model → provider, source, latency band | **Already built** (§9.2). Evidence, not work |
| `dashboard/settings/feature-flags` | Grouped `Security / Network / Policies / Runtime / CLI / Health`, each flagged **Requires Restart** | **Slice 3.** SabiRoute has no flag register. The value is the *restart-scoped* honesty, not the toggles — D-18-D |
| `dashboard/logs` | Empty states that say why | **Slice 4.** The console already says why in most views; audit the ones that don't |
| `dashboard/api-manager/routing` | Alias defaults: retries + timeout + provider overrides | **Declined by record.** §8.1 already declined per-hop timeout/retries (LiteLLM owns them); provider override remains a per-hop field decision, not a Tier D build |
| `dashboard/api-manager/endpoints` | Key reveal affordance | **Forbidden, §7.2.** No key is ever revealed after issue |
| `dashboard/api-manager/api` | Copy buttons, quota walls, version badges | **Declined by record.** No consumer need in SabiRoute today |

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

### Slice 4 — empty states that say why

11. Audit every console view's empty state against the §7.1 logs observation:
    the empty panel must name the reason (no ledger rows / not yet polled /
    endpoint failed / feature off) rather than a generic "nothing here". Where
    the reason is not knowable from the payload, the view says so rather than
    guessing.
12. Where a fix is a console-only string, it is console-only. Where the reason
    is missing from the payload, the slice records the gap instead of widening
    an endpoint under a documentation task.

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
- Every console empty state names its reason or says the reason is unknown;
  no view fabricates a cause.
- No mutating call is added to the console bundle (both `POST` helpers stay
  pinned to their single callers).
- Full suite, `ruff` and `mypy` clean.

## Approval

- [ ] Accept spec `docs/planning/TBR-18_tier_d_observed_behaviour.md`.
- [ ] D-18-A … D-18-E as above.

Owner: ____________________ Date: __________
