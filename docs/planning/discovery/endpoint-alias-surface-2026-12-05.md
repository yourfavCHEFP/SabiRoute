# Discovery: the endpoint and alias surface today

- **Read-only investigation, 2026-12-05.** No code was written against this
  report. It exists to de-risk `FS-007_per_protocol_endpoints.md` and to make
  the *current* behaviour auditable before anything changes it.
- **Method:** static inspection of `origin/main` at `4c22054`. Nothing was
  executed to produce these findings; where I did not verify something, it says
  so.

## 1. Every client surface that accepts a model name

| Protocol | Route | Source | Flag-gated |
|---|---|---|---|
| OpenAI chat | `POST /v1/chat/completions` | `api/completions.py` | no — always mounted |
| Anthropic messages | `POST /v1/messages` | `protocols/messages.py` | yes — `messages_protocol_enabled()` |
| OpenAI responses | `POST /v1/responses` | `protocols/responses.py` | yes — `responses_protocol_enabled()` |
| Discovery | `GET /v1/models` | `api/model_discovery.py` | no — always mounted (FS-003) |

`GET /v1/models` is protocol-agnostic: it answers the same list whoever asks,
because it reads the one shared namespace.

## 2. The resolution order, and the fact that it has no protocol input

`_resolve_target(state, model)` at `api/completions.py:164` is the single
resolver. Its signature carries **no protocol**. It tries, in order:

1. deployment alias — `completions.py:173`
2. combo — `completions.py:186`
3. policy — `completions.py:198`

Consequence, stated plainly: **a name means the same thing on every protocol.**
There is no per-protocol layer to inspect because none exists.

## 3. There is no endpoint/alias admin surface

A search for `endpoints` and `api-endpoints` in `api/admin.py` returns nothing.
The admin router manages keys, budgets, rate limits, lineage, pricing, usage,
webhooks and gateway controls — not aliases. Aliases are not objects the running
system exposes; they are consequences of config.

There is also no console view for them: the Tier A rail is `overview`,
`chains`, `traces`, `spend`, `cooldowns`, `protocol`, `webhooks`, `keys`,
`compare`. `protocol` reports translation fidelity, which is adjacent but not
the same question — it does not say what a name resolves to per surface.

## 4. Where aliases actually come from

| Source | File | Shape |
|---|---|---|
| deployments | `config/config.yaml` `model_list[].model_name` | `sabiroute-<provider>` |
| combos | `config/combos/*.yaml` (`reliable.yaml`) | name + members + strategy |
| policies | `config/policies/*.yaml` (`cost.yaml`) | name + strategy |

All three are config-declared and validated at startup. None carries a protocol
field. **That absence is the whole gap FS-007 addresses** — and it is why the
change is additive rather than a rewrite: a new optional section, resolved
ahead of a namespace that keeps working.

## 5. What FS-007 must not break

- `_resolve_target` is on the hot path of every completion, including the
  `/v1/messages` and `/v1/responses` translations.
- The shared namespace is what `GET /v1/models` advertises. Any change to what
  it returns is a client-visible contract change, which is why FS-007 Q1 defaults
  to leaving `/v1/models` alone in v1.
- A name that resolves today must resolve identically after the change when
  `protocol_aliases` is absent. That is the regression the spec pins.

## 6. Not verified here

- Whether `protocols/messages.py` and `protocols/responses.py` call
  `_resolve_target` directly or via a shared helper. I read the route
  declarations, not their full bodies. FS-007 implementation must confirm this
  before assuming one insertion point.
- Actual runtime resolution behaviour per protocol. Not exercised; this report
  is static only. A runtime check belongs with the implementation, not with a
  discovery pass.
