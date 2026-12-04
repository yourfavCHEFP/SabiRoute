# Phase 11 — capability matrix, 2026-12-03

**Scope.** Phase 11's stated gap was "`chat` evidenced for 6 deployments; every
other capability UNVERIFIED". This record replaces that gap for the six
reachable aliases with a measured matrix, and states exactly which cells are
still unknown and why. No cell is inferred from a model name.

Evidence labels follow `CLAUDE.md` §3: [R] runtime, [I] inspection, [S] static
analysis, [U] unverified.

---

## 1. Command that produced every row

```bash
SABIROUTE_ENV_FILE=/path/to/.env \
PYTHONPATH=<worktree>/src \
  ./.venv/bin/python scripts/probe_capabilities.py    # JSON to stdout
```

Run on 2026-12-03 against the six aliases with 2026-11-23 `chat` evidence.
26 provider requests, 1 budget escalation, 0 transport retries retained.
The raw JSON (each cell's latency, finish reason and error text) is not
committed; every number below is copied from that run's stdout.

## 2. The matrix [R]

| alias | model | streaming | json | tool_use | long_context | vision |
|---|---|---|---|---|---|---|
| `sabiroute-groq` | `groq/openai/gpt-oss-120b` | SUPPORTED / 2728 ms | ERROR_400 | SUPPORTED / 1665 ms | ERROR_429 | NOT_APPLICABLE |
| `sabiroute-cloudflare` | `cloudflare/@cf/meta/llama-3.3-70b-instruct-fp8-fast` | SUPPORTED / 8996 ms | SUPPORTED / 11109 ms | SUPPORTED / 1628 ms | SUPPORTED / 14573 ms | NOT_APPLICABLE |
| `sabiroute-openrouter` | `openrouter/google/gemini-3.8-flash` | SUPPORTED / 5556 ms | SUPPORTED / 9874 ms | SUPPORTED / 4759 ms | SUPPORTED / 5115 ms | SUPPORTED / 3190 ms |
| `sabiroute-nvidia` | `nvidia_nim/nvidia/nemotron-3.5-bolt-e4b` | SUPPORTED / 4114 ms | SUPPORTED / 8835 ms | SUPPORTED / 2274 ms | SUPPORTED / 9676 ms | NOT_APPLICABLE |
| `sabiroute-cohere` | `cohere_chat/command-a-03-2025` | SUPPORTED / 10966 ms | ERROR_400 | SUPPORTED / 2866 ms | SUPPORTED / 7536 ms | NOT_APPLICABLE |
| `sabiroute-pollinations` | `openai/openai` | SUPPORTED / 2602 ms | SUPPORTED / 2761 ms | SUPPORTED / 1572 ms | SUPPORTED / 5978 ms | NOT_APPLICABLE |

What each test actually asserts:

| capability | test | a pass means |
|---|---|---|
| `streaming` | `stream=True`, ≥1 non-empty content delta before the wall-clock cap | the deployment streams content |
| `json` | `response_format={"type":"json_object"}` and the content parses as JSON | it honours the router's JSON-mode request |
| `tool_use` | one function tool offered with `tool_choice="auto"`; ≥1 `tool_calls` entry | it emits a tool call |
| `long_context` | ~12k-token haystack with `PELICAN-7741` buried at 60% depth; the exact code must come back | it *used* the context, not merely accepted the prompt |
| `vision` | 32×32 solid-red PNG plus "what colour is this image?" | it read the image (answer contains "red") |

`vision` is `NOT_APPLICABLE` wherever the configured model is not declared
multimodal. It was probed only for `sabiroute-openrouter` (gemini-3.8-flash).
Sending an image to a text-only model and recording the rejection would measure
the probe, not the deployment.

## 3. The cells that are not `SUPPORTED`, stated exactly

### 3.1 `sabiroute-groq` × `json` — ERROR_400

```
litellm.BadRequestError: GroqException - {"error":{"message":
"Failed to validate JSON. Please adjust your prompt. ...
```

The provider answered and rejected the request in JSON mode. That is a clear
provider answer, so `config/config.yaml` records `json: false` for this
deployment. The rejection concerns the request shape Groq validates in
`json_object` mode; it is not evidence that Groq can never emit JSON text under
a different prompt. One prompt was sent, and the matrix says so.

### 3.2 `sabiroute-groq` × `long_context` — ERROR_429

```
litellm.RateLimitError: GroqException - {"error":{"message":
"Request too large for model `openai/gpt-oss-120b` ...
```

Groq's own quota tier refuses a ~12k-token request. The context *window* was
therefore never exercised, so this cell stays **unknown**, not false: a quota
is not a model property. It is recorded as unknown in the config.

### 3.3 `sabiroute-cohere` × `json` — ERROR_400

```
litellm.UnsupportedParamsError: cohere_chat does not support parameters:
['response_format'], for model=command-a-03-2025
```

An explicit, quotable statement that the route does not accept the parameter.
`json: false` and `structured_output: false` are recorded for this alias.

### 3.4 A false negative that the retry policy caught

The first run recorded `sabiroute-openrouter` × `json` as `UNSUPPORTED`. The
content preview was `{"status":` — the answer had been cut by the 64-token
budget, and the check only escalated on *empty* content. The probe now
escalates whenever a JSON answer fails to parse at `finish_reason == "length"`.
Re-run: **SUPPORTED**. The earlier cell was an artefact of the probe, and
recording it would have written "no JSON support" for a deployment that has it.

The same policy applies to transport failures: `Connection reset by peer` and
`Server disconnected` arrived when six probes per alias fired at once on free
tiers. Every transport-level error is retried once, sequentially, after a pause;
4xx answers are never retried, because the provider has actually answered.
Only what survives that retry is reported.

## 4. What this does not prove

1. **Eight aliases are not covered at all**: openai (429, no credit), gemini
   (503), together (401, key), deepinfra (402), kimi (429, suspended), minimax
   (402), huggingface (402), cerebras (402). Their capabilities stay `unknown`
   in config. The owner action that clears each one is in
   `artifacts/PHASE-00-20-TO-DONE-2026-12-03.md` §4.
2. **`long_context` is a threshold claim, not a window size.** Passing at ~12k
   tokens says nothing about 128k. No alias's true window was measured.
3. **One prompt per capability.** A pass is a demonstrated success; a non-400
   failure is not a demonstrated absence.
4. **`low_latency`, `coding`, `reasoning`, `embedding`, `multimodal` were not
   probed** and stay `unknown`.
5. Latency figures are single samples on one machine, not percentiles; they are
   quoted to show the request completed, not as a performance claim.

## 5. Config changes made from this evidence

| alias | flag | before | after | basis |
|---|---|---|---|---|
| `sabiroute-groq` | `json` | unknown | **false** | 400 "Failed to validate JSON" |
| `sabiroute-cloudflare` | `long_context` | unknown | **true** | recall at ~12k |
| `sabiroute-openrouter` | `long_context`, `vision` | unknown | **true** | recall at ~12k; red image named |
| `sabiroute-nvidia` | `long_context` | unknown | **true** | recall at ~12k |
| `sabiroute-cohere` | `json`, `structured_output` | unknown | **false** | UnsupportedParamsError on `response_format` |
| `sabiroute-cohere` | `long_context` | unknown | **true** | recall at ~12k |
| `sabiroute-pollinations` | `long_context` | unknown | **true** | recall at ~12k |

Nothing else changed. `streaming`, `tool_use` and (where already true) `json` /
`structured_output` are now also *evidenced* rather than merely configured, and
`tests/test_capability_evidence_contract.py` fails if a covered alias claims a
capability this matrix does not list as `SUPPORTED`.
