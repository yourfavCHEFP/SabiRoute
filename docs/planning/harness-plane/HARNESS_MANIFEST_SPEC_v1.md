# Harness manifest specification, format 1 (draft)

A **harness manifest** is a small YAML data file that teaches SabiRoute how to connect one coding harness (a CLI or editor agent) to the gateway. It is **data, never code**. The reference validator is `tools/validate_manifest.py` (19 tests in `tools/test_validate_manifest.py`); SabiRoute must re-validate at load time. Examples: `manifests/examples/` (all `untested`).

## Principles
1. Declarative only: no scripts, no shell strings, no hooks that run code.
2. Secrets by reference: a seat key may appear only in environment-variable values, never in argv and never in rendered files.
3. Everything a manifest writes lives inside the seat's own home directory.
4. Unknown fields are errors, so typos and smuggled behavior fail loudly.
5. Honest status: a manifest is `tested` only with a concrete harness version, tested protocols and a passing conformance run; otherwise `untested`.

## Fields
| Field | Required | Meaning |
|---|---|---|
| `format` | yes | Must be `1` |
| `id` | yes | `^[a-z0-9][a-z0-9-]{0,39}$`; unique in a registry |
| `name`, `maintainer` | yes | Display name and who maintains the manifest |
| `homepage` | no | URL |
| `verified_against` | yes | `status` (`tested` or `untested`), `date`, `harness_version`, `protocols_tested` (required when `tested`) |
| `install.detect` | no | argv list that proves the harness is installed (for example its version command) |
| `protocols` | yes | Non-empty subset of `openai_chat`, `anthropic_messages`, `openai_responses`: what the harness speaks to the gateway |
| `requires` | no | `tools`, `streaming`, `vision` (booleans), `min_context_tokens` (positive integer). Used for capability gating |
| `connect.env` | no | Environment variables set for the seat. May use `{{seat.key}}` |
| `connect.files` | no | Files rendered into the seat home: `path` (relative, no `..`, no absolute, no `~`), `mode` (`0600` default or `0644`), `template` |
| `connect.model` | no | How the model is selected: `method` is `env`, `flag`, `config_file` or `none` |
| `launch` | yes | `argv` (list, first item a bare command name or absolute path, never a shell), `prompt_argv` (optional headless flags; the prompt follows as one argument), `cwd`, `env` |
| `ready` | no | `kind`: `process`, `stdout_regex` or `none` |
| `permissions` | yes | `default` names a mode in `modes`; each mode may add `argv_append`. The default must be a least-privilege mode, never full access |
| `guidance` | no | `mode`: `none` or `managed_block` (opt-in file block with markers) |
| `resume` | no | Declared only if resume is verified |
| `on_budget_exhausted` | no | Text describing what the harness shows when the gateway refuses on budget |
| `limits` | no | List of honest limitations shown to users |
| `conformance` | no | How the conformance runner drives this harness: `config_path` (relative to the seat home), `extra_env` (merged into the child environment for the run only), `completion_event` (the JSON event type that proves the streamed reply arrived), `stream_required` (boolean, default `true`), `virtual_model` (the model id the run uses, for harnesses that reject an unknown name). Absent keeps the OpenCode-shaped defaults |

## Template variables
Only these are allowed; anything else is an error.
`{{gateway.base_url}}` (gateway root), `{{gateway.openai_base_url}}` (root plus `/v1`), `{{seat.key}}`, `{{seat.id}}`, `{{seat.name}}`, `{{seat.home}}`, `{{seat.cwd}}`, `{{seat.model}}` (the virtual model id).
`{{seat.key}}` is allowed **only** inside `connect.env` and `launch.env` values.

## Security rules (enforced by the validator)
- argv is a list of non-empty strings; `sh`, `bash`, `zsh`, `dash`, `fish`, `ksh`, `csh`, `cmd`, `powershell`, `pwsh` are refused as argv[0].
- File targets are confined to the seat home; absolute paths, `~` and `..` are refused. The runtime must also refuse symlinks that leave the seat home and create files with the declared mode.
- `permissions.default` may not be a full-access mode.
- `tested` requires evidence fields.

## Runtime obligations (not checkable by the validator)
Render files atomically with the declared mode; never log rendered environment values; journal every write with before and after hashes; revoke the seat key on stop; warn when the detected harness version differs from `verified_against`; refuse a launch whose `requires` are not satisfied by evidence for the chosen virtual model.

## Versioning and registry
`format` changes only for breaking changes; additive fields need a minor note in the changelog. Registry entries carry a sha256 of the manifest; a signed registry is item R-6.

**Changelog.** *Minor, additive (R-2b):* the optional top-level `conformance` block. It carries no new template variables and no new security surface; a manifest without it behaves exactly as before. Added so the runner stops hardcoding OpenCode's config path, environment variables, completion event and upstream path, which is what blocked Claude Code and Codex from being verified.

## Conformance (what "tested" means)
1. Install the harness at the recorded version.
2. Start a stub upstream that records every request.
3. Render the manifest, launch the real harness, send one prompt.
4. Assert: the harness reached the gateway with the seat key, used a protocol in `protocols_tested`, a streamed response completed, no provider key was present in the seat environment, and the user's global config files are byte-identical before and after. The stub answers in the wire format the request asked for (Anthropic Messages, OpenAI Responses or OpenAI chat), and a non-streaming probe gets one JSON body rather than a stream.
5. Record version, date and protocols in `verified_against`.

## Open points
Version-conditional templates (for example Codex profile file locations by version) need a syntax; propose `when: {harness_version: ">=x.y.z"}` blocks in format 1.1. JSON Schema export is a milestone H0 deliverable.
