# Stage 2 — Independent Assessment (BUILD lens)

**Row:** `qitem-s2-build-20261130` · **Seat:** `dev-build@factory` (`dev.build`) · **Lens:** implementer
**Stage:** 2 of 5 — independent assessment · **Date:** 2026-11-30
**Subject:** `/Users/airm2/My ML Hub/SabiRoute` @ `feat/sabiroute-routing-foundation` (`33d1e5a`)

---

## 0. Scope, independence, and what this document is not

**This is an assessment, not a design.** I own feasibility, correctness, risk, ordering and buildability.
I do not design the interface and I do not decide product scope. Where I name a shape (an endpoint, a
column set) it is the minimum needed to say whether the thing can be built and how it would behave —
not a proposal competing with the interface seat.

**Independence.** I read: `STAGE-1-INVESTIGATION-2026-11-30.md`, `artifacts/console-v4.1-spec.md`,
`docs/planning/README.md`, and the repository source. I did **not** read `CODEX-READINESS-2026-11-30.md`
or `CODEX-REPAIR-2026-11-30.md`, did not list the queue to find other Stage 2 rows, did not read any
other `STAGE-2-*` file (including `STAGE-2-ASSESSMENT-ADVISOR-2026-11-30.md`, which appeared in the
directory during this session — I noted its existence and did not open it), and did not communicate with
any other seat. Where I disagree with Stage 1 I say so plainly; reconciling that is Stage 3's job.

**Mutation.** None. The branch and HEAD were re-verified before writing (§1). The working tree held
**148** uncommitted paths. This file is the single authorised write and is the 149th path. No file in
the assessed repository was modified, no branch was switched, no migration was run, no query was issued
against any database.

**Evidence tags.** `[V]` verified by me in the repo with `path:line` · `[W]` verified by web fetch ·
`[I]` inference · `[U]` unverified. This follows the row's contract. The repo's own contract in
`docs/planning/README.md:48` uses `[Verified]/[Inference]/[Unverified]`; the two are mapped, but I use
the row's tags because the row binds this deliverable. **No `[W]` appears in this document — I fetched
nothing from the web.** Anything I could not verify is `[U]` and is named as such.

---

## 1. What I verified myself, and what I inherited

I re-verified every claim this assessment leans on. I did not verify anything by trusting Stage 1.

| # | Claim | Evidence | Tag |
|---|---|---|---|
| V1 | Branch is `feat/sabiroute-routing-foundation` at `33d1e5a`; working tree has 148 uncommitted paths | `git branch --show-current`, `git log -1`, `git status --porcelain \| wc -l` | `[V]` |
| V2 | There is **no dashboard** on this branch. `web/` contains exactly `app.js`, `index.html`, `styles.css`. The only directory named `dashboard*` is `artifacts/dashboard-expansion` | `ls -R web`, `find -maxdepth 3 -type d -name 'dashboard*'` | `[V]` |
| V3 | `UsageRecord` has no timestamp field at all | `src/sabiroute/monitoring/usage.py:6-11` | `[V]` |
| V4 | `/admin/usage` returns `_state(request).usage.totals()` — in-memory, keyed by model, cumulative since process start | `src/sabiroute/api/admin.py:100-102`, `monitoring/usage.py:33-39` | `[V]` |
| V5 | `sabiroute_request_usage.created_at` is `DateTime(timezone=True), nullable=False` | `src/sabiroute/security/store.py:71` | `[V]` |
| V6 | `prompt_tokens`, `completion_tokens`, `total_tokens` are all **`nullable=True`** | `store.py:75-77` | `[V]` |
| V7 | `final_status` is `Integer, nullable=True` | `store.py:74` | `[V]` |
| V8 | Index `ix_sabiroute_request_usage_key_time` is `(key_id, created_at)` — key_id **leading** | `store.py:88` | `[V]` |
| V9 | Migrations are a tuple of `(revision, description)` recorded into `sabiroute_schema_versions`; DDL lives in separate Python functions using `ALTER TABLE … ADD COLUMN IF NOT EXISTS`; both paths run inside `engine.begin()` under `_acquire_migration_lock` | `store.py:137-143`, `181-217`, `224-262`, `393` | `[V]` |
| V10 | The ledger row is **created before the request is attempted**, with `created_at=now()` and `final_status=None` | `src/sabiroute/api/completions.py:364-372`, `store.py:1458-1460` | `[V]` |
| V11 | `final_status` is set to `response.status_code` at finalize — it is an HTTP status, not a success enum | `completions.py:676-680`, `store.py:1504-1519` | `[V]` |
| V12 | Token totals are `None` per component when no attempt reported that component — including for successful requests | `completions.py:253-264`, `670-672` | `[V]` |
| V13 | The per-key usage endpoint filters and orders by `key_id` only, `created_at DESC, request_id DESC` — no date range | `store.py:1524-1545` | `[V]` |
| V14 | 14 aliases `sabiroute-*` in config; **no `enabled`/`disabled` key exists anywhere in the file** (0 occurrences) | `config/config.yaml`, `grep -c 'enabled\|disabled'` → 0 | `[V]` |
| V15 | Capability declarations are mixed: 10 aliases use the `*unverified_capabilities` anchor (all twelve capabilities `unknown`); 3 aliases declare `chat: true` with a dated `2026-10-08` runtime-verification comment, and one of those also declares `streaming: true` | `config/config.yaml:27`, `53-65`, `79-91`, `166-177`; `grep -n capabilities` | `[V]` |
| V16 | The only machine-readable verification artifact is `reports/provider_verification.json`, generated `2026-10-10T10:46:30Z`, covering **1** alias (`sabiroute-together`), status `FAIL` (`AUTHENTICATION_ERROR`). Summary: `passed: 0, failed: 1` | `reports/provider_verification.json` | `[V]` |
| V17 | The admin router exposes `/health`, `/metrics`, `/latency`, `/errors`, `/usage`, and `/api-keys/...`. **There is no endpoint serving capability declarations or verification status** | `admin.py:80-104`, route enumeration | `[V]` |

