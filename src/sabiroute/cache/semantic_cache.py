"""P-2 slice 2 (phase 51) — the semantic layer, behind its own flag.

The exact layer (TBR-12) can only be wrong if its key is wrong. The semantic
layer can be wrong *while its key is right*: two different prompts that embed
close together would share an answer. Every rule below exists to make that
impossible rather than unlikely.

* **Its own flag** (D-P2-A). ``enabled: false`` means the gateway never
  constructs this layer, and the exact layer behaves exactly as before.
  Enabling the exact layer never enables this one.
* **Only for requests the exact layer would cache** (D-P2-C). The caller
  passes the same cacheability verdict; a request that bypasses the exact
  layer is never looked up here either.
* **Tenant and project are part of the lookup scope** (D-P2-D). A candidate
  is only ever compared against entries stored for the same tenant and
  project, so a cross-tenant hit is not expressible.
* **A hit is labelled with its score.** The response carries
  ``x-sabiroute-cache: semantic`` and ``x-sabiroute-cache-similarity``, so a
  caller can tell a semantic hit from an exact one without asking.
* **No prompt text in the index.** An entry holds the embedding vector, the
  key digest, the stored body and its provenance — never the prompt.
* **In memory only**, bounded, TTL'd, inspectable and clearable, like the
  exact layer.

The embedding function is injected. This module never calls a provider; the
gateway supplies an embedder only when an operator configures one.
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .cache_metrics import SEMANTIC_LAYER, CacheMetrics

#: The value the response header carries for a semantic hit.
SEMANTIC_HIT = "semantic"
#: The header carrying the similarity score of a semantic hit.
SIMILARITY_HEADER = "x-sabiroute-cache-similarity"

#: Embedder: prompt text -> a dense vector. Injected; never a provider call here.
Embedder = Callable[[str], Sequence[float]]


class SemanticCachePolicy(BaseModel):
    """P-2 slice 2 config. Disabled by default; separate from the exact layer."""

    enabled: bool = False
    max_entries: int = Field(default=128, ge=1, le=10_000)
    ttl_seconds: float = Field(default=300.0, gt=0)
    #: Cosine similarity a candidate must reach to be served. Deliberately
    #: high: a false hit is a wrong answer, not a slow one.
    threshold: float = Field(default=0.97, gt=0.0, le=1.0)
    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True)
class SemanticEntry:
    """One stored response and the vector that finds it. No prompt text."""

    key_digest: str
    vector: tuple[float, ...]
    body: dict[str, Any]
    deployment: str
    stored_at: float
    request_id: str | None = None
    hits: int = 0


@dataclass
class SemanticStats:
    """Counts only, never content."""

    hits: int = 0
    misses: int = 0
    stores: int = 0
    evictions: int = 0
    expirations: int = 0
    embed_failures: int = 0
    below_threshold: int = 0


@dataclass(frozen=True)
class SemanticHit:
    """A served semantic hit: the entry plus the score that justified it."""

    entry: SemanticEntry
    similarity: float


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity, or ``0.0`` when either vector has no magnitude.

    A zero vector is not "similar to everything"; it is evidence of nothing,
    so it scores zero and can never clear a positive threshold.
    """
    if len(a) != len(b) or not a:
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for x, y in zip(a, b, strict=True):
        dot += x * y
        norm_a += x * x
        norm_b += y * y
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def scope_digest(tenant_id: str, project_id: str) -> str:
    """The lookup scope. Two tenants can never share a scope digest."""
    material = f"{tenant_id}\x00{project_id}".encode()
    return hashlib.sha256(material).hexdigest()


