# Codex Repair Report

**Date:** 2026-11-30 · **Authorised by:** owner ("pause and repair codex first")
**Outcome:** transport fault **fixed**; Codex still cannot infer — **blocked on credentials/credit only.**

> **Supersedes `CODEX-READINESS-2026-11-30.md` §1 verdict.** Read this file for current state;
> keep that one as the record of the *before* measurement.

---

## 1. What was actually wrong (two-layer failure)

The earlier "Reconnecting 1/12 … 12/12" loop was **masking** a precise error. Root cause:

```toml
# ~/.codex/config.toml  (before)
model = "gpt-6.2-sol"
model_provider = "brewkeg"          # <-- points Codex at brewkeg.dev

[model_providers.brewkeg]
base_url = "https://brewkeg.dev/v1"
wire_api = "responses"
request_max_retries = 12            # <-- this is the "1/12 … 12/12" loop
```

Codex was sending inference to **BrewKeg** using an **OpenAI** API key. Proof:

| Test | Result | Meaning |
|---|---|---|
| `GET brewkeg.dev/v1/models` (no auth) | **200**, lists `gpt-6.2-sol` | endpoint healthy, model name correct |
| `POST brewkeg.dev/v1/responses` (with key) | **401** `{"error":"invalid or revoked key"}` | BrewKeg rejects this key |
| `POST brewkeg.dev/v1/chat/completions` (with key) | **401** same | not a wire-API shape problem |
| `GET api.openai.com/v1/models` (same key) | **200**, 103 models | key is a genuine **OpenAI** key |
| `gpt-6.2-sol` present at OpenAI? | **yes** | model name valid on both sides |

So: correct endpoint, correct model, **wrong provider for the credential**. Every request 401'd,
and `request_max_retries = 12` converted each 401 into a 12-step retry storm that hid the cause.

## 2. Repair applied

One line changed, fully reversible:

```diff
  model = "gpt-6.2-sol"
- model_provider = "brewkeg"
+ model_provider = "openai"
  model_reasoning_effort = "high"
```

- **Backup:** `~/.codex/config.toml.bak.20261130T171404Z` (earlier backup `…092127Z` also present)
- **`[model_providers.brewkeg]` block left intact** — reverting is a one-line edit if a valid
  BrewKeg key is obtained.
- No other keys, plugins, hooks or MCP servers were altered.

## 3. Result: transport fixed, then a *new* blocker surfaced

The retry loop is **gone**. The same probe now returns a clean, actionable error:

```
ERROR: Quota exceeded. Check your plan and billing details.
```

Direct API confirmation:

```
HTTP 429
{ "error": { "message": "You have no credits remaining. Add credits to continue using
  the API at https://platform.openai.com/settings/organization/billing/.",
  "type": "insufficient_quota", "code": "credit_balance_exhausted" } }
```

**Both credential paths are now dead, for different reasons:**

| Path | State |
|---|---|
| BrewKeg (as configured) | key **invalid or revoked** — 401 |
| OpenAI (valid key) | account has **zero credits** — 429 `credit_balance_exhausted` |

The config repair was necessary and correct: it converted an opaque retry storm into an exact,
actionable billing error. It cannot fix a balance.

## 4. Secondary faults (not blocking, still noisy)

1. **Two plugins crash their MCP transport worker on every start** `[V]`
   `figma@openai-api-curated` and `slack@openai-api-curated` are `enabled = true` but never
   OAuth-completed, so each run emits
   `worker quit with fatal: Transport channel closed, when AuthRequired(...)`.
   These are the `3 warnings` in both Codex TUIs. Reversible fix: set those two plugin entries to
   `enabled = false`, or complete their OAuth. **Not applied** — it changes tooling availability
   and is not needed to unblock inference.
2. **Marketplace update fails every start** `[V]`
   `openrig-app` git clone times out after 30s (`fatal: early EOF`). Startup latency only.