**Inherited unverified from Stage 1** (I did not re-derive these and they are not load-bearing for any
answer below): the pre-existing tenancy decision-making outputs, the console-v3 file inventory, the
`.sabiroute-main` / `.sabiroute-console-v3` checkout contents, and the historical commit archaeology.

**Two corrections to Stage 1's framing** that matter for the build:

1. Stage 1's headline "0 of 14 verified" `[I]` is **too pessimistic as a statement about the config**.
   Three aliases carry dated, in-file runtime verification of `chat: true` (V15). What *is* accurate is
   that the only *machine-readable, dated report artifact* records zero passes and covers one alias
   (V16). These are different facts and the UI must not conflate them — see §5.
2. Stage 1 and `console-v4.1-spec.md §7` both assume Recent Requests needs a **new bounded in-memory
   deque** appended in `completions.py`. That is not true: a persisted per-request record already
   exists and is written for every admitted request (V10). Any successor feature should read
   `sabiroute_request_usage`, not add a second, lossier record next to it. This removes a file from
   the old scope and removes a whole class of restart-loss bugs.

---

## 2. Q1 — Minimum viable cross-key, date-ranged aggregate endpoint

### 2.1 What the minimum actually is

One read-only endpoint, no new table, no schema change, no write path:

```
GET /admin/usage/daily
    ?start=<ISO date>      required, inclusive
    &end=<ISO date>        required, exclusive,  start < end, window ≤ 366 days
    &tz=<IANA zone>        required, e.g. Europe/London
    &attribution=requested_alias | final_deployment   (default requested_alias)
```

One round trip, aggregated in the database, not in Python:

```sql
SELECT (created_at AT TIME ZONE :tz)::date AS day,
       count(*)                                                   AS attempts,
       count(*) FILTER (WHERE final_status BETWEEN 200 AND 299)    AS succeeded,
       count(*) FILTER (WHERE final_status IS NOT NULL
                          AND final_status NOT BETWEEN 200 AND 299) AS failed,
       count(*) FILTER (WHERE final_status IS NULL)                AS unfinished,
       sum(total_tokens)                                          AS tokens_total,
       count(*) FILTER (WHERE total_tokens IS NULL)               AS attempts_without_tokens,
       coalesce(sum(actual_cost_usd), 0)                          AS cost_actual,
       coalesce(sum(estimated_cost_usd), 0)                       AS cost_estimated
FROM sabiroute_request_usage
WHERE created_at >= :start_ts AND created_at < :end_ts
GROUP BY 1
ORDER BY 1;
```

`[I]` This is sufficient for Daily usage statistics, the Activity Roadmap, and the heatmap from a
single call — see §8. Nothing in it is speculative: every column referenced exists (V5–V7), and
`created_at` is tz-aware so `AT TIME ZONE` is well-defined.

**Deliberately excluded from the minimum**, and why:
- Per-alias breakdown — a second `GROUP BY` dimension doubles the row count and is only needed if the
  interface seat asks for a stacked chart. Add `attribution` as a group key later, not now.
- Latency percentiles — the ledger stores no duration column. This endpoint cannot serve them at all
  (§6, "what the code cannot do").
- Any write, rollup table, or cache — premature. See §2.4.

### 2.2 Query plan, honestly stated

With only `(key_id, created_at)` available, the planner **cannot use that index for this query**. The
predicate is on `created_at` alone, and `created_at` is the second column of the index. PostgreSQL has
no index skip-scan. Expect:

- **Today:** `Seq Scan on sabiroute_request_usage` → `GroupAggregate` (or `HashAggregate`) over the
  window. Full heap read of every row in range.
- With a hypothetical `(created_at)` index: `Index Scan` over the window → heap fetch → aggregate.
  It reads the **same heap pages** for the rows in range. The saving is only rows *outside* the window.

That last point is the whole argument, and it is the part usually missed.

### 2.3 Is the key-leading index a real problem? At what volume?