class SemanticCache:
    """A bounded, tenant-scoped, TTL'd vector index. Thread-safe."""

    def __init__(self, policy: SemanticCachePolicy) -> None:
        self.policy = policy
        self._lock = threading.Lock()
        # scope digest -> (key digest -> entry), insertion-ordered for LRU.
        self._scopes: dict[str, OrderedDict[str, SemanticEntry]] = {}
        self.stats = SemanticStats()
        self.metrics = CacheMetrics()

    @property
    def enabled(self) -> bool:
        return self.policy.enabled

    def _scope(self, tenant_id: str, project_id: str) -> OrderedDict[str, SemanticEntry]:
        return self._scopes.setdefault(scope_digest(tenant_id, project_id), OrderedDict())

    def _live(self, entries: OrderedDict[str, SemanticEntry], now: float) -> None:
        """Drop expired entries in place, counting each."""
        expired = [
            key for key, entry in entries.items() if now - entry.stored_at > self.policy.ttl_seconds
        ]
        for key in expired:
            del entries[key]
            self.stats.expirations += 1

    def lookup(
        self,
        *,
        tenant_id: str,
        project_id: str,
        vector: Sequence[float],
    ) -> SemanticHit | None:
        """The best entry at or above the threshold, or ``None``.

        Only entries in this tenant's and project's scope are considered, so
        a cross-tenant hit cannot be produced by this method.
        """
        if not self.enabled:
            return None
        now = time.monotonic()
        with self._lock:
            entries = self._scope(tenant_id, project_id)
            self._live(entries, now)
            best: SemanticEntry | None = None
            best_score = 0.0
            for entry in entries.values():
                score = cosine_similarity(vector, entry.vector)
                if best is None or score > best_score:
                    best, best_score = entry, score
            if best is None or best_score < self.policy.threshold:
                # A candidate existed but none cleared the bar: that is a
                # near miss worth counting, distinct from an empty scope.
                if best is not None:
                    self.stats.below_threshold += 1
                self.stats.misses += 1
                return None
            served = SemanticEntry(
                key_digest=best.key_digest,
                vector=best.vector,
                body=best.body,
                deployment=best.deployment,
                stored_at=best.stored_at,
                request_id=best.request_id,
                hits=best.hits + 1,
            )
            entries[best.key_digest] = served
            entries.move_to_end(best.key_digest)
            self.stats.hits += 1
            return SemanticHit(entry=served, similarity=round(best_score, 6))

    def put(
        self,
        *,
        tenant_id: str,
        project_id: str,
        key_digest: str,
        vector: Sequence[float],
        body: dict[str, Any],
        deployment: str,
        request_id: str | None = None,
    ) -> None:
        """Store a response under this tenant's scope, evicting the oldest."""
        if not self.enabled:
            return
        with self._lock:
            entries = self._scope(tenant_id, project_id)
            entries[key_digest] = SemanticEntry(
                key_digest=key_digest,
                vector=tuple(float(x) for x in vector),
                body=body,
                deployment=deployment,
                stored_at=time.monotonic(),
                request_id=request_id,
            )
            entries.move_to_end(key_digest)
            self.stats.stores += 1
            while len(entries) > self.policy.max_entries:
                entries.popitem(last=False)
                self.stats.evictions += 1

    def record_embed_failure(self) -> None:
        with self._lock:
            self.stats.embed_failures += 1

    def list_entries(self) -> list[dict[str, Any]]:
        """Key digest, deployment, hits and age per entry. No bodies, no vectors."""
        now = time.monotonic()
        with self._lock:
            rows = [
                {
                    "key": entry.key_digest[:12],
                    "deployment": entry.deployment,
                    "hits": entry.hits,
                    "request_id": entry.request_id,
                    "age_seconds": round(now - entry.stored_at, 3),
                }
                for entries in self._scopes.values()
                for entry in entries.values()
            ]
        return sorted(rows, key=lambda row: row["key"])

    def clear(self) -> int:
        """Drop every entry in every scope; return how many were removed."""
        with self._lock:
            removed = sum(len(entries) for entries in self._scopes.values())
            self._scopes.clear()
            return removed

    def status(self) -> dict[str, Any]:
        """Counts and ages only. Never a body and never a vector."""
        with self._lock:
            now = time.monotonic()
            ages = [
                now - entry.stored_at
                for entries in self._scopes.values()
                for entry in entries.values()
            ]
            return {
                "enabled": self.enabled,
                "entries": len(ages),
                "scopes": len(self._scopes),
                "max_entries": self.policy.max_entries,
                "ttl_seconds": self.policy.ttl_seconds,
                "threshold": self.policy.threshold,
                "hits": self.stats.hits,
                "misses": self.stats.misses,
                "stores": self.stats.stores,
                "evictions": self.stats.evictions,
                "expirations": self.stats.expirations,
                "embed_failures": self.stats.embed_failures,
                "below_threshold": self.stats.below_threshold,
                "oldest_entry_age_seconds": round(max(ages), 3) if ages else None,
                "metrics": self.metrics.snapshot()[SEMANTIC_LAYER],
            }


def embed_for_lookup(
    cache: SemanticCache,
    embedder: Embedder | None,
    text: str,
) -> tuple[float, ...] | None:
    """Embed ``text``, or ``None`` when there is no embedder or it fails.

    A failure is counted and swallowed: a broken embedder must never fail the
    traffic it observes, and must never be read as "no similar entry".
    """
    if embedder is None:
        return None
    try:
        vector = tuple(float(x) for x in embedder(text))
    except Exception:  # noqa: BLE001 - an embedder fault is not a request fault
        cache.record_embed_failure()
        return None
    if not vector:
        cache.record_embed_failure()
        return None
    return vector


__all__ = [
    "SEMANTIC_HIT",
    "SIMILARITY_HEADER",
    "Embedder",
    "SemanticCache",
    "SemanticCachePolicy",
    "SemanticEntry",
    "SemanticHit",
    "SemanticStats",
    "cosine_similarity",
    "embed_for_lookup",
    "scope_digest",
]
