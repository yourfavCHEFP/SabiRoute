# SabiRoute Console (Phase 15)

A single-page console over the admin endpoints that already exist and are
already authenticated. It is the page titled "SabiRoute Console" served for
Phase 15. It reads by default; the only writes it can send are the two the
owner accepted — TBR-14's key lifecycle and TBR-17's playground — and each
is absent unless its own config switch is on.

| Region | Source endpoint | Renders |
|---|---|---|
| Sidebar | — | wordmark, route search, five section links with an active rail |
| Verdict | `GET /admin/health`, `GET /admin/latency`, `GET /admin/metrics` | one display-size sentence: deployments available, failures in the poll window, the weighted gateway mean, and the names of DOWN/HELD routes |
| Ribbon | `GET /admin/metrics` | REQUESTS SINCE START, SUCCESS, FAILED, RATE-LIMITED — one flat row, no tiles, no sparklines |
| Routes table | `GET /admin/health` + `GET /admin/latency` | **one row per deployment**: ROUTE · STATE · OK · FAIL · REL · AVG · LAST · HOLD |
| Errors | `GET /admin/errors` | error category counts |
| Tokens by model | `GET /admin/usage` | total tokens by model |
| Traffic by model | `GET /admin/metrics` | per-model request counts |

It is authorised by the owner decision recorded in
`docs/architecture-decision-record.md` §7 (D9). It adds no new data surface,
no new authority, no new persistence, and no change to authentication. It does
not weaken admin authentication, does not expose provider credentials, and does
not bypass budgets, rate limits, capability filtering, or health filtering.

## Console v2

The page is one flat surface with hairline hierarchy, not a dashboard of cards.
It is built to `artifacts/console-v2-visual-spec-20261128.md`, as corrected by
the seven corrections and the D9 ruling in the approval ticket.

- **One table, one row per deployment.** Health and latency are joined on
  deployment name. Both payloads are flat objects keyed by that name, so the
  join is exact and costs no request. A latency record with no health record is
  a registry fault: it lands in the second `<tbody>` with `NO HEALTH`, never
  dropped and never folded into a second panel.
- **Reachability vocabulary.** `HELD` (cooldown), `DOWN` (`available: false`),
  `DEGRADED` (`healthy: false`), `UP`. Cooldown is tested first, so a
  deployment that is both unavailable and cooling reads `HELD`. Rows sort by
  state severity — DOWN, HELD, DEGRADED, UP — then by name.
- **There is no live countdown.** The HOLD cell is computed once per poll from
  `cooldown_until` and refreshed on the next 15-second poll; the bundle has a
  single `setInterval`, the poll itself. There is no one-second tick and no
  in-place text rewrite, so the earlier revision's row-identity claim described
  a mechanism that is not shipped.
- **No sparklines, no tiles, no bars.** The admin endpoints report cumulative
  counters, not a time series, so a sparkline would describe a polling window
  while looking like traffic. The ribbon is a row of figures; the one trend
  available (state severity) is carried by sort order.
- **No decorative canvas is shipped.** An earlier revision of this section
  described an "orbit field" drawn on a canvas. The merged bundle contains no
  canvas element and no `orbit` identifier at all (checked 2026-12-03 against
  `web/dashboard/dashboard.js` on `main`), and the console renders without one.
  The content column's weight comes from the verdict and the routing table. If
  a decorative layer is ever added it must be `aria-hidden`,
  `pointer-events: none`, and must not animate under
  `prefers-reduced-motion: reduce`.
- **Nothing animates that is not specified to.** Transitions are
  `cubic-bezier(0.32, 0.72, 0, 1)` at 120–180ms, and
  `prefers-reduced-motion: reduce` sets `none` rather than a shorter duration.
- **Type.** `--font-data` is the page — every number, identifier, column
  header and control. `--font-display` carries the display-size verdict, the
  wordmark, the nav labels and the one explanatory paragraph. All numerals are
  `tabular-nums lining-nums`.
- **Colour is rationed.** `--lime` appears only on the live dot, the active nav
  rail, the `UP` state, the orbit accents and the healthy verdict dot.
  `--warn`/`--bad` appear only where a value reports a state. The focus ring is
  `--text`, so lime stays a signal rather than decoration.
