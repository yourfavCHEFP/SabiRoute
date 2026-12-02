# Console v4.1 — independent review (review-r2@factory)

**Qitem:** `qitem-review-v41-diff` · **Requested by:** orch-chef-p@factory · **Target repo:** `/Users/airm2/.sabiroute-console-v3`, branch `feat/console-v3`.

## Scope actually reviewed (differs from the assignment row)

The row described **7 modified files, +2073/−300, `dashboard.css` dirty, all uncommitted**. The tree moved
while the review was open:

- `f5f745d` — owner-authored checkpoint at 11:52 (`wip(console): checkpoint topology 01/04, lifecycle
  gating, A15 focus fix`), **not pushed, `main` untouched**, holding **2826/−300 across 12 files**.
- Working tree at review time: **2 modified + 2 untracked** — `dashboard.js` (+11/−12, comment block
  above `LIFECYCLE_COPY`), `tests/test_console_v41_lifecycle.py` (+46), and untracked
  `tests/test_console_v41_acceptance_a11_a12.py`, `tests/test_console_v41_acceptance_a15.py`.
- `dashboard.css` is **clean in the tree**; its 552 lines are inside `f5f745d`.

Reviewed target: **`git diff 9b28f51..HEAD` (12 files, 2826/−300) plus the 45/−12 working-tree delta**, i.e.
the whole v4.1 change set as it stands. No commit, push or branch switch was performed.

## Findings

### R1 — HIGH — cold start now reports every route healthy with zero evidence
`src/sabiroute/gateway.py:184-186` · `src/sabiroute/routing/health.py:20` · `health.py:149-150` · `web/dashboard/dashboard.js:706-708`

Pre-registering every configured deployment is new, and `DeploymentHealth.healthy` defaults to `True`, so
`/admin/health` now returns `healthy: true, available: true` for every deployment before a single request has
been routed. The console counts `tone === "up"` (`:706`), prints *"N up · 0 not up"* (`:707`) and the verdict
banner resolves green. An operator opening the console on a cold process sees an all-green health surface with
no measurement behind it — the exact honesty failure the em-dash/`unknown` conventions elsewhere in this file
are built to avoid.

VERIFIED BY INSPECTION · **introduces** (before this change the snapshot was empty and the console correctly
said "No deployments reporting"). Falsifier: `GET /admin/health` on a fresh process returns `healthy:true` for
all 14 deployments.

Suggested fix: registration should create the entry in an "unobserved" state (`healthy: None`, or an explicit
`observed: false`) and `snapshot()`/`stateOf()` should render that as `unknown`, not `up`.

### R2 — MEDIUM — keyboard focus is still lost to `<body>` on the 15s poll
`web/dashboard/dashboard.js:435-436` (`renderStage` clears the stage) · `:2013` (`setInterval(load, 15000)`) · `:1078` (the only `refocusTopoNode` call)

`refocusTopoNode` is invoked only from the node `keydown` handler. Every poll calls `load()` → `renderStage()`,
which clears `stageEl` and destroys the focused `<g>`. A keyboard user who Tabs onto a node — a target class
this change introduced — and reads for up to 15 seconds loses focus at the next poll, which is the same defect
class A15 fixed, on the timer path.

VERIFIED BY INSPECTION · **leaves**. Falsifier: focus a node, wait one poll interval, read
`document.activeElement` (expects `<body>`). Fix: capture the focused route name in `renderStage` before
`clear()` and restore it after the rebuild, rather than only from the keydown site.

### R3 — MEDIUM — a test file this change rewrote is still red (2 failures)
`tests/test_phase15_dashboard_static.py:120,141`

`test_dashboard_handles_401_with_a_key_prompt` and `test_dashboard_html_landmarks` assert
`id="auth-panel"`, `id="admin-key"`, `id="auth-form"` in `index.html`. None of those ids has ever existed:
`git show 9b28f51:web/dashboard/index.html | grep -c auth-panel` → `0`, while the test file referenced
`auth-panel` twice at that commit.

VERIFIED BY RUNTIME — `uv run python -m pytest tests/test_console_v41_lifecycle.py
tests/test_console_v41_recent_requests.py tests/test_phase15_dashboard_static.py
tests/test_console_v41_acceptance_a11_a12.py tests/test_console_v41_acceptance_a15.py -q` → **2 failed,
35 passed**. The two failures are **pre-existing, not introduced**. But this change added `_strip_function()`
and rewrote `test_dashboard_issues_no_mutating_requests` in the *same file* without clearing the dead
assertions, so "the suite is green" cannot be claimed for this checkpoint. **leaves**.

### R4 — LOW — focus restore matches rendered label text, not route identity
`web/dashboard/dashboard.js:1165-1173` · `:615-617` (`routeLabel` strips `sabiroute-`)

