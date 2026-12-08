# FS-008: Seat supervisor, team spec and OpenRig interop

- **Status:** **Accepted (2026-12-07, owner).** Full spec, accepted as written with D-1 to D-8 locked. Phases 36-38 are authorised to build.
- **Date / owner:** 2026-12-07 / SabiRoute owner
- **Delivers:** `HARNESS_PLANE_SCOPE.md` items R-3 (supervisor), R-4 (team spec), R-5 (OpenRig interop), built as three slices in phases 36–38 (D-8: three slices, one review at the wave boundary).
- **Wave position:** W2 in `reports/PHASE35-40-PLAN-2026-12-07.md`. W3 = phase 36 (R-3), W4 = phase 37 (R-4), W5 = phase 38 (R-5).
- **Depends on (implemented, verified):**
  - FS-007 H0 manifest validation, H1 renderer/journal/undo (`baf86b9`), H2 seat service (`24224f4`), H3 wire telemetry and state inference (`24224f4`), H4 conformance and H5 `seat connect` CLI (`e3b3cdf`). All on `feat/tbr12-tbr13-build`; existing tests `tests/test_harness_manifest_h0.py`, `test_harness_renderer_h1.py`, `test_harness_seat_service_h2.py`, `test_harness_telemetry_h3.py`, `test_harness_conformance_h4.py`, `test_harness_cli_h5.py` must stay green.
  - R-0 decision (`reports/R-0-HARNESS-DISCOVERY-2026-12-05.md`): **supervisor transport is a PTY owned by the supervisor**; tmux is a human-attach surface only.
- **Companion docs:** `ADR-002_harness_plane_architecture.md` (seat definition, data model, journal, T4/T10 threats, Q4 managed-block rule), `HARNESS_PLANE_SCOPE.md` (D-10 SabiCrew name, D-11 least privilege), `HARNESS_MANIFEST_SPEC_v1.md`, `APPROVALS.md` Q2.

## Locked decisions (D-1 to D-8, from APPROVALS.md Q2 — not reopenable in this spec)

| # | Decision | Where honored |
|---|---|---|
| D-1 | PTY transport; tmux for attach only | §4 |
| D-2 | No auto-restart; opt-in `on-failure` | §7 |
| D-3 | Seat home under `.sabiroute/seats/<name>` | §3, §5 |
| D-4 | 30-day content-free journal | §8 |
| D-5 | `sabicrew.yaml` format 1 | §9 |
| D-6 | Accepted project memory only; seats propose | §11 |
| D-7 | Export-first interop | §10, §12 |
| D-8 | Phases 36–38 as three slices, one review at the wave boundary | §14 |

Also binding from earlier approvals: D-04 (SabiRoute does not filter tool calls on the wire), D-11 (least-privilege default, full access only per-seat with recorded reason), D-12 (ephemeral seat keys, hashed at rest, revoked on stop, default lifetime 12 h), D-09 (no OpenRig code or text copied), ADR-002 Q4 (project-file edits only via explicit flag, managed block, journaled).

## Goals

1. **Supervisor (R-3):** `sabiroute seat up | down | restart | ps | logs | attach | exec | exec-team | undo` managing seats as OS processes owned by a SabiRoute supervisor daemon, reusing the FS-007 seat service, renderer, journal, telemetry and ledger.
2. **Team spec (R-4):** `sabicrew.yaml` declares several seats, starts them together, with opt-in role guidance and shared project memory through the gateway.
3. **Interop (R-5):** SabiRoute usable as the model plane inside OpenRig (export community-harness presets); OpenRig rig specs convertible into `sabicrew.yaml` (import subset).

## Non-goals (unchanged from the outline; all Later, L-6 to L-9)

Seat messaging and queues, workflow engines, TUI/dashboard, sandboxes, remote hosts. No attempt to match OpenRig's team coordination features. SabiRoute never filters or rewrites harness tool calls on the wire (D-04).

---

## 1. Supervisor process model

A **supervisor** is a per-project daemon process, started lazily by the first `sabiroute seat up` for a project and owning every seat PTY of that project.

