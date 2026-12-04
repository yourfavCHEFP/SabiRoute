# Phase 18: the hosted-CI PostgreSQL pin, prepared

Date: 2026-12-04
Status: **applied and merged**, PR #50 (`4d79644`). Owner decision: approved
2026-12-04 and applied at the owner's instruction the same day. One value changed
from the patch below: the database is `sabiroute_test`, not `sabiroute`, because
the first CI run failed honestly - the R3 real-service controls refuse a database
name that does not advertise itself as disposable (`_DISPOSABLE_DB` in
`tests/test_r3_real_service_controls.py`). The guard was not weakened.

`main` @ `4d79644`, run `47433144043`: **1832 passed, 2 skipped** - against
`1813 passed, 15 skipped` before the pin.

## The gap

`uv run pytest -q` in `.github/workflows/ci.yml` runs the suite with Redis but
without PostgreSQL, so every `SABIROUTE_TEST_PG_URL`-gated test skips. Locally
that is 15 skipped tests on `7ae6b0a` (`1813 passed, 15 skipped`). CI has
therefore never executed the row-locking, quota and real-service-control paths
(`tests/test_user_quotas.py`, `tests/test_r3_real_service_controls.py`), which
are exactly the paths where a race would hide.

## The change

Two hunks against `.github/workflows/ci.yml`.

### 1. Add the service, beside the existing `redis` service

```yaml
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_USER: sabiroute
          POSTGRES_PASSWORD: sabiroute
          POSTGRES_DB: sabiroute
        ports:
          - 5432:5432
        options: >-
          --health-cmd "pg_isready -U sabiroute"
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
```

### 2. Add the URL beside the existing Redis URL in `env:`

```yaml
          SABIROUTE_TEST_PG_URL: postgresql://sabiroute:sabiroute@localhost:5432/sabiroute
```

### 3. Update the file header, which currently says only Redis runs as a service

```diff
-# No provider credentials, no secrets, no deployments. Redis runs as a
-# service so the environment-gated rate-limit tests are not skipped.
+# No provider credentials, no secrets, no deployments. Redis and PostgreSQL run
+# as services so the environment-gated rate-limit and row-locking tests are not
+# skipped. The credentials above are disposable CI-only values, not secrets.
```

## Why these values

- **Postgres, not SQLite**: the skipped tests take a lock and assert on
  `SELECT ... FOR UPDATE SKIP LOCKED` behaviour. SQLite cannot evidence that, so
  pointing them at a different engine would make them run without proving the
  thing they exist for.
- **`postgres:16-alpine`** matches the image the local verification used on
  2026-12-04, so a passing run here is comparable to the local one.
- **Plain password in the workflow**: it is a throwaway container on a runner
  that is destroyed after the job, with no route from the job to anything real.
  Naming it in `env:` is not a secret leak; it should still be labelled as such
  in the header so a future reader does not copy the pattern into production.
- **Health check, not `sleep`**: `pg_isready` gating avoids the intermittent
  "connection refused" failure that fixed sleeps produce on a loaded runner.

## Tradeoffs, stated plainly

| | |
|---|---|
| Gain | 15 tests move from skipped to executed in CI, including the only tests that exercise row locking under contention |
| Cost | Roughly 20-40 s of job time for container start, plus a second image pull on a cold cache |
| Risk | A new flake surface: if the service is slow to accept connections the job fails for infrastructure reasons. The health check exists to bound that, and `--health-retries 5` gives it 50 s before giving up |
| Risk not addressed | The tests will now run in CI *and* locally, so a Postgres-version skew between this pin and any developer's local container could surface as a pass-locally / fail-CI difference. Pinning 16 in `docs/` and here keeps the two aligned |

## Verification performed

Not applied, so no CI run exists yet. What was checked:

- the workflow's existing `redis` service uses the same shape (`image`, `env`,
  `ports`, `options` with a health command), so the block follows a pattern this
  repository already runs
- both gated test modules read `SABIROUTE_TEST_PG_URL` from the environment and
  skip when it is absent, so adding the variable is the whole activation
  (`tests/test_user_quotas.py:43`, `tests/test_r3_real_service_controls.py:76`)
- the 15 skips were reproduced on `7ae6b0a` today; the same 15 are what this
  change should convert

## What still needs the owner

Apply the three hunks to `.github/workflows/ci.yml` and merge. Then the claim in
Phase 18 changes from "15 environment-gated skips" to a number that includes
them. If the suite fails once the pin lands, that failure is real information:
it will be in code CI has never run.
