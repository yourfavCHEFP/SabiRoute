# D1 — Protocol discovery: what the gateway emits today vs. what a protocol-compatibility layer needs

- **Date:** 2026-12-05
- **Phase:** 22 (agent-protocol compatibility), work item D1
- **Work item:** `qitem-20261204235046-91feab63e1692dbc` (also covered by duplicate row `qitem-20261204235223-0ab5bc69b1bf52bd`)
- **Mode:** read-only. No code written, no code edited outside this file. Spend cap $0, no live provider calls.
- **Repo root:** `/Users/airm2/My ML Hub/SabiRoute`, HEAD `28348bd`
- **Evidence convention:** every claim is tagged **[Verified path:line]**, **[Inference]**, or **[Unverified]**.

---

## 0. Scope and method

Four surfaces were mapped against `src/sabiroute/api/`, `src/sabiroute/providers/`,
`src/sabiroute/intelligence/`, `src/sabiroute/request_transform/` and `docs/`.

The surfaces are:

1. `GET /v1/models`
2. Anthropic Messages shape (`POST /v1/messages`)
3. OpenAI Responses shape (`POST /v1/responses`)
4. Streaming tool calls (SSE fidelity on an existing OpenAI-style route)

For each: **present today**, **missing**, and **the smallest change** that would supply it.

---

## 1. Baseline: the route surface as it stands

**[Verified src/sabiroute/main.py:162-166]** The app registers exactly five routers:
`health_router`, `completions_router`, `admin_router`, `chat_router`, `shutdown_router`.

**[Verified src/sabiroute/api/completions.py:300]** The only model-traffic route is
`@router.post("/v1/chat/completions")`.

**[Verified src/sabiroute/api/chat.py:394,427,458,467,472,575,589,608,683]** The `chat_router`
serves `/v1/auth/*`, `/v1/chat/quota-summary` and `/v1/conversations*` — product APIs for the
SabiChat UI, not model-protocol surfaces.

**[Verified src/sabiroute/api/admin.py:118-503]** Admin routes are unprefixed (`/health`,
`/metrics`, `/latency`, `/errors`, `/usage`, `/api-keys/*`) and API-key-gated.

**[Verified src/sabiroute/api/health.py:14,22,29]** `/health`, `/health/live`, `/health/ready`.

Therefore, as of `28348bd`, **there is no `/v1/models`, no `/v1/messages`, and no
`/v1/responses` route anywhere in `src/`.**

**[Verified src/sabiroute/main.py:134-148]** OpenAPI/docs are disabled unless
`SABIROUTE_DOCS_ENABLED` is truthy, so the app does not advertise a route inventory to clients by default.

**[Verified docs/planning/SCOPE_v1.md:55]** Scope item A1 names exactly these four surfaces
("Anthropic Messages API, OpenAI Responses API, `GET /v1/models`, streaming tool-call fidelity")
and records that "the repository currently exposes only `/v1/chat/completions` for model traffic."

**[Verified docs/planning/FS-001_agent_protocol_compatibility.md:17]** FS-001 independently
records the same finding at base commit `9f162de` — so this is not a regression, it is the
unchanging starting state.

### 1.1 A material discovery about `request_transform/`

**[Verified]** `/Users/airm2/My ML Hub/SabiRoute/src/sabiroute/request_transform/` contains
**only `__pycache__/*.pyc` files — zero `.py` source files.** The directory holds compiled
artifacts for twelve modules (`canonical`, `pipeline`, `guard`, `capability`, `compression`,
`bypass`, `effective`, `errors`, `frozen`, `record`, `validation`, `__init__`).

**[Verified docs/planning/FS-001_agent_protocol_compatibility.md:20]** FS-001 states that a
`request_transform/` package "exists with `canonical.py`, `pipeline.py`, `guard.py`,
`compression.py`".

**Discrepancy, recorded honestly:** the source FS-001 describes is not present in the tree at
`28348bd`. Either the sources were removed or never committed while bytecode remained. **[Inference]**
This is almost certainly a stale `.pyc` artifact from an earlier working copy; the import will fail
at runtime because Python cannot import a namespace with only `.pyc` files under `__pycache__`.