Two deployments differing only by the prefix (`sabiroute-x` vs `x`) render the same `.node-label`, so
`refocusTopoNode` focuses whichever comes first in document order — the pin and the focus can land on
different routes. Contrived, but the `<g>` already carries the full name in `aria-label`; matching that (or a
`data-route` attribute) removes the collision class entirely.

VERIFIED BY INSPECTION · introduced with the fix.

### R5 — LOW — two vocabularies for one selection state in CSS
`web/dashboard/dashboard.css:767` (`.node.pinned`) vs `:997` (`.node.sel`)

The JS only ever emits `sel` (`dashboard.js:979`); `.node.pinned` is dead. Anti-slop: the next agent sees two
names for one concept and must guess which is live. Delete `.node.pinned`.

VERIFIED BY INSPECTION.

### R6 — LOW — a restart can fail silently after the 202 has already been sent
`src/sabiroute/api/admin.py` — `restart_gateway` / `_restart_process`

`os.execv(argv[0], argv)` does not search `PATH`. If the launcher's `sys.orig_argv[0]` is a bare program name
rather than an absolute path, the daemon thread raises `FileNotFoundError` after `202 {"ok": true}` has left
the socket: the console shows the reconnect banner while nothing restarted. Not reachable on the documented
`python -m uvicorn` / console-script paths, which is why this is LOW and untested.

UNVERIFIED / untested concern · **exposes**. Falsifier: launch with a non-absolute `orig_argv[0]`, POST
`/admin/gateway/restart`, watch stderr. Cheap hardening: resolve `argv[0]` with `shutil.which`, and log the
exec failure to stderr before the thread dies.

### R7 — INFO — `getJSON` clears the stored admin credential on *any* 403
`web/dashboard/dashboard.js:101-106`

Checked against the new 403 surface: `postLifecycle` (`:1841-1856`) uses raw `fetch` and renders
`body.detail`, so a lifecycle refusal gated by `/capabilities` does **not** sign the operator out. The concern
is only forward-looking — `/admin/gateway/capabilities` rides `getJSON`, so a future admin route returning 403
for a non-auth reason would silently wipe the session key. No action required today.

## Verified as designed (no action)

- **Lifecycle gating** — the disabled branch sets a real `disabled` property (`:382`) and attaches **no** click
  handler (`:387-389`); the server's `reason` is rendered as visible `<p class="rail-note">` text
  (`:358-363`), reachable by both buttons through `aria-describedby="lifecycle-why"`; fail-open on
  `caps === null` is exactly as documented (`:374-377`, `:1961`). Server side: two gates, both evaluated by
  `_refusal`, fail-closed CIDR default covering both address families, and `/capabilities` performs nothing.
- **Label anchor** — `label.style.textAnchor` (`:1020`) is an inline style and therefore beats
  `.node text { text-anchor: middle }` (`dashboard.css:744`); no `style="text-anchor…"` or
  `setAttribute("style", …)` pattern survives anywhere under `web/dashboard/` (grep: none).
- **`ENDPOINTS` payload shape** — `load()` (`:1944-1961`) stores each payload under its own key and reads only
  `caps.restart/shutdown/reason`; nothing else iterates `ENDPOINTS` assuming a shape.
- **Recent-requests ring** — six fields, no prompt text, no response text, no client address, bounded at 50
  (`recent_requests`); `tokens[2]` is always safe (keyword default `(None, None, None)`, `completions.py:641`);
  `deployment` defaults to `None` so no `NameError` on early-denial paths; `recent_recorded` keeps it to one
  row per request.
- **No injection sinks** — `innerHTML` / `outerHTML` / `insertAdjacentHTML` / `eval` / `new Function` appear
  nowhere in `dashboard.js` or `landing.js`.
- **`HealthRegistry.register` is `setdefault`** (`health.py:75-79`) — pre-registration is idempotent and later
  `mark_success` does not reset state.
- **`landing.*` is served** (the mount is `StaticFiles(..., html=True)`), so it is not dead code; it is simply
  unlinked from console navigation.

## Merge readiness

**Nothing here blocks the WIP checkpoint — it has already landed and it is a checkpoint, not a release.**
For promotion beyond a checkpoint: **R1 must be fixed first** (the console would present unmeasured health as
green), and **R2 + R3 should close** before this slice is called done. R4–R6 are cleanups.

**Scope note for the owner:** the row said the work was uncommitted; `f5f745d` (yours, 11:52) committed it
mid-review, `dashboard.css` included, and the tree no longer matches the row's 7-file description. Review was
therefore taken against `9b28f51..HEAD` plus the small remaining delta. Still unpushed, `main` untouched.
