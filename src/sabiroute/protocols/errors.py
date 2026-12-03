"""Client-facing errors for the edge adapters.

Deliberately separate from ``request_transform/errors.py``. Those exceptions are
*degradation signals*: I9 catches them and falls back to the original request, and
they are "never surfaced as a 4xx" (``canonical.py:10-11``). An edge adapter needs
the opposite — a refusal the client must see. Sharing the hierarchy would invite a
future edit to route one through a fallback that was written for the other.
"""

from __future__ import annotations

from typing import Any


class ProtocolError(Exception):
    """A request the edge adapter refuses, in the client's own error shape.

    ``message`` must never echo request content. Naming the offending *type*
    (``"content block type 'image' is not supported"``) is enough for a client
    author to fix it, and carries nothing a provider could have sent us.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        error_type: str = "invalid_request_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_type = error_type

    def to_body(self) -> dict[str, Any]:
        """The Anthropic error envelope.

        ``{"type": "error", "error": {"type": ..., "message": ...}}``. The OpenAI
        envelope differs and is the projection's job, not this class's — this class
        only carries the facts.
        """
        return {
            "type": "error",
            "error": {"type": self.error_type, "message": self.message},
        }
