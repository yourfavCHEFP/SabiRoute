"""Drill-only injectable client.

Implements the same seam as production's LiteLLM client so scenarios run
through the real request path. Nothing here is reachable from the HTTP server:
the drill runner constructs it directly, and no env flag turns the gateway into
a drill target.

Every failure mode raises what production's client raises for that class, so a
drill measures the shipped classification rather than a parallel one.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from sabiroute.providers.litellm_client import LiteLLMClientError


@dataclass
class DrillMode:
    """One scripted outcome.

    kind:
      ok             a normal completion
      status         raise LiteLLMClientError with `status`
      timeout        raise a timeout error (status None, no HTTP code)
      disconnect     raise a transport error with no HTTP status
      invalid_json   raise the error production raises when the body is not JSON
      malformed      return valid JSON the caller cannot use as a completion
      stream_cut     begin a stream and end it mid-frame
      slow_then_ok   wait `delay_s`, then succeed
    """

    kind: str = "ok"
    status: int | None = None
    delay_s: float = 0.0


@dataclass
class DrillClient:
    """Scripted per-deployment outcomes, consumed in order."""

    script: dict[str, list[DrillMode]] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    def _next(self, deployment: str) -> DrillMode:
        queue = self.script.get(deployment) or []
        if not queue:
            return DrillMode()
        if len(queue) == 1:
            return queue[0]
        return queue.pop(0)

    async def chat_completion(self, decision: Any, messages: Any, **extra: Any) -> dict[str, Any]:
        self.calls.append(decision.deployment)
        mode = self._next(decision.deployment)

        if mode.delay_s:
            await asyncio.sleep(mode.delay_s)

        if mode.kind == "status":
            raise LiteLLMClientError(
                f"drill status {mode.status}",
                status_code=mode.status,
            )
        if mode.kind == "timeout":
            # Same translation production's client performs on httpx.TimeoutException.
            raise LiteLLMClientError(
                "LiteLLM gateway request timed out.", timed_out=True
            )
        if mode.kind == "disconnect":
            raise LiteLLMClientError("drill connection reset before headers")
        if mode.kind == "invalid_json":
            # Production parses JSON inside the client, so a body that is not
            # JSON surfaces exactly here, as LiteLLMClientError.
            raise LiteLLMClientError(
                "drill body was not JSON: Expecting value at line 1"
            )
        if mode.kind == "malformed":
            # Valid JSON, unusable content: an empty choices list. Kept separate
            # from invalid_json because it is a different observation.
            return {"id": "drill", "choices": []}

        return {
            "id": "chatcmpl-drill",
            "model": decision.deployment,
            "choices": [{"message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        }

    async def start_chat_completion_stream(
        self, decision: Any, messages: Any, **extra: Any
    ):
        self.calls.append(decision.deployment)
        mode = self._next(decision.deployment)

        if mode.kind == "status":
            raise LiteLLMClientError(
                f"drill status {mode.status}",
                status_code=mode.status,
            )
        if mode.kind == "timeout":
            # Same translation production's client performs on httpx.TimeoutException.
            raise LiteLLMClientError(
                "LiteLLM gateway request timed out.", timed_out=True
            )
        if mode.kind == "disconnect":
            raise LiteLLMClientError("drill connection reset before headers")

        class _Session:
            """Same shape as LiteLLMStream: an object exposing events()."""

            async def events(self):
                if mode.kind == "stream_cut":
                    # One frame, then the transport dies mid-frame. The client
                    # must see a terminated stream, never a clean finish.
                    yield b'data: {"choices":[{"delta":{"content":"par"}}]}\n\n'
                    raise LiteLLMClientError("drill stream interrupted mid-frame")
                yield b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n'
                yield (
                    b'data: {"choices":[],"usage":{"prompt_tokens":3,'
                    b'"completion_tokens":2,"total_tokens":5}}\n\n'
                )
                yield b"data: [DONE]\n\n"

        return _Session()
