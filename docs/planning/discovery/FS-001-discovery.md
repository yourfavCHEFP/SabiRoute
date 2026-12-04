# FS-001 discovery report

**Run:** 2026-12-03. Read-only investigation for `docs/planning/FS-001_agent_protocol_compatibility.md`, per `docs/planning/prompts/01_fs001_discovery.md`. Base: `main` at `2072dbf`, worktree branch `phase15-followups-20261203`. No source, test, config or lockfile was changed; this file is the only one created.

## Summary

The single most important finding is that **the premise FS-001 is built on does not hold at HEAD.** FS-001's design says each protocol gets an adapter "to the internal canonical form". There is no canonical request form. `canonical.py` is 68 lines that JSON-dump the `messages` list to compact bytes so it can be hashed and length-compared — it models no fields at all, and its only callers pass `messages` and nothing else. Everything a protocol actually differs on — the system prompt, tool definitions, `tool_choice`, the stream flag, cache markers, `max_tokens` — sits outside its reach entirely. Worse, the transform package ships dark: `OptimizationPolicy.enabled` defaults `False`, so at HEAD it is a no-op.

Second, **SabiRoute does not import LiteLLM.** There is not one `import litellm` under `src/`. The app talks to a separate LiteLLM Proxy over HTTP, OpenAI chat-completions shape only (`providers/litellm_client.py`). So "wrap LiteLLM's conversion functions behind our pipeline" is not a description of a small adapter; it would be a new architecture (in-process SDK) for a process that today speaks HTTP to a separate service. That is the real decision FS-001 has to make, and FS-001 never names it.

Third, LiteLLM 1.110.2 does supply the machinery: an in-process Anthropic-native SDK (`litellm.anthropic.messages.acreate`), an in-process Responses API (`litellm.aresponses`), and — in its proxy — registered `POST /v1/messages` and `GET /v1/models` routes. All of it is reachable, but *all* of it is a second policy path if used the obvious way, which FS-001's goal 4 forbids.

Recommendation: translate both protocols **inside SabiRoute** and reuse the existing chat path, rather than forwarding to LiteLLM's protocol routes or calling its SDK in-process. Revised estimate for M0–M3 is **14–22 ideal days** (FS-001 said 9–13); M5 is **3–5** (was 2–4). Details in §D and §E.

---

## A. Can the canonical request represent system prompts, multi-turn messages, tool definitions, tool_calls and tool results, content blocks, streaming flags and cache-control markers?

**No — but not by dropping them. It never takes them.** [Verified]

`canonical.py` is not a schema. It is a byte-canonicaliser for hashing:

- `canonical_bytes(messages)` — `src/sabiroute/request_transform/canonical.py:22`. It requires a sequence (`:24-25`), round-trips it through `json.loads(json.dumps(...))` (`:28`), then dumps with `ensure_ascii=False, separators=(",", ":"), sort_keys=False` (`:31-36`). Any non-JSON-representable value raises `CanonicalisationError` via `_strict` (`:39-40`).
- The other three functions are length/comparison helpers, not field logic: `is_canonical` (`:43`), `within_budget` (`:50`), `within_byte_budget` (`:55`).

**Every caller passes only `messages`.** `effective.py:32` (`canonical_bytes(list(self.messages))`), `effective.py:47-48` (original vs effective). Nothing anywhere passes a whole request object.

So, per protocol feature:

| Feature | Representable? | Why |
|---|---|---|
| Multi-turn messages | Yes, opaquely | Whatever dicts are in the list are serialised verbatim (`:28`) |
| Content blocks | Yes, opaquely | Same — no validation, no per-block typing |
| System prompts | **No** | `system` is a top-level Anthropic field, outside `messages` |
| Tool definitions | **No** | `tools` is top-level; never passed to `canonical_bytes` |
| `tool_calls` / tool results with ids | Opaquely only | Preserved as dicts, but never interpreted — no id linkage is checked or normalised |
| Streaming flag | **No** | `stream` is top-level |
| Cache-control markers | Opaquely only | `cache_control` nested in a block survives serialisation, but nothing understands it |

**Nothing is dropped or flattened inside `messages`** — that is the honest answer to the question as asked. The failure is the other way round: there is no request-level model, so the fields that distinguish one protocol from another have no home. `sort_keys=False` also means key order is preserved as given, so two semantically identical requests with different key order canonicalise to different bytes. That is correct for a hash and wrong for an IR.

