"""ADR-001 — memory's trust-boundary primitives.

This package holds the pieces that can be proven without a live memory store:
the three capability scopes, delimiter escaping, and redaction of canary
secrets. It deliberately contains **no storage and no request-path hook**: a
memory table that is never read is the only safe default until the storage
slice has its own accepted design and tests.

Nothing here is enabled by importing it. The gateway does not import this
package yet, so today's `/v1/chat/completions` path is byte-for-byte unchanged.
"""

from .trust import (
    CAPABILITIES,
    Capability,
    MemoryBlock,
    MemoryScope,
    decode_block,
    encode_block,
    redact_canaries,
)

__all__ = [
    "CAPABILITIES",
    "Capability",
    "MemoryBlock",
    "MemoryScope",
    "decode_block",
    "encode_block",
    "redact_canaries",
]