**[Inference]** Any minimal-change plan that assumes the canonical/transform layer exists as
importable source is unsound until this is resolved. §6 lists this as the first open question.

### 1.2 A material discovery about `intelligence/`

**[Verified]** `src/sabiroute/intelligence/classifier.py`, `scorer.py` and `selector.py` are
**0 bytes** (empty files, dated Sep 30). Only `dataset.py` (71 KB, `make_pre_routing_snapshot`,
`FEATURE_SCHEMA_VERSION`) has content.

**[Verified src/sabiroute/api/completions.py:33]** `completions.py` imports
`make_pre_routing_snapshot` and `FEATURE_SCHEMA_VERSION` from `intelligence.dataset` — the only
`intelligence` import on the request path.

**[Inference]** The "intelligence" layer relevant to protocol compatibility today is the
pre-routing feature snapshot plus `capabilities.classify_request`. The empty classifier/scorer/selector
files are dead placeholders and do not bear on the four surfaces.

---

## 2. Surface 1 — `GET /v1/models`

### Present today

- **Nothing routes it.** **[Verified src/sabiroute/api/completions.py:300]** is the sole model route; no `@router.get` exists for `/v1/models` in any router (**Verified** grep over `api/*.py`).
- Model identity is nonetheless fully available in memory. **[Verified src/sabiroute/api/completions.py:150-174]** `_resolve_target()` accepts either a deployment alias (`state.registry.has_deployment(alias)`) **or** a routing-policy name (`sabiroute_<policy>`), and policy requests fan out to `policy.deployments` or every registered deployment.
- The registry is enumerable: **[Verified src/sabiroute/api/completions.py:936-939]** already does exactly this for error bodies — `available_models=[deployment.name for deployment in state.registry.list_deployments()]`.
- The policy registry is enumerable: **[Verified src/sabiroute/api/completions.py:168]** `state.policies.get(policy_key)`, and `RoutingPolicy` carries `name`, `deployments`, `strategy`, `max_attempts` (**Verified src/sabiroute/api/completions.py:163**, `RoutingPolicy(name="alias", max_attempts=2, strategy="priority")`).
- **[Verified config/routes/]** six policy files exist: `cheap.yaml`, `coding.yaml`, `fast.yaml`, `reasoning.yaml`, `research.yaml`, `ultimate.yaml`.

### Missing

1. A `GET /v1/models` handler. **[Verified, absence]**
2. Any notion of which models *this key* may use. **[Inference]** `require_client_key` authenticates identity (**Verified src/sabiroute/api/completions.py:55**) but nothing on the request path filters the registry or policy list by key permissions or capability. FS-001 goal 3 asks for "the virtual models a key may use" (**Verified docs/planning/FS-001_agent_protocol_compatibility.md**, Goals §3).
3. Served-model naming convention: clients expect *virtual* names (policy names such as `fast`, `SabiRoute_Ultimate`) as the `id` field, not internal deployment names. **[Inference]** Both are resolvable today (**Verified** `_resolve_target`), but only the policy/alias surface should be listed.

### Smallest change

Add one authenticated `APIRouter` handler in a new `api/models.py` that emits the OpenAI list envelope
`{"object": "list", "data": [{"id": ..., "object": "model", "created": ..., "owned_by": "sabiroute"}, ...]}`,
populated from `state.policies` names plus `state.registry.list_deployments()` names — i.e. the same two
sources `_resolve_target()` already consults (**Verified src/sabiroute/api/completions.py:159-174**) —
and register it in `create_app()` (**Verified src/sabiroute/main.py:162-166**).

**[Inference]** This is the only one of the four surfaces that needs no wire-format translation, no
streaming work and no LiteLLM cooperation: it is a read of state that already exists. It is the correct
first ship.

**[Unverified]** Whether the owner wants deployments listed at all, given D-R3-1's position that
provider *identity* selection belongs to routing and not to the caller (**Verified src/sabiroute/api/completions.py:75-92**). Listing deployment names may conflict with that policy intent. Policies-only listing would not.