- **Identity and lock.** The daemon writes `.sabiroute/supervisor.lock` in the project root containing `{"pid": int, "started_at": iso8601, "socket": str}`. The lock file is created with `O_CREAT|O_EXCL`. If the lock exists and its PID is alive and the socket answers a health probe, the new invocation does **not** start a second daemon; it connects to the existing one. If the lock exists but the PID is dead or the socket probe fails, the stale lock is removed and a fresh daemon starts (stale-lock removal is logged as a `supervisor.stale_lock` event with the recorded PID).
- **Socket.** A unix domain socket at `.sabiroute/supervisor.sock` (mode 0600) carries the control protocol (request/response JSON lines). Windows fallback: a named pipe with the same contract. Only the project owner's OS user can connect.
- **Ownership.** Each seat harness process is a direct child of the supervisor, spawned in its own process group (`setsid`). The supervisor captures stdout/stderr through the PTY, the exit code, and the signal that killed it.
- **Idle exit.** The daemon exits 60 seconds after the last seat of its project stops (no seats in `up`, `blocked`, `waiting_restart` or any live state). Exit is journaled as a `supervisor.exit` event. On exit it removes the lock and socket.
- **Degraded mode.** If the socket is unavailable and cannot be established within 5 seconds, CLI commands that only need the FS-007 service (`ps`, `logs`, `undo`, `connect`/`exec` in foreground mode) fall back to **direct operation**: they act on the store directly, without a daemon. The CLI output is prefixed `[degraded: no supervisor]` and the seat record's `attach_tmux_session` is `null`. Any command that requires live process ownership (`up` spawn, `restart`, `attach`) fails with a typed error in degraded mode rather than guessing.
- **Crash behavior.** If the supervisor itself dies, seat children are **not** killed (they were `setsid`ed); they are re-parented and keep running. Their keys and TTLs are unaffected. The next supervisor start adopts running seat processes whose recorded PID matches a live process bound to the expected PTY; otherwise the seat row is marked `orphaned`, its key is revoked (D-12 backstop), and a `seat.orphaned` event is emitted. This is the zombie backstop from the risk table.

## 2. CLI surface

All verbs are project-scoped; `--project` defaults to the current project. Output is JSON with `--json`, human-readable otherwise. Exit codes: 0 success, 2 refused (typed refusal code in output), 3 degraded fallback used, 4 internal error.

| Verb | Behavior |
|---|---|
| `seat up [--team FILE] [--dry-run]` | Resolve manifest (or team file), run gate, issue key, render home, spawn under supervisor PTY, record row, journal, emit `seat_event`. See §3. |
| `seat down <name>` / `seat down --all` | Send SIGTERM to the seat process group; wait 10 s; SIGKILL; capture exit code; revoke key; write journal entry; emit `seat.stopped`. `--all` stops every seat of the project **and the supervisor** (supervisor shutdown is journaled). |
| `seat restart <name>` | `down` then `up` with a fresh key; `restart_count` +1; resume rules of §6 apply only when the process exited on its own or crashed — an operator `restart` is always a fresh start unless §6 conditions hold. |
| `seat ps [--all]` | Table: name, harness, model, state (§5), pid, uptime, restart_count, key expiry, budget spent/limit. Reads the store; works in degraded mode. |
| `seat logs <name> [--tail N] [--follow]` | Print the seat's redacted PTY capture (same redaction rules as §13.3: no key material, no rendered env values, canary strings redacted). Works in degraded mode from the on-disk capture file. |
| `seat attach <name>` | Attach a human terminal. See §4.2. |
| `seat exec <name>` | Non-interactive single-shot: ensures the seat is up (starting the supervisor if needed), waits for ready (§5), runs the harness attached to the caller's terminal, detaches cleanly on exit. This is the command embedded in OpenRig presets (§12). |
| `seat exec-team FILE` | Start all seats of a team file together, print the plan first unless `--yes`, honor dry-run semantics of `--dry-run`. |
| `seat undo <path>` | Restore journaled state per §8.3. |

## 3. Seat lifecycle: `up`

`seat up --manifest M --model V --name N [--budget {...}] [--permissions MODE] [--cwd DIR]` executes, in order; **any step failing aborts with a typed refusal and no partial state** (every step before it is rolled back — a key issued in step 3 is revoked before `up` returns):

