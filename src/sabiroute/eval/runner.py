"""The shadow-evaluation runner (FS-012 §2, §4).

The runner is deliberately dumb about providers: it takes a callable and a
budget, and it stops when the budget is gone. Everything that decides whether a
case passed lives in :mod:`sabiroute.eval.corpus`; everything that decides what
a run may claim lives in :mod:`sabiroute.eval.report`.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from .corpus import Corpus, evaluate_assertion


class BudgetError(ValueError):
    """A run that must not start because its ceiling is missing or unusable."""

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True, slots=True)
class CallResult:
    """One shadow call.

    ``error_class`` set means the route could not be evaluated for this case.
    That is ``unknown`` -- never a failure, and never a pass.
    """

    text: str | None = None
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    error_class: str | None = None


Executor = Callable[[str, str], CallResult]


def _percentile(samples: Sequence[float], fraction: float) -> float | None:
    if not samples:
        return None
    ordered = sorted(samples)
    if len(ordered) == 1:
        return round(ordered[0], 1)
    position = (len(ordered) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return round(ordered[low] * (1 - weight) + ordered[high] * weight, 1)


def _check_budget(max_cost_usd: float, max_requests: int, timeout_s: float) -> None:
    if not isinstance(max_cost_usd, (int, float)) or max_cost_usd <= 0:
        raise BudgetError(
            "cost_ceiling_required",
            "max_cost_usd must be greater than 0; there is no default spend",
        )
    if not isinstance(max_requests, int) or max_requests <= 0:
        raise BudgetError("request_ceiling_required", "max_requests must be > 0")
    if not isinstance(timeout_s, (int, float)) or timeout_s <= 0:
        raise BudgetError("timeout_required", "timeout_s must be > 0")


def run(
    *,
    corpus: Corpus,
    routes: Sequence[str],
    executor: Executor,
    max_cost_usd: float,
    max_requests: int,
    timeout_s: float,
    run_id: str | None = None,
    started_at: datetime | None = None,
) -> dict[str, Any]:
    """Run ``corpus`` against every route, stopping at the first ceiling hit.

    Returns the report body. It carries ``evidence: "synthetic"`` because a
    report that does not say so would be read as production evidence (§5).
    """
    _check_budget(max_cost_usd, max_requests, timeout_s)
    if not routes:
        raise BudgetError("no_routes", "at least one --route is required")

    started = started_at or datetime.now(UTC)
    clock = time.monotonic()
    planned = len(corpus.cases) * len(routes)

    spent = 0.0
    requests = 0
    truncated = False
    truncation_reason: str | None = None
    per_route: list[dict[str, Any]] = []
    case_results: list[dict[str, Any]] = []

    for route in routes:
        passed = failed = unknown = 0
        route_cost = 0.0
        latencies: list[float] = []

        for case in corpus.cases:
            if requests >= max_requests:
                truncated, truncation_reason = True, "max_requests"
                break
            if spent >= max_cost_usd:
                truncated, truncation_reason = True, "max_cost_usd"
                break
            if time.monotonic() - clock >= timeout_s:
                truncated, truncation_reason = True, "timeout_s"
                break

            result = executor(route, case.prompt)
            requests += 1
            spent += result.cost_usd
            route_cost += result.cost_usd
            latencies.append(result.latency_ms)

            if result.error_class is not None:
                unknown += 1
                verdict = "unknown"
                detail = result.error_class
            elif evaluate_assertion(case.assertion, result.text or ""):
                passed += 1
                verdict = "passed"
                detail = None
            else:
                failed += 1
                verdict = "failed"
                detail = None

            case_results.append(
                {
                    "route": route,
                    "case": case.case_id,
                    "verdict": verdict,
                    "error_class": detail,
                    "cost_usd": round(result.cost_usd, 8),
                    "latency_ms": round(result.latency_ms, 1),
                }
            )

        denominator = passed + failed
        per_route.append(
            {
                "route": route,
                "cases": passed + failed + unknown,
                "passed": passed,
                "failed": failed,
                "unknown": unknown,
                # Stated, not implied: unknown is excluded from the denominator
                # and a reader must be able to see what the rate was taken over.
                "denominator": denominator,
                "pass_rate": round(passed / denominator, 4) if denominator else None,
                "cost_usd": round(route_cost, 8),
                "latency_p50_ms": _percentile(latencies, 0.50),
                "latency_p95_ms": _percentile(latencies, 0.95),
            }
        )
        if truncated:
            break

    return {
        "format": 1,
        "run_id": run_id or uuid.uuid4().hex[:16],
        "corpus": corpus.name,
        "corpus_sha256": corpus.sha256,
        "corpus_cases": len(corpus.cases),
        "started_at": started.isoformat(),
        "evidence": "synthetic",
        "truncated": truncated,
        "truncation_reason": truncation_reason,
        "unrun_cases": planned - requests,
        "requests": requests,
        "cost_usd": round(spent, 8),
        "budget": {
            "max_cost_usd": max_cost_usd,
            "max_requests": max_requests,
            "timeout_s": timeout_s,
        },
        "routes": per_route,
        "cases": case_results,
    }
