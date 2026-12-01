# Status board addendum (rows to merge into `docs/planning/README.md`)

Apply with `python3 docs/planning/harness-plane/tools/merge_board.py` (dry run) and `--apply` (backs up the README first, appends once). Rows follow the existing columns: ID | Item | Document | Depends on | Spec accepted | Branch | Status.

| ID | Item | Document | Depends on | Spec accepted | Branch | Status |
|---|---|---|---|---|---|---|
| R-0 | Harness discovery and verification (read-only) | harness-plane/prompts/21 | S0, D1 | n/a | | Not started |
| R-1 | Harness manifest v1: spec, validator, renderer, conformance, OpenCode reference | harness-plane/FS-007 (H0, H1, H4) | R-0, K-1 | No | | Not started |
| R-2 | Seats: keys, budgets, capability gate, wire telemetry, per-seat ledger, `seat connect` | harness-plane/FS-007 (H2, H3, H5) | R-1, A-1, A-2 | No | | Not started |
| R-2b | Claude Code and Codex manifests | harness-plane/FS-007 (H6) | R-2, K-2, K-3 | No | | Not started |
| R-3 | Seat supervisor, isolated homes, journal and undo | harness-plane/FS-008 (outline) | R-2b | No | | Deferred until FS-007 H0-H3 |
| R-4 | Team spec, role guidance, shared memory across seats | harness-plane/FS-008 (outline) | R-3, B-1 | No | | Deferred |
| R-5 | OpenRig interop (export presets, import subset) | harness-plane/FS-008 (outline) | R-3 | No | | Deferred |
| R-6 | Community registry, checksums and conformance badges | later FS | R-1 | No | | Deferred |
| L-6 | Seat messaging and queues (or integrate OpenRig) | later ADR | R-4 | No | | Deferred |
| L-7 | TUI or dashboard | later | R-3 | No | | Deferred |
| L-8 | Sandboxed execution platforms | later ADR | R-3 | No | | Deferred |
| L-9 | Remote hosts for seats | later ADR | R-3 | No | | Deferred |

**Queue order with decision D-07 accepted:** S0, D1, A-1, A-2, A-3, K-1 to K-5, **R-0, R-1, R-2, R-2b**, B-1 to B-3, then R-3 to R-6 and the Later items. If D-07 is rejected, run B-1 to B-3 before R-0.