3. **Hook timeout clamp warning** `[V]`
   `clamping SessionEnd hook timeout to 3s` in the `codex@openai-codex` plugin hooks.

## 5. What the owner must do (cannot be done from here)

**Pick one — either unblocks Codex, no other change needed:**

- **Option A — top up OpenAI.** Add credits at
  `https://platform.openai.com/settings/organization/billing/`.
  Config is already on `openai`; Codex works the moment the balance clears.
- **Option B — get a real BrewKeg key.** Log in to `brewkeg.dev`, create/rotate an API key, set it
  in `~/.codex/auth.json` (`OPENAI_API_KEY`), then revert `model_provider = "brewkeg"`.
  This routes inference through BrewKeg credit instead of OpenAI billing.

**Then:** the three live Codex seats were started at 14:44–14:45, *before* this config change.
Codex reads config at startup, so `orch-lead`, `dev-qa` and `review-r2` still hold the old provider
in memory. **Restart them after the credential fix**, or they will keep failing.
(Restart needs `--reason` and `--keep-conversation`; only a new `sessionId` proves it ran.)

## 6. Verification checklist for whoever confirms this

| # | Check | Pass condition |
|---|---|---|
| V1 | `grep model_provider ~/.codex/config.toml` | `openai` (or `brewkeg` with a new key) |
| V2 | `codex exec --skip-git-repo-check "Reply with exactly CODEX_READY"` | prints `CODEX_READY`, **no** `Reconnecting` lines |
| V3 | Same, from each restarted seat | new `sessionId`, idle prompt, no warnings |
| V4 | `curl -s -o /dev/null -w "%{http_code}" -H "Authorization: Bearer $KEY" https://api.openai.com/v1/models` | `200` |

**Do not mark Codex ready on V2 alone** — V3 is what the factory actually depends on.

## 7. Final resolution — CODEX REPAIRED AND VERIFIED

Owner supplied a fresh BrewKeg key. The failure turned out to have **three** stacked causes, not one.
Only the third was the blocker once the key existed.

### 7.1 Cause 1 — wrong provider for the credential (fixed first)
As in §1. `model_provider = "brewkeg"` with an OpenAI key in `auth.json`. Fixed by pointing at
`openai` long enough to prove the key was genuinely OpenAI's, then reverted.

### 7.2 Cause 2 — Codex ignored `auth.json` for this provider (the real trap)
The `[model_providers.brewkeg]` block carries its **own** credential:

```toml
[model_providers.brewkeg]
base_url = "https://brewkeg.dev/v1"
wire_api = "responses"
request_max_retries = 12
experimental_bearer_token = "<a different, revoked bk_liv... key>"
```

Codex sends `experimental_bearer_token`, **not** `auth.json`'s `OPENAI_API_KEY`. So writing the new
key into `auth.json` changed nothing — the old revoked token was still being sent. Both were
51-character `bk_liv…` keys, which is why it looked like the update had been applied.
**Patched `experimental_bearer_token` to the new key** (previous config backed up
`config.toml.bak.20261130T175*Z`).

### 7.3 Cause 3 — `gpt-6.2-sol` is not served to Codex by BrewKeg (the final blocker)
With a valid key the 401 disappeared and the true error surfaced:

```
HTTP 404 Not Found: "That model is busy right now. Nothing was billed. Try again in a few minutes."
url: https://brewkeg.dev/v1/responses
```

Debug log (`RUST_LOG=codex_core=debug`) is what exposed this; the TUI only showed `Reconnecting…`.
Isolation results — every one of these returned **200** from BrewKeg directly, so the request shape
was never the problem: plain input, structured input array, `instructions`, `tools`, `include:
reasoning.encrypted_content`, `prompt_cache_key`, `parallel_tool_calls`, `store`, `max_output_tokens`,
streaming on/off, and 12 back-to-back requests. Reasoning effort was not the cause either — `high`,
`medium`, `low` and `minimal` all failed identically through Codex.

