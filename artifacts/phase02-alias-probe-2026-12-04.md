# Phase 02 — alias probe, 2026-12-04

Fresh run of `scripts/probe_provider_aliases.py` against every configured alias, on
`origin/main` @ `6268e0a`. One minimal real completion per alias, credentials read from
the environment and never printed.

**Result: 6 of 14 aliases answered. Identical to the 2026-11-23 record — the same eight
failures, with the same status codes.**

| Alias | Outcome | Status | Provider says |
|---|---|---:|---|
| `sabiroute-groq` | OK | 200 | — |
| `sabiroute-cloudflare` | OK | 200 | — |
| `sabiroute-openrouter` | OK | 200 | — |
| `sabiroute-nvidia` | OK | 200 | — |
| `sabiroute-cohere` | OK | 200 | — |
| `sabiroute-pollinations` | OK | 200 | — |
| `sabiroute-openai` | ERROR | 429 | rate limited |
| `sabiroute-gemini` | ERROR | 503 | service unavailable |
| `sabiroute-together` | ERROR | 401 | bad credentials |
| `sabiroute-deepinfra` | ERROR | 402 | "You need positive credit" |
| `sabiroute-kimi` | ERROR | 429 | rate limited |
| `sabiroute-minimax` | ERROR | 402 | payment required |
| `sabiroute-huggingface` | ERROR | 402 | "Purchase credits" |
| `sabiroute-cerebras` | ERROR | 402 | "Payment required to access this resource" |

## What this settles

Phase 02 has **not** drifted in either direction since 2026-11-23. A set credential is
still not a working alias: `together` holds a key and returns 401, and five aliases hold
credentials and return 402 from an unfunded account.

Because Phase 11's capability breadth and Phase 14's first-selection divergence both
inherit Phase 02, this probe is also the current answer for both:

- **11** cannot gain breadth: eight aliases remain unmeasurable, so their non-`chat`
  capabilities stay UNVERIFIED by definition.
- **14** cannot break its degeneracy on a reachable alias ahead of `sabiroute-groq`,
  because the two candidates that would sit ahead of it (`openai`, `gemini`) are a 429
  and a 503.

No engineering in 00–20 changes any of the eight codes. They are account states:
four need funds, one needs a working key, and two are provider-side rate limits that
would need a paid tier.

## What remains doable without money

Only Phase 14's free step: declare `input_cost_per_million_tokens` and
`output_cost_per_million_tokens` per deployment so cost ranking stops reporting
undeclared prices. The plumbing already exists (`config/models.py:28-29`, consumed by
`security/budgets.py:51` and `completions.py:1592,2192`); only the values are missing.

It was not done in this run on purpose: those same fields feed budget enforcement, so a
guessed price produces wrong budget math against real money. They must come from the
owner's actual billing rates, or from provider pricing pages the owner confirms.