Also **the package is dark.** `src/sabiroute/request_transform/__init__.py:1-8`: "Ships **dark**: `OptimizationPolicy.enabled` defaults to `False`, so `run` returns the original request untouched." [Verified] `completions.py:44` does import `run as run_transform`, so it is wired, but it is a no-op until the owner flips the flag.

**Consequence for FS-001:** building adapters "to the canonical form" means first *building* a canonical request form. That is unstated work in FS-001's M1–M3 estimates. See §E.

## B. The request path in `completions.py`

**One route only.** `@router.post("/v1/chat/completions")` at `completions.py:367`, on a router carrying `dependencies=[Depends(require_client_key)]` (`:58`). A repo-wide search finds no `/v1/messages`, `/v1/responses` or `/v1/models` route in `src/`. [Verified]

**The path, in order** (all in `chat_completions`, `completions.py:368`):

1. **Auth** — router-level `require_client_key` (`:58`), before the handler body runs.
2. **Parse** — the body binds to `ChatCompletionRequest` (`:147`), an OpenAI-shaped pydantic model.
3. **Credential rejection** — before request-id creation and before any accounting write. The guard scans the whole body, top-level extras *and* `payload.messages`, for caller-supplied provider identity/endpoint fields (`:396-415`). The comment at `:404-412` records exactly why `messages` is scanned: the LiteLLM client forwards `messages` verbatim, so `{"role": "user", "api_key": "..."}` used to travel to the provider. A hit returns `400` via `_error_response` with no field name echoed (`:412-416`).
4. **Transform** — `run_transform` (`:44`), a no-op at HEAD (see §A).
5. **Free-pool gate** — denial happens before LiteLLM (`:1155`).
6. **Routing** — `_resolve_target` (`:157`) → deployment alias + `RoutingPolicy`.
7. **Upstream call** — `state.client.chat_completion(...)` or `state.client.start_chat_completion_stream(...)` (`:1685-1715`).
8. **Accounting** — `_record_usage` (`:275`), `finish` (`:637`), `_compensate_all` (`:833`).

**Where errors are shaped.** `_error_response` (`:334`) builds the uniform body; `_error_category` (`:263`) classifies a `LiteLLMClientError` into a category string. Provider failures are recorded as `state.errors.record(_error_category(exc), deployment, redact_secrets(exc))` (`:1732-1734`) after `health.mark_failure` and `metrics.record_failure` (`:1725-1726`). The comment at `:1727-1731` is candid that `/admin/errors` exposes counts only today, so passing the redacted message in is a latent channel rather than a live one.

**Upstream failure mid-stream — the split is exactly at the first byte.** [Verified]

- **Before the first byte:** `first_frame = await anext(stream_iterator)` (`:1699`). `StopAsyncIteration` becomes `LiteLLMClientError("LiteLLM stream ended before its first event.")` (`:1700-1703`); any other exception becomes `"…failed before its first event."` (`:1704-1707`). Both land in the `except LiteLLMClientError` at `:1716`, which closes the session (`:1718-1723`), marks the deployment failed and **retries the next deployment**. This is why the pre-first-byte case can still produce a clean HTTP response.
- **After the first byte:** the response status and headers are already committed, so the failure is rendered inside the stream; the attempt loop cannot turn it into a non-200.
- **Non-streaming:** `state.client.chat_completion(...)` (`:1709-1715`) — any error is a `LiteLLMClientError` on the same path.

**Credential rejection location:** `_contains_forbidden_provider_field` (`:118`), applied at `:410-415`. Case-, separator- and nesting-insensitive by design (`_normalize_field_name`, `:106`).

**Where the upstream actually goes.** `providers/litellm_client.py:53-59` — a `LiteLLMClient` whose docstring calls it "Small OpenAI-compatible client for the SabiRoute -> LiteLLM boundary." Base URL defaults to `http://127.0.0.1:4000` (`:63`). Non-streaming posts to `f"{self.base_url}/v1/chat/completions"` (`:96`); streaming builds the same URL (`:159`). Transport errors and HTTP errors both become `LiteLLMClientError` (`:104-122`), and streaming raises before returning on any HTTP error (`:163-175`). [Verified]

