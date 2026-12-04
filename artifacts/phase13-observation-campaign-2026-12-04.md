# Phase 13: observation campaign, 240 real gateway requests

Date: 2026-12-04
Scope: `scripts/phase13_observation_campaign.py` (new), Phase 13 dataset audit
Branch: `feat/phase13-observation-campaign` (w11 worktree, based on `ef1c5b5`)

## What this is

A scripted observation campaign that sends real completions through the running
SabiRoute gateway on port 18001, cycling the six aliases that were answering on
this machine, so the Phase 13 dataset accumulates volume, outcome variation and
per-deployment coverage from actual provider traffic rather than from fixtures.

It is **self-generated traffic, not organic user traffic**. It proves the capture
pipeline, the labelling path and the volume; it does not show that the observed
outcomes reflect how real callers use the router. Neither the readiness gate nor
anything downstream should be read as if it did.

## Method

- Transport: `POST /v1/chat/completions` against `http://127.0.0.1:18001`.
- Deployment is pinned by naming a routing alias in `model`. That is what
  produces `routing_policy_id = alias` in the stored decisions.
- Auth: a client key minted for this run via `POST /admin/api-keys` using the
  admin key from the untracked `.env`. Its value is never printed or stored in
  this artifact or in the JSON output.
- Project tag: `phase13-observation-campaign`, so the run's rows are separable
  from the 4 earlier rows (`w2-phase20-e2e`, `phase13-capture-e2e`).
- Rotation: 40 requests per alias across `sabiroute-groq`, `sabiroute-cloudflare`,
  `sabiroute-openrouter`, `sabiroute-nvidia`, `sabiroute-cohere`,
  `sabiroute-pollinations`; 2.5 s between requests; 120 s timeout; 32 max output
  tokens; prompt drawn from a fixed short-prompt list.
- `sabi_route_request_type` alternates between unset and `chat`. `coding_agent`
  is deliberately **not** used: every deployment declares its coding capability
  `unknown`, so those requests 503 with no eligible candidate. That is a router
  refusal, not a provider observation, and storing it would put a fabricated
  minority-outcome label in the dataset. An earlier 5-request smoke run used it
  and produced exactly one such 503; that is why it was removed.

Started `15:43:37Z`, finished `16:17:53Z` (34 min 16 s).

## Result (VERIFIED BY RUNTIME)

Campaign driver's own record (`/tmp/phase13_campaign.json`):

- 240 sent, **235 success, 5 failure**
- per alias: groq 39/1, cloudflare 39/1, openrouter 39/1, nvidia 40/0,
  cohere 39/1, pollinations 39/1
- latency: p50 1.88 s, p95 21.0 s, max 120 s
- the 5 driver failures: 3 transport timeouts at the 120 s cap
  (`non_json_body`), 2 HTTP 502

Stored rows in `sabiroute_request_usage` for project
`phase13-observation-campaign`: **246** (15:35 to 16:17 UTC). That is more than
the 240 this script sent because the earlier smoke runs share the project tag.
Statuses: 240 x 200, 5 x 502, 1 x 503 (the `coding_agent` smoke request).

Note the discrepancy between driver and database on the failure split (3
timeouts / 2 x 502 versus 5 x 502 in the table): the router records a gateway
timeout as 502 to the caller, which is the correct client-facing status. The
audit's own classification is the authoritative one and reports
`{"server": 2, "timeout": 3}`, with
`transport_failures_not_inferred_as_timeouts: 0` - i.e. the three timeouts were
explicitly evidenced, not guessed from a dropped socket.

## Phase 13 readiness audit on this dataset (VERIFIED BY RUNTIME)

`scripts/audit_routing_dataset.py --exclude-pre-instrumentation`, exit 0.

- **status: `READY_FOR_HUMAN_REVIEW`**, `blockers: []`,
  `training_authorized: false`
- scope: 250 rows read, 249 included, 1 excluded (pre-instrumentation, the
  2026-12-03 row), required schema `1.1`
- logical requests 249, provider attempts 249, labelled attempts 249,
  unlabelled 0, unfinished requests 0
- outcomes: 244 success / 5 failure, **2 distinct observed outcomes**
- observations per deployment: groq 44, openrouter 43, cloudflare 41, cohere 41,
  nvidia 40, pollinations 40 - **6 deployments**