- **Nothing is hidden at any width.** Below 720px the sidebar becomes a 48px
  icon rail and the table scrolls horizontally with ROUTE pinned; no column is
  ever dropped.

Measured contrast (WCAG 2.1, computed from the shipped tokens): the smallest
labels are 5.11:1 in dark (`--text-3` on `--canvas`) and 5.15:1 in light;
`--text-2` is 7.53:1; `UP` is 4.91:1 in light. All clear AA for normal text,
which is the regression `611edd8` fixed and these tests hold.

## Open it

1. Set the admin secret for the server process (variable **name** only — never
   commit a value):

   ```
   SABIROUTE_ADMIN_KEY=<your-admin-key>
   ```

2. Start the gateway as usual:

   ```
   sabiroute
   ```

3. Browse to:

   ```
   http://127.0.0.1:<port>/admin/dashboard/
   ```

   The listener binds to loopback by default. ADR-010 (`docs/remote-access.md`)
   makes any non-loopback bind a startup error unless
   `SABIROUTE_ALLOW_NON_LOOPBACK_BIND=1` is set deliberately. To reach the
   console from another device, keep the loopback bind and put a private
   tailnet in front of it — `tailscale serve --bg --https=443
   http://127.0.0.1:8000` — or use an SSH tunnel. Do not widen the bind to
   reach this page.

4. Paste your admin key into the page and choose **Connect**.

The page is served from the same FastAPI application that serves the API and
the SabiChat UI at `/app/`. It is a zero-build static bundle
(`web/dashboard/index.html`, `dashboard.js`, `dashboard.css`) — no bundler, no
external CDN, no third-party script, no network request other than the five
admin endpoints.

## How authentication works

The console does **not** bypass admin auth. The static page is a secret-free
shell; it is served without a credential, and it holds none. The operator
pastes their admin key into the page. The page:

- keeps the key in this tab's `sessionStorage` only, under
  `sabiroute.console.admincredential` (never `localStorage`, never a cookie,
  never a URL, never a log);
- sends it as the normal `Authorization: Bearer <key>` header on each `GET`
  to `/admin/health`, `/admin/metrics`, `/admin/latency`, `/admin/errors`, and
  `/admin/usage`, with `credentials: "omit"` and `cache: "no-store"`;
- clears the key from storage when the server answers `401`, and shows
  "That admin key was rejected (401). Paste a current key to reconnect.";
- offers **Forget key** in the top bar, which drops the stored key immediately.

Every data request therefore passes through the existing `require_admin_key`
dependency. The API's own behaviour is unchanged: the same endpoints return
`401` without a valid admin key, and remain the only path by which the console
can read data.

## Reading the numbers

One convention matters, because the admin endpoints report **cumulative**
counters, not time series:

- **Every figure is cumulative.** "Requests since start" is every request since
  the process started, not since the page opened. There are no per-poll deltas
  and no trend plot: a sparkline over a cumulative counter describes a polling
  window while looking like traffic, which is why Console v2 has none.

The page polls every 15 seconds (`POLL_MS` in `dashboard.js`) and **pauses while
the tab is hidden**. A failed refresh raises a banner and keeps the last
figures. Panels are marked **Stale** when their last reading is no longer
current; the figures stay on screen, are never presented as current, and the
stale state is also exposed as a description to assistive technology. Cooldown
times tick down once a second locally in the HOLD cells.

## Keys view (FS-003)

The **Keys** view lists every client API key the gateway knows about, read from
`GET /admin/api-keys`: key id, project, name, the model allowlist, the
configured rate limit, the configured budget, revoked state and creation time.

Two readings are deliberate:

- **`unrestricted`** in the Models column means the key's allowlist is `NULL`.
  That is every key issued before FS-003 and every key issued without an
  allowlist. It is not the same as "no models" and must never be rendered as
  one; an explicit empty allowlist is refused at issuance instead.
- **`none`** in the Rate limit or Budget column means no policy is configured.
  A missing ceiling reads as absent, never as zero.

