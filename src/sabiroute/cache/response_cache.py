"""TBR-12 — bounded, tenant-keyed, off-by-default response cache.

The cache is a correctness feature, not a speed feature: a cached completion
served to the wrong tenant, or served after the upstream model changed, is a
wrong answer that looks like a right one. Every rule below exists to make that
impossible rather than unlikely.

* **Off by default** (D-12-A). ``enabled: false`` means the gateway never
  constructs a cache and the request path is byte-identical to before.
* **Tenant and project are in the key** (D-12-B). Two tenants sending the same
  body can never share an entry.
* **Only cacheable requests are cached** (D-12-C): non-streaming, tool-free,
  ``temperature == 0`` (or unset), and a deployment whose price is known.
  Anything else bypasses and records why.
* **Failures are never stored.** Only a 200 with a JSON body is cached.
* **In memory only** (D-12-D). No persistence across restarts.
* **Counts only on the admin surface** (D-12-E). No cached body is ever
  returned by a route.

The cache stores the response body and the deployment that produced it. It
never stores the request body, a key, or a header.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .cache_metrics import EXACT_LAYER, CacheMetrics

#: The only observable difference between a hit, a miss and a bypass.
CACHE_HEADER = "x-sabiroute-cache"

#: Bypass reasons, recorded as counts so an operator can see why the cache is
#: not helping. Each is a stable string; the admin route reports them verbatim.
BYPASS_DISABLED = "disabled"
BYPASS_STREAMING = "streaming"
BYPASS_TOOLS = "tools"
BYPASS_TEMPERATURE = "temperature"
BYPASS_UNPRICED = "unpriced"
BYPASS_UNKNOWN_MODEL = "unknown_model"


class ResponseCachePolicy(BaseModel):
    """TBR-12 config. Disabled by default; enabling it is an explicit change."""

    enabled: bool = False
    max_entries: int = Field(default=256, ge=1, le=10_000)
    ttl_seconds: float = Field(default=300.0, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True)
class CacheEntry:
    """One stored response. The body is the provider's JSON, unmodified."""

    body: dict[str, Any]
    deployment: str
    stored_at: float
    request_id: str | None = None
    hits: int = 0


@dataclass
class CacheStats:
    """Counters for the admin surface. Counts only, never content."""

    hits: int = 0
    misses: int = 0
    stores: int = 0
    evictions: int = 0
    expirations: int = 0
    bypasses: dict[str, int] = field(default_factory=dict)

    def bypass(self, reason: str) -> None:
        self.bypasses[reason] = self.bypasses.get(reason, 0) + 1


def cache_key(
    *,
    tenant_id: str,
    project_id: str,
    deployment: str,
    model: str,
    body: dict[str, Any],
) -> str:
    """A stable hash of everything that makes two requests interchangeable.

    Tenant and project are first in the tuple so a key can never be built
    without them (D-12-B). The body is serialised with sorted keys so two
    equivalent JSON objects hash the same.
    """
    material = json.dumps(
        {
            "tenant": tenant_id,
            "project": project_id,
            "deployment": deployment,
            "model": model,
            "body": body,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def cacheability(
    *,
    stream: bool,
    has_tools: bool,
    temperature: Any,
    priced: bool,
    known_model: bool,
) -> str | None:
    """Return the bypass reason, or ``None`` when the request is cacheable.

    D-12-C: only non-streaming, tool-free, ``temperature == 0`` requests to a
    known, priced deployment are cacheable. ``temperature`` unset is treated as
    zero because that is the provider default for the models this gateway
    serves; an explicit non-zero value is never cached.
    """
    if not known_model:
        return BYPASS_UNKNOWN_MODEL
    if stream:
        return BYPASS_STREAMING
    if has_tools:
        return BYPASS_TOOLS
    if temperature is not None and temperature != 0:
        return BYPASS_TEMPERATURE
    if not priced:
        return BYPASS_UNPRICED
    return None


class ResponseCache:
    """A bounded LRU with TTL. Thread-safe; every method is O(1) amortised."""

    def __init__(self, policy: ResponseCachePolicy) -> None:
        self.policy = policy
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, CacheEntry] = OrderedDict()
        self.stats = CacheStats()
        self.metrics = CacheMetrics()

    @property
    def enabled(self) -> bool:
        return self.policy.enabled

    def get(self, key: str) -> CacheEntry | None:
        """Return a live entry, or ``None``. Expired entries are dropped."""
        if not self.enabled:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self.stats.misses += 1
                return None
            if now - entry.stored_at > self.policy.ttl_seconds:
                del self._entries[key]
                self.stats.expirations += 1
                self.stats.misses += 1
                return None
            self._entries.move_to_end(key)
            self.stats.hits += 1
            served = CacheEntry(
                body=entry.body,
                deployment=entry.deployment,
                stored_at=entry.stored_at,
                request_id=entry.request_id,
                hits=entry.hits + 1,
            )
            self._entries[key] = served
            return served

    def put(
        self,
        key: str,
        body: dict[str, Any],
        deployment: str,
        request_id: str | None = None,
    ) -> None:
        """Store a successful response, evicting the oldest entry if full."""
        if not self.enabled:
            return
        with self._lock:
            self._entries[key] = CacheEntry(
                body=body,
                deployment=deployment,
                stored_at=time.monotonic(),
                request_id=request_id,
            )
            self._entries.move_to_end(key)
            self.stats.stores += 1
            while len(self._entries) > self.policy.max_entries:
                self._entries.popitem(last=False)
                self.stats.evictions += 1

    def list_entries(self) -> list[dict[str, Any]]:
        """P-2: key digest, deployment, hits and age per entry. No bodies."""
        now = time.monotonic()
        with self._lock:
            rows = [
                dict(
                    key=key[:12],
                    deployment=e.deployment,
                    hits=e.hits,
                    request_id=e.request_id,
                    age_seconds=round(now - e.stored_at, 3),
                )
                for key, e in self._entries.items()
            ]
        return sorted(rows, key=lambda r: r["key"])

    def clear(self) -> int:
        """P-2: drop every entry; return how many were removed."""
        with self._lock:
            n = len(self._entries)
            self._entries.clear()
        return n

    def record_bypass(self, reason: str) -> None:
        with self._lock:
            self.stats.bypass(reason)

    def status(self) -> dict[str, Any]:
        """Counts and ages only. Never a cached body (D-12-E)."""
        with self._lock:
            now = time.monotonic()
            oldest = (
                max(now - entry.stored_at for entry in self._entries.values())
                if self._entries
                else None
            )
            return {
                "enabled": self.enabled,
                "entries": len(self._entries),
                "max_entries": self.policy.max_entries,
                "ttl_seconds": self.policy.ttl_seconds,
                "hits": self.stats.hits,
                "misses": self.stats.misses,
                "stores": self.stats.stores,
                "evictions": self.stats.evictions,
                "expirations": self.stats.expirations,
                "bypasses": dict(sorted(self.stats.bypasses.items())),
                "oldest_entry_age_seconds": (round(oldest, 3) if oldest is not None else None),
                "metrics": self.metrics.snapshot()[EXACT_LAYER],
            }


__all__ = [
    "BYPASS_DISABLED",
    "BYPASS_STREAMING",
    "BYPASS_TEMPERATURE",
    "BYPASS_TOOLS",
    "BYPASS_UNKNOWN_MODEL",
    "BYPASS_UNPRICED",
    "CACHE_HEADER",
    "CacheEntry",
    "CacheStats",
    "ResponseCache",
    "ResponseCachePolicy",
    "cache_key",
    "cacheability",
]
