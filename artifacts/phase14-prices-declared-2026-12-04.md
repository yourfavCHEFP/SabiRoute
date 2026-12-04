# Phase 14: per-deployment prices declared, and cost routing now ranks

Date: 2026-12-04
Scope: `config/config.yaml`, `src/sabiroute/routing/router.py::_rank_by_cost`
Branch: `feat/phase11-14-evidence` (w1 worktree)

This resolves the finding recorded in
`artifacts/phase14-nondegenerate-2026-12-03.md` §4 and §10 ("`config/config.yaml`
declares no prices, so `_rank_by_cost` returns the configured order and labels
the fallback `cost_undeclared`").

## What was closed

The 2026-12-03 Phase 14 record named the one defect that made the four-strategy
comparison partly forced: the cost strategy could not rank at all, so its
agreement with `priority` was an artefact of missing data, not evidence.

That is now fixed. All fourteen deployments declare
`input_cost_per_million_tokens` and `output_cost_per_million_tokens`.

## Declared prices, with source

USD per 1,000,000 tokens. Each price carries its source as a comment in
`config/config.yaml` immediately above the two fields.

| Deployment | Model behind the alias | In | Out | Source |
| --- | --- | ---: | ---: | --- |
| sabiroute-openai | openai/gpt-4o-mini | 0.15 | 0.60 | LiteLLM price map, `gpt-4o-mini` |
| sabiroute-gemini | gemini/gemini-3.8-flash | 0.75 | 3.75 | LiteLLM price map, `gemini/gemini-3.8-flash` |
| sabiroute-groq | groq/openai/gpt-oss-120b | 0.33 | 0.71 | LiteLLM price map, `groq/openai/gpt-oss-120b` |
| sabiroute-together | together_ai/openai/gpt-oss-120B | 0.15 | 0.60 | LiteLLM price map, `together_ai/openai/gpt-oss-120b` |
| sabiroute-deepinfra | deepinfra/Meta-Llama-3-70B-Instruct | 0.30 | 0.40 | DeepInfra `/models/list`: `cents_per_input_token` 3e-05, `cents_per_output_token` 4e-05 |
| sabiroute-kimi | moonshot/kimi-k3.1-pro | 2.00 | 10.00 | LiteLLM price map, `moonshot/kimi-k3.1-pro` |
| sabiroute-minimax | minimax/MiniMax-M3 | 0.30 | 1.20 | LiteLLM price map, `minimax/MiniMax-M3` |
| sabiroute-cloudflare | @cf/meta/llama-3.3-70b-instruct-fp8-fast | 0.293 | 2.253 | LiteLLM price map, same model id |
| sabiroute-openrouter | google/gemini-3.8-flash | 0.825 | 4.125 | `openrouter.ai/api/v1/models` live response |
| sabiroute-huggingface | meta-llama/Llama-3.3-70B-Instruct | 0.23 | 0.40 | HF bills provider rates with no markup (inference-providers pricing doc); the mapped provider rate for this model is DeepInfra's |
| sabiroute-cerebras | cerebras/gpt-oss-120b | 0.35 | 0.75 | LiteLLM price map, same model id |
| sabiroute-nvidia | nvidia_nim/nemotron-3.5-bolt-e4b | 0 | 0 | free NIM API catalog, no per-token charge |
| sabiroute-cohere | cohere_chat/command-a-03-2025 | 2.50 | 10.00 | LiteLLM price map, `command-a-03-2025` |
| sabiroute-pollinations | openai/openai (free public endpoint) | 0 | 0 | free public API, no per-token charge |

The LiteLLM price map (`model_prices_and_context_window.json`) is the map the
proxy itself bills from, so declaring from it keeps SabiRoute's cost ordering
consistent with LiteLLM's own accounting. Values were converted from
`input_cost_per_token` to per-million (multiply by 1e6) without rounding beyond
what the map carries.

## Evidence: cost now ranks

VERIFIED BY RUNTIME, 2026-12-04.

1. Config parses: all 14 deployments report both fields through
   `yaml.safe_load`. `pytest -k "cost or config or price"` gives
   **89 passed, 1 skipped**; the full suite on this branch gives
   **1636 passed, 15 skipped** (the 15 are the PostgreSQL/Redis integration
   tests whose service URLs are not exported).
2. `_rank_by_cost` over all 14 names returns `fallback=None` and an order
   sorted by declared (input + output) total. Cheapest five: `sabiroute-nvidia`
   (0), `sabiroute-pollinations` (0), `sabiroute-huggingface` (0.63),
   `sabiroute-deepinfra` (0.70), `sabiroute-openai` (0.75). Dearest three:
   `sabiroute-openrouter`, `sabiroute-kimi`, `sabiroute-cohere`.
3. Replaying the 2026-12-03 observations
   (`/tmp/phase14_obs_20261203.json`, 200 logical requests per strategy,
   `--max-attempts 2`), the attempt distribution per strategy is:

   | strategy | primary receiver | attempts | fallback rate |
   | --- | --- | ---: | ---: |
   | priority | sabiroute-groq | 200/200 | 0.0 |
   | measured | sabiroute-groq | 200/200 | 0.0 |
   | latency | sabiroute-groq | 200/200 | 0.0 |
   | cost | **sabiroute-nvidia** | 200/200 | 0.0 |

   Cost is now distinguishable from the other three by construction, which is
   the property the 2026-12-03 record said was missing. `measured` still agrees
   with `priority`; that is the separate, already-recorded finding (the
   reliability/latency weights do not reorder these six on this sample), not a
   consequence of missing prices.

## Tradeoffs and caveats, stated plainly

- **Declaring a free tier at 0 makes it permanently cheapest.** `cost` now
  sends 100% of traffic to `sabiroute-nvidia`, a free-tier endpoint with rate
  limits and 4.7 s mean latency over 5 samples. That is a faithful reading of
  "lowest declared price", and it is why `cost` is a benchmark strategy rather
  than a production default. Price *within a reliability floor* would be a
  separate policy.
- **`sabiroute-huggingface` is a pass-through estimate.** HF charges the
  provider's rate with no markup, but which provider HF routes a request to is
  not fixed by the model id, so the declared figure is the cheapest mapped
  route. A request served elsewhere can cost more than declared.
- **`sabiroute-deepinfra` is the rate for the model the config names.** The
  config asks for `Meta-Llama-3-70B-Instruct`; the LiteLLM map carries only the
  3.3 variant, so the DeepInfra catalogue was read directly for the named model.
- **Eight priced aliases have never answered** (openai, gemini, together, kimi,
  minimax, huggingface, cerebras, deepinfra). Their prices are sourced but their
  behaviour is unobserved; cost cannot be measured against them until their
  accounts are cleared.
- These are list rates, not the owner's contracted or credit-based rates. If any
  account has negotiated or credit pricing, those numbers are what budgets
  should enforce and this table should be corrected.

## What this does and does not make Phase 14

Phase 14's bar was four strategies non-degenerate by construction, on real
observations. With prices declared, `cost` meets that bar for the first time.
`measured` still does not separate from `priority` on this sample, and that
stays an open Phase 14 question that price data cannot close.

The declaration lives on `feat/phase11-14-evidence`, which is local, one commit
ahead of `origin/main` and 29 behind. Nothing here reaches trunk until that
branch is rebased, pushed and reviewed.