1. **Resolve manifest** from the checksummed registry (`loader.py`), validate (H0 rules: unknown fields refused, argv lists not shell strings, `verified_against` present).
2. **Capability gate** via `SeatService.check_gate` (H2). Blocked → refuse with the block codes; never start.
3. **Issue ephemeral seat key** through the H2 `KeyIssuer` (existing `seat connect --exec` path): key hashed at rest (sha256), plaintext returned only to the seat environment, TTL 43200 s (12 h, D-12) via config `harness_plane.seat_key_ttl_s`. Bind key to seat, set budget and rate limit on the key.
4. **Bind virtual model** on the seat row (manifest virtual model id must exist in `config/config.yaml` registry; unknown model → refusal `model_unknown`).
5. **Render seat home** under `.sabiroute/seats/<name>` (D-3) with `render.py` (H1): only `connect.files` entries, path-confined, atomic writes, every write journaled with before/after sha256.
6. **Map permission mode** to harness flags per the client adapter (§6.1) and spawn the harness process under the supervisor PTY: argv from manifest, cwd from seat row, environment = seat home redirects + seat key + virtual-model base URL, **no other secrets in env** (T-09: gateway holds all upstream credentials; the seat key is the only credential the harness sees).
7. **Record the seat row**: `name, project, manifest_id, manifest_sha256, virtual_model, permission_profile, escalation_reason (nullable), pid, pty_master_path, cwd, seat_home, key_id, started_at, attach_tmux_session (null until §4.2 runs), ready_state ('unknown'), restart_count, status ('up'), budget_usd, rate_limit`.
8. **Journal entry** and `seat_event` `seat.started` with pid, pty master path, manifest sha256, key id (never key material).

`up` on an existing live seat name → refusal `seat_exists`. `up` of a quarantined manifest (sha256 in quarantine table, §13.5) → refusal `manifest_quarantined`.

## 4. Transport and attach

### 4.1 PTY (D-1)

The supervisor opens a PTY per seat (`pty.openpty`), spawns the harness on the slave side in its own process group, and mirrors master output to `.sabiroute/seats/<name>/pty.log` (mode 0600, redacted per §13.3) while keeping the master open for injection. Stdin injection for `attach` writes to the master. Teardown is `killpg(pid, SIGTERM)` → 10 s → SIGKILL, then the PTY master is closed. Exit code and terminating signal are captured from `waitpid`.

### 4.2 Attach

- **tmux present** (probed at runtime, not config): `seat attach` creates or reuses a tmux session named `sabiroute-<project>-<seat>` whose single pane runs `tmux attach` bridging to the seat PTY via a small `socat`/`cat` bridge started by the supervisor. Detach (`Ctrl-b d`) leaves the seat running. The session name is stored on the seat row (`attach_tmux_session`); repeated attaches reuse it. Session death (user kills it) does not stop the seat.
- **tmux absent** (or bridge fails): fallback to **direct PTY foreground**: the CLI connects the caller's terminal to the PTY master and blocks until the caller detaches with the escape sequence (default `Ctrl-]`, configurable) or the seat exits. Output states `[degraded attach: no tmux; detach with Ctrl-]]`.
- tmux availability is a **runtime capability flag**, recorded per attach attempt in the `seat_event` meta — it does not reopen D-1.

## 5. Ready inference

Readiness comes from the H3 telemetry state machine, never from the CLI's guess:

| State | Rule (H3 defaults; owner-tunable via `harness_plane.ready_*` config, FS-007 Q1) |
|---|---|
| `unknown` | before the seat's first gateway request |
| `working` | a request is in flight, or one completed within the last 30 s |
| `idle` | no model traffic > 30 s |
| `blocked` | last 3 requests refused |
| `degraded` | harness process not running, or upstream error rate over the 5-minute window |

`seat up` waits up to `--ready-timeout` (default 60 s) for the first `seat_event` from the gateway; on timeout it still returns success with `ready_state: unknown` and says so. `seat exec` uses the same wait. **No state is ever claimed without telemetry evidence**: `ps` shows `unknown` where evidence is absent.

## 6. Permissions

### 6.1 Manifest modes → harness flags

