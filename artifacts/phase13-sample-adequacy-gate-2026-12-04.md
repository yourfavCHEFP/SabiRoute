# Phase 13 — the sample-adequacy gate, 2026-12-04

Branch: `feat/phase13-dataset-verified`. Extends the 13.2 dataset tooling with an
explicit floor, so "do we have enough data?" is a check rather than a judgement.

## What changed

`src/sabiroute/intelligence/dataset.py`

- **`SampleAdequacyPolicy`** — a frozen dataclass of five floors, each validated
  positive at construction.
- **`evaluate_sample_adequacy(audit, time_split, policy)`** — compares one audit to
  the policy and returns, per dimension, the required floor, the observed value and a
  pass flag, plus `failed_checks`.
- **`assess_phase13_readiness(..., adequacy_policy=None)`** — when a policy is
  supplied, an unmet floor appends the blocker `sample_adequacy_unmet`; when it is
  omitted the report states `configured: false` and behaviour is unchanged.
- **`readiness_report` / `training_candidate_export` / `write_training_candidate_export`**
  accept and forward `adequacy_policy`, so the export gate cannot carry a dataset past
  a floor it fails.

`scripts/audit_routing_dataset.py`

- The audit now applies `SampleAdequacyPolicy()` **by default**.
- `--no-sample-adequacy` disables it and reports that no floor was applied.
- `--fail-on-inadequate` exits **3** when a floor is unmet.

## The floors

| Floor | Value | Why this one |
|---|---:|---|
| `min_training_logical_requests` | 150 | keeps a chronological split from being a rounding artifact |
| `min_evaluation_logical_requests` | 50 | an evaluation slice of one request measures nothing |
| `min_distinct_outcomes` | 2 | a dataset where everything succeeded teaches nothing |
| `min_minority_outcome_attempts` | 15 | one blip is not a rare class |
| `min_selected_deployments` | 3 | the choice dimension must not be degenerate, which is the Phase 14 defect |

These are engineering floors, not a derivation from learning theory, and the code says
so in the docstring. Meeting them advances a dataset to human review; it never
authorizes training, and `training_authorized` stays `false`.

## Live verdict on the real dataset

Run against the same PostgreSQL volume as the capture verification (4 rows), with the
audit applying the new default policy:

```
exit code: 3
status: BLOCKED
blockers: ['no_outcome_variation', 'sample_adequacy_unmet']

training_logical_requests     observed 3    required 150
evaluation_logical_requests   observed 1    required 50
distinct_outcomes             observed 1    required 2
minority_outcome_attempts     observed 4    required 15
selected_deployments          observed 2    required 3
```

This is the gate doing its job: it fails, it names five numbers, and it fails loudly.

## Verification

```
tests/test_dataset_sample_adequacy.py                    8 passed
dataset test modules (8 files)                         109 passed
full suite (this branch, no PG/Redis URL exported)      1738 passed, 15 skipped
ruff check (changed files)                              All checks passed
mypy src + scripts                                      73 files, no issues
```

## Tradeoffs, stated plainly

1. **The numbers are invented, not derived.** 150/50/15/3 is defensible hygiene, not a
   power calculation. A statistically honest floor needs a target metric and an effect
   size, and there is no data to calibrate either against. The alternative is no number
   at all, which is what the row had before.
2. **Goodhart risk.** Any floor can be met by collecting easy traffic. 150 successful
   single-provider `chat` requests would satisfy volume and, thanks to the outcome floor,
   still fail — but the volume floors alone are gameable.
3. **A permanently red audit becomes background noise.** `--fail-on-inadequate` will
   exit 3 on every run until the campaign produces rows. Normalised failure is worse than
   no gate, so this should be read weekly, not wired into a dashboard nobody looks at.
4. **Volume does not scale with deployment count.** Requiring 3 selected deployments and
   150 requests implies roughly 50 observations per deployment, which is thin for
   learning per-deployment behaviour. A stricter version would make the volume floor a
   function of the deployment count; that complexity is not warranted before any data
   exists.
5. **The export path is now closed.** Because the floors are applied to
   `training_candidate_export`, no review candidate can be produced until they are met.
   That is correct — fail closed — but it also means nobody can export a dataset "just to
   look" without explicitly lowering the policy or passing `--no-sample-adequacy`.
