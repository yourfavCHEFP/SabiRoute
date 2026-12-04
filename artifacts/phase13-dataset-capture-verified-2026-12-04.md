# Phase 13 — dataset capture verified end to end, 2026-12-04

Branch: `feat/phase13-dataset-verified`, based on trunk `940f912` (the merge of PR #35).
Worktree: `/Users/airm2/My ML Hub/SabiRoute-worktrees/w10-phase13-dataset`.

## Why this run happened

The 2026-12-04 scorecard recorded Phase 13 as blocked on "no dataset". That was true of the
repository — there is no data file in it — but not of the system: the dataset lives in the
usage ledger in PostgreSQL, and the capture path (`completions.py` writing
`pre_routing_features` schema 1.1 and ordered `routing_decisions`), the audit
(`scripts/audit_routing_dataset.py`) and the export and split maths (`intelligence/dataset.py`,
1560 lines) are all already built on trunk. What had never been shown, in this session or in
the 13.2 record, is the pipeline running against a live database with a real provider call.

This run shows exactly that, and records the actual row counts so the gap is measured rather
than described.

## What ran

Startup used the Compose definitions but only the two datastores as containers, because the
application image build is unnecessary for a capture check:

```
docker compose -p sr13 up -d postgres redis     # POSTGRES_PORT=15432 REDIS_PORT=16379
python -m sabiroute.migrate                     # Migrations applied (groups=full)
python -c "from sabiroute.main import main; main([])"   # SABIROUTE_API_PORT=18001
```

`SABIROUTE_API_PORT`, not `SABIROUTE_PORT`, is the port variable — worth knowing, because the
first attempt bound 8000 and collided with the console build already listening there.

Readiness: `GET /health/ready` returned `{"status":"ready"}`.

A scoped key was minted through `POST /admin/api-keys` (project `phase13-capture-e2e`) using
the environment-provided admin secret. One real completion then ran:

```
POST /v1/chat/completions  model sabiroute-groq
  -> HTTP 200 in 3.05s
  -> content "pong"
  -> usage prompt 76 / completion 38 / total 114 (28 reasoning tokens)
```

## Finding 1 — the volume was not empty

The audit reported **4 logical requests**, not the 1 sent today. `sabiroute_postgres_data` was
kept when the Phase 20 stack was torn down on 2026-12-03, so three genuine observations from
that run survived and today's request is the fourth:

```
daily_observations: {"2026-12-03": 3, "2026-12-04": 1}
attempts_per_logical_request: {"1": 4}
stored_feature_schema_versions: {"1.1": 4}
```

That matters beyond row counting: the Phase 20 e2e run already produced dataset rows, and the
capture path has been writing correct schema 1.1 snapshots since then.

## Finding 2 — capture integrity passes on real data

```
requests_with_feature_snapshot: 4
requests_missing_feature_snapshot: 0
transport_failures_not_inferred_as_timeouts: 0
audit_scope: rows_read 4, rows_included 4, rows_excluded 0
```

The exclusion filter (`--exclude-pre-instrumentation`) is present and applied; with 4 rows the
scope is a no-op, which the report states rather than hides (`applied: false`).

## Finding 3 — there is real selection variety, but no outcome variety

```
success_failure_counts: {"success": 4}
sabiroute-groq:       selected 2/4, eligible 4/4
sabiroute-openrouter: selected 2/4, eligible 2/4, selection_rate_when_eligible 1.0
time_split.available: true   training 3 / evaluation 1
```

Two different deployments were selected across four requests, so the label space is not
degenerate in the *choice* dimension. It is degenerate in the *outcome* dimension: every
attempt succeeded, so nothing here can teach a model to distinguish a good route from a bad
one.

## Finding 4 — sample adequacy is not even configured

```
sample_adequacy_threshold_configured: false
telemetry_coverage.deployments_with_no_observed_outcomes: []
capability_distribution: {"chat": 2}
```

The audit cannot say "too few rows" because no threshold has been set. Until one is written
down, "enough data" is an opinion rather than a check. `capability_distribution` also shows
today's rows are `chat` only, and only two of the four rows carry a capability label, which is
consistent with the Phase 11 breadth gap.

## What this changes about Phase 13

| Claim before this run | After |
|---|---|
| "No dataset exists" | 4 real observations exist in PostgreSQL, 3 of them from 2026-12-03 |
| "Outcome capture is unbuilt" | It is built and verified writing schema 1.1 on every request, 0 missing |
| "The pipeline is theoretical" | Audit, exclusion filter, split and coverage maths all ran against live rows |
| "Training is blocked only by authorization" | Still blocked, but also by volume (4 rows), zero failure labels, no adequacy threshold and no model code |

**Phase 13.3 is not close.** Training on 4 all-success rows would produce a model that has
learned nothing a constant could not. The honest next actions, in order:

1. Write down a sample-adequacy threshold, so the gate is a number and not a judgement.
2. Accumulate natural campaign traffic (13.2 design, now on trunk) until that number is met.
3. Only then reach for `training_authorized`, with a leakage-safe chronological split that has
   more than one evaluation row.

## Honest gaps in this run

- **Four rows is not a dataset.** Nothing here supports a training claim.
- **All four succeeded.** No failure label exists, so no outcome contrast exists.
- **One call was made for verification**, not to inflate counts; the 13.2 design forbids
  manufacturing traffic, and one verification request for an instrumentation check is
  recorded here as exactly that.
- **`chat` capability only**, and the capability label is absent on two rows.
- The application ran from the worktree's source against containerised datastores, not from
  the built image; the image path was already proven on 2026-12-03.

## Reproduce

```bash
cd "/Users/airm2/My ML Hub/SabiRoute-worktrees/w10-phase13-dataset"
POSTGRES_PORT=15432 REDIS_PORT=16379 docker compose \
  --env-file "/Users/airm2/My ML Hub/SabiRoute/.env" -p sr13 up -d postgres redis
export DATABASE_URL="postgresql://sabiroute:<password>@127.0.0.1:15432/sabiroute"
PYTHONPATH=src "/Users/airm2/My ML Hub/SabiRoute/.venv/bin/python" -m sabiroute.migrate
export PYTHONPATH=src
"/Users/airm2/My ML Hub/SabiRoute/.venv/bin/python" scripts/audit_routing_dataset.py
```
