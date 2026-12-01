# Approvals

Agents may not start a slice until its document is **Accepted**. Only the owner accepts. An agent must never edit a status line or this file on its own.

## What accepting means
- The design is approved for implementation, within its stated scope and non-goals.
- Effort figures are still builder estimates, not measurements.
- Nothing here approves a public claim. Claims need the benchmarks named in the documents.

## How to accept a document
1. Read the document and answer or accept the defaults for its open questions.
2. Change the first status line from `Proposed` to `Accepted (YYYY-MM-DD, owner)`; if conditions apply, write them (for example: `Accepted with condition: re-estimate after discovery`).
3. Fill in the Approval block at the bottom of the document.
4. Commit the documents alone, in their own commit.

## SCOPE_v1.md
- [ ] D-01 to D-06 are what I want.
- [ ] I agree the eight deferrals stay deferred.
- [ ] I accept the slice order and the 72 to 79 ideal-day estimate as a planning figure, not a promise.
- [ ] I understand "beating OmniRoute and OpenRouter" is a goal that needs measured proof.

Approved by: ______  Date: ______  Conditions: ______

## ADR-001 (memory trust boundary)
- [ ] Memory is default-off and per-project opt-in.
- [ ] Open questions Q1 to Q5 answered or defaults accepted (90 days, 800 tokens, 500 characters, admin key as the accepting principal, no SabiChat proposals, JSON lines export).
- [ ] The admin or owner credential will never be placed in an agent environment.
- [ ] Out-of-scope list is acceptable (no vector database, no automatic capture, no tool-call enforcement in this ADR).
- [ ] I accept that the benchmark measures attack success rates and does not prove prevention.
- [ ] Phase 17 threat model reviewed (the table in the ADR is the starting point).

Approved by: ______  Date: ______  Conditions: ______

## FS-001 (agent-protocol compatibility)
- [ ] Open questions Q1 to Q4 answered or defaults accepted (Claude Code first, then Codex; tools in M2; verify Codex requirements before M3; reject image blocks for now).
- [ ] New routes stay behind flags, default off, until their conformance suites pass.
- [ ] The discovery report (`prompts/01_fs001_discovery.md`) is finished and the estimates are revised before M1 starts. Recommended condition: `Accepted with condition: re-estimate after discovery`.

Approved by: ______  Date: ______  Conditions: ______
