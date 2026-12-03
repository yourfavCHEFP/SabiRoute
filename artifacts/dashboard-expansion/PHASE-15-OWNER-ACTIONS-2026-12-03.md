# Phase 15 — the two owner actions, 2026-12-03

Scope: items 4 and 5 of `PHASE-15-STATUS-2026-12-03.md`. Neither can be closed
by an agent: one is prohibited by `CLAUDE.md` §9A, the other needs a person
listening. This is the procedure for each.

## 1. `docs/planning/APPROVALS.md` — there is no Phase 15 entry

Checked against the file on 2026-12-03. It carries three sections —
SCOPE_v1.md, ADR-001, FS-001 — and **no Phase 15 or console entry**. An earlier
draft of this document told the owner to "tick the Phase 15 boxes"; that
instruction was wrong. There is nothing here to tick for Phase 15.

What the file does show, and what is genuinely unresolved:

- All three sections carry `Approved by: owner Date: 2026-12-02`, while every
  checkbox above those lines is unticked.
- The file's own procedure says acceptance means changing that document's first
  status line to `Accepted (YYYY-MM-DD, owner)`. No file under `docs/planning`
  contains such a line, and `SCOPE_v1.md` has no status line at all — line 3 is
  a metadata paragraph — so step 2 of the procedure has nowhere to land.
- The gate reads "Agents may not start a slice until its document is Accepted."
  Phase 15 was built and merged on 2026-12-03 under that gate.

Owner decision — one of:

- **(a)** Treat 2026-12-02 as the real acceptance date and reconcile: tick the
  boxes, add `Accepted (2026-12-02, owner)` where a status line exists or create
  one, and commit those documents alone as the file requires; or
- **(b)** Demote the footers to "approved in principle; formal acceptance not
  executed" and keep the gate honest about it.

Paste-ready text for (a) is in `APPROVALS-DRAFT-2026-12-03.md`.

Separately: decide whether Phase 15 should have a retroactive entry. It has
none today, and nothing in the build waits on one.

Acceptance: APPROVALS.md and the three documents agree with each other, and
nothing claims a state the documents themselves do not show.

## 2. Human screen-reader pass — human-only, about 20 minutes

The automated substitute is already accepted, so this is optional. It is the
only thing that upgrades the claim from "accessibility tree verified" to
"human-verified".

Protocol (macOS, VoiceOver). The operational form, with the expected
announcement for each step captured from the real accessibility tree, is
`SCREEN-READER-SHEET-2026-12-03.md`:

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