Each manifest declares `permissions.modes.<name>` with `argv_append` (H0 schema). The client adapter passes `argv_append` through verbatim; SabiRoute adds no flags of its own. The default mode is `permissions.default` (least privilege, D-11).

### 6.2 Escalation

- Full access requires **both** `--allow-full-access` and `--reason "<text>"` on `seat up`/`exec-team`. Either missing while requesting a full-access mode → refusal `escalation_incomplete`.
- The chosen profile name and the reason string are stored on the seat row (`permission_profile`, `escalation_reason`) and in the `seat.started` event.
- SabiRoute does not filter tool calls on the wire (D-04); the profile is what the harness itself enforces.

## 7. Restart policy (D-2)

- Default: **none**. A seat that exits stays exited; the exit code and signal are recorded and journaled.
- Opt-in `on-failure` (per seat: `restart_policy: on-failure` in team file or `--on-failure` on `up`):
  - Retry cap default **3**, configurable `harness_plane.restart_cap` (max 5).
  - Backoff 30 s / 60 s / 120 s before retries 1/2/3.
  - Each retry issues a **fresh key** (the old one is revoked first — D-12); `restart_count` increments; a `seat.restarted` event records attempt, backoff and reason.
  - After 5 cumulative restarts the seat is flagged `needs_manual_intervention` and no further auto-restart occurs.
  - **Never restart** if the seat key was revoked for budget or security reasons, or if the exit was an operator `down`; the condition (`key_revoked`, `operator_stop`) is recorded on the seat row and the reason surfaces in `seat ps`.
- `seat down --all` stops the supervisor, which cancels all pending restart timers.

## 8. Change journal

### 8.1 Schema and retention (D-4)

Reuse the `seat_change_journal` table from ADR-002/FS-007 H1: `(seat_id, path, before_hash, after_hash, backup_ref, at)`. Content-free: hashes and paths only — never prompts, rendered env values, or secrets. A daily pruning job (supervisor timer; CLI `seat prune-journal` for manual runs) deletes rows with `at` older than 30 days together with their content-addressed backup blobs. Pruning is itself idempotent and crash-safe (delete blob after row, on restart re-run).

### 8.2 What is journaled

Every `render.py` write (H1), every guidance-block write (§10), every `undo`, every seat home removal on `down` (the removal itself is journaled so `undo` can recreate an empty home), and supervisor start/exit.

### 8.3 Undo

`seat undo <path>`:

1. Look up the latest journal row for the path with a readable `backup_ref`.
2. Restore the blob to the path, atomic write, mode preserved.
3. Revoke the seat key bound to the seat (a rolled-back file may contain a stale key reference), emit `seat.undone` with path, before/after hashes.
4. If `backup_ref` is missing (pruned or backup failed): the journal entry is **final** — the command refuses with `undo_unavailable` and prints the last known hashes; no silent success.

## 9. Team spec `sabicrew.yaml` (format 1, D-5)

```yaml
format: 1
name: refactor-crew
project: sabiroute
restart_policy: none            # none | on-failure
seats:
  - name: planner
    harness: claude-code
    model: smart-planner        # SabiRoute virtual model id
    budget: { usd: 5 }
    permissions: ask            # must exist in that harness's manifest modes
    cwd: .
    guidance: roles/planner.md  # opt-in managed block, §10
```

Rules (each enforced, each tested):

1. **Unknown fields refused** at every level (file, seat entry) — validator error names the path.
2. `format` must be `1`; anything else → refusal `unsupported_format`.
3. Seat **names unique** within the file and not colliding with live seats of the project.
4. Each `harness` must resolve in the registry and each `model` must pass the capability gate; the whole file is refused before any seat starts if any seat fails (no partial crews).
5. **Total budget** (sum of seat budgets) is printed in the plan and must fit under `harness_plane.team_budget_cap_usd` if set; over cap → refusal `team_budget_cap`.
6. **No seat receives another seat's key**: keys are issued per seat at spawn time (§3 step 3); the team file never contains key material and a key found in the file is refused (`secret_in_team_file`).
7. `--dry-run` prints, per seat: resolved manifest + sha256, gate result, permission profile, rendered file list, budget, rate limit, cwd, guidance plan — and starts nothing. The dry-run plan is byte-stable for identical input (deterministic ordering) so it can be diffed.
8. `seat up --team FILE` without `--dry-run` runs the plan, then starts seats **sequentially** (each passes its gate and renders before the next starts) so a mid-file failure leaves a clean prefix; on failure the started prefix is torn down (`down --all` on that team) and the refusal reports what was rolled back.

