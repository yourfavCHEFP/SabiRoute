# SabiCrew plugin boundary

Status: accepted boundary for the first extraction slice (2026-12-11);
host contract made plugin-owned in the follow-up slice; gateway
adapters moved to `seat_host.py` with an import-isolation proof.
Implementation: `src/sabiroute/harness/plugin.py`.

## What SabiCrew is

SabiCrew is SabiRoute's connector plugin for external coding harnesses
(OpenCode, Claude Code, Codex). It is **not** a standalone server, not the
SabiRoute dashboard, and not OpenRig. OpenRig is an external reference
system whose concepts (seats, supervisor, team spec) informed the design;
no OpenRig code is embedded.

The initial implementation lives in-tree at `src/sabiroute/harness/` because
seats depend on gateway internals (seat keys, budgets, routing, telemetry).
Physical extraction into a separately distributed package is a later step;
from this slice on, it is loaded and named as a plugin.

## Registration and discovery

- Entry-point group: `sabiroute.harness_plugins`
- Built-in descriptor: `sabiroute.harness.plugin:sabicrew_plugin`
- Console script: `sabicrew` -> `sabiroute.harness.plugin:sabicrew_main`
  (the plugin's own entry point; `sabiroute` remains the gateway server)
- Host inspection: `sabiroute plugins [--json]`
- Host API version: `PLUGIN_API_VERSION = 1`

An entry point in the group may resolve to a `HarnessPlugin`, a zero-arg
factory returning one, or a module exposing `SABIROUTE_HARNESS_PLUGIN` or
`get_harness_plugin()`. Discovery fails closed: a plugin that fails to
load, resolves to the wrong type, has an empty required field, declares an
unsupported API version, or conflicts with another registration of the
same name aborts discovery with `HarnessPluginError`. Silent skipping is
forbidden.

`harness/host.py` owns the plugin's host contract: frozen,
plugin-owned types (`SeatKeyRecord`, `SeatKeyBudget`,
`SeatKeyRateLimit`, `CapabilityResolution`, `CapabilityChecker`,
`HarnessPlaneView`) plus the lazy `seat_cli` dispatch. It imports no
gateway types; gateway-side adapters in `seat_host.py` convert between
the contract and gateway types at the boundary (`seat_cli.py` wires
them; `UnavailableKeyIssuer`'s CLI-error surface stays there). A test enforces that
no other harness module imports gateway internals, and that the
contract types are not gateway re-exports, and importing the plugin
packages in a clean interpreter loads zero non-harness `sabiroute`
modules. Severing `host.py` plus `seat_host.py` is the physical
extraction step.


## Inside the plugin boundary

| Part | Notes |
|---|---|
| Harness manifests, validation, loader, schema | `harness/{model, validator, loader, schema}.py` |
| Isolated seat homes, rendering, journal | `harness/{render, isolation, guidance}.py` |
| Seat service policy | `harness/seats.py`; persistence/key issuance stay host-side protocols |
| Telemetry inference and ledger | `harness/telemetry.py` |
| Conformance runner and badges | `harness/{conformance, badges}.py` |
| Supervisor, team spec, messaging, OpenRig export | `harness/{supervisor, team, messaging, openrig}.py` |
| `seat` CLI surface | `seat_cli.py`, `seat_supervisor_cli.py` |
| Discovery and descriptor | `harness/plugin.py` |

## Outside the boundary (host/gateway)

Authentication and seat-key issuance, budget enforcement in the request
path, capability derivation, routing, persistence stores, the model-plane
HTTP routes, and the gateway dashboard. The seat dashboard panel is a
**gateway** surface that reads plugin state; it is not the plugin.

## Rules for future extraction

1. Nothing inside the boundary may import gateway request-path internals
   beyond the documented host protocols (`SeatStore`, `KeyIssuer`,
   telemetry port, `HarnessPlaneSettings`).
2. The descriptor contract (`HarnessPlugin`, API v1) changes only with a
   version bump and a test.
3. The `sabicrew` console script and `sabiroute seat` must keep invoking
   the same handler, so extraction is a packaging move, not a behaviour
   change.
4. `harness_plane.enabled: false` must keep the plugin fully inert:
   discovery is metadata-only and must not create seats, homes, or keys.