- chronological split: 200 training / 49 evaluation logical requests
- temporal provenance: 249/249 verified, 0 unknown
- feature snapshots: 249 present, 0 missing; schema 1.1 on all 249

## The adequacy gate, and where it actually lives

This is the part that mattered most, and it was not what the 2026-12-04 scorecard
said. `SampleAdequacyPolicy` is **not on `main`**: the commit that adds it
(`c7b3961`) was pushed to the PR #36 branch after PR #36 merged, so
`git merge-base --is-ancestor c7b3961 origin/main` is false and
`git grep SampleAdequacyPolicy origin/main` finds nothing. Trunk therefore
reports `configured: false` not because nobody wrote a threshold but because the
threshold never landed. It is reopened as PR #42 (8 tests pass).

A first 48-request top-up ran after the campaign (all 48 succeeded) to clear the
evaluation floor, which the campaign alone missed by one row. Live gate result on
297 rows, `--fail-on-inadequate`, exit 3:

| floor | observed | required | passed |
|---|---|---|---|
| training logical requests | 238 | 150 | yes |
| evaluation logical requests | 59 | 50 | yes |
| distinct outcomes | 2 | 2 | yes |
| selected deployments | 6 | 3 | yes |
| minority-outcome attempts | 5 | 15 | **no** |

So four of five floors pass and exactly one fails, for an honest reason: only 5
attempts failed. Clearing 15 minority-outcome attempts requires 10 more real
failures, and those cannot be manufactured without also manufacturing the labels
the dataset is supposed to carry. That is the precise remaining Phase 13 gap.

## The honest limits of this result

1. **Self-generated traffic.** See above. Volume and structure were produced on
   purpose; the natural failure rate of real usage is not measured here.
2. **Minority outcomes are thin and clustered.** 5 failures in 297 rows is
   ~1.7%, against a gate that requires 15 minority-outcome attempts. That is the
   one floor still failing. Worse than the count, the failures cluster in one
   4-minute window (index 82-85) where the whole run stalled at 78-93 s per
   request. Read that window as one upstream incident affecting several
   providers, not five independent failure events - so even "5" overstates the
   diversity of what was observed.
3. **Candidate sets are degenerate by construction.** Pinning the alias means
   247 of 249 decisions had a candidate set of size 1 and 2 had size 2.
   `selection_bias.selection_imbalance_detected: true` and
   `unselected_candidates_have_counterfactual_outcomes: false`. This dataset
   cannot support comparing routing strategies; it can support capturing,
   labelling and auditing.
4. **Three features are 100% missing**: `selection_propensity`,
   `experiment_id`, `context_size_requirement`. Expected for alias-pinned
   traffic on the `priority-v1` strategy, and reported by the audit rather than
   hidden.
5. **Six of fourteen deployments.** The eight provider-blocked aliases
   (openai, gemini, together, deepinfra, kimi, minimax, huggingface, cerebras)
   cannot contribute until they are funded or keyed - owner action, unchanged
   from the 2026-12-04 re-probe.

## What this does and does not change

Phase 13 stays **In progress**. What changed: the dataset went from 4 rows to 297,
now with 6 deployments, 2 outcomes, 238 train / 59 eval, schema 1.1 and verified
temporal provenance on every row, and the readiness screen returns
`READY_FOR_HUMAN_REVIEW` with no blockers before the adequacy policy is applied.
With the gate applied (PR #42) it is `BLOCKED` on one floor only: 5 minority-outcome
attempts against 15 required. That is a screening verdict and explicitly not
approval to train; `training_authorized` remains false and Phase 13.3 is untouched.

## Reproduction

Gateway on `:18001` with migrations applied against the `sabiroute-postgres`
container on `127.0.0.1:15432`, then:

```
set -a; . <repo>/.env; set +a
DATABASE_URL="${DATABASE_URL/127.0.0.1:5432/127.0.0.1:15432}" \
PYTHONPATH=src:. .venv/bin/python scripts/phase13_observation_campaign.py \
  --requests 240 --delay 2.5 --output /tmp/phase13_campaign.json
PYTHONPATH=src:. .venv/bin/python scripts/audit_routing_dataset.py \
  --exclude-pre-instrumentation
```
