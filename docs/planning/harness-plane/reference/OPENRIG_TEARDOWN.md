# OpenRig teardown (evidence-based)

**Evidence base.** Shallow clone of `github.com/mvschwarz/openrig` at commit `be696ea4c254dd9367f967cdb9e1d6c7ea4ae937` (committed 2026-11-26 23:17 -0800), inspected 2026-11-27. Read: `README.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `SECURITY.md`, `docs/reference/harness-runner-contract.md`, `docs/reference/community-harness-presets.md`, `packages/daemon/src/domain/runtime-adapter.ts`, the adapters directory listing, and the package manifests. **Not read:** most of the 200 database migrations, the TUI and UI code, the tests, the changelog. GitHub API statistics (stars, forks) were not retrievable (rate limited); popularity is **unknown** here.

Tags: **[Verified]** = seen in the cloned files (path given), **[Inference]** = my reasoning, **[Unverified]** = not checked.

## 1. What it is
- Tagline idea (README): a harness wraps a model, and a rig wraps your harnesses. It runs and coordinates teams of coding agents ("seats") from a YAML spec: launch, snapshot and restore, messaging and queues, a TUI, and an MCP server. [Verified: README, ARCHITECTURE]
- Local architecture: a daemon (HTTP server built on Hono, SQLite via better-sqlite3, tmux for terminals), a `rig` CLI, a TUI, and an MCP server. Requires Node `^22.14 || ^24`, tmux, and macOS, Linux or WSL2. [Verified: ARCHITECTURE, package.json files, README]
- It needs a signed-in Claude Code or Codex for its built-in "kernel" harnesses. [Verified: README]
- Version and activity: CLI package 0.7.24 at this commit; a very active repository (200 migration files, 104 CLI command files, 2,268 test files in the tree). [Verified: file counts, package.json]
- License: **Apache-2.0**; no `NOTICE` file at the repository root. [Verified]

## 2. How harnesses plug in
- **Runtime adapter interface** in the daemon with six methods (identify the runtime, list installed, project config, deliver startup, launch, check readiness). Built-in adapters: `claude-code`, `codex`, `pi`, `omp`, `terminal`, `stub`. Adding a built-in harness needs a code change in TypeScript. [Verified: ARCHITECTURE, runtime-adapter.ts, adapters listing]
- **Community harness presets:** one small YAML file per harness (`format: 1`, `command`, `maintainer`, `limits`, optional `launch_result`, `names_conversation`, `resume`, `startup_assisted`, `first_input`, `runner`, `passes_model`, `launch_wrapper`). The command is typed into the seat's tmux pane; shell syntax in the command is refused; unknown fields are refused; built-in names are reserved. [Verified: community-harness-presets.md]
- Example community presets shipped as documentation: `agy`, `cursor`, `dsh`, `hermes`, `omo`, `openclaw`, `openshell`, `pi-tui`. [Verified: directory listing]
- **Runner contract:** a declared runner can report a seat's activity and relay permission requests. [Verified: harness-runner-contract.md]
- The roadmap lists "more harnesses: working out one way for any coding-agent CLI to plug in" as an open design discussion. [Verified: ROADMAP.md]

## 3. What a plain community harness does and does not get
From the presets reference [Verified]:
- Launch: yes (process check only; ready means something other than a shell runs in the pane).
- Activity: **partly**, read from the screen only; a quiet screen reads `unknown`, never idle.
- Approvals: **no**. They stay in the harness's own pane.
- Cancel: **no** for a plain preset.
- Identity and resume: only if the preset declares them.
- **Not placed:** guidance, skills and startup files, **and the model.** The model is set in the harness's own configuration, or through `passes_model` for a cooperating launcher.

## 4. Models and cost
- OpenRig does not provide a model plane. Each harness uses its own provider login and its own model configuration. [Verified: README requirements; presets doc "Not placed: ... the model"]
- It tracks context usage and usage samples, and records OpenRouter charges for Pi seats (migrations `107_pi_usage_entries`, `108_pi_usage_charges`; `openrouter-charge.ts`). [Verified: file names]
- I did not find a cross-harness cost ledger keyed to a model gateway, and I did not search exhaustively. [Inference]

## 5. Permissions and configuration posture
- `rig` writes configuration for harnesses: `~/.claude.json`, skills under `~/.claude`, `$CODEX_HOME/config.toml`, project `.claude/settings.local.json`, `.mcp.json`, managed blocks in `CLAUDE.md` / `AGENTS.md`, and `~/.tmux.conf`. [Verified: SECURITY.md]
- README states OpenRig does not guarantee it can preserve or roll back these files and tells users to back them up first (README line 73). [Verified]
- Defaults: the operator ("kernel") Codex seat runs with full access and no approval prompts (`-s danger-full-access -a never`, README line 69). Team seats default to Claude `acceptEdits` and Codex `workspace-write` unless a policy or profile applies (README lines 265 to 285). [Verified]

## 6. Strengths to respect
Mature team coordination (queues, messaging, handover, restore), real activity hooks for Claude and Codex, approval relay, an execution-platform concept for sandboxes, a large test suite, and an active maintainer. **Do not try to out-build it on orchestration breadth.** [Inference]

## 7. Gaps relative to the SabiRoute thesis
| ID | Gap | Evidence | Opportunity |
|---|---|---|---|
| G1 | No unified model plane; harness login and model config are per harness | README; presets doc | SabiRoute is a model plane: any model in any harness through one endpoint |
| G2 | Community harness support is graded and lighter (screen-based activity, no approvals, no model, no guidance placement) | presets doc | A richer, testable manifest and **wire-level telemetry** that needs no harness cooperation |
| G3 | "One way for any CLI to plug in" is still a design discussion | ROADMAP | Ship a concrete manifest spec with a conformance suite |
| G4 | Invasive global config writes, no rollback guarantee | README, SECURITY.md | Per-seat isolated homes, a change journal and undo |
| G5 | Permissive defaults for the operator seat | README | Least-privilege default; explicit, recorded escalation |
| G6 | Cost visibility limited to usage samples and Pi/OpenRouter charges | file names | Per-seat cost ledger with provenance from the gateway |
| G7 | Heavy runtime stack for a Python gateway project (Node, tmux, SQLite daemon) | package.json | A thin Python supervisor inside SabiRoute; interop with OpenRig rather than a rewrite |

## 8. Legal and licensing notes (not legal advice)
- Apache-2.0 permits reuse, modification and redistribution, including inside an MIT project, if you keep the license text, mark changes, and retain any notices in files you copy. It grants no trademark rights: do not use the OpenRig name or branding. [Verified license text; general knowledge of the license]
- Recommended stance: write an independent Python implementation from the public behavior and documentation. Reading Apache-2.0 source for ideas is allowed. If any code or specification text is copied, keep the Apache headers and add a `NOTICE` entry.

## 9. What this means for the plan
Do not rebuild OpenRig. Build the layer it lacks (**model plane + harness manifest + wire telemetry + safe config isolation**), a thin seat supervisor, and **interop** so OpenRig users can adopt SabiRoute as their model plane. See `../HARNESS_PLANE_SCOPE.md` and `../ADR-002_harness_plane_architecture.md`.