## 10. Role guidance (managed block, ADR-002 Q4)

- Guidance targets: a file named in the seat's `guidance:` field (e.g. `roles/planner.md`, or `CLAUDE.md`/`AGENTS.md` when the owner explicitly points there). Default target is `seats/<name>/guidance.md` — inside the seat home, no project-file edit needed.
- Writes go **only inside a marked managed block**:

```
<!-- SABIROUTE MANAGED BLOCK: BEGIN -->
...guidance content...
<!-- SABIROUTE MANAGED BLOCK: END -->
```

- Markers are fixed literals; their line numbers and sha256 are journaled with every block write. Content outside the markers is **never read, never journaled, never overwritten** — a same-file write outside the block is refused (`guidance_outside_block`).
- Moving or removing markers is an owner-approved edit only: the block writer detects marker-line changes since the last journal entry and refuses (`markers_moved`), pointing at `seat undo`. Marker edits are themselves journaled.
- The guidance file is **separate from project memory** (ADR-001): guidance is per-seat instructions, memory is project knowledge (§11).

## 11. Shared project memory (D-6, ADR-001)

- Accepted project memory reaches every seat via gateway retrieval (ADR-001 B-1 path); SabiRoute adds no new retrieval channel.
- Seats may only **propose**: the seat calls the gateway endpoint `POST /api/seats/<id>/memory/propose` with a memory key. Seats have **no** memory-accept scope; the key's scope simply does not include acceptance, so a seat cannot accept its own or another's proposal (enforced at the gateway, not by convention).
- Proposal lifecycle: `pending` → owner review or accepted-pipeline → `accepted` or `rejected`. Each proposal is a journal entry `{proposer_seat, memory_key, status, at}`; status transitions append rows (history kept), acceptance itself flows through the existing ADR-001 acceptance pipeline.
- On `accepted`, memory becomes visible to all seats of the project through ordinary retrieval. No seat-scoped memory.

## 12. OpenRig interop

### 12.1 Export (D-7: export first)

- For each seat, `sabiroute seat export --rig <name> [--out DIR]` writes an OpenRig **community-harness preset** whose `command` is the bare executable `sabiroute seat exec <seat>` — a single argv token, **no shell syntax** (OpenRig refuses shell metacharacters in preset commands). The `sabiroute seat exec` wrapper (§2) connects the seat and launches the harness, so OpenRig supplies the terminal and team features while SabiRoute supplies models, keys, budget and telemetry.
- Preset schema is generated against the **pinned OpenRig version's documented schema** (recorded in the export output as `preset_schema_ref`); conformance is checked with OpenRig's own validator when OpenRig is installed, otherwise the export reports `validator: untested` (never a silent pass).
- **D-09:** no OpenRig code or text is copied into the preset or the repo; field names follow OpenRig's public schema only. License and notice files of the pinned OpenRig release are re-checked at export time (a recorded checklist item in the export event; a changed license fails the export with `openrig_license_changed` pending owner review).

### 12.2 Import (subset)

- `sabiroute seat import --rig-spec FILE --out sabicrew.yaml` reads a subset of an OpenRig rig spec: seats (name, harness, model), and emits a `sabicrew.yaml` format 1.
- **Unsupported fields are reported, never silently dropped**: every ignored field is listed in the command output and as a comment header in the generated file.
- Manifest provenance is carried through: a seat whose harness has no SabiRoute manifest gets `status: local` on the generated entry, and a harness flagged `untested` keeps the flag — both surface at `up` time as gate warnings, never as hidden pass.
- The same license/notice check as §12.1 runs at import time.

## 13. Failure modes (stated outcomes)

