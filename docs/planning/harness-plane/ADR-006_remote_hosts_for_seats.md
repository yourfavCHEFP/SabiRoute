# ADR-006: Remote hosts for seats

- **Status:** Proposed — awaiting owner decision
- **Date:** 2026-12-09
- **Phase:** 48 (L-9)
- **Depends on:** phase 36 (R-3 seat supervisor, merged), ADR-005 (isolation)
- **Precedent:** FS-008 §1 (process model), FS-008 §4 (PTY transport, D-1)

## Context and evidence

The seat supervisor is a local process manager. It spawns a harness CLI as a child
with a PTY, keeps its home under `.sabiroute/seats/<name>`, journals its changes and
can undo them. Every one of those properties assumes the seat is on this machine.

The question this ADR answers is whether seats can run on another machine, and if so
what has to change first.

Evidence available today:

| Fact | Source |
|---|---|
| Seats are child processes with a PTY | FS-008 §1, §4.1, D-1 |
| Seat homes are local paths | FS-008 §3, D-3 |
| The journal is a local file | FS-008 §8, D-4 |
| Undo restores local files | FS-008 §8.3 |
| No remote transport exists | `harness/` module listing |
| L-9 was never estimated | `HARNESS_PLANE_SCOPE.md` |

## Options

### Option A — SSH transport for the supervisor

The supervisor opens an SSH connection and runs the harness there, proxying the PTY
over the connection.

- **For:** reuses an existing, well-understood transport; no new daemon.
- **Against:** the journal, the seat home and undo all become remote operations with
  their own failure modes. A dropped connection mid-undo leaves a half-restored tree
  and no record of where it stopped. The PTY proxy is a new code path with its own
  terminal-semantics bugs.

### Option B — A remote agent per host

A small SabiRoute agent runs on each host, owns the seat locally, and reports to a
coordinator.

- **For:** the local model is preserved on each host — journal, home and undo stay
  local, which is what makes them correct.
- **Against:** a new deployable, a new protocol, a new auth surface, and a
  coordinator that must reconcile state across hosts. This is a distributed system.

### Option C — Defer

Record the constraint, state the precondition, and do not build.

- **For:** honest; the local supervisor is correct and complete for one machine; the
  cost of getting remote wrong is a half-restored tree on a machine nobody is
  watching.
- **Against:** teams that want a seat on a build box cannot have one.

## Decision

**Option C — defer, with the precondition recorded.** Adopted at the safe default;
the owner may overturn.

Rationale: the supervisor's correctness properties — journal, home, undo — are
*local* properties. Making them remote is not a transport change; it is a redesign of
the three things that make the supervisor trustworthy. Shipping SSH transport first
would put a network between the operator and the undo log, which is the one place a
network should not be.

### What this ADR records

1. **The constraint** — seats are local. `sabiroute seat up` on a remote host is not
   supported, and the CLI says so rather than failing obscurely.
2. **The precondition** — a remote seat requires, in order:
   - a transport ADR (PTY over the network, with stated failure semantics);
   - a journal that survives a dropped connection (write-ahead, resumable undo);
   - an identity model for a seat that is not a local child process;
   - ADR-005's isolation declaration extended to the remote host.
3. **The supported workaround** — an operator who needs a seat on another machine
   runs SabiRoute *there* and treats it as a separate installation. Two installations
   are two teams; they do not share a journal, and the docs say so.

### What SabiRoute does not build

- SSH transport, a remote agent, a coordinator, or any cross-host state.
- A `--host` flag on any seat verb. A flag that exists but is unsupported is worse
  than no flag.

## Threat model

| Threat | Mitigation |
|---|---|
| A user assumes `seat up` works remotely and loses work | The CLI refuses with a stated reason and points at the workaround |
| A future phase adds SSH transport without the preconditions | This ADR is the gate: the preconditions are listed and must be met first |
| Two installations silently diverge | Documented as separate teams; no shared state is claimed |

## Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | `seat up` with a remote-looking home path | Refused with a stated reason |
| 2 | Any seat verb with `--host` | Unknown option, not a silent no-op |
| 3 | Docs | State that seats are local and name the workaround |
| 4 | Full suite | No regression |

## Effort

Not estimated in the phase map. This ADR's effort is **0 days of build** — it is a
decision record. The deferred work it gates is estimated at 15-25 days if ever
approved, dominated by the resumable-undo redesign.

## Open questions (owner, safe default)

| # | Question | Safe default |
|---|---|---|
| Q1 | Build remote seats now? | No — defer (Option C) |
| Q2 | Is the "two installations are two teams" workaround acceptable? | Yes, documented |
| Q3 | Should a `--host` flag exist as a stub? | No — a stub invites the assumption it works |
| Q4 | What unblocks this? | The four preconditions in §Decision 2, in order |

## Build slice

One slice, phase 48. Estimated 0.5-1 day (this ADR's estimate; the phase map
carries `n/e`). See `docs/planning/PHASES-45-48-BUILD-PLAN.md` for the order.

| Slice | Build | Tests |
|---|---|---|
| 48.1 | CLI refusal for `--host` on every seat verb; docs record the constraint, the precondition and the two-installations workaround | `--host` refused with `remote_seats_unsupported`; no `--host` flag exists on any verb |

No transport, no agent, no coordinator. The phase's product is a stated refusal
and a written precondition.

## Approval

Not yet accepted. Awaiting the owner's decision in `docs/planning/APPROVALS.md`.
