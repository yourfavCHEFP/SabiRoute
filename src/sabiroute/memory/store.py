"""TBR-10 — in-memory, tenant-keyed memory block store.

Storage only lives here; every write, read and search passes through the
ADR-001 trust primitives (``can_add`` / ``can_read`` / ``can_search``), so a
caller cannot store or fetch a block without naming the project's capability
set. The store holds no text outside its own structures, emits no log line
containing block content, and never persists: D-10-C keeps this slice
in-memory, and persistence needs a fresh acceptance.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from datetime import date

from .trust import (
    Capability,
    MemoryBlock,
    MemoryScope,
    can_add,
    can_read,
    can_search,
    decode_block,
    encode_block,
)

#: Hard ceiling so a misconfigured project cannot grow memory without bound
#: (same bounded-by-construction posture as the other Tier B slices).
MAX_BLOCKS_PER_TENANT = 256


class MemoryStoreError(RuntimeError):
    """A store misuse (duplicate block, overflow); never carries block text."""


def new_block(text: str, source: str, scope: MemoryScope, on: date) -> MemoryBlock:
    """Convenience constructor used by callers and tests."""
    return MemoryBlock(text=text, source=source, scope=scope, created_on=on)


class MemoryStore:
    """Tenant-keyed in-memory block store gated by ADR-001 capabilities."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._blocks: dict[str, list[MemoryBlock]] = defaultdict(list)
        self._encoded: set[str] = set()
        # Per-tenant capabilities adopted on first add; the admin surfaces and
        # request paths consult these instead of bypassing the trust gate.
        self._capabilities: dict[str, frozenset[Capability]] = {}

    def add(
        self,
        tenant_id: str,
        block: MemoryBlock,
        capabilities: frozenset[Capability],
    ) -> bool:
        """Store ``block`` iff ``can_add`` allows it. Returns whether stored.

        Denial is silent-by-design (a denial is not an error the caller must
        handle) and never logs the text: the only observable is ``False``.
        """
        if not can_add(capabilities, block):
            return False
        encoded = encode_block(block)
        with self._lock:
            self._capabilities.setdefault(tenant_id, capabilities)
            rows = self._blocks[tenant_id]
            if encoded in self._encoded:
                raise MemoryStoreError("block already stored for this tenant")
            if len(rows) >= MAX_BLOCKS_PER_TENANT:
                raise MemoryStoreError("memory store is full for this tenant")
            rows.append(block)
            self._encoded.add(encoded)
            return True

    def readable(
        self, tenant_id: str, capabilities: frozenset[Capability]
    ) -> list[MemoryBlock]:
        """Blocks this project may read, or ``[]`` without ``can_read``."""
        if not can_read(capabilities):
            return []
        with self._lock:
            return list(self._blocks.get(tenant_id, ()))

    def search(
        self,
        tenant_id: str,
        query: str,
        capabilities: frozenset[Capability],
    ) -> list[MemoryBlock]:
        """Substring search, gated by ``can_search``; no embedding search."""
        if not can_search(capabilities):
            return []
        needle = query.lower()
        with self._lock:
            rows = list(self._blocks.get(tenant_id, ()))
        return [row for row in rows if needle in row.text.lower()]

    def capabilities_for(self, tenant_id: str) -> frozenset[Capability]:
        """The capabilities this tenant adopted at its first stored block.

        Empty when nothing has ever been stored. Used by the admin surfaces
        and request paths so they never bypass the trust gate.
        """
        with self._lock:
            return self._capabilities.get(tenant_id, frozenset())

    def counts(self, tenant_id: str) -> dict[str, int]:
        """Per-scope counts only. D-10-D: no text ever leaves via counts."""
        with self._lock:
            rows = list(self._blocks.get(tenant_id, ()))
        counts = {scope.value: 0 for scope in MemoryScope}
        for row in rows:
            counts[row.scope.value] += 1
        return counts

    def total_blocks(self) -> int:
        with self._lock:
            return sum(len(rows) for rows in self._blocks.values())

    def decode_first(self, tenant_id: str) -> str | None:
        """Round-trip helper: the first stored block's text, decoded."""
        with self._lock:
            rows = list(self._blocks.get(tenant_id, ()))
        if not rows:
            return None
        return decode_block(encode_block(rows[0]))


__all__ = [
    "MAX_BLOCKS_PER_TENANT",
    "MemoryStore",
    "MemoryStoreError",
    "new_block",
]