| Failure | Outcome |
|---|---|
| Manifest fails validation or gate at `up` | Typed refusal; nothing spawned; no key issued; manifest sha256 recorded on the refusal |
| Manifest fails repeatedly (3 gate failures within 24 h) | Manifest sha256 quarantined (`harness_manifest` quarantine table); `up` of it refuses with `manifest_quarantined` until an owner clears it; other manifests unaffected |
| Seat key issuance fails (no DB, config error) | `up` aborts before render; no home written |
| Render conflict (target file modified since journal) | H1 `RenderRefused` (`close-modified`); `up` refuses; operator resolves via `seat undo` or clean |
| Harness binary missing at spawn | `up` refuses `harness_not_found`; key revoked (rollback) |
| Seat crashes | Exit code + signal captured; journal entry; `seat.exited` event; restart per §7 only |
| Supervisor crashes | Children survive (§1); next start adopts or marks `orphaned` and revokes keys |
| Hard kill of everything, keys leak | TTL 43200 s is the backstop (D-12); keys expire without action |
| tmux missing / bridge fails | Degraded attach (§4.2), seat keeps running |
| tmux session killed by user | Seat unaffected; `attach_tmux_session` cleared on next attach |
| Journal backup missing at undo | `undo_unavailable` refusal; entry final; hashes printed |
| Journal retention expiry | Rows + blobs pruned after 30 days (D-4); undo of a pruned path refuses |
| Key revoked for budget while seat running | Gateway refuses requests; seat enters `blocked` (telemetry); auto-restart suppressed (§7) |
| Team file: unknown field / dup name / failed gate | Whole-file refusal before any start (§9) |
| Guidance target outside managed block | Refusal `guidance_outside_block`; file untouched |
| Markers moved since last write | Refusal `markers_moved`; owner edit path only |
| Secret material found in team file | Refusal `secret_in_team_file` |
| OpenRig not installed at export | Preset written; `validator: untested` reported |
| OpenRig license/notice changed | Export/import fails `openrig_license_changed` pending owner review |
| Logs contain secrets (canary test) | §13.3 redaction fails the test; PTY capture never carries key material |

### 13.3 Log redaction (T10)

PTY capture and `seat logs` redact: seat key plaintext (never enters capture — keys live in env only and the capture filter drops any `sk-`-prefixed or base64 key-shaped token as belt-and-braces), rendered env values, and any string registered as a canary in the test suite. Telemetry carries ids and counts only (ADR-002 T10).

### 13.5 Quarantine

A quarantine row is `(manifest_sha256, quarantined_at, reason, cleared_by, cleared_at)`. Owner clears with `sabiroute seat unquarantine --sha256 <hash> --reason "..."`; the clear is journaled.

## 14. Build slices (D-8: three slices, one review at the wave boundary)

| Slice | Phase | Builds | Review |
|---|---|---|---|
| S1 | 36 (W3) | §1, §2, §3, §4, §5, §6, §7, §8 — supervisor daemon, lifecycle CLI, attach, permissions, restart, journal | one owner review at the W2/W3 boundary |
| S2 | 37 (W4) | §9, §10, §11 — team spec, guidance blocks, memory proposals | owner review |
| S3 | 38 (W5) | §12 — OpenRig export and import | owner review |

Slices land on `feat/tbr12-tbr13-build` lineage; each slice keeps the FS-007 test suite green.

## 15. Configuration

New keys under `config/config.yaml` (all additive, all behind the feature flag):

```yaml
harness_plane:
  enabled: false              # master flag (§16)
  seat_key_ttl_s: 43200       # D-12
  restart_cap: 3              # D-2 opt-in cap, max 5
  team_budget_cap_usd: null
  ready_idle_window_s: 30     # FS-007 Q1 defaults
  ready_blocked_refusals: 3
  ready_timeout_s: 60
  journal_retention_days: 30  # D-4
```

## 16. Rollback and flag-off behavior

- `harness_plane.enabled: false` (the shipped default until the owner flips it): **all** seat operations refuse with `harness_plane_disabled`; the CLI prints the manual re-enable instruction (`config set harness_plane.enabled true`). Supervisor refuses to start.
- Migrations for the new tables (`supervisor` state, quarantine, journal pruning columns, memory proposal journal) are **additive only** and only created when the flag is on; with the flag off the database behaves exactly as before FS-008.
- If a rendered config misbehaves in the field: `seat undo <path>` restores journaled state and revokes the seat key (§8.3). A misbehaving manifest is quarantined by sha256 (§13.5) without affecting other seats.
- Full disable path: `seat down --all` (stops supervisor and seats) → `config set harness_plane.enabled false` → additive migrations remain but are inert.