The view is read-only like every other. Issuing a restricted key, changing a
limit and revoking are `POST`/`PUT` calls on the admin router; the console
prints what to call rather than calling it. No key hash and no plaintext are
ever returned by the list endpoint, so none can be displayed.

## Insights view (TBR-02)

`GET /admin/insights` is a read-only aggregation of three snapshots the console
already had: translator scenarios (`playground`), the router's own deployment
health (`radar`), and declared implementation state for tools. It declares the
same freshness window as `/admin/translate/scenarios`, requires the admin key,
and adds no frontend, provider call or write.

Its `unobserved` count is deliberately separate from `healthy`: a deployment
with no recorded success or failure is not promoted by being displayed. The
tool section says `filter_unwired_first_slice` — TBR-03's decision function is
proven, but no tool call is filtered in the gateway yet.

## Playground view (TBR-17)

The **Playground** view is the console's one write, and it is deliberately not
a special path. It takes a client key, a model and one user message, and posts
them to `POST /admin/playground`; the server forwards the call through the
normal gateway — same auth, same routing, same budget meter, same settlement —
and returns the status, the body and the calls left in the hour.

- **A client key, not the admin key.** The form's credential is sent as the
  bearer on that one request and is held in memory for the page's life. It is
  never written to storage, and it is not the console's own admin key.
- **No console header.** The call carries no `X-Sabiroute-Console`, so it is
  recorded as a client call rather than a console write.
- **Off by default.** `playground.enabled` is `false` unless config says
  otherwise, and while it is off the route is not mounted at all: the view
  says so and offers no form. `GET /admin/console` reports the switch as
  `playground_enabled` so the view can say "off" without probing a 404.
- **Capped twice.** `playground.max_calls_per_hour` (default 60) is a
  per-tenant sliding hour, refused with `429` and `Retry-After` before any
  provider attempt; `playground.max_tokens` (default 4096) caps the request
  body before the provider sees it. Exceeding either is a refusal, never a
  silent truncation.
- **Tagged, not counted as production.** The forwarded call carries
  `X-SabiRoute-Surface: playground`, and the request trace records
  `surface: playground`, so the traffic is visible in Requests and separable
  from ordinary routing traffic. An unknown surface value is dropped rather
  than echoed into the log.

Nothing here fires on load or on a poll. The only mutating request the console
sends is the one the operator submits, and the static tests pin both POST
helpers to their single callers.

## What it will not do

- No `POST`, `PUT`, `PATCH`, or `DELETE` beyond the two the owner has
  accepted: the TBR-14 key-lifecycle writes (behind
  `console.writes_enabled`) and the TBR-17 playground submit (behind
  `playground.enabled`). Nothing else in the UI mutates gateway state.
- No credentials in HTML, JavaScript, CSS, logs, or committed files.
- No rendering by HTML-string injection — the page builds DOM nodes with
  `createElement` and writes text with `textContent`. There is no `innerHTML`,
  `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval` or `new Function`
  in the bundle.

## Mount path

The console is mounted at `/admin/dashboard`, beside the admin router rather
than over it, so it can never shadow `/admin/health` and friends. Requesting
the bare path `/admin/dashboard` (no trailing slash) redirects to
`/admin/dashboard/`.

Because the dashboard lives under `web/`, the existing `/app` mount also serves
it at `/app/dashboard/`. That is the same secret-free static shell and has no
additional access; the data endpoints are unaffected.

Note that the console shares an origin with `/app` and `/docs`, so the key sits
in origin-scoped `sessionStorage`. Any script-execution bug in those surfaces
could read it. If the admin key is ever meant to outrank the chat UI, the
console belongs on its own origin rather than a path on this one. That is
recorded as a known limitation, not a property of this page.

## Verification

Behaviour is covered by four files, **86 tests**, all passing on 2026-12-03:

- `tests/test_phase15_dashboard_serving.py` (11 tests) — serving, content types,
  the mount not shadowing the API, and proof that admin authentication is
  unchanged (missing key, wrong key, and a valid *client* key all get `401`;
  the correct admin key gets `200`).