**Not today, and not at the volume this product can plausibly have yet.** Reasoning `[I]`, with the
assumptions stated:

- Row width: 19 columns including 3 JSON columns, 4 numerics and several varchars. Call it 250–600
  bytes per heap row.
- A `Seq Scan` of 100k rows ≈ 25–60 MB ≈ tens of milliseconds warm. Invisible.
- 1M rows ≈ 250–600 MB ≈ 100–400 ms. Noticeable on a polling Home page, still survivable.
- 10M rows ≈ 2.5–6 GB ≈ seconds. Unacceptable for an interactive page.

**Verdict: reject the index change for now.** Two independent reasons:

1. **It does not buy what it looks like it buys.** For a *windowed, all-rows-in-window* aggregation —
   which is exactly what a daily chart or a year heatmap is — the cost is dominated by heap rows in
   the window either way. An index reduces cost only for narrow windows ("today", "last 7 days") or
   when the table retains history far beyond the window.
2. **The table's true size is unmeasured.** I did not query the database (see §9). Justifying a
   migration from a guess would be exactly the pattern the repo's own evidence rule forbids
   (`docs/planning/README.md:48`).

**What would make it warranted** — all three, not any one:
- `EXPLAIN (ANALYZE, BUFFERS)` on production-shaped data shows the `Seq Scan` dominating page latency; **and**
- the median query window excludes a large fraction of the table (i.e. history is being retained far
  beyond what Home displays); **and**
- the measured table exceeds roughly 10⁶ rows.

The existing per-key endpoint is **not** affected: its predicate is `key_id = ?` (V13), which the
current key-leading index serves perfectly. Grouping by the wrong dimension is a cross-key problem, not
an index-shape problem.

### 2.4 The cheaper lever, if slow

In order of preference, before any index:
1. Bound the window hard and **reject** requests wider than 366 days (`422`).
2. Serve the chart from the endpoint with an explicit `stale_ok` cache header and let the page hold the
   last good payload rather than re-querying on every poll.
3. Only then consider a rollup table, and only if (2) is insufficient.

---

## 3. Q2 — Correctness: the definitions that would silently mislead

This is the strongest part of my assessment, because the schema and the write path have properties
that a naive implementation will get wrong in ways nobody notices for weeks.

### 3.1 NULL `prompt_tokens` / `completion_tokens` are normal, and can occur on success

The columns are nullable (V6), and the write path produces NULLs deliberately: `_sum_actual_tokens`
returns `None` for a component when no attempt reported it (`completions.py:253-264`), and the
telemetry value falls back to that partial sum when settlement is unknown (`completions.py:670-672`).
**A `200` response whose provider returned no `usage` object persists `total_tokens = NULL`.** `[V]`

Consequences:
- `sum(total_tokens)` **silently skips** those rows. A day with 40% missing usage reports a token count
  that is simply wrong, with no signal in the number.
- Therefore `attempts_without_tokens` is not an optional nicety — it is the only thing that makes the
  token figure honest. If the UI cannot show coverage, it must not show a token total.
- Never `coalesce(total_tokens, 0)` inside `SUM` — that converts "unknown" into a fabricated zero and
  destroys the distinction the schema went to the trouble of preserving.

### 3.2 NULL `final_status` means "never finalized", not "outcome unknown"

The row is inserted **before** the attempt (V10) and `final_status` is only ever written at finalize
(V11, and `store.py:1504-1519` requires `final_status IS NULL` to allow the update). So a NULL row is
an **admitted request that never reached a finalize write** — process kill, crash, cancellation,
shutdown mid-flight. `[V]`

Therefore:
- Three buckets, defined by construction: `succeeded` (2xx), `failed` (non-2xx), `unfinished` (NULL).
- `unfinished` must be **visible**, not folded into either neighbour. Folding NULL into success
  overstates health; folding it into failure invents errors. Both are silent lies.
- `attempts = succeeded + failed + unfinished` must hold exactly, and should be asserted in a test.
  If it does not hold, the definition has drifted.

### 3.3 `created_at` is **admission time**, not completion time

This is the single definition most likely to be wrong in the shipped UI, and it is invisible unless
stated. `created_at` is stamped when the admission row is written (V10). A request admitted at 23:58 that
streams for two minutes and writes tokens at 00:00 belongs to **yesterday** in every aggregate this
endpoint can produce. `[V]`

That is defensible — "requests started on day D" is a coherent metric — but it is not "usage on day D",
and it must be labelled as what it is. No column in the table records completion time, so a
completion-based series **cannot be built at all** without a schema change.

### 3.4 Timezone: whose day?

`created_at` is `timestamptz` (V5), so the storage frame is unambiguous; the *bucketing* frame is the
question. Three candidates:

- **UTC** — stable, but an operator at UTC+1 gets a "today" that ends at 01:00 local, and a "yesterday"
  that contains two hours of their today. Misleading in the specific way that erodes trust.
- **Server-local** — depends on the process's `TZ`; silently changes if the host is reconfigured.
- **Viewer-local** — correct for a local-first gateway whose operator sits in front of it.

