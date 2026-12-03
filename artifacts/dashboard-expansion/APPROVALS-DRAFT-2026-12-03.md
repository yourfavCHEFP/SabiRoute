# APPROVALS.md — proposed reconciliation (option a), 2026-12-03

**This is a draft. The agent has not edited `docs/planning/APPROVALS.md`,
`SCOPE_v1.md`, `ADR-001_memory_trust_boundary.md` or
`FS-001_agent_protocol_compatibility.md`, and must not.** Apply it yourself.
The file's own procedure requires the design documents to be committed alone,
in their own commit.

Acceptance date carried over: **2026-12-02**, the date already written in all
three footers.

## Why anything needs changing

`APPROVALS.md` says acceptance means changing the design document's first
status line to `Accepted (YYYY-MM-DD, owner)`. No document carries that line:

| Document | Line 3 today | Action |
|---|---|---|
| `SCOPE_v1.md` | metadata paragraph; no status line exists | insert one |
| `ADR-001_memory_trust_boundary.md` | `- **Status:** Proposed. No code until the owner accepts` | replace |
| `FS-001_agent_protocol_compatibility.md` | ``- **Status:** Proposed (see `APPROVALS.md`)`` | replace |

## Edit 1 — the status lines

**`docs/planning/SCOPE_v1.md`** — insert immediately after line 3 (the
"Prepared 22 November 2026. Base commit …" paragraph), with a blank line either
side:

```
**Status:** Accepted (2026-12-02, owner)
```

**`docs/planning/ADR-001_memory_trust_boundary.md`** — replace the whole line:

```
- **Status:** Proposed. No code until the owner accepts
```
with:
```
- **Status:** Accepted (2026-12-02, owner). Implementation may start.
```

**`docs/planning/FS-001_agent_protocol_compatibility.md`** — replace the whole
line:

```
- **Status:** Proposed (see `APPROVALS.md`)
```
with:
```
- **Status:** Accepted (2026-12-02, owner) with condition: re-estimate after discovery
```

## Edit 2 — the replacement text for `docs/planning/APPROVALS.md`

Twelve of the thirteen boxes are ticked. The thirteenth is FS-001's discovery
box, left open deliberately: `prompts/01_fs001_discovery.md` does not exist in
the tree, so that sentence cannot be asserted. The footer's existing condition
("re-estimate after discovery") already accounts for it. Ticking it would be
the one dishonest keystroke in the file.

Replace the entire contents with:

```markdown
Approvals

Agents may not start a slice until its document is Accepted. Only the owner accepts. An agent must never edit a status line or this file on its own.

What accepting means

* The design is approved for implementation, within its stated scope and non-goals.
* Effort figures are still builder estimates, not measurements.
* Nothing here approves a public claim. Claims need the benchmarks named in the documents.

How to accept a document

1. Read the document and answer or accept the defaults for its open questions.
2. Change the first status line from `Proposed` to `Accepted (YYYY-MM-DD, owner)`; if conditions apply, write them (for example: `Accepted with condition: re-estimate after discovery`).
3. Fill in the Approval block at the bottom of the document.
4. Commit the documents alone, in their own commit.

SCOPE_v1.md

* [x] D-01 to D-06 are what I want.
* [x] I agree the eight deferrals stay deferred.
* [x] I accept the slice order and the 72 to 79 ideal-day estimate as a planning figure, not a promise.
* [x] I understand "beating OmniRoute and OpenRouter" is a goal that needs measured proof.

Approved by: owner Date: 2026-12-02 Conditions: none

ADR-001 (memory trust boundary)

* [x] Memory is default-off and per-project opt-in.
* [x] Open questions Q1 to Q5 answered or defaults accepted (90 days, 800 tokens, 500 characters, admin key as the accepting principal, no SabiChat proposals, JSON lines export).
* [x] The admin or owner credential will never be placed in an agent environment.
* [x] Out-of-scope list is acceptable (no vector database, no automatic capture, no tool-call enforcement in this ADR).
* [x] I accept that the benchmark measures attack success rates and does not prove prevention.
* [x] Phase 17 threat model reviewed (the table in the ADR is the starting point).

Approved by: owner Date: 2026-12-02 Conditions: none

FS-001 (agent-protocol compatibility)

* [x] Open questions Q1 to Q4 answered or defaults accepted (Claude Code first, then Codex; tools in M2; verify Codex requirements before M3; reject image blocks for now).
* [x] New routes stay behind flags, default off, until their conformance suites pass.
* [ ] The discovery report (prompts/01_fs001_discovery.md) is finished and the estimates are revised before M1 starts. — open: the report does not exist yet; covered by the condition below.

Approved by: owner Date: 2026-12-02 Conditions: Accepted with condition: re-estimate after discovery
```

## Edit 3 — record it

Append one line to item 2 of `PHASE-15-CLOSURE-2026-12-02.md`:

```
Item 2 closed 2026-12-03: APPROVALS.md reconciled to option (a); status lines
added to SCOPE_v1, ADR-001 and FS-001 at <sha>.
```

## Applying it

```
git add docs/planning/SCOPE_v1.md docs/planning/ADR-001_memory_trust_boundary.md \
        docs/planning/FS-001_agent_protocol_compatibility.md
git commit -m "docs(planning): mark SCOPE_v1, ADR-001 and FS-001 Accepted (2026-12-02)"
git add docs/planning/APPROVALS.md
git commit -m "docs(planning): tick the approvals this file already asserts"
```

## Verify

```
grep -rn "Status:" docs/planning/SCOPE_v1.md \
  docs/planning/ADR-001_memory_trust_boundary.md \
  docs/planning/FS-001_agent_protocol_compatibility.md
```

All three must read `Accepted (2026-12-02, owner)`. Then:

```
grep -c "\[ \]" docs/planning/APPROVALS.md
```

Expect `1` — the FS-001 discovery box, and no other.

## What this does not do

- It does not approve Phase 15 or add an entry for it. Phase 15 is not a slice
  in this framework; add one only if you want a record, and say so first.
- It does not approve any public claim. The documents still require the named
  benchmarks.
- `BUILD_GUIDE.md` and `02_sliceA_evidence.md` still read `Status: Proposed`.
  They are not referenced by `APPROVALS.md`, so this reconciliation leaves them
  alone — deliberately, not by omission.
