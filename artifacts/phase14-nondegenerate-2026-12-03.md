# Phase 14 — non-degenerate benchmark, 2026-12-03

**Decision D5 is recorded in `docs/benchmarking.md` before this run.** This file
is the result, including the part where the strategies still agree.

Evidence labels follow `CLAUDE.md` §3: [R] runtime, [I] inspection, [S] static
analysis, [U] unverified.

---

## 1. What changed before the run

The earlier measured comparison was degenerate: `priority` and `measured` both
selected `sabiroute-groq`, because it was both first in configured order and the
highest scorer. Two strategies that can only agree are not a comparison.

So the router gained two ranking policies that consume **different quantities**:

| strategy | ranks on | where it lives |
|---|---|---|
| `priority` | configured order | existing |
| `measured` | `deterministic-v1` score (reliability 0.7 / latency 0.3) | existing |
| `latency` | observed mean latency, unobserved last | new: `Router._rank_by_latency` |
| `cost` | declared `input_cost_per_million_tokens` + `output_cost_per_million_tokens` | new: `Router._rank_by_cost` |

`cost` declines to rank when any candidate has no declared price: it returns the
configured order and reports `cost_undeclared`, rather than ordering only the
priced half and silently preferring whichever deployment happens to have a price.

## 2. The observation set [R]

```bash
SABIROUTE_ENV_FILE=/path/to/.env PYTHONPATH=src \
  ./.venv/bin/python scripts/phase14_multi_observation_probe.py \
    --samples 12 --delay 1.5 --output /tmp/phase14_obs_20261203.json
```

72 real provider calls (6 aliases × 12), 1.5 s apart, no retries, no budget
escalation. `2026-12-03T18:14:58Z` → `18:22:25Z`. Fixture SHA-256:

```
ab65d455bcd7fb1372298a6c093ff616e8c0e6ed55fa4c037dd149fb0c83a61e
```

| alias | OK / 12 | mean ms | p50 ms | p95 ms |
|---|---|---|---|---|
| `sabiroute-groq` | 12 | 1086.4 | 950.7 | 1964.5 |
| `sabiroute-cloudflare` | 12 | 2187.1 | 1861.7 | 3145.1 |
| `sabiroute-pollinations` | 12 | 3096.8 | 3161.1 | 3791.9 |
| `sabiroute-nvidia` | 12 | 5478.2 | 4885.6 | 9868.5 |
| `sabiroute-cohere` | 11 | 5627.1 | 2768.6 | 14007.5 |
| `sabiroute-openrouter` | 9 | 10440.5 | 9968.9 | 15386.9 |

Failures are recorded as failures, never backfilled: openrouter returned 2 empty
completions and 1 error, cohere 1 error. The benchmark replays these outcomes
verbatim.

## 3. The comparison [R]

```bash
PYTHONPATH=src ./.venv/bin/python scripts/benchmark.py \
  --strategy all --measured /tmp/phase14_obs_20261203.json --requests 7
```

`--requests 7` because the harness warms each deployment from the first 5
observations (`minimum_samples`), leaving 7 of the 12 to route over. Both the
warm-up and the routed requests consume the same matrix for every strategy.

| strategy | requests | success | fallback | unroutable | mean ms | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|
| priority | 7 | 100.0% | 0.0% | 0.0% | 1089.9 | 991.7 | 1688.9 |
| measured | 7 | 100.0% | 0.0% | 0.0% | 1089.9 | 991.7 | 1688.9 |
| latency | 7 | 100.0% | 0.0% | 0.0% | 1089.9 | 991.7 | 1688.9 |
| cost | 7 | 100.0% | 0.0% | 0.0% | 1089.9 | 991.7 | 1688.9 |

First selection, all four strategies: `sabiroute-groq` × 7 (100%). The `cost`
strategy's first-selection explanation carries the fallback reason
`cost_undeclared`.

### 3.1 The strategies agree on first place, and here is why

1. **`latency` picks groq because groq is genuinely the fastest** (1086 ms mean
   against 2187 ms for the next best). This is not abstracted agreement: it is
   the same conclusion reached from a different quantity.
2. **`measured` picks groq because it is both 12/12 reliable and fastest**, which
   is what a 0.7/0.3 score rewards.
3. **`priority` picks groq because it is first in configured order** among the
   healthy candidates.
4. **`cost` cannot rank at all.** `config/config.yaml` declares no prices, so
   `_rank_by_cost` returns the configured order and labels the fallback
   `cost_undeclared`. Its agreement with `priority` is *forced*, and the report
   says so instead of presenting it as a result.

### 3.2 Where they do disagree

The first selection is identical; the *rankings* are not. Over the same six
candidates:

| position | priority (configured) | latency (mean ms) | measured (score) |
|---|---|---|---|
| 1 | groq | groq (1086) | groq (1.0000) |
| 2 | cloudflare | cloudflare (2187) | cloudflare (0.9666) |
| 3 | **openrouter** | **pollinations** (3097) | **pollinations** (0.9526) |
| 4 | nvidia | nvidia (5478) | nvidia (0.9203) |
| 5 | cohere | cohere (5627) | cohere (0.6296) |
| 6 | **pollinations** | **openrouter** (10441) | **openrouter** (0.4200) |

`priority` puts openrouter third and pollinations last. Both data-driven
strategies invert that pair, because openrouter is both the slowest and the
least reliable of the six. Two of six positions differ; the winner does not.

## 4. What this does and does not establish

**Establishes:** four strategies with different ranking quantities can be
compared over one identical, real observation set; the harness runs them
without retuning the baseline; disagreement appears where the data supports it
and is absent where the data does not.

**Does not establish** that `measured` beats `priority` in production. On these
six aliases it cannot: the candidate that wins every ordering is the same one,
and a benchmark over free-tier aliases says nothing about a candidate set where
the fastest deployment is not also the most reliable.

**Nor** that `cost`-optimised routing is meaningless — only that it is
*unresolvable today* because no deployment declares a price. Declaring
`input_cost_per_million_tokens` and `output_cost_per_million_tokens` in
`config/config.yaml` is the single change that would make this strategy produce
a real ranking. That is an owner data decision (prices must be current provider
prices, not guesses), so it is recorded here rather than invented.

## 5. Provenance

| field | value |
|---|---|
| observation command | `scripts/phase14_multi_observation_probe.py --samples 12 --delay 1.5` |
| benchmark command | `scripts/benchmark.py --strategy all --measured … --requests 7` |
| fixture SHA-256 | `ab65d455bcd7fb1372298a6c093ff616e8c0e6ed55fa4c037dd149fb0c83a61e` |
| config version | `config/config.yaml` on `feat/phase11-14-evidence`, from `origin/main` 2072dbf |
| seed | not applicable — measured replay; the synthetic path keeps its own seed |
| machine | macOS, single workstation, Python from the repo venv |
| spend | 72 free-tier calls for the observations; the benchmark itself calls no provider |
| limitations | 12 samples/alias; 7 routed requests/strategy; routing decisions simulated, outcomes and latencies real |
