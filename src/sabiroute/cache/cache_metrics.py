"""P-2 slice 3 (phase 51) — what each cache layer saved.

Metrics only, never content. A hit is charged the *stored* body's tokens at
the stored deployment's recorded prices: those tokens are what the gateway
would have bought for the equivalent miss. When the stored body carries no
usage, or the deployment has no recorded prices, the hit still counts as a
hit, but the token and cost savings stay at zero and the hit is counted in
``unpriced_hits`` rather than invented.

All money is integer micro-USD, rounded half-up from the exact Decimal.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

EXACT_LAYER = "exact"
SEMANTIC_LAYER = "semantic"


def _token_count(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def usage_tokens(body: Any) -> tuple[int, int] | None:
    """(prompt, completion) tokens from a stored body, or None without usage."""
    if not isinstance(body, dict):
        return None
    usage = body.get("usage")
    if not isinstance(usage, dict) and isinstance(body.get("error"), dict):
        usage = body["error"].get("usage")
    if not isinstance(usage, dict):
        return None
    prompt = _token_count(usage.get("prompt_tokens"))
    completion = _token_count(usage.get("completion_tokens"))
    if prompt is None and completion is None:
        return None
    return prompt or 0, completion or 0


def _price(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        price = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not price.is_finite() or price < 0:
        return None
    return price


def cost_micro_usd(
    prompt_tokens: int,
    completion_tokens: int,
    input_price: Any,
    output_price: Any,
) -> int | None:
    """Exact cost of one hit in micro-USD, or None when unpriced."""
    in_price = _price(input_price)
    out_price = _price(output_price)
    if in_price is None or out_price is None:
        return None
    total = (Decimal(prompt_tokens) * in_price + Decimal(completion_tokens) * out_price) / Decimal(
        1_000_000
    )
    return int((total * Decimal(1_000_000)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass
class LayerMetrics:
    """Counters for one layer. Counts and money only, never content."""

    lookups: int = 0
    hits: int = 0
    bypasses: int = 0
    saved_prompt_tokens: int = 0
    saved_completion_tokens: int = 0
    saved_cost_micro_usd: int = 0
    unpriced_hits: int = 0

    @property
    def hit_rate(self) -> float:
        denominator = self.lookups + self.hits
        return self.hits / denominator if denominator else 0.0

    @property
    def saved_tokens(self) -> int:
        return self.saved_prompt_tokens + self.saved_completion_tokens

    def as_dict(self) -> dict[str, Any]:
        return {
            "lookups": self.lookups,
            "hits": self.hits,
            "bypasses": self.bypasses,
            "hit_rate": round(self.hit_rate, 6),
            "saved_prompt_tokens": self.saved_prompt_tokens,
            "saved_completion_tokens": self.saved_completion_tokens,
            "saved_tokens": self.saved_tokens,
            "saved_cost_micro_usd": self.saved_cost_micro_usd,
            "unpriced_hits": self.unpriced_hits,
        }


class CacheMetrics:
    """Thread-safe per-layer savings ledger for the P-2 caches."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._layers: dict[str, LayerMetrics] = {
            EXACT_LAYER: LayerMetrics(),
            SEMANTIC_LAYER: LayerMetrics(),
        }

    def record_lookup(self, layer: str) -> None:
        with self._lock:
            self._layer(layer).lookups += 1

    def record_bypass(self, layer: str) -> None:
        with self._lock:
            self._layer(layer).bypasses += 1

    def record_hit(
        self,
        layer: str,
        *,
        body: Any,
        input_price: Any,
        output_price: Any,
    ) -> None:
        """Credit one served hit with the savings its stored body implies."""
        tokens = usage_tokens(body)
        saved = (
            cost_micro_usd(tokens[0], tokens[1], input_price, output_price)
            if tokens is not None
            else None
        )
        with self._lock:
            metrics = self._layer(layer)
            metrics.hits += 1
            if tokens is None or saved is None:
                metrics.unpriced_hits += 1
                return
            metrics.saved_prompt_tokens += tokens[0]
            metrics.saved_completion_tokens += tokens[1]
            metrics.saved_cost_micro_usd += saved

    def snapshot(self) -> dict[str, Any]:
        """Per-layer metrics plus a combined view. Both layers, separately."""
        with self._lock:
            layers = {name: metrics.as_dict() for name, metrics in self._layers.items()}
        combined = LayerMetrics()
        for name in (EXACT_LAYER, SEMANTIC_LAYER):
            combined.hits += layers[name]["hits"]
            combined.lookups += layers[name]["lookups"]
            combined.bypasses += layers[name]["bypasses"]
            combined.saved_prompt_tokens += layers[name]["saved_prompt_tokens"]
            combined.saved_completion_tokens += layers[name]["saved_completion_tokens"]
            combined.saved_cost_micro_usd += layers[name]["saved_cost_micro_usd"]
            combined.unpriced_hits += layers[name]["unpriced_hits"]
        return {
            "exact": layers[EXACT_LAYER],
            "semantic": layers[SEMANTIC_LAYER],
            "combined": combined.as_dict(),
        }

    def _layer(self, layer: str) -> LayerMetrics:
        try:
            return self._layers[layer]
        except KeyError:
            raise ValueError(f"unknown cache layer: {layer!r}") from None


__all__ = [
    "EXACT_LAYER",
    "SEMANTIC_LAYER",
    "CacheMetrics",
    "LayerMetrics",
    "cost_micro_usd",
    "usage_tokens",
]
