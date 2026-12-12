# P-4 slice 3: the training gate, documented

- **Phase:** 52 (parking lot P-4, traffic distillation)
- **Spec:** [P-4_traffic_distillation.md](P-4_traffic_distillation.md) §3
- **Status:** capture and export built; **training not authorized**
- **Date:** 2026-12-11

This page is the gate documentation P-4 §6 slice 3 asks for. It states what
the built code does, what it deliberately does not do, and what a future
training spec must satisfy before the gate can move. It changes no code and
no flag.

## What is built

| Piece | Module | What it does |
|---|---|---|
| Opt-in capture | `src/sabiroute/intelligence/distillation.py` | Records `(redacted prompt, response, model, outcome)` digests into the existing FS-011 outcome store, only for a tenant:route pair the owner opted in. Off by default. |
| Read-only export | `src/sabiroute/intelligence/distillation_export.py` | Builds a chronological export document. Refuses content fields. Writes `labels: null`, `propensities: null`, `training_authorized: false`. |
| Config | `DistillationSettings` in `src/sabiroute/config/models.py` | `training_authorized: Literal[False] = False` — the type makes `true` unrepresentable, not merely discouraged. |

## What is not built, and will not be built here

- **No training.** No ML dependency, no training loop, no fine-tune job.
- **No labels.** The export carries `labels: null`. A label is an outcome the
  gateway observed, never one it inferred.
- **No invented timestamps or propensities.** Rows are ordered by their
  recorded time; an undated row sorts last rather than being given a time.
  Selection propensities are `null` because the gateway does not record them.
- **No gate change.** `training_authorized` stays `false` in code, in config,
  and in every export document.

## The gate

The Phase 13 gate is described in
[`docs/phase13-data-foundation.md`](../../phase13-data-foundation.md). Its
current state, as recorded there:

- **Phase 13.2 closure:** pending — the aggregate dataset-integrity
  acceptance criterion has not passed.
- **Aggregate integrity:** failed — one historical feature/outcome mismatch
  and one outcome without a feature snapshot remain. No historical record was
  repaired or inferred.
- **Phase 13.3 training readiness:** blocked by the integrity mismatch,
  incomplete temporal provenance, no outcome variation, and no available
  chronological split.

P-4 does not move any of these. Capturing more traffic does not repair a
historical mismatch, and an export is not a readiness claim.

## What a future training spec must satisfy

A spec that proposes training must, at minimum:

1. Pass the Phase 13 dataset-integrity gate — every attempt paired with a
   feature snapshot, every outcome matched, no repaired history.
2. Pass the temporal-provenance gate — decision, attempt-start,
   attempt-completion and outcome-recording times all present and ordered.
3. Demonstrate a leakage-safe chronological split, with the split boundary
   recorded in the export.
4. Show observed label variation for the approved target, from normal
   authorized traffic — never from traffic generated to inflate row counts.
5. Record selection propensities, or state explicitly that the evaluation
   design does not need them.
6. Pass a separate human review of dataset coverage and evaluation design.

Until all six hold, `training_authorized` stays `false` and no training code
is added to this repository.

## How to verify the gate is still closed

```bash
grep -rn "training_authorized" src/sabiroute/config/models.py
```

The only declaration is `training_authorized: Literal[False] = False`. The
export document sets it to `false` literally
(`src/sabiroute/intelligence/distillation_export.py`), and the tests in
`tests/test_p4_distillation_export.py` assert it.