## 17. Acceptance tests

New test files: `tests/test_fs008_supervisor_lifecycle.py`, `tests/test_fs008_journal.py`, `tests/test_fs008_permissions.py`, `tests/test_fs008_sabicrew.py`, `tests/test_fs008_interop.py`, `tests/test_fs008_regression.py`. Harness version note: lifecycle tests run against a stub harness script (a pinned fixture in `tests/fixtures/`); conformance-grade runs reuse the H4 runner.

### Lifecycle

| Test | Expected outcome |
|---|---|
| `test_up_spawns_pty_and_records_row` | seat row has live pid, pty_master, started_at, ready_state `unknown`, key bound |
| `test_up_refuses_existing_seat_name` | refusal `seat_exists`, no second spawn |
| `test_down_terminates_process_group_and_revokes_key` | exit code captured, key revoked at gateway, `seat.stopped` event |
| `test_down_all_stops_supervisor` | supervisor exits, lock/socket removed, no pending restart timers |
| `test_restart_fresh_key_each_time` | old key revoked before new issue; `restart_count` increments |
| `test_supervisor_lock_single_instance` | second `up` connects to first daemon, no second process |
| `test_stale_lock_reclaimed` | dead-PID lock removed, fresh daemon starts, event recorded |
| `test_supervisor_idle_exit_60s` | daemon exits after last seat stops (clock-injected) |
| `test_supervisor_crash_orphans_and_revokes` | orphaned seat marked, key revoked |
| `test_degraded_mode_ps_and_logs` | store-backed verbs work with `[degraded: no supervisor]` prefix |
| `test_attach_tmux_session_named` | session `sabiroute-<project>-<seat>` created, detach leaves seat up |
| `test_attach_fallback_without_tmux` | degraded foreground attach, escape detaches, seat survives |
| `test_ready_states_from_telemetry` | `unknown`/`working`/`idle`/`blocked` transitions match §5 rules with synthetic events |
| `test_resume_supported_vs_fresh` | manifest `resume.supported: true` + intact journal → resume; else fresh start with `seat restarted fresh after crash at <ts>` event and `restart_count` +1 |
| `test_exit_code_and_signal_captured` | SIGTERM and crash exits both recorded on the row |

### Journal

| Test | Expected outcome |
|---|---|
| `test_journal_content_free` | no row contains prompt text, env values, or key material (canary scan) |
| `test_undo_restores_and_revokes` | path restored byte-exact from backup_ref, key revoked, `seat.undone` event |
| `test_undo_missing_backup_refuses` | `undo_unavailable`, hashes printed, no write |
| `test_journal_prune_30d` | rows + blobs older than 30 days removed; newer kept; idempotent re-run |
| `test_manifest_quarantine_sha256` | 3 gate failures quarantine the sha256; other manifests unaffected; unquarantine clears |

### Permissions

| Test | Expected outcome |
|---|---|
| `test_default_least_privilege` | spawned argv matches `permissions.default.argv_append` |
| `test_full_access_requires_flag_and_reason` | missing either → `escalation_incomplete`; both → profile+reason on row and event |
| `test_no_wire_filtering` | SabiRoute adds no filtering middleware; proxy behavior unchanged with flag on (D-04 regression) |
| `test_guidance_managed_block` | write inside markers succeeds; outside → `guidance_outside_block`; moved markers → `markers_moved`; markers journaled with line numbers + sha256 |

### Team / sabicrew

| Test | Expected outcome |
|---|---|
| `test_dryrun_plan_no_seats_started` | plan printed; zero rows, zero keys, zero processes |
| `test_dryrun_deterministic` | identical input → byte-identical plan |
| `test_unknown_fields_refused` | named refusal path per level |
| `test_duplicate_seat_names_refused` | refusal before any start |
| `test_capability_gate_per_seat` | one failing seat refuses the whole file; no partial crew |
| `test_total_budget_enforced` | sum shown; cap exceeded → `team_budget_cap` |
| `test_no_cross_seat_keys` | each key bound to exactly one seat id |
| `test_team_partial_failure_rollback` | mid-file failure tears down started prefix, reports rollback |
| `test_memory_propose_only` | seat-scope key has no accept scope; proposal rows carry proposer/key/status/at |

