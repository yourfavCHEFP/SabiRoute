# Prompt: FS-001 discovery (read-only)

Run after Slice 0 or in parallel (it changes no code). Output: `docs/planning/discovery/FS-001-discovery.md`.

```
ROLE
You are a read-only investigator. Follow CLAUDE.md. Do NOT change any source file, test, config or lockfile. The only file you may create is docs/planning/discovery/FS-001-discovery.md. No network access is needed: inspect the repository and the installed packages in the project's virtual environment.

READ FIRST
docs/planning/README.md, docs/planning/FS-001_agent_protocol_compatibility.md, docs/planning/SCOPE_v1.md (A1 to A3).

QUESTIONS (answer each with evidence: file:line or the exact module and function name)
A. src/sabiroute/request_transform/canonical.py: can the canonical request represent system prompts, multi-turn messages, tool definitions, tool_calls and tool results (with ids), content blocks, streaming flags, and cache-control markers? List every field it drops or flattens.
B. src/sabiroute/api/completions.py: describe the exact path request parse -> canonical -> pipeline -> LiteLLM call -> response or stream. Where are errors shaped? What happens when the upstream fails mid-stream (before and after the first byte)? Where is credential rejection done?
C. Installed LiteLLM (pinned 1.110.2 in uv.lock): look in the installed package for Anthropic-format message handling (search for "anthropic_messages", "v1/messages"), Responses API support ("responses", "aresponses"), a models listing, and prompt-cache passthrough ("cache_control"). Give exact module paths, function names and what each does. Do not copy or import anything from litellm's enterprise/ directory.
D. Which of /v1/messages, /v1/responses and GET /v1/models could SabiRoute implement by WRAPPING existing LiteLLM conversion functions behind its own pipeline, and which would need its own translation code? Recommend wrap or reimplement per route, with reasons and risks (policy bypass, streaming fidelity, tool-call fidelity).
E. Revise the FS-001 milestone estimates (M0 to M5) with a confidence level for each and say what changed from the document's estimates and why.
F. Answer FS-001 open questions Q1 to Q4 only where local evidence allows. Mark Q3 (Codex requirements) [Unverified] unless the repository contains proof.
G. Describe how existing tests could host a stub upstream and conformance fixtures (fixtures dir, markers, fake LiteLLM stream).

RULES
- Tag every claim [Verified] (with file:line or command output), [Inference] or [Unverified].
- No secrets: do not open .env files.
- If you cannot determine something, say so. Do not guess.

OUTPUT
Write docs/planning/discovery/FS-001-discovery.md with sections A to G, a one-paragraph summary at the top, and a list of document corrections to propose (do not apply them). Reply with the summary and the file path.
```