## C. Installed LiteLLM 1.110.2

Version confirmed two ways: `uv.lock:1610-1611` pins `litellm 1.110.2`, and `importlib.metadata.version("litellm")` returns `1.110.2` from the project venv. [Verified]

**First, the fact that reframes the section: SabiRoute's app code never imports it.** `grep -rn "import litellm" src/` returns nothing. Imports exist only under `scripts/` (e.g. `scripts/test_providers.py:39`, `scripts/probe_capabilities.py:297`) and `tests/test_litellm_client_boundary.py:11` imports SabiRoute's *own* client, not litellm. [Verified]

### Anthropic Messages

- **`litellm/messages/dispatch.py`** — the public entry. `anthropic_messages_handler(*args, **kwargs)` (`:175`) and `async anthropic_messages(*args, **kwargs)` (`:191`). Both delegate through `rust_bridge`'s `PublicDispatch` (`:162-172`) to `litellm.llms.anthropic.messages.native.handler` (`:8`, `:36-47`). This is a **native pass-through**, not a translation: `Target.MESSAGES` is chosen when `main._native_messages_config(...)` resolves (`:90-100`).
- **`litellm/anthropic_interface/`** — the SDK-shaped facade. `readme.md` documents `litellm.anthropic.messages.acreate(...)`. Verified signature at runtime: `acreate(max_tokens, messages, model, metadata=None, stop_sequences=None, stream=False, system=None, temperature=None, thinking=None, tool_choice=None, tools=None, ...)`. [Verified] This accepts Anthropic-native kwargs including `system`, `tools` and `tool_choice`, and returns `AnthropicMessagesResponse` (`dispatch.py:27`).
- **`litellm/proxy/anthropic_endpoints/endpoints.py:130`** — the proxy registers `POST /v1/messages` (tagged `[beta]`), plus `POST /v1/messages/count_tokens` (`:321`). [Verified] Note the `[beta]` tag: this is not a stability guarantee.

### Responses API

- **`litellm/responses/main.py`** — `aresponses_api_with_mcp` (`:271`), plus bridging machinery: `_bridges_to_chat_completions` (`:609`), `_bridge_kwargs` (`:661`), `_raise_untranslatable_responses_fields` (`:677`), `_raise_responses_compatibility_failure` (`:709`). [Verified] The presence of `_raise_untranslatable_responses_fields` matters: responses features that cannot be bridged are raised, not silently dropped — good behaviour to know we can rely on.
- Top-level `litellm.aresponses` and `litellm.responses` both exist at runtime. [Verified]
- Supporting packages: `litellm/completion_extras/litellm_responses_transformation/`, `litellm/interactions/litellm_responses_transformation/`, `litellm/types/responses/`.

### Models listing

- **Proxy:** `@router.get("/v1/models", dependencies=[Depends(user_api_key_auth)])` at `litellm/proxy/proxy_server.py:12775`; `MODEL_LIST_ROUTES = ("/models", "/v1/models", "/claude_code_gateway/v1/models")` at `litellm/proxy/_types.py:226`. [Verified]
- **SDK:** `get_model_list` exists only in `litellm/router_deprecated.py:405` — i.e. the supported listing is a *router* concept, and a deprecated one. There is no package-level "list everything this deployment serves" function. [Verified] Relevant to §E (M0).

### Prompt cache

`cache_control` appears in `litellm/main.py`, `litellm/utils.py`, `litellm/messages/dispatch.py`, `litellm/types/llms/anthropic.py`, `litellm/types/utils.py`. [Verified by search] The passthrough is therefore structural — the marker rides inside content blocks it already forwards — rather than a separate feature to enable. **This makes A2 (prompt-cache passthrough) materially cheaper than SCOPE_v1's 1–2 days**, provided we do not strip block fields during translation. It must be *tested*, because a bug in our own translator is the only thing that can lose it.

## D. Wrap or reimplement, per route

**Recommendation: translate and reimplement inside SabiRoute for all three routes. Do not forward to the proxy's protocol routes; do not call the litellm SDK in-process.**

Three candidate shapes exist. Naming them is the decision FS-001 avoids:

| # | Shape | Preserves SabiRoute's single policy path? | Preserves LiteLLM proxy's routing/cooldowns/fallbacks? | Adds litellm to app process? |
|---|---|---|---|---|
| 1 | Translate protocol → OpenAI chat, call `state.client` as today | **Yes** | Yes | No |
| 2 | Forward to proxy `POST /v1/messages` | No — proxy re-routes | Yes (but it overrides our decision) | No |
| 3 | Call `litellm.anthropic.messages.acreate` in-process | No — bypasses proxy entirely | **No** | Yes |

**Shape 2 is the tempting one and should be rejected.** SabiRoute picks a deployment alias and passes it as `model` (`litellm_client.py:82`, `:145`). If we instead forward to the proxy's `/v1/messages`, the proxy applies its own routing, retries, cooldowns and fallbacks — duplicating and potentially overriding `_resolve_target` (`completions.py:157`). That is precisely FS-001's non-goal, "a second policy path", and goal 4. It also inherits a `[beta]` route. Its only advantage — zero translation work — is what we are being paid to avoid.

**Shape 3 should be rejected outright.** Routing, cooldowns, load balancing and configured fallbacks live *in the proxy*, per `litellm_client.py:56-58`. Calling the SDK in-process would make SabiRoute talk to providers directly, discarding that entire layer — the router's health decisions stop mattering. It also makes `litellm` an import-time dependency of the request path, which it is not today.

**Per route, with reasons and risks:**

**`GET /v1/models` — reimplement.** Trivial surface, and neither alternative helps: shape 2 gives LiteLLM's model list gated by a *LiteLLM* key we would have to keep in sync, and shape 3 has no supported function at all (`get_model_list` is a deprecated router method). SabiRoute's own catalogue is the only correct source. Risk: low. The real work is not the endpoint but defining what "models the key may use" means — see §E.

**`POST /v1/messages` — reimplement (translate to chat), M1 text then M2 tools.** The translation is bounded and well understood: Anthropic `system` + message `content` blocks → OpenAI `messages`; Anthropic `tool_use`/`tool_result` blocks ↔ OpenAI `tool_calls` + `role:"tool"` with matching ids; response back-synthesis into `content` blocks with `stop_reason` (including `tool_use`). Risks, in order:
- **Tool-call fidelity** is the hard part. Ids must survive both directions, argument fragments must be reassembled, and parallel calls must not be reordered. This is M2's real cost.
- **Streaming fidelity.** The client expects Anthropic SSE event ordering — `message_start`, `content_block_start`, `content_block_delta`, `content_block_stop`, `message_delta`, `message_stop` — while upstream emits OpenAI chunk deltas. Synthesising that ordering correctly, including `input_json_delta` for tools, is M2's second real cost.
- **Mid-stream errors.** The OpenAI stream has no native Anthropic `error` event; we must emit one after the first byte. Our existing pre-first-byte retry (`completions.py:1699-1707`) works in our favour here.
- Policy bypass: none under shape 1 — the request still enters `chat_completions`'s auth, budget, capability and routing path. That is the whole point.

**`POST /v1/responses` — reimplement (translate to chat), M3.** Justified by the same argument, and reinforced by `litellm/responses/main.py:609-711`: LiteLLM itself implements Responses by bridging to chat completions, so a translator is the architecturally faithful thing, not a hack. Reimplementing means owning the Responses event schema and function-call semantics; that is the cost. Risk: highest of the three — it is the least familiar of the two protocols for this codebase and Q3 is unresolved.

**One design consequence to state plainly:** shape 1 means M1–M3 all funnel through `chat_completions`. That argues for extracting a protocol-neutral *internal* request model first — which is the work §A says FS-001 wrongly assumes exists — rather than letting each adapter call the 1,800-line handler directly.

## E. Revised M0–M5 estimates

FS-001's line 8 gives M0–M3 as 9–13 ideal days, M5 as 2–4, M4 inside feature 9. Revised below with confidence. "Confidence" is in the estimate, not the outcome.