Model matrix **through Codex, same key, same endpoint**:

| Model | Result |
|---|---|
| `gpt-6.2-sol` | **FAIL** — 404 "model is busy" at every effort level |
| `gpt-6.1-sol` | **PASS** |
| `gpt-6.2-astra` | **PASS** |

So BrewKeg answers `gpt-6.2-sol` for plain API calls but does not serve it to Codex. Not our config.

### 7.4 Repair
`model = "gpt-6.2-sol"` → `"gpt-6.1-sol"` — the closest working model, **same `sol` family**, one
minor version back. Chosen over `gpt-6.2-astra` to preserve the family the owner selected.

**Final verified state:**

```toml
model = "gpt-6.1-sol"
model_provider = "brewkeg"
model_reasoning_effort = "high"
```

```
$ codex exec --skip-git-repo-check "Reply with exactly CODEX_READY and nothing else."
CODEX_READY
tokens used: 25,001
```

**Revert when BrewKeg frees up `gpt-6.2-sol`:** change one line back —
`model = "gpt-6.2-sol"`. Re-run the probe; if it prints `CODEX_READY` without `Reconnecting`, sol is
serving again.

### 7.5 Live seats — RESOLVED by fresh relaunch

**Superseding outcome (later the same day).** The three Codex seats were relaunched fresh with
`rig seat launch <seat>@factory --fresh --stop --reason ...` and all three verified live
(VERIFIED BY RUNTIME):

| Seat | New sessionId | Superseded |
|---|---|---|
| `orch-lead` | `01M8PW9NDDXYS2C1PDZTSS1M2Q` | `01M8PB7RR2V1QN8FRE1836Z8R2` |
| `dev-qa` | `01M8PWBK5ZPASH5N22AQHB88AX` | `01M8PB86QP8YCKKWKA0CFY7KBJ` |
| `review-r1` | `01M8PWC24S7HNCJQTPZMX4KG7W` | `01M8PB8NAR5A7HFY6NNS6J8ZNM` |

Each shows `GPT-6.2-Astra high`, an active `Working` state, no `Reconnecting` line and no auth
warning, and each completed a real MCP round-trip (`rig whoami --json` resolved by `node_id`;
`review-r1` additionally returned a live pending queue item).

**Correction — the seats do not read `~/.codex/config.toml`.** Each Codex seat is launched with
its own profile file — `~/.codex/factory-lead.config.toml` (orch-lead),
`~/.codex/factory-qa.config.toml` (dev-qa), `~/.codex/factory-r2.config.toml` (review-r1) — and
every one pinned `model = "gpt-6.2-sol"`, the exact model proven in §7.3 to be shed with
`404 "That model is busy right now"`. That is a **fourth, independent cause**, and it is why a
plain restart would have relaunched three still-broken seats. All three profiles were repinned to
`gpt-6.1-sol` (backups `*.bak.20261130T184213Z`) before relaunch.

The launch also reports `model: gpt-6.2-astra`, showing the rig injects its own model on the
command line and overrides the profile pin; `gpt-6.2-astra` is therefore the model actually in
force. Both models are in the §7.3 PASS set. `rig seat launch --fresh --stop` was sufficient;
`rig seat restart` was never required.

**Roster correction.** `rig.yaml` declares `review.r2` as `runtime: claude-code`; the live Claude
Code there is correct. The third Codex seat is `review.r1`.

**Seat-name collision — found and REPAIRED.** `factory-r2.config.toml` is assigned to
`review.r1` but declared `OPENRIG_SESSION_NAME = "review-r2@factory"`, so the seat announced
itself to the MCP server under another seat's identity. It was inert only because the rig also
supplies the name. Corrected to `"review-r1@factory"` (backup
`factory-r2.config.toml.bak.20261130T191038Z`), the two misleading header comments fixed, the
file re-validated with `tomllib`, and `review-r1` relaunched to load it. Verified by reading the
**live process environment** (VERIFIED BY RUNTIME): pid 36198/37275 now carry
`OPENRIG_SESSION_NAME=review-r1@factory`, and the seat queried `review-r1@factory`'s queue and
stood by with no assignment. `orch-lead` and `dev-qa` were confirmed to carry their own correct
names in the same pass.

