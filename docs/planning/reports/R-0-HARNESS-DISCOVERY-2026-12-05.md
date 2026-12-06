# R-0 harness discovery (read-only) — 2026-12-05

Phase 29 / FS-007 precondition. Read-only: no source file, test, config or lockfile was changed. No .env file was opened. No harness was run against a provider; no install or login command was run. Spend 0.
Measured at HEAD 28348bd. Method prompt: docs/planning/harness-plane/prompts/21_harness_discovery_for_claude_code.md. Parts A to D are done; Part C was fetched from vendor documentation on 2026-12-05.

## Summary

The model plane is a strong base for harness seats. Keys are SHA-256 digests with a project id, per-key budgets and rate limits exist, and every request writes a durable usage row keyed by key_id and project_id. Three gaps decide the R-1 shape: API keys have no expiry and no permission-scope field, so an ephemeral model-plane-only seat key needs new columns and a migration; there is no GET /v1/models route and no per-key model allow-list; and the console script has no subcommands, so harness and seat commands are new surface. The local machine can host the two reference harnesses (Claude Code 2.1.337 and Codex CLI 0.173.0); OpenCode, Aider, Gemini CLI and Goose are not installed. Codex requires the OpenAI Responses wire API, so its manifest depends on phase 26's Responses surface, not only on the Anthropic route.

## Part A — SabiRoute code

| # | Question | Finding | Tag |
|---:|---|---|---|
| 1 | Key creation, storage, revocation, expiry, project, scope | Create hashes SHA-256 and stores key_hash + project_id (security/keys.py:394-395, ApiKeyRecord keys.py:20-30). get/revoke/rotate are on the store (keys.py:301-320). No expires_at on API keys: the only expires_at in the key tables is on SabiChat sessions (security/store.py:788, 479). ApiKeyRecord has no scope list; metadata is free-form (keys.py:30). | [Verified] |
| 2 | Budgets and rate limits | ApiKeyBudget carries daily/monthly token and USD ceilings (keys.py:55-60). Admin routes set/read/delete them per key (api/admin.py:455, 480, 503). Rate limits are per key (admin.py:332-384). A seat key can therefore reuse these with no new mechanism, if seats get their own key ids. | [Verified] |
| 3 | Telemetry record fields and seat id | RequestUsageEvent carries request_id, key_id, project_id, alias, final deployment, status, tokens, failure category, estimated and actual cost USD, routing decisions and pre-routing features (keys.py:105-125). No seat column exists. A seat id would ride either in API-key metadata or as a new nullable column. | [Verified] |
| 4 | Virtual models and per-key listing | Route policies are loaded as config (README.md:329 "Six route policies loaded and validated at startup"); policy_version lives in config/models.py:70. There is no GET /v1/models route: the only model route is POST /v1/chat/completions (api/completions.py:300). No per-key model allow-list was found. | [Verified] for routes; [Verified] absence on the surface checked |
| 5 | Capability evidence, unknown state | capabilities.py models support as bool or "unknown" (capabilities.py:27) and computes the missing set (capabilities.py:54-59). README.md:349 states unknown never counts as verified support. | [Verified] |
| 6 | CLI and admin auth | The console script is sabiroute = sabiroute.main:main (pyproject.toml:62-63). main() runs uvicorn and rejects every argument except -h/--help (main.py:193-206), so there are no harness or seat subcommands. Admin routes are separated from client routes by require_admin_key vs require_client_key (security/auth.py:103, 66). | [Verified] |
| 7 | Test infrastructure | tests/conftest.py provides StubLiteLLMClient (conftest.py:557, 607) with stub completions and injected failures (conftest.py:430-452). Redis is addressed by env var in tests (conftest.py:1971); the documented suite skips Redis/PostgreSQL integration when those env vars are unset (RE-VERIFICATION-2026-12-05.md claim g). A conformance runner can reuse the stub client. | [Verified] |
| 8 | Where a harness package goes | src/sabiroute/ contains api, config, chat, freepool, intelligence, monitoring, providers, request_transform, routing, security, utils. src/sabiroute/harness/ is the natural sibling and would import security.keys, security.budgets, config.models and api.admin conventions. | [Inference] |

Two code facts change FS-007's assumptions:

- FS-007's base commit note says "re-verify in R-0"; at HEAD the base is 28348bd, not the 9f162de recorded in FS-007:6.
- request_transform/ holds only __pycache__ at HEAD (zero tracked source files), matching RE-VERIFICATION claim (e). Any R-1 design that assumes a transform pipeline must restore it first.

## Part B — this machine (read-only)

