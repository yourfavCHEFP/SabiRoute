"""TBR-16 — content-addressed, tenant-scoped, off-by-default media cache.

Text caching (TBR-12) has a failure mode that is merely wrong. Media caching
has one that is *silently* wrong: a cached image served after the upstream
model or a rights state changed is a wrong asset that looks like a right one.
Every rule below exists to make that impossible rather than unlikely.

* **Off by default** (D-16-A). ``enabled: false`` means the gateway never
  constructs a cache and the request path is byte-identical to before.
* **Inline base64 only** (D-16-B). Bytes we produced and already hold. A
  hosted ``http(s)`` URL is never fetched and never cached.
* **Content-addressed and tenant-scoped** (D-16-C). The key is
  ``sha256(media bytes)``; the tenant and project are part of the lookup
  scope, never part of the stored value. Two tenants producing identical
  bytes get two entries, and no cross-tenant read is expressible.
* **In memory only** (D-16-D). LRU over entries with a hard byte cap; no
  persistence across restarts.
* **Counts only on the admin surface** (D-16-E). No stored byte and no
  per-entry digest is ever returned by a route.

A hit is re-verified: the bytes returned must hash to the key that was asked
for. A tampered or corrupted entry is a miss, never a served asset.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

#: The only observable difference between a hit, a miss and a bypass.
MEDIA_CACHE_HEADER = "x-sabiroute-media-cache"

#: Bypass reasons, recorded as counts so an operator can see why the cache is
#: not helping. Each is a stable string; the admin route reports them verbatim.
BYPASS_DISABLED = "disabled"
BYPASS_NO_MEDIA = "no_media"
BYPASS_TOO_LARGE = "too_large"
BYPASS_REMOTE_URL = "remote_url"
BYPASS_NOT_OK = "not_ok"


class MediaCachePolicy(BaseModel):
    """TBR-16 config. Disabled by default; enabling it is an explicit change."""

    enabled: bool = False
    max_entries: int = Field(default=64, ge=1, le=10_000)
    max_bytes_total: int = Field(default=256 * 1024 * 1024, ge=1)
    max_bytes_per_entry: int = Field(default=16 * 1024 * 1024, ge=1)
    ttl_seconds: float = Field(default=3600.0, gt=0)
    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True)
class MediaEntry:
    """One stored asset. The bytes are the provider's, unmodified."""

    data: bytes
    stored_at: float


@dataclass
class MediaCacheStats:
    """Counters for the admin surface. Counts only, never content."""

    hits: int = 0
    misses: int = 0
    stores: int = 0
    evictions: int = 0
    expirations: int = 0
    bytes_stored: int = 0
    bypasses: dict[str, int] = field(default_factory=dict)

    def bypass(self, reason: str) -> None:
        self.bypasses[reason] = self.bypasses.get(reason, 0) + 1


def media_digest(data: bytes) -> str:
    """The content address. Two identical assets share one digest."""
    return hashlib.sha256(data).hexdigest()


def _scope_key(tenant_id: str, project_id: str, digest: str) -> str:
    """Tenant and project are first so a key cannot be built without them.

    The stored value is the bytes alone; the scope lives only in this key, so
    a cross-tenant read is not expressible rather than merely discouraged.
    """
    return f"{tenant_id}\x00{project_id}\x00{digest}"


#: An inline data URI. Only ``;base64,`` payloads are media we hold; a plain
#: ``data:`` URI with a non-base64 payload is not something this slice stores.
_DATA_URI = re.compile(r"^data:(?P<mime>[\w.+-]+/[\w.+-]+);base64,(?P<payload>[A-Za-z0-9+/=\s]+)$")


def iter_inline_media(body: Any) -> list[bytes]:
    """Decoded bytes for every inline base64 data URI in a response body.

    D-16-B: only bytes already present in a response we produced. A hosted
    ``http(s)`` URL is never fetched, so it never appears here. A payload
    that does not decode is skipped rather than raising: a malformed asset
    must not fail a response that already succeeded.
    """
    found: list[bytes] = []
    stack: list[Any] = [body]
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            match = _DATA_URI.match(node.strip())
            if match is None:
                continue
            try:
                found.append(base64.b64decode(match.group("payload"), validate=True))
            except (binascii.Error, ValueError):
                continue
        elif isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return found


