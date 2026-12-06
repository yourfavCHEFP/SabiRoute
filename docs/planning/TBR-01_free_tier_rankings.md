# TBR-01: Free-tier rankings (read-only)

- **Status:** **Accepted (2026-12-06, owner).**
- **Tier:** B — ledger row 7, "Free-tier discovery / rankings".
- **Numbering:** `TBR-` prefix avoids the existing harness-plane `FS-008`.
- **Depends on:** `scripts/probe_capabilities.py` output; no routing dependency.
- **Owner instruction:** "okay, let's accept the specs then, bring it on !" — reopens the row D3 left deferred.

## Problem

The 2026-12-05 probe produced per-alias capability evidence, but no deterministic
way to read it as a ranking. Without one, "which free alias is best" is answered
ad hoc, and an unprobed alias can be mistaken for a bad one.

## Goals / non-goals

Goals:
1. A pure ranking function over probe JSON: one row per alias, a score equal to
   the count of capabilities with outcome `SUPPORTED`, alphabetical tie-break.
2. An explicit `unprobed` state for any alias with a `NO_CREDENTIAL` cell;
   unprobed aliases are neither ranked as failures nor as successes.
3. `ERROR_*`, `UNSUPPORTED` and `NOT_APPLICABLE` never count as `SUPPORTED`.
4. A read-only CLI `sabiroute free-tiers --input FILE` that prints the table and
   writes nothing, makes no network call and prints no credential value.

Non-goals: no routing change, no provider calls, no config writes, no UI, no
claim that a ranked alias is healthy or authenticated right now.

## Slice 1 (this build)

`src/sabiroute/freepool/rankings.py`, tests, and a CLI branch in `main.py`.
Input is the existing probe schema (`verdict`, `capabilities`, `matrix`);
output is frozen dataclasses. Missing or malformed input exits 2 with a message.

## Acceptance

- The 2026-12-05 matrix ranks its six configured aliases deterministically;
  no `ERROR_*` cell raises a score.
- A `NO_CREDENTIAL` cell makes its alias `unprobed`, not low-ranked.
- Re-running the CLI on the same input produces byte-identical output.
- No file is written; no env value is printed; full suite stays green.

## Approval

Accepted by the owner 2026-12-06: "okay, let's accept the specs then, bring it on !".
Open questions: none — the defaults above are accepted.
