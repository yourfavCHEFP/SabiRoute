# Phase 15 — the two owner actions, 2026-12-03

Scope: items 4 and 5 of `PHASE-15-STATUS-2026-12-03.md`. Neither can be closed
by an agent: one is prohibited by `CLAUDE.md` §9A, the other needs a person
listening. This is the procedure for each.

## 1. `docs/planning/APPROVALS.md` — owner-only, about 5 minutes

Agents may not edit it. The work is mechanical.

1. Open `docs/planning/APPROVALS.md`.
2. Find the Phase 15 / console slice entries.
3. Change the status line from `Proposed` to `Accepted` for each slice you approve.
4. Tick that slice's checkbox.
5. Enter the decision date and your initials.
6. Touch nothing else in the file.

Verify (expect no output for the approved slices):

```
grep -n "Proposed" docs/planning/APPROVALS.md
```

Record: append one line to item 2 of `PHASE-15-CLOSURE-2026-12-02.md`:

```
Item 2 closed YYYY-MM-DD: APPROVALS.md slices marked Accepted at <sha>.
```

Acceptance: every slice the Phase 15 build rests on is `Accepted`, or is
explicitly listed as deferred with a reason. Do not mark a slice Accepted
merely to unblock a status line.

## 2. Human screen-reader pass — human-only, about 20 minutes

The automated substitute is already accepted, so this is optional. It is the
only thing that upgrades the claim from "accessibility tree verified" to
"human-verified".

Protocol (macOS, VoiceOver):

1. Start the fixture server:
   `SABIROUTE_ADMIN_KEY=<key> PYTHONPATH=src ./.venv/bin/python scripts/phase15_browser_verify.py`
2. Open `http://127.0.0.1:8099/admin/dashboard/`, paste the key, choose Connect.
3. Turn VoiceOver on (Cmd-F5). Ctrl stops speech.
4. Rotor to Landmarks (VO-U): expect eight named regions. A route panel reading
   "Provider topology" for a different panel was the 2026-12-03 defect; it must
   not come back.
5. Tab through the header: Connect, Forget key, the three theme radios, search.
   Every control must announce a name and its state.
6. VO-Cmd-T in the Deployments table: headers read once; one row per
   deployment; unmeasured values spoken as "dash", never "zero".
7. Press Enter on a topology node: "pressed" is announced, and changes.
8. Stop the fixture server and wait for the next poll: panels go Stale, and the
   stale description is announced, not merely displayed.
9. Press Escape: selection clears and that is announced.

Record: date, OS, browser, VoiceOver version, what was heard at each step, and
any defect found. File defects rather than noting them here alone.

Acceptance: either the note exists for this cycle, or the owner restates the
substitute acceptance in writing. A note claiming a pass that did not happen is
worse than no note.

## 3. Exit criteria

| Item | Closes when |
|---|---|
| 1–3 (build) | Closed by this PR: 86 Phase 15 tests plus the verdict measurement |
| 4 | Owner marks the slices Accepted and records the date |
| 5 | Owner runs the protocol and records a note, or restates the substitute |

Until all four rows are true, the honest status is: Phase 15 Complete on
implementation, tests, runtime evidence and documentation; human listening
still unproven.