class MediaCache:
    """A bounded LRU with TTL and a hard byte cap. Thread-safe."""

    def __init__(self, policy: MediaCachePolicy) -> None:
        self.policy = policy
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, MediaEntry] = OrderedDict()
        self._bytes = 0
        self.stats = MediaCacheStats()

    @property
    def enabled(self) -> bool:
        return self.policy.enabled

    def get(self, *, tenant_id: str, project_id: str, digest: str) -> bytes | None:
        """Return live bytes for this scope, or ``None``.

        The digest is re-checked on read (D-16-C): an entry whose bytes no
        longer hash to the requested key is dropped and reported as a miss,
        never served.
        """
        if not self.enabled:
            return None
        key = _scope_key(tenant_id, project_id, digest)
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                self.stats.misses += 1
                return None
            if now - entry.stored_at > self.policy.ttl_seconds:
                self._drop(key)
                self.stats.expirations += 1
                self.stats.misses += 1
                return None
            if media_digest(entry.data) != digest:
                # Tampered or corrupted: never serve it, and do not keep it.
                self._drop(key)
                self.stats.misses += 1
                return None
            self._entries.move_to_end(key)
            self.stats.hits += 1
            return entry.data

    def put(self, *, tenant_id: str, project_id: str, data: bytes) -> str | None:
        """Store an asset, evicting oldest entries until both caps hold.

        Returns the digest, or ``None`` when the asset is too large to store
        under ``max_bytes_per_entry``.
        """
        if not self.enabled:
            return None
        if len(data) > self.policy.max_bytes_per_entry:
            self.record_bypass(BYPASS_TOO_LARGE)
            return None
        digest = media_digest(data)
        key = _scope_key(tenant_id, project_id, digest)
        with self._lock:
            existing = self._entries.get(key)
            if existing is not None:
                self._bytes -= len(existing.data)
            self._entries[key] = MediaEntry(data=data, stored_at=time.monotonic())
            self._entries.move_to_end(key)
            self._bytes += len(data)
            self.stats.stores += 1
            self.stats.bytes_stored += len(data)
            while self._entries and (
                len(self._entries) > self.policy.max_entries
                or self._bytes > self.policy.max_bytes_total
            ):
                self._evict_oldest()
        return digest

    def _drop(self, key: str) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None:
            self._bytes -= len(entry.data)

    def _evict_oldest(self) -> None:
        key, entry = self._entries.popitem(last=False)
        self._bytes -= len(entry.data)
        self.stats.evictions += 1

    def record_bypass(self, reason: str) -> None:
        with self._lock:
            self.stats.bypass(reason)

    def status(self) -> dict[str, Any]:
        """Counts and ages only. Never a byte, never a per-entry digest."""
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
                "bytes": self._bytes,
                "max_entries": self.policy.max_entries,
                "max_bytes_total": self.policy.max_bytes_total,
                "max_bytes_per_entry": self.policy.max_bytes_per_entry,
                "ttl_seconds": self.policy.ttl_seconds,
                "hits": self.stats.hits,
                "misses": self.stats.misses,
                "stores": self.stats.stores,
                "evictions": self.stats.evictions,
                "expirations": self.stats.expirations,
                "bypasses": dict(sorted(self.stats.bypasses.items())),
                "oldest_entry_age_seconds": (
                    round(oldest, 3) if oldest is not None else None
                ),
            }


__all__ = [
    "BYPASS_DISABLED",
    "BYPASS_NO_MEDIA",
    "BYPASS_NOT_OK",
    "BYPASS_REMOTE_URL",
    "BYPASS_TOO_LARGE",
    "MEDIA_CACHE_HEADER",
    "MediaCache",
    "MediaCachePolicy",
    "MediaCacheStats",
    "MediaEntry",
    "iter_inline_media",
    "media_digest",
]
