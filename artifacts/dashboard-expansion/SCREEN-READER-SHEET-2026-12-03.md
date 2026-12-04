# Screen-reader pass — expected announcements, 2026-12-03

**How to use this.** The *expected* column is filled from the real accessibility
surface, captured 2026-12-03 by `scripts/phase15_sr_surface.mjs` against the
shipped bundle with the six admin endpoints stubbed. I cannot fill the *heard*
column, and I will not guess it. Write what VoiceOver says, or dictate and I
will transcribe it afterwards.

**Rules.** The expected column is frozen before you listen, so neither of us can
rationalise what comes back. `NA` is a valid entry when a step cannot be
exercised — write why. Every mismatch gets filed as a defect, not just noted.

## Setup

```
SABIROUTE_ADMIN_KEY=test-key PYTHONPATH=src ./.venv/bin/python scripts/phase15_browser_verify.py
```

Then open `http://127.0.0.1:8099/admin/dashboard/`, paste `test-key`, and press
the button — it reads **"Set key"**, not "Connect" as the earlier protocol said.
VoiceOver on with Cmd-F5; Ctrl stops speech.

## What is actually on the page

Captured, not remembered:

- Title **SabiRoute Console**. Headings: **Routing**, **Deployments**.
- Landmarks: `aside` "Console navigation", `main`, `section` "Deployments …",
  and **two** `div role="status"` — one reading "3 deployments reporting.", one
  empty.
- Nav links: Overview, Routing (3), Latency, Errors (0), Tokens (0).
- Controls: a search box "Search routes", three theme radios, Refresh, Set key.
- Table headers: Route, State, OK, Fail, Rel, Avg, Last, **Hold**.
- Three body rows. Verdict: "3 deployments reporting · 5 failures since start ·
  avg 123.4 ms".
- **No `aria-pressed` toggles exist at the default viewport.** The state script
  found one at 900px; at this width there are none. Step 7 below depends on it.

## The nine steps

| # | Step | Expected | Heard | Verdict |
|---|---|---|---|---|
| 1 | Start the fixture server | no speech; server prints its port | | |
| 2 | Load the page | "SabiRoute Console", then the key prompt; the action button is "Set key" | | |
| 3 | Enable VoiceOver | "VoiceOver on" | | |
| 4 | Rotor → Landmarks (VO-U) | **four** landmarks: Console navigation (complementary), main, Deployments (region), plus the status region. The earlier protocol claimed eight — it was wrong. | | |
| 5 | Tab the header | "Search routes, search field"; three radios; "Refresh, button"; "Set key, button". **The radios' names were not resolvable by my extractor** — they may read as unlabelled. This is the step most likely to find a real defect. | | |
| 6 | VO-Cmd-T in the table | eight headers read once; three rows; unmeasured cells spoken as "dash", never "zero" | | |
| 7 | Enter on a topology node | "pressed" announced, and it changes. **Not reproducible at the default viewport** — no toggles exist there. Widen the window, or mark NA with the reason. | | |
| 8 | Stop the server, wait for the next poll | panels go Stale, and the stale text is announced as a status, not only drawn | | |
| 9 | Escape | selection clears, and that is announced | | |

## What I need back

Either the filled table, or your spoken notes. Then: OS, browser, and VoiceOver
version, so the record is reproducible.

After that I diff expected against heard, file the mismatches, and write the
closure line. The claim only moves from *accessibility tree verified* to
*human-verified* if your words support it — a half-filled table produces a
half-claim, stated as such.