- `tests/test_phase15_dashboard_static.py` (60 tests) — no embedded secret,
  session storage only, read-only requests, endpoint references, safe DOM
  rendering, a `node --check` syntax gate, and the structural stylesheet and
  DOM contracts carried over from STAGE-5 §5–§8 (focus ring, colour literals,
  target sizes, the sized map-node hit rect).
- `tests/test_phase15_console_routing_table.py` (14 tests) — drives the shipped
  bundle in headless Chrome through `scripts/phase15_console_table_probe.mjs`,
  which serves the real static files and answers the admin endpoints from
  in-page fixtures. It asserts the eight columns, one row per deployment, the
  four states (`up`/`down`/`held`/`unknown`), cooldown-before-unavailable
  precedence, the latency join, em dashes for unmeasured values,
  severity-then-name ordering, HOLD seconds, the empty ledger, and the search
  filter.
- `tests/test_phase15_a11y_states.py` (1 test) — runs
  `scripts/phase15_a11y_states_verify.mjs` over the empty ledger, a single
  failing provider, the narrow spine at 900px, and `aria-pressed` selection:
  10/10 checks.

**One suite an earlier revision named still does not exist:
`tests/test_phase15_console_quality.py`.** Its claimed properties — a
self-contained page, the accessible skeleton, and the stated-preference media
queries — are not covered by any test in this repository. The routing-table
suite also did not exist before 2026-12-03; it does now, and its assertions are
against the shipped DOM, not the earlier revision's description of it.

`dashboard.js` is plain JavaScript and passes `node --check`. CI currently runs
`node --check web/app.js` for the SabiChat bundle; extending that step to the
dashboard file is an owner/CI decision, so this change does not edit
`.github/**`.

## Browser verification

**2026-11-23 — previous console revision.** Performed in a real Chrome against a
locally running server, not via `TestClient`. Harness:
`scripts/phase15_browser_verify.py` starts the real app with seeded **fixture**
telemetry so the page has something worth rendering. That data is a UI fixture,
not provider evidence; real provider telemetry was verified separately in
Phase 07 and Phase 12. This run is what closed Phase 15.

**2026-11-28 — second revision.** The console was rebuilt with its own design
system, sparklines, a live cooldown countdown and staleness labelling, and its
rendered DOM was asserted in headless Chrome against a stubbed server returning
the same fixture shapes.

**2026-11-28 — this revision (Console v2).** The four KPI tiles were removed,
health and latency were merged into one routing table with two tbodies, the
reachability vocabulary became `UP`/`DEGRADED`/`HELD`/`DOWN`, sparklines and
meters were deleted, and the visual system was replaced with the flat,
dark-first one above.

**2026-12-03 — Console v2, accessibility tree.** Opened in headless Chrome
(158.0.8127.89) against `scripts/phase15_browser_verify.py` and inspected
through the DevTools accessibility tree, not by matching strings. Harness:
`scripts/phase15_a11y_tree_verify.mjs` — Node and the installed Chrome only, no
Playwright and no new dependency — asserts roles, names, descriptions, live
regions, IDREF integrity and ARIA state across 14 checks, including a blocked
refresh that must mark panels stale in text. See
`artifacts/dashboard-expansion/PHASE-15-A11Y-TREE-2026-12-03.md`. The run found
three defects the static tests could not see: a panel-naming path that never
executed, duplicate panel ids that pointed `aria-labelledby` at the wrong
title, and route selection carrying no `aria-pressed`. All three are fixed.
This is **not** a human screen-reader pass; the owner accepted this substitute
on 2026-12-03, so the item closed at that stated scope rather than by a person
listening.

**Visual judgement still open.** This revision has now been rendered in
headless Chrome for the accessibility-tree run, but nobody has judged it
visually. Its DOM behaviour is asserted by executing `dashboard.js` itself in
Node against a stub DOM (not by matching strings in it), and its stylesheet is
asserted structurally. One visual judgement therefore remains open and belongs to the owner: whether
the corrected 20px verdict floor still fits the 728px content column at 1024px
wide without wrapping. The arithmetic behind that is the spec's measurement,
not a rendered one. The second question this section used to carry — whether
the orbit field reads as an instrument panel — is moot, because no orbit field
is shipped.
