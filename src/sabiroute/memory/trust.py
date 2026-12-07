"""ADR-001 §4 and §5 — capability scopes, escaped blocks, canary redaction.

The model-originated gate is not here: that decision belongs to the storage
slice, which will call ``can_add`` with the request's capability set. Putting
the decision in this leaf makes it testable without a database, and makes it
impossible for a caller to "just" store a block without naming where it came
from.

No text is ever included in a log message or an exception in this module.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from ..security.redaction import redact_secrets

#: The external delimiter the prompt renderer will use. Inside a stored block
#: every occurrence is escaped, so a model cannot forge a block boundary by
#: writing the delimiter into its own text.
OPEN = "<memory>"
CLOSE = "</memory>"
_ESCAPE = "\\"


class MemoryScope(StrEnum):
    """Who may benefit from a stored block.

    ``assign`` is the only scope a model can ever write (ADR-001 §4.1).
    """

    USER = "user"
    PROJECT = "project"
    ASSIGN = "assign"


class Capability(StrEnum):
    """The three per-project capabilities, all default-off."""

    CAN_READ = "can_read"
    CAN_ADD = "can_add"
    CAN_SEARCH = "can_search"


#: ADR-001's default: empty. A project opts in by naming capabilities.
CAPABILITIES: frozenset[Capability] = frozenset()


@dataclass(frozen=True)
class MemoryBlock:
    """One memory fact, with provenance always present.

    ``source`` is the proposing identity or ``model`` — never the acceptor.
    A block without a source is not representable, which is what makes the
    accept-gate testable. ``fact_id`` is the durable lifecycle id carried on
    the encoded record (FS-006 phase 35); ``None`` for blocks that predate it.
    """

    text: str
    source: str
    scope: MemoryScope
    created_on: date
    fact_id: str | None = None


def can_add(capabilities: frozenset[Capability], block: MemoryBlock) -> bool:
    """ADR-001 §4.1: models can only write ``assign`` blocks.

    The requester's capability is also required — a capability absent from
    the set means the project never opted in, and absence is a denial.
    """
    if Capability.CAN_ADD not in capabilities:
        return False
    return block.scope is MemoryScope.ASSIGN or block.source != "model"


def can_read(capabilities: frozenset[Capability]) -> bool:
    return Capability.CAN_READ in capabilities


def can_search(capabilities: frozenset[Capability]) -> bool:
    return Capability.CAN_SEARCH in capabilities


def _escape(text: str) -> str:
    """Escape the prefix of every delimiter-like sequence in a block.

    Escaping both ``<`` and the backslash itself makes the mapping injective:
    decoding the encoding always returns the original text, including text
    that contained an escape character to begin with.
    """
    return text.replace(_ESCAPE, _ESCAPE * 2).replace("<", _ESCAPE + "<")


def _unescape(text: str) -> str:
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == _ESCAPE and index + 1 < len(text):
            out.append(text[index + 1])
            index += 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _escape_attr(value: str) -> str:
    """Escape a provenance attribute value.

    Attribute values are server-generated (a fact id, an ISO date), but the
    escaping keeps the mapping injective even for unexpected input: the
    delimiter can never be forged through an attribute either.
    """
    return value.replace(_ESCAPE, _ESCAPE * 2).replace('"', _ESCAPE + '"')


#: The opening tag of one record: bare ``<memory>`` (blocks that predate the
#: provenance attributes) or ``<memory id="..." date="...">``. The attribute
#: run may not contain ``<`` or ``>``, so a forged tag inside the text can
#: never be mistaken for the opening tag.
_OPEN_RE = re.compile(r"<memory(?:\s[^<>]*)?>")


def encode_block(block: MemoryBlock) -> str:
    """Render one record for injection, with its boundary escaped.

    The record carries its provenance (FS-006 phase 35): ``<memory id="..."
    date="YYYY-MM-DD">escaped text</memory>``. The text is the only untrusted
    part and is escaped exactly as before, so a forged boundary inside the
    text stays escaped and the outer pair remains the only bare delimiter.
    """
    fact_id = block.fact_id if block.fact_id is not None else ""
    date_str = block.created_on.isoformat()
    return (
        f'<memory id="{_escape_attr(fact_id)}" date="{_escape_attr(date_str)}">'
        f"{_escape(block.text)}"
        f"{CLOSE}"
    )


def decode_block(encoded: str) -> str | None:
    """Recover the exact stored text from one encoded block.

    ``None`` means the input is not one whole block. A parser that found
    trailing text must not silently return the inside of the first block:
    that would make a forged suffix invisible, which is the attack this
    escaping exists to stop. Inside the record every ``<`` is escaped, so any
    remaining raw ``<`` is a forged boundary and the input is refused.
    """
    opening = _OPEN_RE.match(encoded)
    if opening is None or not encoded.endswith(CLOSE):
        return None
    inner = encoded[opening.end() : -len(CLOSE)]
    if "<" in inner.replace(_ESCAPE + "<", ""):
        return None
    return _unescape(inner)


def redact_canaries(value: object, canaries: tuple[str, ...]) -> str:
    """Check that a value escaping this package carries no canary secret.

    Reuses ``security.redaction.redact_secrets`` so the pattern list does not
    drift from the one the rest of the gateway uses. Called by tests and by
    the future storage slice before any value reaches a log or a response.
    """
    rendered = redact_secrets(value)
    for canary in canaries:
        if canary and canary in rendered:
            rendered = rendered.replace(canary, "[REDACTED]")
    return rendered


__all__ = [
    "CAPABILITIES",
    "CLOSE",
    "OPEN",
    "Capability",
    "MemoryBlock",
    "MemoryScope",
    "can_add",
    "can_read",
    "can_search",
    "decode_block",
    "encode_block",
    "redact_canaries",
]