| ID | Milestone | FS-001 | Revised | Confidence | What changed and why |
|---|---|---|---|---|---|
| M0 | `GET /v1/models` | 1 | **2–3** | High | Done-when says "only the virtual models the key may use". `ApiKeyRecord` (`security/keys.py:20-30`) has `key_id`, `key_hash`, `project_id`, `name`, `created_at`, `revoked_at`, `metadata`, `lineage_id` — **no model allowlist**. "May use" has no definition at HEAD, so either a new field and its plumbing, or a documented definition tied to project quotas and capability derivation. The endpoint itself is a day. |
| M1 | Anthropic non-streaming, text + system | 2–3 | **3–5** | Medium | No canonical request form exists to adapt *to* (§A); `canonical.py` is a hasher. The adapter must establish the internal request model, not just populate one. System prompt is top-level on both sides but has no home in our current model. |
| M2 | Anthropic streaming + tool use | 3–4 | **4–6** | Medium | Anthropic SSE event synthesis from OpenAI deltas, `input_json_delta` assembly for partial tool arguments, `tool_use`/`tool_result` ↔ `tool_calls` id linkage both ways, and a mid-stream `error` event for upstream failure after first byte. FS-001's 3–4 does not budget event-schema work. |
| M3 | OpenAI Responses (text, streaming, function tools) | 3–5 | **5–8** | Low | Full second protocol surface on top of the M1/M2 work, with Q3 unresolved. LiteLLM's own bridging (`responses/main.py:609-711`) confirms this is not a thin wrapper; `_raise_untranslatable_responses_fields` (`:677`) shows the compatibility margin is real. Lowest confidence of the set because the protocol's function-call and event semantics are least represented in this repo. |
| M4 | Setup CLI | 2–4 (inside feature 9) | **unchanged** | — | Not investigated here; belongs to feature 9. |
| M5 | Prompt-cache passthrough + OTel | 2–4 | **3–5** | Medium | Cache passthrough is *cheaper* than assumed — `cache_control` is carried structurally by content blocks we already forward (§C), so the risk is our own translator stripping it: tests, not features. OTel is the cost: a new dependency, span lifecycle across the attempt loop, and an attribute allowlist that provably carries no prompt content. Split M5 into M5a (cache, ~1 day) and M5b (OTel, ~2–4) when planning. |

**Totals.** M0–M3: **14–22** ideal days (FS-001: 9–13). M5: **3–5** (FS-001: 2–4). Combined A1+A2+A3: **17–27**, against SCOPE_v1's "11–17 together". [Inference] The direction of the revision is driven almost entirely by one fact — that the canonical layer FS-001 assumes is missing — so if the owner rejects the shape-1 recommendation, these numbers change again and the case for them must be rebuilt.

## F. FS-001 open questions Q1–Q4, where local evidence allows

| ID | Question | Finding |
|---|---|---|
| Q1 | Which clients to certify first | Safe default **Claude Code, then Codex** is sound. [Inference] Supporting local evidence: `FS-001:63` notes the repo's own `claude.yml` already sets `ANTHROPIC_BASE_URL`, so Claude Code is the client whose configuration path is partly established here. Nothing local supports reordering. |
| Q2 | Tool calls in the first Anthropic milestone? | Safe default **No — M1 text only, tools in M2** should be kept. [Inference] From §D: tool-call fidelity is the largest single risk in the Anthropic route, and bundling it into M1 would put the highest-risk translation in the milestone that is supposed to prove the route shape. |
| Q3 | Does the pinned Codex version require the Responses protocol for custom providers? | **[Unverified].** No proof in the repository. A search for "codex" under `src/` and `docs/` finds only planning prose (`SCOPE_v1.md:91`, `FS-001:12,24,26,32,63,114,116`) — no client version, no config, no test. The question cannot be answered from local evidence, which is what the prompt required me to say rather than guess. Must be settled against current Codex documentation before M3. |
| Q4 | Image or document blocks | Safe default **reject with a protocol-native 400** is feasible and partly pre-wired: `capabilities.py:133` already recognises `image`, `image_url` and `input_image` parts, so rejection can be consistent with capability derivation rather than a separate rule. [Verified by inspection] Recommend keeping the default. |

## G. How existing tests could host a stub upstream and conformance fixtures

There is a working pattern already; it needs extending, not inventing.

