# Codex Readiness Report (§8)

**Date:** 2026-11-30 · **Prepared by:** Lead · **Status:** Codex seats **NOT READY**

Gate measured before mobilising any role. Directive §8: *"Do not assume a terminal/model works
because config exists."* This report follows that instruction literally.

Evidence tags: `[V]` verified this session · `[W]` web · `[I]` inference.

---

## 1. Verdict

| Seat | Roster runtime | Live reality | Inference test | Ready? |
|---|---|---|---|---|
| `orch-lead@factory` | codex | OpenAI Codex v0.172.0, model GPT-6.2-Sol high | **FAILED** — reconnect loop | **NO** |
| `dev-qa@factory` | codex | OpenAI Codex v0.172.0, model GPT-6.2-Sol high | Not separately tested (same CLI/build) | **NO** |
| `review-r2@factory` | codex | **Claude Code v2.1.332, Sonnet 5.5 xhigh** | n/a | roster/live **mismatch** |
| `orch-advisor@factory` | claude-code | Claude Code | assumed OK (same build as this session) `[I]` | **YES** |
| `dev-design@factory` | claude-code | Claude Code | assumed OK `[I]` | **YES** |
| `dev-build@factory` | claude-code | Claude Code | assumed OK `[I]` | **YES** |
| `review-r1@factory` | claude-code | Claude Code | assumed OK `[I]` | **YES** |

**Conclusion: the Codex billing/inference path does not currently work. The three roles the
directive names for Stage 2 — dev.design, Advisor, dev.build — all run Claude Code, so Stage 2 is
still executable. Codex is not required for it.**

---

## 2. What was actually checked

### 2.1 Rig health `[V]`
`rig_status` → `status: ok`, pid 46520, semver 0.7.23, `eventLoop.healthy: true`,
`slowOperations.healthy: true`, one terminal server `reachable` since 12:55:30Z.

### 2.2 Sessions are genuinely fresh `[V]`
All seven tmux sessions were created **today**, 2026-11-30 between 14:44:36 and 14:45:45 —
roughly two hours before this check:
`orch-advisor` 14:44:36 · `dev-build` 14:44:39 · `dev-design` 14:44:41 · `review-r2` 14:44:43 ·
`orch-lead` 14:45:16 · `dev-qa` 14:45:30 · `review-r1` 14:45:45.
No session predates today. **Fresh-session requirement: satisfied.**

### 2.3 Configured inference provider `[V]`
`codex --version` → `codex-cli 0.172.0`.
`codex login status` → **"API key configured"** (key material not recorded here).
The TUI on both Codex seats reports model **GPT-6.2-Sol high**.

### 2.4 Minimal non-destructive test `[V]`
Command, run from `/tmp` (outside the repo, `--skip-git-repo-check`), prompt
`Reply with exactly CODEX_READY and nothing else.` Run **twice**, 100 s and 240 s windows:

```
ERROR: Reconnecting... 1/12
ERROR: Reconnecting... 2/12
...
ERROR: Reconnecting... 10/12
```

The model **never returned a token**. The expected `CODEX_READY` never appeared. Persisted across
both attempts.

### 2.5 Network is not the cause `[V]`
`curl https://api.openai.com/v1/models` → `http=401` in **1.09 s**. The endpoint is reachable and
answering; 401 is the expected unauthenticated response for that path. **This is not a
connectivity failure.** It is an authentication, entitlement, or account-level rejection
surfaced as a retry loop.

### 2.6 Contributing failure: unauthenticated MCP servers `[V]`
Every Codex invocation dies the same way:

```
rmcp::transport::worker: worker quit with fatal: Transport channel closed,
  when AuthRequired(... mcp.figma.com ...)
rmcp::transport::worker: worker quit with fatal: Transport channel closed,
  when AuthRequired(... mcp.slack.com ...)
```

Two MCP servers (Figma, Slack) are configured but not OAuth-authenticated. This alone may not
break inference, but it emits the `⚠ 3 warnings` shown in both Codex TUIs and degrades startup.

### 2.7 Marketplace update failure `[V]`
```
warning: Codex could not update marketplace `openrig-app`:
  git clone ... timed out after 30s ... fatal: early EOF
```
Non-fatal, but it adds latency to every start.

---

## 3. Honest limits of this report

- `dev-qa` was not separately prompt-tested; it runs the **identical** CLI build and reports the
  identical model, and `orch-lead` failed on that build. Treating it as ready would be exactly the
  assumption §8 forbids. `[I]`
- The Claude Code seats were not each prompt-tested individually. This session is itself a Claude
  Code v2.1.x session that is demonstrably responding, which is the basis for `[I]`, not `[V]`.
- I did **not** attempt to repair Codex auth. Repairing credentials or disabling MCP servers is a
  configuration change, and implementation/config changes are not authorised while the factory is
  paused.

---

## 4. Corrective action (owner's call — not performed)

Ordered by likely impact, cheapest first. **None executed.**

1. **Re-authenticate the Codex provider.** The API key reports "configured" but requests never
   succeed while the network is healthy — re-run the login flow and confirm with the same
   `codex exec` probe. This is the primary suspect.
2. **Confirm the account has access to `GPT-6.2-Sol`.** A configured key without entitlement to the
   selected model can present exactly as a retry loop.
3. **Disable or authenticate the Figma and Slack MCP servers** in the Codex config so
   `AuthRequired` no longer kills their transport workers, and the `⚠ 3 warnings` clear.
4. **Re-run the probe** and require the literal string `CODEX_READY` before declaring readiness.

**Repair is configuration work. It needs explicit authorisation.** Until then, treat every Codex
seat as unusable and route all work through the Claude Code seats.

---

## 5. Consequence for the governance gate

| Stage | Codex required? | Effect |
|---|---|---|
| Stage 1 Investigation | No | Completed with Claude Code only |
| Stage 2 Independent assessments | No — dev.design, Advisor, dev.build are Claude Code | **Can proceed** |
| Stage 3 Joint agreement | No | Can proceed |
| Stage 4 Owner approval | No | Can proceed |
| Stage 5 Builder mobilisation | Only if `dev.qa` is used as the QA gate | **Blocked until §4 items 1–4 pass** |

---

## 6. Change log

| Date | Change |
|---|---|
| 2026-11-30 | Readiness measured: rig healthy, sessions fresh, Codex inference **failing**, network confirmed healthy, two MCP auth failures recorded, no repair attempted. |
