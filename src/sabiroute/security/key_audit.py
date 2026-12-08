"""TBR-14 — audit rows for console-originated key writes.

The console changes *who types the request*, not *what the server can do*:
every route here already existed and was already admin-key authenticated.
What the console adds is a second actor, so the record has to say which one
it was. A row carries no secret material — not the plaintext, not the
digest, not a prefix of either.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

ACTOR_CONSOLE = "console"
ACTOR_API = "api"
ACTOR_CLI = "cli"

#: The header the console sets. Honoured only when ``console.writes_enabled``.
CONSOLE_HEADER = "X-Sabiroute-Console"

#: The only value the header may carry. Anything else is rejected, not
#: coerced — a typo must not silently become a different actor.
CONSOLE_HEADER_VALUE = "1"

KNOWN_ACTORS = frozenset({ACTOR_CONSOLE, ACTOR_API, ACTOR_CLI})


@dataclass(frozen=True, slots=True)
class KeyAuditRow:
    """One content-free record of a key write."""

    actor: str
    route: str
    key_id: str | None
    result: str


class UnknownConsoleHeader(ValueError):
    """The console header carried a value that is not the one allowed."""


def resolve_actor(request: Any, *, writes_enabled: bool) -> str:
    """Which actor a key write came from.

    The header is honoured only when the flag is on, so a deployment that
    never enabled console writes cannot be made to record one. A header
    that is present but wrong is an error rather than a silent fallback:
    coercing it would file a console write under the wrong actor.
    """
    raw = request.headers.get(CONSOLE_HEADER)
    if raw is None:
        return ACTOR_API
    if raw != CONSOLE_HEADER_VALUE:
        raise UnknownConsoleHeader(raw)
    if not writes_enabled:
        raise UnknownConsoleHeader(raw)
    return ACTOR_CONSOLE


class KeyAuditLog:
    """Process-local bounded ring; recording never raises into a request."""

    def __init__(self, maxlen: int = 500) -> None:
        self._rows: deque[KeyAuditRow] = deque(maxlen=maxlen)

    def record(
        self,
        *,
        actor: str,
        route: str,
        key_id: str | None,
        result: str,
    ) -> KeyAuditRow | None:
        if actor not in KNOWN_ACTORS:
            return None
        row = KeyAuditRow(actor=actor, route=route, key_id=key_id, result=result)
        try:
            self._rows.append(row)
        except Exception:  # pragma: no cover - defensive tracing boundary
            return None
        return row

    def rows(self) -> tuple[KeyAuditRow, ...]:
        return tuple(self._rows)

    def clear(self) -> None:
        self._rows.clear()


__all__ = [
    "ACTOR_API",
    "ACTOR_CLI",
    "ACTOR_CONSOLE",
    "CONSOLE_HEADER",
    "CONSOLE_HEADER_VALUE",
    "KNOWN_ACTORS",
    "KeyAuditLog",
    "KeyAuditRow",
    "UnknownConsoleHeader",
    "resolve_actor",
]
