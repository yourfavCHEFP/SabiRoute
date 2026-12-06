# Owner decisions still open (as of 2026-12-05)

> **Tier B decisions taken 2026-12-05 (owner: "i accept all recommendations,
> build now !").** D1 MCP/a2a/acp declined for v1. D2 playground deferred.
> D3 free-tier re-probe before any spend. D4 batch/file jobs stay a non-goal.
> D5 FS-005 accepted, narrowed to FS-001 M4 — and M4 is now built
> (`setup_cli.py`). With those, **Tier B has no buildable row left**: three
> rows shipped (FS-002, FS-003, FS-007), two were settled by earlier verdicts,
> and the rest are the declines above. What remains open below is the earlier
> 00–20 list, not Tier B.

Four decisions are waiting on the owner. Each has a **trigger** - the point at
which it must be taken - so none of them blocks 00-20 from being
engineering-complete. A daily reminder on this machine points here (see the
last section), and the notification text is generated from the same list, so
the two cannot drift.

Decided and closed on 2026-12-04: the Phase 20 exposure review (declined,
tailnet-only) and the CI PostgreSQL pin (applied, PR #50, `4d79644`).
Everything else in 00-20 is done.

---

## At a glance

| # | Decision | Trigger | State |
|---|---|---|---|
| 1 | Rotate the `openai` and `huggingface` credentials | **now** | open |
| 2 | Fund or key the eight blocked aliases | when breadth is worth money | open, re-probe first; also clears the two LiteLLM startup warnings |
| 3 | Commission the external penetration test | before any public bind | open, deferred safely |
| 4 | Set `training_authorized: true` | after a human review of real data | hold |
| 5 | Response caching: adopt or decline | when a correctness case exists | **declined 2026-12-05** |
| 6 | Conversations: durable message storage | before any engineering | **declined for v1, 2026-12-05** |
| 7 | MCP / a2a / acp agent protocols | after FS-001 closes | **declined for v1, 2026-12-05 (D1)** |
| 8 | Playground console surface | after real agents hit the routes | **deferred, 2026-12-05 (D2)** |
| 9 | Batch / file jobs | — | **stays a non-goal, 2026-12-05 (D4)** |
| 10 | Setup CLI scope (FS-001 M4) | — | **accepted narrow, 2026-12-05 (D5)** — FS-005, built |

The two that matter today are 1 and 2. 3 is deferred by the Phase 20 review and
4 is held on the record. Neither 3 nor 4 is a task until its trigger fires.

---

## 1. Rotate the `openai` and `huggingface` credentials

**Trigger: now.** This is the one of the four that ages badly, and the leaked
values are still valid, which is the entire argument for doing it.

**Unblocks:** Phase 17's last security follow-up.

**Do it in one window:** `.env`, GitHub Actions secrets and the LiteLLM config
all consume the same value. Rotate, update all three, restart, then confirm a
live call succeeds. Rotating without updating the consumers gives 401s
mid-flight, which is why this needs a single sitting rather than a spare moment.

**Done when:** a live completion succeeds against each of the two providers on
the rotated key, and the old value is revoked at the provider.

---

## 2. Fund or key the eight blocked aliases

**Trigger:** when breadth is worth money, or when Phase 14's criterion question
is taken up.

**Unblocks:** Phase 02 (6 of 14 reachable), Phase 11 breadth, and Phase 14's
cheap-alias exit.

**Done 2026-12-05 (D3).** Re-ran `scripts/probe_capabilities.py` with
`SABIROUTE_ENV_FILE` pointing at the live `.env`: **6 of 6 configured aliases
answered**, 27 requests, no file written, no key printed.

| Alias | streaming | json | tool_use | long_context | vision |
|---|---|---|---|---|---|
| sabiroute-groq | OK | `ERROR_400` | OK | `ERROR_429` | n/a |
| sabiroute-cloudflare | OK | OK | OK | OK | n/a |
| sabiroute-openrouter | OK | OK | OK | OK | **OK** |
| sabiroute-nvidia | OK | OK | OK | OK | n/a |
| sabiroute-cohere | OK | `ERROR_400` | OK | OK | n/a |
| sabiroute-pollinations | OK | OK | OK | OK | n/a |

Two failures are provider-side and specific, not quota deaths: Groq rejects the
strict-JSON prompt (`Failed to validate JSON`) and answers 429 on the 12k-token
probe; Cohere does not accept `response_format`. **Conclusion: fund nothing
yet** — the "eight blocked aliases" of 2026-11-23 are not a roster of dead
keys, and the next useful step is Phase 02's breadth work on these six.

Historical note, still the cheapest first move for anyone re-opening this: On
2026-12-04 six of fourteen were reachable with no config change since
2026-11-23, which means some of the eight "blocked" aliases are quota resets
(429) rather than dead keys. Paying for eight accounts to discover three were
transient is the avoidable version of this decision.

**Then:** key the signup-only providers before the paid ones. Seen on
2026-12-04: openai 429, gemini 503, together 401, deepinfra 402, kimi 429,
minimax 402, huggingface 402, cerebras 402.

**Done when:** a re-probe shows how many of the eight are still blocked, and the
decision is made per alias against that number rather than against the original
eight.

**Re-probe run 2026-12-05 — and it does NOT close this decision.** The six
*configured* aliases were probed live (27 requests, no file written, no key
printed) and **all six answered**: every one supports streaming, JSON, tool use
and long context, with vision on `sabiroute-openrouter` alone. Two failures are
provider-specific rather than dead keys — `sabiroute-groq` rejects the
strict-JSON prompt (`ERROR_400`) and answers 429 on the 12k-token probe;
`sabiroute-cohere` does not accept `response_format` (`ERROR_400`).

That says the aliases **we run** are healthy. It says nothing about the eight
unconfigured ones, which is exactly what this decision asks, so the per-alias
verdict above still waits on each of them being keyed.

**Also parked here, to clear in the same sitting** - two LiteLLM startup warnings
seen on 2026-12-05, both harmless while every funded alias is reachable, neither
of which is worth a session of its own:

| Warning | Consequence | Action |
|---|---|---|
| `trusted_proxy_ranges is not set` | failed admin sign-ins throttled per address+username, not per address across usernames | set it to `[]` - clients connect directly on loopback |
| `Prisma Client Exception connect(): 'Prisma' object has no attribute '_Prisma__engine'` | LiteLLM's own DB spend logging may be degraded; the proxy serves normally and SabiRoute's usage ledger is unaffected | confirm whether spend rows are still written; if not, decide whether it matters |

Both were left alone deliberately on the owner's instruction ("leave it, we will
come back to it when i fund all keys").

---

## 3. Commission the external penetration test

**Trigger:** before any public bind, not before the current tailnet-only
posture. The Phase 20 review on 2026-12-04 declined public exposure precisely so
this could stay deferred without leaving a hole.

**Unblocks:** Phase 17's completeness claim.

**When the posture changes** - a public listener, a wider ACL, a tunnel, or a
third-party callback - this and the credential rotation must both be closed
*first*.

---

## 4. `training_authorized: true`

**Trigger:** a human review of the dataset, after the adequacy gate's passing
state has been re-read against data that is not self-generated.

**Unblocks:** Phase 13.3, and with it the Phase 13 phase status.

**Recommendation on the record: hold it.** The adequacy gate now passes (six of
six checks, no blockers), but a passing gate means a human review is warranted -
the gate's own wording - and the dataset behind it is:

- self-generated traffic from an observation campaign, not organic usage
- alias-pinned, so 247 of 249 candidate sets had exactly one member and the data
  cannot compare routing strategies
- carrying five minority outcomes that all came from one four-minute upstream
  incident

Training on that teaches a model the harness rather than its users. To clear it
honestly, one of these must happen: real usage accumulates (the only source of
organic labels), or the dataset is explicitly re-scoped for pipeline validation
and any model it produces is never promoted.

**Cheap middle path:** authorise a **dry-run export marked SYNTHETIC** to prove
the training pipeline end to end, with no model committed and no promotion path.
That closes the engineering question without pretending the data is
representative.

---

## The daily reminder

A per-user launchd agent was installed on 2026-12-04:

- plist: `~/Library/LaunchAgents/dev.sabiroute.owner-decisions.plist`
- generator: `scripts/owner_reminder_plist.py` - it reads the At-a-glance table
  above and writes both the plist and `scripts/owner-reminder.sh`, so editing
  the table and re-running it is the whole update
- fires daily at **09:00** local, shows a macOS notification listing all four
- inspect: `launchctl print gui/$(id -u)/dev.sabiroute.owner-decisions`
- run it now: `launchctl kickstart -k gui/$(id -u)/dev.sabiroute.owner-decisions`
- remove it: `launchctl bootout gui/$(id -u)/dev.sabiroute.owner-decisions`

It carries no network access and reads no repository state; it exists so these
four do not get lost, and it is safe to remove the moment they are closed.

### The exact notification text

The block below is written by `scripts/owner_reminder_plist.py` from the table
above. Do not edit it by hand; edit the table and regenerate.

<!-- OWNER-REMINDER:BEGIN -->

```
1. Rotate the openai and huggingface credentials | 2. Fund or key the eight blocked aliases | 3. Commission the external penetration test | 4. Set training_authorized: true - details: docs/owner-decisions-open-2026-12-04.md
```

<!-- OWNER-REMINDER:END -->

---

## Tier B rows reopened (owner, 2026-12-06)

"okay, let's accept the specs then, bring it on !" reopens rows 4, 5, 7 and 10
of the Tier B ledger at spec level, and records row 6 as an accepted boundary.
D1 (agent protocols declined), D2 (playground deferred), D4 (batch non-goal) and
D3's free-tier deferral are superseded **only for the five TBR slice-1 specs**;

| Spec | Row | Scope accepted now |
|---|---|---|
| TBR-01 | 7 | Read-only free-tier rankings; no routing change |
| TBR-02 | 10 | Read-only insights; memory stays ADR-001 |
| TBR-03 | 5 | Deny-by-default tool filter; no MCP/A2A/ACP server |
| TBR-04 | 4 | Bounded in-memory batch state machine; no worker |
| TBR-05 | 6 | Fleet boundary, not absorbed |

Acceptance is recorded in `docs/planning/APPROVALS.md`. Slice 2 of each spec
still needs a fresh owner decision.

---

## Tier B decisions (owner, 2026-12-05)

Five questions blocked the remaining Tier B rows. All five were answered, and
the answers are recorded where the work will read them — this section is the
index, not a second copy.

| # | Decision | Answer | Consequence |
|---|---|---|---|
| 1 | Allowlist granularity | **Accept raw deployment names** | FS-003 Q2 amended; see `docs/planning/FS-003_api_key_lifecycle.md`. The shipped code was already correct; the spec was not. |
| 2 | Stale allowlist row at boot | **Fail closed, 503** | No code change: this is what `validate_key_allowlists` already does. One bad row cannot take the gateway down. |
| 3 | Conversations | **Declined for v1** | Durable message content is a privacy decision with no engineering answer. No storage is added. |
| 4 | Response caching | **Declined** | Prompt-cache passthrough (FS-001 M5a) covers the useful half; response caching carries a correctness cost with no accepted case. |
| 5 | Agent protocols (MCP / a2a / acp) | **Hold until FS-001 closes** | A different axis from FS-001's client protocols; building both at once doubles the surface for no shared proof. |

What this unblocks: nothing, yet. Every remaining Tier B row is still gated on
FS-001 closing (endpoint/alias management, playground) or on the catalogue being
measured (free-tier discovery). These decisions remove the guessing from the
rows they cover rather than opening new build work — which is the honest result,
not a shortfall.

### Amendment 2026-12-05 — FS-001 is closed

Decision 5's condition has been met. FS-001's milestones are all settled: M0
shipped under FS-003, M1–M3 complete, M4 is feature 9's work (not FS-001's),
M5a merged as PR #59 and M5b as PR #60. FS-007 (endpoint/alias management)
merged as PR #58 and was built on FS-001's translator as §3 required.

**What this does and does not change.** The hold on MCP / a2a / acp is lifted
*as a condition*, not as an authorization: the agent-protocol work now needs its
own accepted spec before any slice starts (CLAUDE.md §12). It is a product
decision about a new surface, not Tier B finishing. "Playground" named A1 as its
prerequisite and A1 is FS-001, which is now closed, so that prerequisite is
satisfied — but playground has no Accepted spec either, so it likewise starts
nothing on its own.

**Superseded later that day** by the owner's "take Tier B to 100% DONE":
MCP/a2a/acp is now **declined for v1** (D1) and playground **deferred** (D2),
so this "hold" no longer reads as pending. The Tier B closure table is §10 of
`artifacts/omniroute-reverse-engineering-2026-12-04.md`.
