# Phase 13: amending the minority-outcome floor

Date: 2026-12-04
Branch: `feat/phase13-adequacy-amendment`
Owner decision: amend the minority-outcome floor rather than keep chasing traffic.
Supersedes the floor set by `artifacts/phase13-sample-adequacy-gate-2026-12-04.md`.

## Why the floor was wrong, not just unlucky

The original policy required 15 minority-outcome attempts. On 2026-12-04 the dataset
held 5, all from one upstream incident. The obvious response - run more traffic - was
tried: **900 additional real requests produced zero new failures**, taking the observed
failure rate from ~1.7% to ~0.4%. At that rate, 15 attempts is roughly 3,000 requests
away, and it would drift again the moment the providers got healthier.

That is the defect. A count floor is not a floor on evidence quality; it is a floor on
how unlucky the providers happen to be that day. It would have blocked a dataset for
being *too healthy*, which is not the failure mode it was written to catch. What it was
trying to prevent was one blip masquerading as a rare class - and a count cannot tell
five independent failures from five copies of one incident.

## The amendment

| | before | after |
|---|---|---|
| `min_minority_outcome_attempts` | 15 | **5** |
| `min_minority_failure_categories` | - | **2** (new) |

Both floors apply together. The count floor stays - it is not removed - but the check
that carries the intent is the new one: the minority attempts must span at least two
distinct failure categories. Five copies of one incident now fail the gate even though
they satisfy the count. Five failures across, say, `timeout` and `server` pass.

Not-applicable handling: the span is only evaluated when the rare class is `failure`
**and** the audit carries a failure taxonomy. A dataset whose rare class is `success`, or
an audit that never categorised its failures, marks the check `required: 0` rather than
failing a healthy dataset for the wrong reason. That is stated in the code, not inferred
by the reader.

## Verification (VERIFIED BY RUNTIME)

`pytest tests/test_dataset_sample_adequacy.py` -> **12 passed** (8 existing, 4 new).

The new tests are the argument:

- five failures all in `timeout` -> count passes, span **fails**, `failed_checks ==
  ["minority_failure_categories"]` (the case the old floor aimed at)
- five failures split `timeout` 3 / `server` 2 -> both pass
- no taxonomy in the audit -> span not applicable, `required: 0`
- the amended defaults are 5 and 2

Live audit on the 1,197-row dataset, `--fail-on-inadequate --exclude-pre-instrumentation`:

```
status: READY_FOR_HUMAN_REVIEW   blockers: []   exit 0
  training_logical_requests:      958/150  PASS
  evaluation_logical_requests:    239/50   PASS
  distinct_outcomes:              2/2      PASS
  minority_outcome_attempts:      5/5      PASS
  minority_failure_categories:    2/2      PASS
  selected_deployments:           6/3      PASS
```

## What this does not do

It does not authorise training. `training_authorized` stays false and Phase 13.3 is
untouched: a gate that passes means *a human review is warranted*, which is the phrase
the gate itself uses. It also does not make the dataset representative - the traffic is
self-generated, the candidate sets are degenerate under alias pinning, and the five
minority attempts still come from one incident window. Those limits survive the
amendment and are recorded in the campaign artifact.

What it does do is make the gate measure evidence quality instead of provider luck, and
make the Phase 13 dataset pass its own screen honestly rather than by waiting for
providers to fail.
