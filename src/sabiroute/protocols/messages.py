"""Anthropic Messages protocol entry point (``POST /v1/messages``).

The route is registered only when ``SABIROUTE_ANTHROPIC_MESSAGES_ENABLED`` is
truthy. While the flag is off the endpoint does not exist, so the gateway
answers 404 exactly as if the protocol were unsupported -- the default.

Translation onto the gateway's OpenAI-compatible execution path is not wired
yet (M1 scope). An enabled route therefore answers 501 rather than pretending
to serve traffic.
"""

from __future__ import annotations

import os
from typing import Final

from fastapi import APIRouter, HTTPException

FLAG_ENV: Final = "SABIROUTE_ANTHROPIC_MESSAGES_ENABLED"
_TRUTHY: Final = frozenset({"1", "true", "yes", "on"})

router = APIRouter(tags=["protocols"])


def messages_protocol_enabled() -> bool:
    """Return True when the Anthropic Messages protocol is switched on."""
    return os.environ.get(FLAG_ENV, "").strip().lower() in _TRUTHY


@router.post("/v1/messages")
async def create_message() -> None:
    """Anthropic Messages entry point; translation is not implemented yet."""
    raise HTTPException(
        status_code=501,
        detail="anthropic messages protocol translation is not implemented",
    )
