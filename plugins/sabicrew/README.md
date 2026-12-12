# SabiCrew

SabiRoute's connector plugin for external coding harnesses — **OpenCode,
Claude Code, and Codex**. A *seat* is an isolated home for one harness run:
its own config, credentials (an ephemeral, budgeted seat key), journal, and
gateway route, so a harness never touches your provider keys directly.

SabiCrew is registered like any external plugin:

- Entry point: `sabicrew = sabiroute.harness.plugin:sabicrew_plugin`
  (group `sabiroute.harness_plugins`, API version 1)
- Console script: `sabicrew`
- Built-in harness manifests: `src/sabiroute/harness/manifests/`
  (`claude-code`, `codex`, `opencode`)

## See your seats

```bash
sabicrew ps                                   # how many seats, by state
sabicrew ps --json                            # machine-readable + summary
sabicrew logs <seat-name>                     # seat output (degraded-safe)
```

Or open the gateway dashboard: enable `harness_plane.enabled: true` and
`seat_dashboard.enabled: true`, start `sabiroute`, then visit
`http://127.0.0.1:8000/admin/dashboard` → **Seats** (read-only; the CLI acts).

## Create a seat

Dry run first (prints files + launch command, issues nothing):

```bash
sabicrew connect claude-code --model <virtual-model> --print
```

Headless run with a prompt (`--message` requires `--exec`):

```bash
sabicrew connect claude-code --model <virtual-model> --exec --message "hello"
```

## Plugins in this repo

Every plugin lives in `plugins/<name>/` with this layout:

```
plugins/<name>/
  README.md          what it is, how to install/use it
  plugin.json        name, version, api_version, cli_command, description
  CHANGELOG.md       per-plugin history
  releases/          one note per version: releases/vX.Y.Z.md
```

List everything (installed entry points **and** folder-only plugins):

```bash
sabiroute plugins
sabiroute plugins --json
```

## Releases

One GitHub Release per plugin version, backed by `releases/vX.Y.Z.md`
in this folder. See [CHANGELOG.md](CHANGELOG.md) and
[releases/_template.md](releases/_template.md).

## Normative docs

- Plugin boundary: `docs/planning/harness-plane/SABICREW_PLUGIN_BOUNDARY.md`
- Tier roadmap (Tier Factory): `docs/planning/harness-plane/SABICREW_TIER_REGISTER.md`
- Harness Plane specs: `docs/planning/harness-plane/` (FS-007…FS-015, ADR-002…006)