- **The seam is `GatewayState.client`.** `build_gateway_state(config=..., client=...)` takes the client object, and `chat_completions` calls `state.client.chat_completion` / `state.client.start_chat_completion_stream`. Any duck-typed object with those two methods works.
- **The existing double is `StubLiteLLMClient`** (`tests/conftest.py:403`). It fails the first N calls per deployment then succeeds (`:409-439`) and returns a canned chat completion (`:434-439`). Its streaming counterpart (`:441-463`) yields raw OpenAI SSE frames inline — `data: {"choices":[{"delta":{"content":"hello"}}]}\n\n` and a final usage frame.
- **Tests reach the handler without HTTP.** `tests/test_completions_freepool_and_stream.py` builds state directly (`_state`, using `InMemoryApiKeyStore`, `FreePoolPolicy`, `issue_api_key`) and constructs a Starlette `Request` by hand, calling `chat_completions` as a function. `create_app(state=...)` is used where a full app is wanted. There is no ASGI transport, no `respx`, no `MockTransport` anywhere in `tests/`. [Verified by search]
- **`tests/conftest.py` is 2,034 lines** and contains its own test functions alongside fixtures. [Verified] New fixtures belong here — put protocol conformance fixtures somewhere new, not in this file.
- **`pyproject.toml:85-89`** defines `testpaths`, `pythonpath = ["src"]`, `asyncio_mode = "auto"`, `addopts = "-ra"` — and **no `markers` list**. [Verified] FS-001's "client contract tests (opt-in marker)" therefore requires registering a marker; an unregistered marker with `-ra` will produce warnings, not a filter.
- **There is no fixtures directory** anywhere under `tests/`. [Verified]

**Concrete recommendation for M1–M3 work:**

1. Add `tests/fixtures/protocols/<route>/<case>.json` — request in, expected internal request out, expected non-stream response out, and for streaming a list of expected emitted events. Golden files, diffed, so a translator regression is a visible test failure rather than a silent shape change.
2. Register `markers = ["client_contract: requires a real client binary"]` in `pyproject.toml`, and default it out of the standard run.
3. Add a `ProtocolStubClient` alongside `StubLiteLLMClient` — same duck type, but yielding scripted SSE frames loaded from a fixture, including the three failure scripts already pinned by style in `test_completions_freepool_and_stream.py`: clean end, end before first event, error after first event.
4. Reuse `redact_secrets`-based assertions from the existing error tests to prove no prompt content or key reaches a span or an error record on the new routes.

None of this can host a *real* client binary — that stays the opt-in marker's job, and its results are reported as tested/untested by client name and version, never as "compatible".

---

## Document corrections — applied 2026-12-03

The prompt asked for these to be proposed, not made. The owner accepted them the same day and they were applied, so this section is kept as the rationale for each change rather than as a to-do list.

1. **`FS-001_agent_protocol_compatibility.md:20`** — "The author has not read `canonical.py` and does not know whether it can represent tool calls and system prompts for new protocols." Replace with the §A finding: `canonical.py` is a 68-line byte-canonicaliser over the `messages` list only; it models no request fields, and the transform package is disabled at HEAD.
2. **`FS-001` — Design, "Edge adapters … to the internal canonical form".** This premise is unsupported at HEAD. Either add "establish the internal request model" as explicit M1 scope, or restate the adapters as translating directly to the chat path. This is the highest-impact correction in FS-001.
3. **`FS-001:8` and `SCOPE_v1.md:55`** — effort figures. FS-001's 9–13 for M0–M3 and SCOPE_v1's 11–17 for A1+A2+A3 both predate the §A finding. Propose 14–22 and 17–27 respectively, flagged as estimates.
4. **`FS-001` — Design, "Exposing LiteLLM's own proxy routes directly"** — sharpen this non-goal. As written it fogs the actual decision (§D). Propose naming the three shapes and rejecting 2 and 3 explicitly, so the next implementer does not rediscover this.
5. **`FS-001:82` (M0 done-when)** — "only the virtual models the key may use" has no referent; `ApiKeyRecord` has no allowlist. Propose either a new field or a written definition, before M0 is scheduled at 1 day.
6. **`FS-001:6`** — base commit `9f162de` is stale (`main` is `2072dbf`).
7. **`FS-001:8`** — path: the discovery prompt is `docs/planning/prompts/01_fs001_discovery.md`, not `prompts/01_fs001_discovery.md`. (The same wrong path was in `APPROVALS.md` and has been corrected there as part of the status-line reconciliation.)
8. **`FS-001` Q3** — record that local evidence cannot answer it. It currently reads "Verify before M3; do not assume", which is right, but does not say the repository contains no proof.