---

## 3. Surface 2 — Anthropic Messages shape (`POST /v1/messages`)

### Present today

- **No route.** **[Verified, absence]** — grep across `api/*.py` finds no `/v1/messages`.
- **No Anthropic-shaped request model.** **[Verified src/sabiroute/api/completions.py:140-147]** the only request model is `ChatCompletionRequest` with `model`, `messages: list[dict]`, `sabi_route_request_type`, `extra="allow"`. There is no `system` top-level field, no Anthropic `content` block union, no `max_tokens` as required.
- **No Anthropic-shaped response.** **[Verified src/sabiroute/api/completions.py:1994-1998]** the non-streaming path returns `JSONResponse(status_code=200, content=body)` where `body` is the LiteLLM chat-completions body **returned verbatim** — `choices[].message.{role, content}`. Anthropic clients require `{"type":"message","role":"assistant","content":[{...}],"stop_reason":...,"usage":{"input_tokens","output_tokens"}}`. No adapter exists. **[Verified src/sabiroute/providers/litellm_client.py:124-131]** `chat_completion()` returns the parsed dict unchanged, performing no shape conversion.
- **No Anthropic error envelope.** **[Verified src/sabiroute/api/completions.py:267-276]** `_error_response()` emits `{"error": {"message", "type", ...}}` which happens to match the Anthropic error *envelope* shape closely enough that error bodies are the one part already near-compatible. **[Inference]** Anthropic uses `{"type":"error","error":{"type":"...","message":"..."}}`; the top-level `type` is missing.

### Missing

1. The route itself. **[Verified, absence]**
2. Request translation: Anthropic `system` (string or block list) → OpenAI `system` message; Anthropic content blocks (`text`, `tool_use`, `tool_result`, `image`) → OpenAI `content` parts and `tool_calls`/`tool` messages; `stop_sequences` → `stop`; `metadata.user_id` → attribution. **[Inference]** None of these exist anywhere in the tree.
3. Response translation: OpenAI `choices[0].message` → Anthropic `content` blocks; `finish_reason` → `stop_reason` mapping (`stop`→`end_turn`, `length`→`max_tokens`, `tool_calls`→`tool_use`); `usage.prompt_tokens/completion_tokens` → `usage.input_tokens/output_tokens`. **[Inference]**
4. `x-api-key` / `anthropic-version` header handling. **[Inference]** **[Unverified]** whether the auth layer accepts `x-api-key`; the only visible requirement is `Authorization: Bearer` (**Verified src/sabiroute/security/auth.py** via `require_client_key` dependency at **src/sabiroute/api/completions.py:55**).

### Smallest change

A dedicated route that **translates into the existing `ChatCompletionRequest` shape and calls the same
pipeline**, then translates the result back — not a second pipeline. FS-001 goal 4 is explicit: "All new
routes feed the existing pipeline. No bypass, no second policy path." (**Verified docs/planning/FS-001_agent_protocol_compatibility.md**, Goals §4).

Concretely, the smallest correct increment is: one module with two pure functions (Anthropic request →
`ChatCompletionRequest` dict; OpenAI body → Anthropic body), plus a thin route that reuses the existing
accounting helpers. **[Inference]** The risk is that the route body in `completions.py` is ~1,700 lines of
entangled admission, budget reservation, quota, retry/fallback, health, snapshot and settlement logic
(**Verified src/sabiroute/api/completions.py:300-2042**); reusing it means either extracting that body into
a callable or duplicating it, and duplication would violate goal 4 by creating a second policy path.

**[Inference]** This is the highest-effort of the four surfaces despite having the smallest *surface area*
to translate, because the pipeline reuse boundary is the unresolved design question, not the format mapping.

---

## 4. Surface 3 — OpenAI Responses shape (`POST /v1/responses`)

### Present today