`[I]` Recommendation: **the viewer supplies an explicit IANA zone or offset, and the server aggregates
in it.** The client computes its own local midnight boundaries and sends `start`/`end`; the server uses
`tz` only to name days. This costs nothing in index terms (boundaries are computed in Python, not
per-row), handles DST correctly because PostgreSQL's `AT TIME ZONE` does, and removes the whole class of
"my day boundary is off by two hours" bugs.

Chrome requirement: if both a UTC-labelled and a local-labelled figure ever appear, they must not share
a caption.

### 3.5 Does "requests" mean attempts or successful completions?

Both readings exist and the code supports both, which is precisely the danger. Define it explicitly:

- **`attempts`** = every row = every request the gateway admitted. This is the honest denominator.
- **`succeeded`** = 2xx rows.

**The misleading shape** is plotting only `succeeded` and captioning it "Requests". It under-reports
failure load, makes an unhealthy gateway look busy-but-fine, and is the exact error a "status-honest"
brief exists to prevent. A page may show either — but the label must say which, and a failed/spike day
must be visible as failure, not as absence.

### 3.6 Attribution: `requested_alias` vs `final_deployment`

The table stores both (V5–V7 region). Grouping by `final_deployment` attributes the whole request to the
deployment that finally answered, **discarding failed fallback attempts** that never carried the
request to completion. Grouping by `requested_alias` records intent and is stable across retries. `[I]`

Neither is wrong; they answer different questions ("what did users ask for" vs "what served it"). An
aggregate that silently picks one and captions it "requests" is wrong. The endpoint exposes the choice;
the label must follow it.

### 3.7 Named misleading definitions — do not ship any of these

1. `count(*)` captioned "successful requests" without a status filter.
2. `succeeded` captioned "requests".
3. `sum(total_tokens)` with no coverage count (§3.1).
4. `coalesce(total_tokens, 0)` (§3.1).
5. NULL `final_status` counted as success **or** as failure (§3.2).
6. A UTC-day series captioned as local, or any day boundary whose frame is unstated (§3.4).
7. `coalesce(actual_cost_usd, estimated_cost_usd)` summed and captioned "cost" — that silently mixes
   measured cost with a pre-flight estimate. It is usable only if captioned "estimated cost" with a
   count of how many rows fell back.

---

## 4. Q3 — Migration safety, if an index change is ever warranted

### 4.1 This repository's migration shape

`[V]` (`store.py:137-143`, `181-217`, `224-262`, `393`):

- Revisions are declared as `(revision_id, description)` tuples in `SCHEMA_MIGRATIONS` and recorded in
  the `sabiroute_schema_versions` table, with the docstring's own rule: *"Each revision must be
  idempotent and purely additive: existing tables and rows are never rewritten or dropped."*
- The revision record is written by `_apply_schema_migrations`, but it does **not** perform DDL. The
  actual DDL lives in separate Python functions (`_migrate_usage_columns`, `_migrate_lineage_columns`)
  using `ALTER TABLE … ADD COLUMN IF NOT EXISTS` on PostgreSQL.
- Both are invoked inside `with engine.begin() as connection:` — i.e. **inside a transaction** — after
  `_acquire_migration_lock` takes a PostgreSQL advisory lock.

**The structural constraint that decides everything below:** `CREATE INDEX CONCURRENTLY` **cannot run
inside a transaction block** `[I][U]` — this is standard PostgreSQL behaviour, but I did **not** execute
it to confirm in this environment, so it is tagged `[U]` as an operational claim, not `[V]`. The repo's
current mechanism is built entirely on `engine.begin()`. It therefore **cannot host** a concurrent
index build without new machinery.

### 4.2 Options, ranked

| # | Approach | Write lock | New machinery | Verdict |
|---|---|---|---|---|
| A | **Do nothing.** Bound the window, cache the payload | none | none | **Recommended now** (§2.3) |
| B | Plain `CREATE INDEX` inside the existing `engine.begin()` path | `SHARE` — blocks INSERT/UPDATE for the build | none (fits current shape) | Acceptable **only** below ~10⁶ rows; sub-second there |
| C | `CREATE INDEX CONCURRENTLY` in a dedicated non-transactional path, with its own `pg_indexes` idempotency check and INVALID-index cleanup | none | yes — a second migration mechanism | Correct at scale; a **decision**, not a chore |

Option C's hidden cost is not the index — it is that a second, non-transactional migration path must
handle interruption: a cancelled concurrent build leaves an `INVALID` index that must be detected and
dropped before retry. That is real code with real failure modes, and it should not be written
speculatively for a table whose size nobody has measured.

### 4.3 Stop conditions (these are refusals, not preferences)

- **No index change until** a measured `EXPLAIN (ANALYZE, BUFFERS)` on production-shaped data shows the
  sequential scan is the bottleneck.
- **Never** a plain (non-concurrent) `CREATE INDEX` on a table above roughly 10⁶ rows without an
  explicitly agreed maintenance window. That is a write-lock on the ledger — the table that records
  billing and quota settlement.
