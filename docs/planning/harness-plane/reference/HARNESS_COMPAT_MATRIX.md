# Harness compatibility matrix

Generated from the validated harness manifests. A row reads **tested** only
when its manifest says verified_against.status: tested with a concrete harness
version, date and protocols. Anything else is **untested**.

<!-- BEGIN GENERATED COMPATIBILITY ROWS -->
| Harness | Manifest id | Protocol | Status | Harness version | Verified date | Protocols tested | Source |
|---|---|---|---|---|---|---|---|
| Claude Code | claude-code | anthropic_messages | untested | unknown | 2026-11-27 | none | built-in |
| Codex CLI | codex | openai_responses | untested | unknown | 2026-11-27 | none | built-in |
| OpenCode | opencode | openai_chat | **tested** | 2.4.5 | 2026-12-06 | openai_chat | built-in |
<!-- END GENERATED COMPATIBILITY ROWS -->

## Human notes

These notes are not generated and cannot change a generated status.

### Documentation observations

Earlier documentation review recorded that Claude Code accepts gateway
environment variables, Codex CLI takes a literal base_url in config.toml, and
OpenCode takes an OpenAI-compatible baseURL in opencode.json. Those are setup
notes only. None is conformance evidence, and none may upgrade a row.

Aider, Gemini CLI, Goose, Crush, Cline CLI, Qwen Code, Amp and Continue have
no validated manifest in this repository. They are intentionally absent from
the generated table.

### How to verify a row

Install the harness at a pinned version, point it at a local stub upstream,
send one prompt, save the request shape, and record the result in the
manifest's verified_against block with status tested, version, date and
protocols. Anything not run stays untested.

### Terms-of-use check

Using a vendor harness through a gateway with your own API key may be covered
by vendor terms; consumer subscription logins routed through a third-party
gateway may be restricted. Read each vendor's current terms before making a
public support claim.
