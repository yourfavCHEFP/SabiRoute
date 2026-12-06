# Tier B reopened — slice 1 evidence (2026-12-06)

The owner accepted `TBR-01`…`TBR-05` (see `docs/planning/APPROVALS.md`). This page
records what slice 1 of each spec actually built. Slice 2 of each needs another
owner decision; none of it is implied here.

| Spec | Built | Still not built |
|---|---|---|
| TBR-01 free-tier rankings | `freepool/rankings.py`, `sabiroute free-tiers --input FILE`, 8 tests | UI, live probes, routing use |
| TBR-02 console insights | `api/insights.py`, `GET /admin/insights`, 4 tests | New frontend, dialogs, memory |
| TBR-03 tool-call firewall | `security/tool_firewall.py`, 5 tests | MCP/A2A/ACP server, gateway wiring |
| TBR-04 batch jobs | `jobs/batch.py` bounded state machine, 5 tests | Worker, persistence, HTTP |
| TBR-05 fleet boundary | 2 boundary tests, no code | Fleet product stays in the harness plane |

## Honest scope

- The gateway chat path is unchanged except for one **read-only** admin route.
  No tool call is filtered, no batch job is executed, and no fleet code exists.
- Rankings read a recorded probe JSON file. `NO_CREDENTIAL` stays `unprobed`;
  `ERROR_*` never counts as `SUPPORTED`. No current health claim is made.
- The insights endpoint reports declared implementation state, not a claim that
  filtering is active.

## Evidence

`ruff check src tests` clean; `mypy src` clean; full pytest run is reported in
the PR that carries this slice. Environment-gated Redis/PostgreSQL tests remain
skipped when those URLs are unset; no contract test is skipped.
