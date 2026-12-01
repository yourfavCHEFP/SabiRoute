# FS-008: Seat supervisor, team spec and OpenRig interop (outline)

- **Status:** Proposed as an **outline**. Write the full spec after FS-007 milestones H0 to H3 are done and R-0 has settled the open questions.
- **Date / owner:** 27 November 2026 / SabiRoute owner
- **Existing phases:** 17, 18, 19, 20
- **Scope source:** `HARNESS_PLANE_SCOPE.md` items R-3, R-4, R-5 (and later R-6); ADR-002
- **Effort (my estimates, unverified):** R-3 12-18 days, R-4 6-10, R-5 4-6
- **Depends on:** R-2b for R-3; R-3 and ADR-001 (B-1) for R-4; R-3 for R-5

## Goals
1. **Supervisor (R-3):** `sabiroute seat up | down | restart | ps | logs | attach` for seats as OS processes owned by SabiRoute, with isolated homes, the change journal and permission profiles from FS-007.
2. **Team spec (R-4):** one file that declares several seats and starts them together, with optional role guidance and shared project memory through the gateway.
3. **Interop (R-5):** make SabiRoute usable as the model plane inside OpenRig, and let OpenRig users adopt it without leaving OpenRig.

## Non-goals
Messaging and queues between seats, workflow engines, TUI, sandboxes, remote hosts (all Later, L-6 to L-9). No attempt to match OpenRig's team coordination features.

## Supervisor design questions (settle in R-0 with evidence)
| Question | Criteria |
|---|---|
| tmux or PTY | Detached sessions and attach support, log capture, portability (tmux is not native on Windows; WSL2 only), dependency footprint, behavior under SabiRoute's Python runtime |
| Restart policy | Default none; opt-in `on-failure` with a small retry cap; never restart a seat whose key was revoked for budget or security reasons |
| Readiness | `ready.kind` from the manifest; never claim ready without evidence |
| Resume | Only for harnesses whose manifest declares and verifies it; otherwise a seat restarts fresh and says so |
| Logs | Redacted; keys and rendered env values never written |

## Team spec sketch (`sabicrew.yaml`, format 1, illustrative)
```yaml
format: 1
name: refactor-crew
project: sabiroute
seats:
  - name: planner
    harness: claude-code
    model: smart-planner          # a SabiRoute virtual model id
    budget: { usd: 5 }
    permissions: ask
    cwd: .
    guidance: roles/planner.md    # opt-in managed block, journaled
  - name: coder
    harness: opencode
    model: fast-coder
    budget: { usd: 3 }
    permissions: ask
```
Rules: dry run by default (prints the plan, files, budgets and the capability check per seat); unknown fields refused; seat names unique; each seat's model must pass the capability gate; total budget shown before start; no seat receives another seat's key.

## Shared memory (with ADR-001)
Accepted project memory reaches every seat through the gateway regardless of harness. Seats may only propose. A seat's guidance file is separate from memory and is never written outside a marked, journaled block.

## OpenRig interop sketch (to verify in R-5)
- **Export:** for each seat write an OpenRig community-harness preset whose `command` is a bare `sabiroute seat exec <seat>` (no shell syntax, which OpenRig refuses). That wrapper connects the seat and launches the harness, so OpenRig supplies the terminal and team features while SabiRoute supplies the models, keys, budget and telemetry. [Inference: confirm against OpenRig's preset rules at the pinned version.]
- **Import (later):** read a subset of an OpenRig rig spec (seats, harness names, models) and produce a `sabicrew.yaml`; unsupported fields are reported, never silently dropped.
- No OpenRig code or text is copied (D-09). Check OpenRig's license and notice files again at that time.

## Acceptance tests (outline)
Lifecycle (up, down, restart, ps, logs, attach); seat keys revoked on every exit path; isolated homes and journal intact after crashes; team plan dry run matches what `up` does; budgets and gating enforced per seat; interop export produces presets that OpenRig's own validator accepts (tested only if OpenRig is installed; otherwise reported untested); regression with the flag off.

## Risks
tmux availability and portability; zombie processes and leaked keys on hard kills (TTL is the backstop); harness updates silently changing flags (version warnings); scope creep toward OpenRig's feature set.

## Approval
Not requested until the full spec is written.