- **Never** introduce a second migration mechanism in the same change that adds the index. One change,
  one risk.
- If the index is ever added, it must be recordable as a `SCHEMA_MIGRATIONS` revision and idempotent on
  re-run, or it violates the file's own stated rule (V9).

---

## 5. Q4 — What a status-honest Quick Start requires, and must never claim

### 5.1 The evidence a verdict would have to rest on

Only two dated artifacts exist:

- **In-file capability declarations** (V15): 3 of 14 aliases assert `chat: true`, dated `2026-10-08`, with
  a comment explicitly scoping the claim ("No other Gemini capability is inferred from this chat-only
  probe"); one of those also asserts `streaming: true`. The other 10–11 aliases declare every capability
  `unknown` via the `*unverified_capabilities` anchor.
- **`reports/provider_verification.json`** (V16): generated `2026-10-10`, **one alias**, `FAIL`,
  authentication error, `passed: 0`.

Those two disagree in an instructive way, and an honest UI must present the disagreement rather than
resolve it: *some* capabilities were verified six weeks before the report ran, and the report that did
run failed on credentials.

### 5.2 What the backend must provide

`[V]` No endpoint currently serves capability declarations or verification status (V17). So an honest
Quick Start needs the backend to expose, **per alias**, at minimum:

1. `configured` — present in `config/config.yaml` (this much is free, from the config).
2. `capabilities` — the declared map, **with the provenance date** attached, so a `true` can be shown as
   "verified 2026-10-08" and an `unknown` as "never verified". Without the date, `true` is undated and
   ages into a lie.
3. `last_verification` — result + timestamp, or explicitly `null` for "never tested".
4. `last_success_at` / `last_failure_at` — from the ledger, not from process memory, so they survive
   restart.

Items 2–4 do not exist today and are **new backend work** `[V]`. Item 3 could be served from the
existing JSON report if its shape (`model_name`, `status`, `timestamp`) is promoted to a real endpoint
rather than a fixture read at render time.

### 5.3 What it must **never** claim

1. **"Verified" / "working" / a green tick** for any alias whose only evidence is `unknown` — which is
   the majority (V15).
2. **"14 routes" unqualified.** `console-v4.1-spec.md:53` puts the literal sub-label `14 routes` on the
   hub. Fourteen is a count of *configured* aliases (V14). It is honest only if it says configured, and
   it must not sit next to a health colour that implies all fourteen answer.
3. **"Supported"** derived from `chat: true`. A dated chat probe is not a capability claim; the config's
   own comments say so explicitly.
4. **"Ready"** derived from a copyable `curl` being on the page. Offering a command is not evidence it
   will succeed.
5. **Health derived from `ok > 0`.** "At least one success since process start" resets to zero on every
   restart. A freshly restarted, perfectly healthy gateway shows `ok = 0` for every route. Rendering
   that as unknown is honest; rendering it as down, or as fine, is not.
6. **Any aggregate "all systems" summary** while the only dated report records zero passes (V16).

### 5.4 The degraded-honest version that is buildable *now*

A Quick Start is buildable today that is fully honest and needs no new endpoint:

- List the 14 aliases read from config, each labelled **"configured — unverified"** or
  **"chat verified 2026-10-08"** from the declarations that exist.
- Show the single dated report as evidence, with its date and its failure, not as a pass/fail badge.
- Show the prerequisite checklist with an explicit third state: **satisfied / not satisfied / no evidence
  yet**. Two-state checklists are what turn "no traffic" into "broken".
- Print the base URL and the `curl` command as *documentation*, captioned as such.

`[I]` This is the right first slice: it is small, it is honest, and it demonstrates the standard the rest
of the page has to meet. The full version waits on the capability/verification endpoint.

---

## 6. Q5 — Source of truth: the in-memory snapshot versus the persisted ledger

**The two sources measure different populations, not the same population at different times.** This is
verifiable from the code and is stronger than "one of them resets on restart".

| | `/admin/usage` (in-memory) | `sabiroute_request_usage` (persisted) |
|---|---|---|
| Written where | `_record_usage` (`completions.py:208-219`) | admission row (`completions.py:364-372`) |
| When | only when a `usage` object exists **and** at least one token count is non-NULL (`:213-215`) | **every admitted request**, before any attempt |
| Population | token-bearing completions only | all attempts, including denied and unfinished |
| Keyed by | `deployment` (`:216-219`) | `requested_alias` **and** `final_deployment` |
| Time dimension | none | `created_at` |
| Survives restart | no | yes |

`[V]` for every row of that table.

So the two numbers differ **within a single process lifetime**, before any restart: the ledger counts a
rate-limited attempt that never reached a provider; `/admin/usage` does not. The ledger keys by intent,
`/admin/usage` keys by outcome. A restart then adds a second, much larger discrepancy on top.

### Verdict

**The persisted ledger is authoritative for Home.** It is the only source that has a time dimension,
per-request granularity, restart survival, and a denominator that includes failure. The in-memory
snapshot is authoritative for exactly one thing: *cumulative counters since process start* — and only if
it says so.

### Reconciliation rule — one number, one source, one label

1. Every figure on Home is rendered from **exactly one** source.
2. Any figure from `/admin/usage` carries the literal caption **"since process start"** in the UI, not a
   tooltip.
3. The two are never summed, ratioed, or shown as a delta. They are not the same quantity.
4. Where both appear, they are visually separated into different sections rather than tiled side by side —
   tiling invites comparison, and comparison of different populations always reads as a bug.
5. The rollup endpoint (§2.1) is the *only* input to the daily/heatmap/roadmap panels.

### What the code cannot do, and the UI must not promise

- **No latency panel from persisted data.** The ledger has no duration column `[V]`; `/admin/latency` is
  in-memory only. A "history of latency" cannot be built without a schema change — see §9.
- **No completion-time series.** `created_at` is admission time (§3.3). No column records completion.
- **No cost-as-measured series** where `actual_cost_usd` is NULL — only the estimated fallback (§3.7.7).

---

## 7. Q6 — Buildability of the eleven deliverables

### 7.0 An explicit caveat about the enumeration

**The canonical eleven-item list is not in the evidence I was authorised to read.** I found only three
anchors, all in Stage 1:

- `STAGE-1-INVESTIGATION-2026-11-30.md:235` — "**Deliverable 6** requires 'all genuinely supported
  providers'" → **D6 = Quick Start** `[V]`
- `:262` — the requests-over-time chart → **D7 = Activity Roadmap** `[V]`
- `:279` — "Full semantics + the Obsidian motion specification are **deliverable 8**" → **D8 = Obsidian
  topology** `[V]`

I reconstructed the remaining eight from `console-v4.1-spec.md §1/§6` and Stage 1's BrewKeg/OmniRoute
tables. **The numbering below is my reconstruction and is `[I]`.** To keep this useful even if the
canonical numbering differs, every row is named by its feature as well as its number: the *status
judgements* are attached to the feature, not the number. Stage 3 should reconcile the numbering; it
should not need to redo the buildability analysis.

Size is a builder estimate, not a measurement (`docs/planning/README.md:48`). Risk is my judgement of
what could invalidate the slice.

### 7.1 The table

| # | Deliverable | Status | Size | Risk | Blocked on / decision needed |
|---|---|---|---|---|---|
| 1 | Shell / navigation + active-pill | **Buildable now** | S | Low | — but see §7.2.1: nav must not imply pages that do not exist |
| 2 | Light/dark toggle | **Buildable now** | S | Low | — |
| 3 | Hero + stat triad | **Buildable now** | S | Medium | Which source each number comes from must be fixed first (§6) |
| 4 | Deployment grid (14 cards) | **Buildable now** | M | Medium | Reads `/admin/health` + config; state vocabulary must stay 3-valued |
| 5 | Daily usage statistics | **Blocked** | M | Medium | The rollup endpoint (§2.1). Nothing else. |
| 6 | **Quick Start** (D6) | **Buildable now, degraded-honest** | M | Medium | Full version needs a capability/verification endpoint (§5.2) |
| 7 | **Activity Roadmap** (D7) | **Blocked** | M | Medium | Same rollup endpoint; **same call also serves #5 and #10** |
| 8 | **Obsidian topology** (D8) — read-only | **Buildable now** | L | High | Motion spec must be gated on `ok > 0` (§5.3.5) |
| 9 | Topology **four modes** (Models/Live/Auto/Disabled) | **Blocked — needs a decision** | M | **High** | **No per-alias enablement exists** (V14). "Disabled" and "Auto" have no backend meaning. |
| 10 | Activity heatmap | **Blocked** | M | **High** | Rollup endpoint **and** a year of retained history that may not exist |
| 11 | Recent Requests | **Needs a decision** | M | Medium | Scope superseded; and see §7.2.2 — read the ledger, do not add a deque |
| 12 | Lifecycle restart / shutdown | **Needs a decision** | L | **Very high** | Supervision + gating semantics; this is a remote kill switch |

That is twelve rows against an eleven-item brief because I could not determine which of "Recent Requests"
and "Lifecycle" the directive counted as superseded. **Treat the table as feature-complete and the
numbering as provisional.** If the canonical list is exactly eleven, one of rows 11–12 is out of scope,
and the other blocked items are unaffected either way.

### 7.2 Things that look small and are not

**7.2.1 Shell / navigation (looks trivial, carries an honesty obligation).**
There is no second page in the repository (V2). A sidebar whose items navigate nowhere, or grey out with
no explanation, is a "coming soon" page — exactly the class of dishonesty the brief targets. The code is
small; the *decision* is whether navigation ships at all before there are destinations.

**7.2.2 Recent Requests (looks like a table, is a query + privacy surface + a scope decision).**
Three separate problems, only one of which is UI:
- The existing endpoint is `GET /api-keys/{key_id}/usage` — **per-key, requires a key id, and takes no
  date range** (V13). A "recent requests across all keys" view is a **new cross-key query**, and is the
  same shape that §2.3 warns about (a `created_at`-ordered scan with a key-leading index).
- `console-v4.1-spec.md §7` planned to *add* a bounded in-memory deque in `completions.py`. **That file
  already writes a full persisted ledger row** (V10). Adding a deque would create a second, lossier,
  restart-volatile copy of data that already exists and survives. Do not.
- The existing endpoint returns `routing_decisions` and `pre_routing_features` (`admin.py:319-322`).
  Acceptance criterion A13 in the old spec (`console-v4.1-spec.md:255`) forbids recording prompt text;
  any new endpoint must be reviewed against that, because the payload it would reuse is broader than six
  fields.

**7.2.3 Topology four modes (looks like a segmented control, has no data behind it).**
`grep -c 'enabled\|disabled' config/config.yaml` → **0** (V14). There is no per-alias enable state
anywhere: not in config, not in the schema, not in an endpoint. "Models / Live / Auto / Disabled" as
distinct *states* cannot be built until someone decides (a) where enablement lives (config file vs
database vs runtime override), (b) whether it survives restart, and (c) who may change it. Until then the
only honest version is a **view filter over data that exists** — e.g. "configured" vs "has traffic" —
clearly not a state toggle. This is the single largest hidden cost in the brief, and it is a product
decision, not an engineering one.

**7.2.4 Activity heatmap (looks like a chart, needs a year of data).**
A 365-cell heatmap over a table whose row count nobody has measured is a calendar of empty squares. It is
blocked twice over: on the endpoint, and on data existing. The honest degraded version renders the days
it has and labels the rest "no data", not zero.

**7.2.5 Lifecycle controls (looks like two buttons, is a remote kill switch).**
`console-v4.1-spec.md §5` outlines three gates, and the spec's own §5.2 default (CIDRs unset → any
authenticated source) has since been tightened by owner ruling to loopback-only. Restart/shutdown also
requires a decided supervision model: if nothing supervises the process, "restart" means "stop and do
not come back", and the spec's own 30-second failure banner (`console-v4.1-spec.md:191`) is the honest
acknowledgement of that. Highest risk item in the brief by a wide margin.

