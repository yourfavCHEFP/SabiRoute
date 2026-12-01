# Harness compatibility matrix (starting point, to be verified in R-0)

A harness works through SabiRoute only if (a) it can be pointed at a custom endpoint and (b) SabiRoute speaks the protocol it uses. Status words: **Verified** (documentation read on 2026-11-27, source named), **Unverified** (from general knowledge or not yet checked). Nothing here is **tested**: no harness has been run against SabiRoute.

| Harness | Protocol it needs | How to point it at a gateway | Model selection | Status |
|---|---|---|---|---|
| Claude Code | Anthropic Messages (`/v1/messages`) | Environment variables `ANTHROPIC_BASE_URL` and `ANTHROPIC_AUTH_TOKEN` (Claude Code's own LLM-gateway documentation also describes what gateways must support) | Env var or setting; exact name to confirm | **Verified** (docs); exact path and header behavior to confirm in FS-001 discovery. Blocked on FS-001 M1 to M2 |
| Codex CLI | OpenAI **Responses** only for custom providers | `config.toml` with a `model_providers.<id>` block: literal `base_url`, `env_key` naming an environment variable, `wire_api = "responses"`. `base_url` is not expanded from the environment. Profile file location depends on the Codex version | `model` in the profile | **Verified** via three third-party integration guides (Cloudflare AI Gateway, Hugging Face, a Codex provider-switching wiki); OpenAI's own page was not fetched. Blocked on FS-001 M3 |
| OpenCode | OpenAI-compatible chat completions (also Anthropic and Responses-style providers exist) | `opencode.json` custom provider using the OpenAI-compatible package with `options.baseURL` and `options.apiKey`; models declared in the config | `provider/model` in config | **Verified** (OpenCode providers documentation). **Works with today's `/v1/chat/completions`**; needs `GET /v1/models` ideas for discovery. Good first reference harness |
| Aider | OpenAI-compatible chat completions | `--openai-api-base` and `--openai-api-key`, or the matching environment variables | `--model openai/<id>` | **Unverified** (general knowledge) |
| Gemini CLI | Gemini API format | A base-URL override exists in some versions | Setting or flag | **Unverified**; may need a Gemini-format route |
| Goose | OpenAI-compatible | Provider environment variables | Config | **Unverified** |
| Crush, Cline CLI, Qwen Code, Amp, Continue | Mixed | Provider config files with base URLs | Config | **Unverified** |
| Harnesses seen as OpenRig community examples: `cursor`, `hermes`, `openclaw`, `agy`, `omo`, `dsh`, `pi-tui` | Unknown | Unknown | Unknown | **Unverified**: listed as OpenRig examples, endpoint configurability not checked |

## How to verify each row (R-0 task)
1. Install the harness at a pinned version.
2. Read its current documentation for custom endpoints and record the exact setting names and file locations.
3. Point it at a stub upstream that records every request; send one prompt; save the request shape (path, headers, body fields, streaming events).
4. Record the result in the manifest's `verified_against` block (`status: tested`, version, date).
5. Anything not done stays `untested` and is shown that way in the public matrix.

## Terms-of-use check (do before any public claim)
Using a vendor harness through a gateway with your own API key is the documented path for Claude Code; other vendors' terms differ, and using a consumer subscription login through a third-party gateway may be restricted. **Unverified.** Read each vendor's current terms before documenting a harness as supported.
