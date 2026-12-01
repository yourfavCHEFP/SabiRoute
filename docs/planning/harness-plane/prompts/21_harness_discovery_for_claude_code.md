# Prompt: R-0 harness discovery (read-only), for Claude Code

Run from a clean worktree on the branch you chose. Output: `docs/planning/harness-plane/discovery/R0-discovery.md`. It changes no code. Harness binaries are only asked for their version and help text.

```
ROLE
You are a read-only investigator. Follow CLAUDE.md. Do NOT change any source file, test, config, lockfile or global setting. The only file you may create is docs/planning/harness-plane/discovery/R0-discovery.md. Do not read .env files. Do not run any harness against a real provider; do not run `install` or `login` commands.

READ FIRST
docs/planning/README.md, docs/planning/harness-plane/README.md, HARNESS_PLANE_SCOPE.md, ADR-002_harness_plane_architecture.md, FS-007_harness_connect.md, HARNESS_MANIFEST_SPEC_v1.md, reference/HARNESS_COMPAT_MATRIX.md.

PART A: SabiRoute code (answer with file:line evidence)
1. Keys: how are client and admin keys created, stored (hashed?), scoped and revoked? Is there expiry? Can a key carry a project and a scope list? What would a short-lived, model-plane-only key need?
2. Budgets and limits: where are per-key budgets and rate limits enforced? Can they be set per key at creation time?
3. Telemetry: what fields does a request record hold? Is there a key or project id that could carry a seat id? Where are token counts and cost values (and their provenance, if any) stored?
4. Virtual models: where are they defined? Is there a way to list the ones a key may use (needed for GET /v1/models)?
5. Capability evidence: what exists today for tools, streaming and context-window evidence per deployment? Is "unknown" represented?
6. Admin API and CLI: is there a `sabiroute` CLI or a click/typer entry point? Where would `harness` and `seat` commands live? How are admin routes authenticated?
7. Tests: how are disposable PostgreSQL and Redis provided? Is there a stub upstream or fake LiteLLM stream to reuse for the conformance runner?
8. Where should a `sabiroute/harness/` package go, and what imports would it need?

PART B: this machine (read-only commands only: `--version`, `--help`)
For each of claude, codex, opencode, aider, gemini, goose, tmux, node, python3: is it installed, which version, and where does it read its configuration (from `--help` or documented defaults; do not open config files that may contain secrets)? Note which accept a custom base URL according to their own help text.

PART C: harness facts to verify from current official documentation (web allowed for docs only)
For Claude Code, Codex CLI and OpenCode: the exact setting names and file locations for a custom endpoint, API-key handling, model selection, config-directory override variables, permission flags. Record the URL and retrieval date for each fact. Update each row of reference/HARNESS_COMPAT_MATRIX.md as a proposed correction (do not edit that file).

PART D: decisions
Recommend tmux or PTY for the future supervisor, with criteria from FS-008. List contradictions between the Harness Plane documents and the code. Revise the effort estimates for R-1, R-2 and R-2b with confidence levels.

RULES
- Tag claims [Verified] (file:line, command output or URL with date), [Inference] or [Unverified]. If you cannot determine something, say so.
- Never print secrets or environment variable values.

OUTPUT
Write docs/planning/harness-plane/discovery/R0-discovery.md with parts A to D, a one-paragraph summary at the top, and a list of proposed document corrections. Reply with the summary and the path.
```