| Tool | Present | Version | Notes |
|---|---|---|---|
| claude | yes, /opt/homebrew/bin/claude | 2.1.337 | |
| codex | yes, /opt/homebrew/bin/codex | codex-cli 0.173.0 | |
| opencode | no | — | install before claiming OpenCode compatibility |
| aider | no | — | |
| gemini | no | — | |
| goose | no | — | |
| tmux | yes, /opt/homebrew/bin/tmux | 3.8 | |
| node | yes, /opt/homebrew/bin/node | v26.13.1 | |
| python3 | yes, miniforge3/envs/ml/bin/python3 | 3.11.16 | |

[Verified] via command -v and --version, 2026-12-05.

## Part C — harness endpoint settings from official docs

Fetched 2026-12-05 from the vendors' own documentation.

| Harness | Base URL setting | Credential | Config location | Model selection | Tag |
|---|---|---|---|---|---|
| Claude Code 2.1.337 | ANTHROPIC_BASE_URL | ANTHROPIC_AUTH_TOKEN (sent as Bearer) or ANTHROPIC_API_KEY (x-api-key) | ~/.claude/settings.json env block, or shell; CLAUDE_CONFIG_DIR overrides the config directory | ANTHROPIC_MODEL; --model overrides | [Verified, code.claude.com/docs/en/env-vars and /docs/en/llm-gateway-connect, fetched 2026-12-05] |
| Codex CLI 0.173.0 | [model_providers.<id>] base_url, selected by model_provider | env_key names the env var holding the key | ~/.codex/config.toml or CODEX_HOME/config.toml. Project .codex/config.toml may NOT set model_providers | model = "<id>" plus model_provider | [Verified, learn.chatgpt.com/docs/config-file/config-reference, fetched 2026-12-05] |
| OpenCode | providers.<id>.settings.baseURL in opencode.jsonc | providers.<id>.env lists env var names | opencode.jsonc | providers.<id>.models | [Verified, opencode.ai/docs/providers, fetched 2026-12-05] |

Two consequences change the plan:

1. **Codex requires the OpenAI Responses wire API.** Its provider block takes wire_api, and current Codex versions require “responses” rather than chat/completions. So the Codex manifest (phase 32, R-2b) depends on phase 26's Responses surface (M4), not only on Anthropic Messages. [Verified against the config reference; the exact supported values should be re-checked against the installed binary's own config schema before coding.]
2. **Codex provider settings cannot live in project config.** A seat needs its own CODEX_HOME, or a user-level config per seat, which matches FS-008's isolated-homes design and gives R-2 a concrete mechanism. [Verified from the project-scope note in the same reference.]

Claude Code note: as of v2.1.196, Remote Control is disabled when ANTHROPIC_BASE_URL points anywhere other than api.anthropic.com. That affects how a person watches a gateway-connected session, not model traffic. [Verified, same env-vars page]

## Part D — decisions

**Supervisor transport: PTY, with tmux as the human-attach surface.** FS-008 needs per-seat stdin injection, clean process-group teardown, and a durability record. A PTY owned by the supervisor gives direct teardown and exit-code capture; tmux adds its own server lifecycle that the supervisor would have to track. tmux remains useful for a person watching a seat.

**Effort revisions (builder estimates, ideal days):**

| Item | Map | Revised | Why |
|---|---:|---:|---|
| R-1 manifest v1 | 8-12 | 8-12 | manifest validation already prototyped (19 tests passing) |
| R-2 seats | 10-15 | 12-17 | key expiry, scope column, migration, and seat-scoped admin routes are new |
| R-2b Claude+Codex manifests | 3-5 | 5-8 | Codex needs Responses (phase 26 M4) and a per-seat CODEX_HOME; OpenCode is not installable for a test |

**Contradictions between documents and code:**

1. FS-007:6 base commit 9f162de vs HEAD 28348bd.
2. FS-007 and ADR-001 assume a request_transform package; HEAD has only .pyc files.
3. HARNESS_PLANE_SCOPE says OpenCode works over the existing chat route; no conformance test exists and OpenCode is not installed.
4. FS-007 promises ephemeral seat keys; the key table has no expiry and no scope column today.
5. FS-001's milestone order puts tools (M2) before verifying Codex requirements (M3). Codex actually needs the Responses surface (M4), so the Codex manifest must follow M4.

## Proposed document corrections (not applied)

- FS-007:6: change the base commit to 28348bd.
- FS-007 and ADR-002: list "API-key expiry + scope" as new schema work inside H2.
- FS-007: record that GET /v1/models is a phase 26 deliverable, not existing.
- HARNESS_PLANE_SCOPE: qualify the OpenCode sentence as untested.
- FS-001 and PHASE_MAP phase 32: record that Codex depends on M4 (Responses), and that a seat uses its own CODEX_HOME because project config cannot carry model_providers.

## Tags

- [Verified] every file:line and command output above.
- [Inference] PTY recommendation and effort revisions; no supervisor prototype was built tonight.
- [Unverified] Part C and any harness behaviour not exercised locally.