- **No route.** **[Verified, absence]** — grep across `api/*.py` finds no `/v1/responses`.
- **No Responses-shaped request or response model.** **[Verified src/sabiroute/api/completions.py:140-147]**, **[Verified src/sabiroute/providers/litellm_client.py:96]** the upstream client only ever posts to `f"{self.base_url}/v1/chat/completions"`.
- **Upstream cannot serve it either.** **[Verified src/sabiroute/providers/litellm_client.py:96,159]** both `chat_completion()` and `start_chat_completion_stream()` hard-code the `/v1/chat/completions` upstream URL against the LiteLLM proxy (`DEFAULT_PROXY_URL = "http://127.0.0.1:4000"`, **Verified src/sabiroute/gateway.py:36**). **[Inference]** LiteLLM 1.110.2 does expose a `/v1/responses` endpoint, but SabiRoute's client has no method for it and no passthrough.

### Missing

1. The route. **[Verified, absence]**
2. Request translation: Responses `input` (string or item list), `instructions`, `tools` (flat function spec), `reasoning` → the chat-completions equivalents. **[Inference]** The Responses tool schema differs structurally: tools are `{"type":"function","name","parameters"}` flat, not nested under `"function"`. **[Unverified]** exact field set for the pinned LiteLLM version.
3. Response translation: Responses `output` item list with `output_text` convenience field, `status`, and `usage.{input_tokens,output_tokens}`. **[Inference]**
4. Streaming: Responses uses *named SSE events* (`event: response.output_text.delta`) not bare `data:` frames. **[Inference]** This is a different event grammar from the chat-completions stream the gateway forwards today (**Verified src/sabiroute/api/completions.py:1795-1803**, which forwards raw upstream frames and only sniffs for `data:` lines and `[DONE]`).

### Smallest change

Same pattern as §3 — translate in, call the shared pipeline, translate out — **plus** a separate SSE
re-framer, because the Responses event grammar cannot be produced by forwarding upstream frames. Two
options, cheapest first:

- **(a) Translate-and-reframe in SabiRoute.** Reuse the chat-completions pipeline and synthesize Responses
  events from the deltas. Preserves goal 4 (single policy path) but requires a real SSE state machine. **[Inference]**
- **(b) Proxy to LiteLLM's native `/v1/responses`.** A new client method that posts the translated request to
  `{base_url}/v1/responses` and streams back verbatim. Cheaper on our side but creates a **second upstream
  contract and a second translation layer**, and the gateway loses its per-frame usage/health accounting hooks,
  which are keyed to `data:`-frame parsing (**Verified src/sabiroute/api/completions.py:279-297,1796-1799**). **[Inference]**

**[Inference]** Recommend (a) for goal-4 conformance; record (b) as the fallback if the re-framer proves larger than the milestone budget.

---

## 5. Surface 4 — Streaming tool calls

### Present today

- **SSE streaming works structurally.** **[Verified src/sabiroute/api/completions.py:1774-1944]** `stream_body()` forwards upstream frames one at a time, yielding before awaiting the next frame (**Verified :1794-1807**), terminates on `[DONE]` (`is_done = "[DONE]" in _sse_data(frame)`, **:1799**), and returns a `StreamingResponse(..., media_type="text/event-stream")` (**Verified :1931-1934**).
- **Usage is harvested from the stream.** **[Verified src/sabiroute/api/completions.py:287-297]** `_sse_usage()` finds the frame carrying `usage`; **[Verified :1557-1562]** `stream_options` is injected as `{"include_usage": True}` by default so that frame exists.
- **Tool use is *detected* for routing.** **[Verified src/sabiroute/capabilities.py:104-110]** `tools` non-empty or `tool_choice != "none"` sets `tool_use_required` and requires `Capability.TOOL_USE`. **[Verified src/sabiroute/capabilities.py:18]** `TOOL_USE` is a first-class `Capability`.
- **Tool fields pass through to upstream.** **[Verified src/sabiroute/api/completions.py:944-948]** every `model_extra` key other than `model`/`messages` is forwarded, so `tools`/`tool_choice` reach LiteLLM untouched. **[Verified src/sabiroute/providers/litellm_client.py:81-85]** `**extra` is splatted into the outbound payload.