### Interop

| Test | Expected outcome |
|---|---|
| `test_export_preset_bare_command` | preset `command` is a single argv token `sabiroute seat exec <seat>`, no shell metacharacters |
| `test_export_validator_untested_without_openrig` | reports `validator: untested`; never fake-passes |
| `test_import_reports_unsupported_fields` | every ignored field listed in output and file header |
| `test_import_carries_local_and_untested` | `status: local` and `untested` flags preserved into sabicrew.yaml |
| `test_license_notice_check` | changed OpenRig license/notice → `openrig_license_changed` refusal |

### Regression (flag off)

| Test | Expected outcome |
|---|---|
| `test_flag_off_all_seat_ops_refuse` | every §2 verb refuses `harness_plane_disabled` |
| `test_flag_off_existing_routes_unchanged` | full pre-FS-008 test suite green with flag off; no new tables created |
| `test_fs007_suite_green` | H0–H5 tests pass unchanged on the FS-008 lineage |

## 18. Decisions taken beyond D-1..D-8 (owner-overturnable)

Recorded here so the owner can overturn any of them at acceptance without reopening D-1..D-8:

1. Supervisor = per-project daemon with `supervisor.lock` + unix socket; 60 s idle exit; degraded direct-operation fallback (exit code 3) when the socket is unavailable.
2. `up` is all-or-nothing per seat: any step failure rolls back (key revoked) before returning.
3. Seat rows record `pid`, `pty_master_path`, `started_at`, `attach_tmux_session`, `ready_state`, `restart_count`; exit code and terminating signal captured on stop.
4. tmux fallback (no tmux → direct PTY foreground with `Ctrl-]` detach) is a runtime capability flag, not a D-1 change.
5. Ready thresholds reuse the FS-007 Q1 owner-tunable defaults; `up --ready-timeout` expires to `unknown`, never to a claim.
6. `on-failure`: cap 3 (max 5), backoff 30/60/120 s, fresh key per restart, `needs_manual_intervention` after 5 cumulative restarts, `down --all` stops the supervisor.
7. Journal pruning is a daily supervisor timer plus manual `seat prune-journal`; backup blob deleted after the row (crash-safe re-run).
8. Resume only with `resume.supported: true` **and** an unbroken journal **and** a still-valid key; refusal of resume is recorded as an event with the timestamp.
9. Team starts are **sequential** with prefix rollback on failure (no parallel start), and dry-run plans are byte-stable.
10. Guidance default target is `seats/<name>/guidance.md` inside the seat home (no project-file edit by default); managed-block markers are fixed literals whose line numbers + sha256 are journaled.
11. Memory proposals go through `POST /api/seats/<id>/memory/propose`; accept scope does not exist for seat keys (gateway-enforced); proposal history is append-only rows.
12. `seat exec` is a new verb wrapping `connect --exec` semantics plus supervisor readiness wait; it is the only command embedded in OpenRig presets.
13. Manifest quarantine: 3 gate failures per sha256 within 24 h quarantines; owner clears via `unquarantine`.
14. New config keys all live under `harness_plane.*`; shipped default `enabled: false`; re-enable is a manual `config set` after review.

## Approval

- [x] The spec is accepted as written; D-1 to D-8 stay locked and are not reopened.
- [x] Section 18's decisions beyond D-1..D-8 are accepted at their stated values, overturnable by the owner at any time.
- [x] Phases 36 (R-3 supervisor), 37 (R-4 team spec) and 38 (R-5 OpenRig interop) are authorised to build in that order, with one review at the wave boundary (D-8).

Approved by: SabiRoute owner Date: 2026-12-07 Conditions: none. No further owner gate for 36-38.

*Recording note 2026-12-07: transcribed from the owner's verbatim reply relayed by
chef-p@external — "I accept, they should start cooking immediately!" The acceptance
is the owner's; the agent recorded it and did not author it.*
