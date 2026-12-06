# FS-005: setup CLI (narrow scope — FS-001 M4)

- **Status:** Accepted (2026-12-05, owner) — see `APPROVALS.md`
- **Date / owner:** 5 December 2026 / SabiRoute owner
- **Scope source:** FS-001 M4 and FS-001 Goals item 6
- **Effort:** ~1 ideal day, measured after the fact rather than estimated

## Why this document exists in this shape

FS-001 lists M4 ("setup CLI") as living **inside feature 9**, and feature 9 has
no accepted spec. A milestone that points at an unaccepted document cannot
start (`CLAUDE.md` §12), so M4 was the one FS-001 row with no path forward.

Rather than accept all of feature 9 (config-as-code, which is a much larger
surface), the owner narrowed it — decision **D5, 2026-12-05**: accept a spec
that covers **only what M4 needs**. This is that document. Feature 9 remains
unaccepted and untouched.

## User and task

A developer has SabiRoute running and a coding agent in front of them. They
need to know exactly which environment variables or config stanza make that
agent talk to SabiRoute instead of to the provider, and they should not have to
read the source to find out.

## Goals

1. `sabiroute setup <client>` prints a working configuration template to stdout.
2. `--write PATH` writes it, **after** copying any existing file to `PATH.bak`.
3. The written file never contains a key, and never asks SabiRoute to handle one.
4. Every template carries the date it was written and says plainly that it has
   not been run against the real client binary.

## Non-goals

- Discovering or editing a client's existing config automatically.
- Writing to a path nobody named: there is no default destination.
- Verifying the template against a client binary. FS-001's client contract
  tests are the thing that would earn that claim; they have not run.
- Any client beyond the two below. Adding one is an entry in `CLIENTS`.
- Overwriting a second time. A write that would replace an existing `.bak`
  stops instead.

## Design

`sabiroute/setup_cli.py` holds a `CLIENTS` registry of `ClientTemplate`
records: key, title, the SabiRoute-side env flags the client's protocol needs,
a caveat line, and a body with `{base_url}` and `{flag}` placeholders.
`render()` produces the text; `write_template()` performs the backup-then-write;
`run_setup()` parses argv and returns an exit code. `main()` routes
`sabiroute setup …` before it would otherwise start uvicorn.

| Client | Protocol | Shape |
|---|---|---|
| `claude-code` | Anthropic Messages | `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN` exports |
| `codex` | OpenAI Responses | `[model_providers.sabiroute]` stanza with `wire_api = "responses"` |

Both name the flag that serves their route (`SABIROUTE_ANTHROPIC_MESSAGES_ENABLED`,
`SABIROUTE_OPENAI_RESPONSES_ENABLED`), because both routes are off by default
and a template that skipped that would produce a 404.

## Security

- No key is read, printed, or written. The Claude Code template contains the
  literal placeholder `<your SabiRoute API key>`; the Codex template names
  `SABIROUTE_API_KEY` as `env_key` and writes no value.
- A test asserts `sr_live_` and `sk-` never appear in a written file.
- The backup is a byte copy; a pre-existing `.bak` refuses the write rather
  than being silently replaced.

## Acceptance tests

- Dry run creates no file.
- Write to a new path creates it; write to an existing path copies it to
  `.bak` first and the backup holds the original bytes.
- A second write raises rather than overwriting `.bak`.
- Writing to a directory is refused.
- Every template renders with no unfilled placeholder, states its date, and
  states that it is unverified.
- `main(["setup", …])` routes to setup and exits without starting uvicorn.

## Open questions

| ID | Question | Answer |
|---|---|---|
| Q1 | Which clients | Claude Code and Codex (FS-001 Q1's order) |
| Q2 | Default destination for `--write` | None. A path is always named explicitly |
| Q3 | Should the template be "verified"? | No — it says what it is: written on a date, not run |

## Approval

Approved by: SabiRoute owner  Date: 2026-12-05  Conditions: narrow to FS-001 M4