The profile *filename* (`factory-r2`) is still misleading for the seat it serves. Renaming it
would require editing `codex_config_profile` in `rig.yaml` and reloading the rig, so it is left
as-is and flagged here rather than churned.

---

**Superseded original text, retained for the record:**

### 7.5 (original) Live seats — one manual step remains
`orch-lead`, `dev-qa` and `review-r2` were launched at 14:44–14:45, **before** these changes, so they
hold the old provider and model in memory.

`rig seat restart` is the correct tool but **it refused for all three**:

```
$ rig seat restart orch-lead@factory --plan --keep-conversation --reason "..."
The running Codex could not be proven to be on the seat's stored conversation
(checked: its argv, then its native logs). Nothing was stopped.
```

`--keep-conversation` is mandatory, and `rig seat status` reports
`Last launch arguments (observed): unknown` for these seats, so the proof cannot be produced.
Nothing was stopped; no seat was harmed. They will pick up the repair on their **next launch**.

This does not block anything: the factory is paused and Stage 2 runs on the Claude Code seats.
Restart them when they are next needed, or once each has taken a turn and recorded launch arguments.

> ~~Also unresolved: `review-r2` is rostered `runtime: codex` but its live terminal is
> **Claude Code v2.1.332 / Sonnet 5.5**. Roster/live mismatch, flagged but not changed.~~
> **WITHDRAWN — this claim was incorrect.** `rig.yaml` declares `review.r2` as
> `runtime: claude-code`, so the live Claude Code is correct and there was never a mismatch.
> See §7.5 (superseding) for the corrected seat list and outcome.

## 8. Change log

| Date | Change |
|---|---|
| 2026-11-30 | Root cause isolated (provider/credential mismatch). Backup taken. `model_provider` switched `brewkeg` to `openai`. Retry loop eliminated. OpenAI `credit_balance_exhausted` surfaced. MCP and marketplace faults recorded, not repaired. Live Codex seats unchanged (need restart). |
| 2026-11-30 | Global `~/.codex/config.toml` repaired and verified (`gpt-6.1-sol` + patched `experimental_bearer_token`); `codex exec` probe returned `CODEX_READY`. |
| 2026-11-30 | **Fourth cause found:** the three Codex seats read per-seat profiles (`factory-lead`, `factory-qa`, `factory-r2`), not the global config, and each pinned the dead `gpt-6.2-sol`. Repinned all three to `gpt-6.1-sol`; backups `*.bak.20261130T184213Z`. |
| 2026-11-30 | `orch-lead`, `dev-qa`, `review-r1` relaunched with `rig seat launch --fresh --stop`; all three verified live and inferring, each with a new sessionId and a successful MCP round-trip. |
| 2026-11-30 | **Correction:** `review-r2` is `runtime: claude-code` per `rig.yaml`; the earlier "roster/live mismatch" claim is withdrawn. Third Codex seat is `review-r1`, not `review-r2`. |
| 2026-11-30 | Seat-name collision **repaired**: `factory-r2.config.toml` set `OPENRIG_SESSION_NAME="review-r1@factory"` (was `review-r2@factory`); header comments corrected; TOML re-validated; backup `*.bak.20261130T191038Z`. |
| 2026-11-30 | `review-r1` relaunched (sessionId `01M8PXWWAB07WSP4GJGZHJG09G`, superseding `01M8PWC24S7HNCJQTPZMX4KG7W`); live process env confirmed `OPENRIG_SESSION_NAME=review-r1@factory`; seat verified inferring and correctly idle with no assignment. |