### 7.3 What is genuinely small

Light/dark toggle and the card grid are the only items I would call small. Everything else that *looks*
small is listed above.

---

## 8. Q7 — Dependency order for a fresh build

This is a greenfield build (V2) — there is no dashboard to extend. B2's settlement (Home is a fresh
build; console-v3 is reference only) means nothing here can be inherited by copy-paste; even a
deliberately reused component is a re-implementation with its own verification.

### 8.1 The critical path — one item unblocks three deliverables

**`GET /admin/usage/daily` is the highest-leverage single item in the programme.** It unblocks #5
(daily statistics), #7 (Activity Roadmap) and #10 (heatmap) simultaneously, and nothing time-based on the
Home surface is possible without it, because the only in-memory source has no time dimension at all
(V3, V4).

### 8.2 Lanes

| Lane | Items | Depends on | Can start |
|---|---|---|---|
| **A — Chrome** | #1 shell, #2 toggle, #3 hero, #4 grid | nothing beyond `/admin/health` | immediately, in parallel |
| **B — Data** | rollup endpoint → #5, #7, #10 | one agreed definition set (§3) | **first**; small, unblocks the most |
| **C — Honesty** | #6 Quick Start (degraded) | nothing (config + existing report) | immediately, in parallel |
| **D — Map** | #8 topology read-only | `/admin/health` | in parallel with A |
| **E — Modes** | #9 four modes | **a decision on enablement** | **cannot start** |
| **F — Requests** | #11 | a scope decision | **cannot start** |
| **G — Lifecycle** | #12 | gating + supervision decisions | last |

