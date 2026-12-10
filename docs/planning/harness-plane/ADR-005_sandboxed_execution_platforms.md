# ADR-005: Sandboxed execution platforms for seats

- **Status:** Proposed — awaiting owner decision
- **Date:** 2026-12-09
- **Phase:** 47 (L-8)
- **Depends on:** phase 36 (R-3 seat supervisor, merged)
- **Precedent:** FS-008 §6 (permission profiles), ADR-002 (harness plane architecture)

## Context and evidence

A seat runs a harness CLI as a child process with a permission profile that maps to
harness flags (`FS-008 §6.1`). That is a **cooperative** control: it asks the harness
to behave. It does not stop a harness — or a tool the harness invokes — from reading
`~/.ssh`, writing outside the seat home, or opening a network connection.

The question this ADR answers is whether SabiRoute should provide **enforced**
isolation, and if so, on which platforms.

Evidence available today:

| Fact | Source |
|---|---|
| Seats run as child processes with a PTY | FS-008 §1, §4.1 |
| Permission profiles are harness flags, not OS enforcement | FS-008 §6.1 |
| Seat homes are isolated directories | FS-008 §3, D-3 |
| No sandbox code exists | `harness/` module listing |
| L-8 was never estimated | `HARNESS_PLANE_SCOPE.md` |

## Options

### Option A — Implement sandboxing per platform

Linux: namespaces / bubblewrap / firejail. macOS: `sandbox-exec` profiles. Windows:
AppContainer or Job Objects.

- **For:** real enforcement; a seat that cannot read `~/.ssh` regardless of what it
  tries.
- **Against:** three platform implementations, three failure modes, three test
  matrices. `sandbox-exec` is deprecated and its profile language is undocumented.
  A sandbox that is subtly wrong is worse than a stated absence of one, because it
  invites trust it has not earned.

### Option B — Declare isolation, refuse what cannot be provided

The manifest declares the isolation it requires (`none`, `process`, `container`,
`vm`). The supervisor checks what the current platform can actually provide and
**refuses to launch** a seat whose requirement it cannot meet.

- **For:** honest; small; no platform-specific code; the refusal is the safety
  property.
- **Against:** does not add enforcement — it only stops SabiRoute from pretending.

### Option C — Delegate to an external sandbox

Require the operator to launch seats inside a container or VM and have SabiRoute
detect that it is inside one.

- **For:** real enforcement with no new code; uses tooling that already exists.
- **Against:** detection is best-effort; a seat that *thinks* it is sandboxed and is
  not is the exact failure this ADR exists to prevent.

## Decision

**Option B now, with Option C as the supported path and Option A deferred.** Adopted
at the safe default; the owner may overturn.

Rationale: the honest move is to make the absence of enforcement **visible and
blocking**, not to ship a partial sandbox that reads as a guarantee. A manifest that
requires `container` isolation will not launch on a machine that cannot provide it,
and the error says so. An operator who wants enforcement runs the seat in a container
and declares `container`; SabiRoute verifies the declaration against detectable
evidence and refuses when the evidence is absent.

### What SabiRoute builds

1. **`isolation` in the manifest** — a required field, closed set:
   `none`, `process`, `container`, `vm`. Default `none`, stated explicitly.
2. **A capability probe** — detects whether the current process is inside a
   container (`/.dockerenv`, cgroup inspection), a VM (hypervisor CPU flag), or
   neither. The probe reports what it found; it never guesses.
3. **A launch gate** — a seat whose declared `isolation` exceeds what the probe
   evidences is **refused**, with the declared and detected values both named.
4. **A visible state** — `sabiroute seat ps` shows the declared and detected
   isolation per seat, and the dashboard shows the same. A seat running with
   `isolation: none` is labelled as unsandboxed, not left blank.

### What SabiRoute does not build

- Any sandbox implementation. No namespaces, no `sandbox-exec`, no AppContainer.
- A claim that `process` isolation is enforcement. `process` means "a separate
  process with a permission profile" — cooperative, and labelled as such.

## Threat model

| Threat | Mitigation |
|---|---|
| A seat reads files outside its home | Not prevented. Stated in `seat ps` and the dashboard; the operator's remedy is a container |
| A seat opens an unexpected network connection | Not prevented. Same disclosure |
| A manifest claims `container` but runs bare | Refused at launch — the probe is the check |
| A probe false-positives (thinks it is sandboxed when it is not) | The probe reports evidence, not a verdict; a seat is only accepted when the evidence matches the declaration, and the evidence is shown |
| A user reads `isolation: process` as a security guarantee | The label says "cooperative, not enforced" wherever it is rendered |

## Data model (proposed names)

```
harness/isolation.py
  IsolationLevel = Literal["none", "process", "container", "vm"]
  probe() -> IsolationEvidence(level, evidence: list[str], detected_at)
  check(declared: IsolationLevel, evidence: IsolationEvidence) -> LaunchDecision
```

## Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | Manifest with no `isolation` | Defaults to `none`, launches, labelled unsandboxed |
| 2 | `isolation: container` on a bare host | Refused, declared and detected both named |
| 3 | `isolation: container` inside a container | Launches |
| 4 | `isolation: vm` on a bare host | Refused |
| 5 | `isolation: process` | Launches, labelled "cooperative, not enforced" |
| 6 | Probe evidence | Listed, not summarised into a verdict |
| 7 | `seat ps` | Declared and detected isolation both shown |
| 8 | Dashboard | Same two values, same labels |
| 9 | Invalid `isolation` value | Manifest validation refuses |
| 10 | Full suite | No regression |

## Effort

Not estimated in the phase map. This ADR's estimate: **4-6 days** — manifest field and
validation (1), probe (1.5), launch gate (1), rendering in CLI and dashboard (1),
tests (1.5).

## Open questions (owner, safe default)

| # | Question | Safe default |
|---|---|---|
| Q1 | Build sandboxing or declare-and-refuse? | Declare-and-refuse (Option B) |
| Q2 | Is `isolation` required or optional in the manifest? | Required, default `none`, stated explicitly |
| Q3 | Should a bare-host seat be refused by default? | No — refused only when the manifest asks for more than the host provides |
| Q4 | Is container detection trustworthy enough to gate on? | It gates only when the declaration exceeds `process`; the evidence is always shown |

## Build slice

Three slices, phase 47. Estimated 4-6 days (this ADR's estimate; the phase map
carries `n/e`). See `docs/planning/PHASES-45-48-BUILD-PLAN.md` for the order.

| Slice | Build | Tests |
|---|---|---|
| 47.1 | `harness/isolation.py`: `IsolationLevel`, `IsolationEvidence`, `probe()`, `check()` | probe on bare host; probe inside container; `check` matrix |
| 47.2 | Manifest field `isolation` (required, default `none`), validation, supervisor launch gate | invalid value refused; `container` on bare host refused; `container` in container launches |
| 47.3 | `seat ps` and dashboard render declared + detected, with the "cooperative, not enforced" label | CLI row; dashboard row |

**Probe detail:** reads `/.dockerenv`, `/proc/1/cgroup`, `/proc/cpuinfo`
(`hypervisor` flag) and, when present, `systemd-detect-virt`. It reports the
evidence lines it found and never summarises them into a verdict.

## Approval

Not yet accepted. Awaiting the owner's decision in `docs/planning/APPROVALS.md`.
