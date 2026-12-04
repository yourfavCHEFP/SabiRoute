# Phase 13.2 natural-observation campaign (designed 2026-12-03, not run)

## Purpose

Grow the routing dataset with honest, naturally occurring owner traffic until
the Phase 13.3 gates can be evaluated. No manufactured failures, no randomised
selection, no synthetic inflation of row counts.

## Source of observations

Only real, authorized SabiRoute traffic through the gateway: the owner's own
requests, whatever policies, routes, and providers they naturally exercise.
No load generator, no probe script, no replayed fixture counts as campaign
data. API-level rejections stay separate from provider-attempt outcomes.

## What is recorded

The existing telemetry path already persists per-decision `pre_routing_features`
(schema 1.1) and ordered `routing_decisions` outcomes on the same logical-request
usage row. The campaign adds no new schema and changes no routing behavior. Each
new request is expected to pass the per-request integrity audit on arrival.

## What is explicitly forbidden

- Sending extra traffic to increase row counts.
- Randomising provider selection or forcing fallback order.
- Deliberately causing provider failures (bad keys, invalid payloads, timeout
  injection) to manufacture outcome variation.
- Backfilling, inferring, or fabricating feature snapshots or timestamps for
historical rows, including the orphan `c43966db-759c-464c-9bd6-39d7c4ae065e`.
- Treating an eligible-but-unselected deployment as a failure or success.
- Training a model on campaign data without a separate owner authorization.

## Cadence and review

Review the read-only audit weekly:

```sh
PYTHONPATH=src .venv/bin/python scripts/audit_routing_dataset.py
PYTHONPATH=src .venv/bin/python scripts/audit_routing_dataset.py \\
  --exclude-pre-instrumentation
```

Track: rows included vs excluded under the scope, outcome variation
(success/failure mix), request-shape breadth (tools, response-format,
multimodal), jointly-eligible decision opportunities, and chronological-split
availability. Preserve legacy integrity issues as issues.

## Promotion criterion

Consider Phase 13.3 only after the scoped audit passes, a leakage-safe
chronological split is possible, observed labels carry useful variation for the
approved target, and the owner separately authorizes training in writing.
Passing the structural checks advances the dataset to human review; it never
authorizes training by itself (`training_authorized` stays `false`).