### 8.3 Sequence

1. **Fix the definitions** (§3.1–§3.6) as a written contract — a handful of sentences, no code. Every
   panel downstream inherits them, and retrofitting them later means rewriting every aggregation.
2. **Build the rollup endpoint + its tests** (bucket sums, NULL tokens, NULL status, tz boundary, window
   cap). Lane B.
3. In parallel from step 1: Lane A chrome and Lane C Quick Start; Lane D topology can start once its
   state vocabulary is agreed.
4. Build #5, #7, #10 against the endpoint — three panels, one call.
5. #9, #11, #12 only after their decisions land.

### 8.4 What must not be parallelised

- Chrome (#3 hero) must not be built before the source-of-truth rule (§6) is fixed, or its stat triad
  will be wired to `/admin/usage` and will show zero after every restart.
- The topology (#8) must not be built before the third state — **"no traffic since restart"** — is
  agreed, or `ok = 0` will be rendered as down.
- Nothing in Lane E, F or G should be started on the theory that the decision will be easy.

---

## 9. Q8 — What I refuse to estimate, and what would release it

I will not put a number against these, and a Stage 2 assessment that did would be worse than useless.

1. **The row count, growth rate, or on-disk size of `sabiroute_request_usage`.** This is the single input
   to the entire index question (§2.3) and I did not issue a query against the database. **Released by:**
   `SELECT count(*), min(created_at), max(created_at) FROM sabiroute_request_usage;` plus
   `pg_total_relation_size`, plus one `EXPLAIN (ANALYZE, BUFFERS)` of the §2.1 query.
2. **How many of the 14 aliases actually work today.** The newest evidence I can see is `2026-10-08`
   (3 chat probes) and `2026-10-10` (1 auth failure) (V15, V16) — both older than this assessment, and
   credentials can rotate at any time. **Released by:** a dated verification run.
3. **Whether a year of history exists for the heatmap.** Depends on (1)'s `min(created_at)`.
4. **Whether `/admin/usage` and the ledger can be made to agree.** I have shown they measure different
   populations by construction (§6); "reconciling" them means changing one of them, which is a product
   and possibly billing decision, not an engineering fix.
5. **Effort for the four topology modes**, before the enablement question is answered (§7.2.3). The range
   is wide enough — a view filter, or a new persisted per-alias state with an audit trail — that quoting
   either end would be worse than quoting none.
6. **Latency history of any kind.** No duration column exists `[V]`. Any estimate would imply a feature
   the schema cannot currently express.
7. **Anything about console-v3 portability.** B2 settles that Home is a fresh build and console-v3 is
   reference only; I have not opened that checkout, so I can say nothing about what might be reusable.

---

## 10. Consequences of decisions already settled (stated, not re-litigated)

- **Home is a fresh build on this branch.** Consequence: every deliverable is greenfield; nothing can be
  "modified" because nothing exists (V2). The file table in `console-v4.1-spec.md §7` names
  `web/dashboard/{index.html,dashboard.css,dashboard.js}` — none of those files exist, so even the
  *verification* of a slice requires creating them. Any estimate that assumes an existing shell to extend
  is too low.
- **Console-v3 is reference only — not merged, not wholesale ported.** Consequence: reuse is
  re-implementation. Nothing from that checkout carries its verification across, so it must be re-evidenced
  in this repo before any acceptance claim rests on it.
- **`console-v4.1-spec.md §4` is superseded; `§2` is extended.** Consequence: I have assessed topology
  (§2) and treated Recent Requests as scope-open. I have not designed a replacement for §4 — that is the
  advisor's and the owner's call. What I *do* assert is that §7's plan to add a deque to `completions.py`
  is now the wrong move regardless of what replaces §4, because the persisted ledger already holds the
  record (V10).
- **Lifecycle gate default is loopback-only when CIDRs are unset.** This supersedes the spec's §5.2
  wording; where I cite §5 I mean the gating *shape*, not that default.

---

## 11. Verdict

**The programme is buildable, but not in the order the brief implies.**

The centre of gravity is not the topology — it is **one read-only SQL endpoint and a written set of
definitions**. Get those two right and three of the eleven deliverables fall out of a single call. Get
them wrong and every panel on the page will be confidently, quietly wrong in the exact way the brief
exists to prevent: tokens that silently skip NULLs, a "requests" line that hides failures, a "today" that
is not the operator's today, and a hero number that reads zero after every restart.

The genuine blockers are two decisions, not two engineering problems: **per-alias enablement** (without
which the four topology modes cannot exist) and **lifecycle supervision semantics** (without which
Restart is a stop button with a hopeful label). Everything else is buildable now, or blocked only on the
rollup endpoint.

The highest-value first slice is the least visually impressive one: the endpoint, its definitions, and
tests that assert `attempts = succeeded + failed + unfinished` and that a NULL-token day reports its
coverage. That slice makes the rest honest. It is also the only slice that can be verified without
deciding anything.

---

### Appendix — evidence index for every `[V]` above

| Tag | File | Lines |
|---|---|---|
| V3 | `src/sabiroute/monitoring/usage.py` | 6-11, 33-39 |
| V4 | `src/sabiroute/api/admin.py` | 100-102 |
| V5, V6, V7 | `src/sabiroute/security/store.py` | 71, 75-77, 74 |
| V8 | `src/sabiroute/security/store.py` | 88 |
| V9 | `src/sabiroute/security/store.py` | 137-143, 181-217, 224-262, 393 |
| V10 | `src/sabiroute/api/completions.py` | 364-372; `store.py:1458-1460` |
| V11 | `src/sabiroute/api/completions.py` | 676-680; `store.py:1504-1519` |
| V12 | `src/sabiroute/api/completions.py` | 253-264, 670-672 |
| V13 | `src/sabiroute/security/store.py` | 1524-1545 |
| V14, V15 | `config/config.yaml` | 27, 53-65, 79-91, 166-177 |
| V16 | `reports/provider_verification.json` | whole file |
| V17 | `src/sabiroute/api/admin.py` | 80-104 |
| D6, D7, D8 anchors | `artifacts/dashboard-expansion/STAGE-1-INVESTIGATION-2026-11-30.md` | 235, 262, 279 |
| Evidence contract | `docs/planning/README.md` | 48 |

**End of assessment.**