### Missing

- **Nothing parses or reassembles tool-call deltas.** **[Verified src/sabiroute/api/completions.py:1795-1807]** the loop treats every frame as opaque bytes; there is no inspection of `choices[].delta.tool_calls[].index`, no accumulation of `function.arguments` fragments, no detection of a truncated argument stream. **[Inference]** Consequently the gateway cannot tell a clean tool-call stream from a stream that lost an argument fragment mid-object — it will record `success` on `[DONE]` regardless.
- **No buffer-and-restart on provider fallback once streaming begins.** **[Verified src/sabiroute/api/completions.py:1569-1578]** exactly one frame is buffered before committing to the stream (so a pre-first-frame failure can still fall back), but after `yield` begins there is no way to retry (**Verified :1819-1826** emits an error event and `[DONE]`). **[Inference]** For agent clients this is the critical gap: a mid-stream tool call is unrecoverable, and the client sees a syntactically valid but semantically truncated tool call.

### Smallest change

Add a **passive** delta observer inside the existing frame loop (**Verified src/sabiroute/api/completions.py:1795-1807**) that tracks, per `choices[].delta.tool_calls[].index`, whether `id`, `type`, `function.name` and a complete balanced `function.arguments` JSON have all been observed by the time `[DONE]` arrives. It would change nothing on the wire — it would only reclassify the outcome from `success` to `stream_interrupted` (the category already exists at **Verified :1867**) when a tool call is incomplete. **[Inference]** That is a few dozen lines, adds no latency, and gives the health/error trackers a true signal.

**[Inference]** Full *fidelity* (correcting the stream rather than observing it) is out of scope for a minimal change: it requires buffering the tool call server-side before forwarding, which trades away first-token latency — a capability the gateway currently routes on (**Verified src/sabiroute/capabilities.py:22**, `LOW_LATENCY`).

---

## 6. Summary table and open questions

| Surface | Route today | Wire translation today | Smallest change | Effort signal |
|---|---|---|---|---|
| `GET /v1/models` | Absent | N/A (read-only) | New read-only router over `policies` + `registry` | Small — state already exists |
| Anthropic Messages | Absent | Absent | Translate in/out around the **shared** pipeline | Large — pipeline-reuse boundary, not format |
| OpenAI Responses | Absent | Absent | Translate in/out **plus** named-SSE re-framer | Large — different event grammar |
| Streaming tool calls | Present, opaque | Passthrough | Passive tool-call delta observer → outcome reclassification | Small — observer only |

### Blocking open questions (for orch.lead/owner, not answerable by reading source)

1. **Where are the `request_transform/*.py` sources?** Only `.pyc` remain (**Verified**). Any plan assuming a canonical transform layer must confirm whether that layer is to be restored from history or rebuilt. **[Unverified]** whether the bytecode matches any tracked commit.
2. **May `GET /v1/models` expose deployment names, or policies only?** D-R3-1 (**Verified src/sabiroute/api/completions.py:75-92**) puts provider identity out of caller reach; listing deployments may contradict that intent.
3. **Does the pipeline body get extracted, or do new routes duplicate it?** Goal 4 forbids a second policy path (**Verified FS-001**), and the body is ~1,700 entangled lines (**Verified src/sabiroute/api/completions.py:300-2042**). This decision gates both §3 and §4.
4. **Does the auth layer accept `x-api-key`?** Anthropic clients send it; only `Authorization: Bearer` is confirmed on the request path (**Verified src/sabiroute/api/completions.py:55**). **[Unverified]** without a live call (spend cap $0 for this task).

### What this report does not claim

- No live provider call, no client handshake, and no wire capture was performed (spend cap $0).
- LiteLLM 1.110.2's internal Responses/Anthropic support was **not** inspected; `prompts/01_fs001_discovery.md`
  step C specifies that inspection (**Verified docs/planning/prompts/01_fs001_discovery.md:15**) and it is
  a separate task.
- Field-level completeness of the Anthropic/Responses mappings is **[Inference]** from the protocols,
  not **[Verified]** against a frozen client version.
