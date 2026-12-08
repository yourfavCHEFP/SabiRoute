# FS-012: Shadow evaluation, synthetic harness only

- **Status:** Accepted (2026-12-09, owner)
- **Date:** 2026-12-09
- **Phase:** 43 (L-4, feature 11)
- **Depends on:** phase 23 (A-1 capability evidence and route-decision record), phase 14
  (routing scoring), phase 17 (security and redaction)
- **Precedent:** FS-002 (capability evidence), FS-004 (failure drills)

## Why this exists

Routing changes are currently argued, not measured. A scoring tweak ships because it
looks right, and the only feedback is production traffic — which is the one dataset
that must not be used to tune the router, because tuning on live traffic means
tuning on user prompts.

Shadow evaluation closes that gap with a **synthetic** corpus: fixed prompts with
known-good answers, run against candidate routes off the request path, compared on
pass rate, cost and latency. It is the smallest honest version of feature 11.

## Goals

1. Run a candidate route against a checked-in synthetic corpus, off the live path.
2. Produce a comparison report: pass rate, cost, latency, and `unknown` where a route
   could not be evaluated.
3. Make the corpus and the report reviewable in a pull request.

## Non-goals

- **Replaying captured traffic.** This is the deferred half of feature 11 and it is
  refused by construction (§2.2), not merely discouraged.
- Automatic routing changes. The report informs a human decision; nothing is applied.
- A hosted evaluation service, a leaderboard, or cross-tenant comparison.
- Judging answer quality with a model. Pass/fail comes from deterministic assertions
  in the corpus, not from an LLM grader — a grader is a second unmeasured system.

## 1. The corpus

A corpus is a directory of YAML files, checked into the repository:

```yaml
# harness/eval/corpora/smoke-v1/001-json-extraction.yaml
id: json-extraction-001
prompt: |
  Extract the "id" field from this JSON and return only the value: {"id": "abc-123"}
assert:
  kind: exact
  value: "abc-123"
tags: [extraction, short]
max_cost_usd: 0.01
```

Assertion kinds, all deterministic:

| Kind | Passes when |
|---|---|
| `exact` | Trimmed response equals `value` |
| `contains` | Response contains every string in `values` |
| `regex` | Response matches `pattern` |
| `json_schema` | Response parses as JSON and validates against `schema` |
| `tool_call` | Response contains a tool call with `name` and matching `arguments` |

A corpus file that uses any other assertion kind is refused at load. There is no
`llm_judge` kind and there will not be one in this phase.

## 2. The runner

```
sabiroute eval run --corpus smoke-v1 --route <route-id> [--route <route-id> ...]
sabiroute eval report <run-id> [--json]
```

### 2.1 Off the live path

The runner is a CLI command. It is not reachable from the gateway, not triggered by
traffic, and holds no reference to the request path. A run is started by a human or
by CI, never by a request.

### 2.2 Synthetic only — enforced, not promised

The runner refuses to start when:

- the corpus directory is outside the repository's `harness/eval/corpora/` tree;
- any corpus file declares a `source` other than `synthetic`;
- the corpus contains a field named `captured`, `replay`, `transcript` or `session`;
- `--corpus` points at a path containing a decision-record export.

The refusal is `400 non_synthetic_corpus` with the offending file named. This is the
one rule in the spec that must be impossible to work around by configuration.

### 2.3 Budget

Shadow calls cost real money. A run requires an explicit ceiling:

```yaml
shadow_eval:
  enabled: false
  max_cost_usd: 0        # must be > 0 to run; no default spend
  max_requests: 200
  timeout_s: 120
```

- The runner stops when either ceiling is reached and reports the run as
  `truncated: true` with the number of unrun cases. A truncated run is never
  presented as a complete one.
- `enabled: false` (default) makes `eval run` refuse with `shadow_eval_disabled`.
- A run that would exceed the ceiling before starting is refused, not started and
  abandoned.

## 3. The report

```json
{
  "format": 1,
  "run_id": "ev_01J...",
  "corpus": "smoke-v1",
  "corpus_sha256": "…64 hex…",
  "started_at": "2026-12-09T10:00:00Z",
  "truncated": false,
  "cost_usd": 0.31,
  "routes": [
    {
      "route": "balanced",
      "cases": 40,
      "passed": 34,
      "failed": 4,
      "unknown": 2,
      "pass_rate": 0.85,
      "cost_usd": 0.12,
      "latency_p50_ms": 900,
      "latency_p95_ms": 2400
    }
  ]
}
```

- `unknown` is a separate column and is **excluded from the pass-rate denominator**,
  with the denominator stated in the report. A route that could not be evaluated is
  not a route that failed, and it is not a route that passed.
- `corpus_sha256` pins the corpus, so a report cannot be compared against a corpus
  that has since changed without the change being visible.
- Per-case results are written alongside the report so a failure can be inspected.

## 4. Failure behaviour

| Failure | Outcome |
|---|---|
| Route unreachable for a case | Case counted `unknown`, run continues |
| Route unreachable for every case | Route reported with `unknown: <all>`, pass rate `null`, never `0` |
| Budget ceiling reached | Run stops, `truncated: true`, unrun count reported |
| Corpus file invalid | Run refused before any call is made |
| Non-synthetic corpus | Refused `400 non_synthetic_corpus` |
| Assertion kind unknown | Corpus refused at load, file and kind named |

## 5. What a report may not claim

- It may not rank routes as "better" — it reports pass rate, cost and latency
  separately, and a reader decides.
- It may not be presented as production evidence. The report header carries
  `"evidence": "synthetic"` and every rendering shows it.
- It may not be compared across corpora without both `corpus_sha256` values shown.

## 6. Rollback and flag-off behaviour

`shadow_eval.enabled: false` (default) makes the runner refuse. No corpus is read, no
call is made, no report is written. Removing the feature removes one module, one
corpus directory and one config block.

## 7. Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | Run a corpus against one route | Report with pass/fail/unknown counts |
| 2 | Corpus with `source: captured` | Refused `non_synthetic_corpus` |
| 3 | Corpus outside the corpora tree | Refused |
| 4 | Corpus with a `transcript` field | Refused |
| 5 | Unknown assertion kind | Refused at load, kind named |
| 6 | Route unreachable for all cases | `unknown` = all, pass rate `null`, never `0` |
| 7 | Budget ceiling reached | `truncated: true`, unrun count reported |
| 8 | `max_cost_usd: 0` | Run refused before any call |
| 9 | Flag off | `shadow_eval_disabled` |
| 10 | Report rendering | `evidence: synthetic` shown |
| 11 | Corpus edited after a run | `corpus_sha256` mismatch visible on comparison |
| 12 | Full suite | No regression |

## 8. Build slice

One slice, phase 43. Estimated 10 days (phase map): corpus format and loader (2),
runner and budget enforcement (3), assertion kinds (2), report and rendering (2),
tests (1).

## 9. Decisions taken in this spec (owner-overturnable)

- **D-1:** Synthetic corpora only; captured traffic is refused by construction.
- **D-2:** Assertions are deterministic; no LLM grader.
- **D-3:** A run requires an explicit cost ceiling; there is no default spend.
- **D-4:** `unknown` is excluded from the pass-rate denominator and the denominator
  is always stated.
- **D-5:** A truncated run is never presented as complete.
- **D-6:** Reports never rank routes; they report three numbers and stop.

## Approval

Accepted by the SabiRoute owner on 2026-12-09. The verbatim acceptance is recorded
in `docs/planning/APPROVALS.md` under "FS-012 (shadow evaluation)".

Approved by: SabiRoute owner Date: 2026-12-09 Conditions: none.
