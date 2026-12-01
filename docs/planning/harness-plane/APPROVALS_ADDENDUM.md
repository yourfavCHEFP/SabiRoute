# Approvals addendum (Harness Plane)

Same rules as `docs/planning/APPROVALS.md`: only the owner accepts; agents never edit status lines. Copy a section below into `APPROVALS.md` or sign here and commit.

## HARNESS_PLANE_SCOPE.md (decisions D-07 to D-12)
- [ ] D-07 Harness Connect (R-0 to R-2b) is built before memory Slice B.
- [ ] D-08 Architecture is the phased native Harness Plane plus OpenRig interop (not a rewrite, not a hard dependency).
- [ ] D-09 Independent implementation; no OpenRig code or text copied; Apache-2.0 obligations honored if anything is reused; no OpenRig branding.
- [ ] D-10 SabiCrew is my chosen name; I will run a name-conflict and trademark check before any public release.
- [ ] D-11 Every seat is least-privilege by default; full access only per seat with a recorded reason.
- [ ] D-12 Seat keys are ephemeral, hashed at rest, revoked on stop; default lifetime 12 hours (or my value: ______).
- [ ] I accept the 23 to 35 ideal-day estimate for Harness Connect as a planning figure, not a promise.

Approved by: ______  Date: ______  Conditions: ______

## ADR-002 (Harness Plane architecture)
- [ ] Open questions Q1 to Q5 answered or defaults accepted (12 hours; tmux or PTY decided in R-0; 8 seats per project; no project-file edits without an explicit flag; second reference harness chosen after R-0).
- [ ] Out-of-scope list acceptable (no messaging, TUI, sandboxes, remote hosts, wire-level tool-call filtering).
- [ ] Threat model T1 to T12 reviewed.

Approved by: ______  Date: ______  Conditions: ______

## FS-007 (Harness Connect)
- [ ] Open questions Q1 to Q4 answered or defaults accepted.
- [ ] New code stays behind `harness_plane.enabled: false` until its tests pass.
- [ ] R-0 discovery is finished and estimates revised before R-1 starts. Recommended condition: `Accepted with condition: re-estimate after R-0`.

Approved by: ______  Date: ______  Conditions: ______
