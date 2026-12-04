"""Re-frame chat-completions SSE as Anthropic Messages stream events.

The gateway already streams: ``POST /v1/chat/completions`` with ``stream: true``
hands back an SSE byte stream of OpenAI-style chunks. ``POST /v1/messages``
cannot return those chunks to an Anthropic client, so this module sits between
the two and re-frames each provider chunk as the Anthropic event sequence:

    message_start
    (content_block_start -> content_block_delta* -> content_block_stop)+
    message_delta
    message_stop

Only framing changes. Routing, health, settlement and telemetry were decided
before the generator was handed the iterator, and nothing here inspects or
reorders content beyond what the Messages shape requires (FS-001 goal 4).

Two provider conditions are reported the way Anthropic reports them rather than
being repaired:

* a provider ``error`` payload mid-stream becomes an Anthropic ``error`` event
  and the stream ends *without* ``message_stop`` -- the client must see a
  truncated stream, not a successful one;
* a tool call whose arguments never resolve stays whatever the provider sent;
  the deltas are passed through verbatim, so the client assembles exactly the
  JSON the provider produced.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterable, AsyncIterator, Mapping
from typing import Any, Final
from uuid import uuid4

from .projection import STOP_REASONS

#: Anthropic event names, in the order this module emits them.
_DATA_PREFIX: Final = "data:"


def sse_frame(event: str, payload: Mapping[str, Any]) -> str:
    """One SSE frame. Compact separators keep the wire form stable for clients.

    Shared with the Responses adapter: both framings wrap the same chunks, so
    there is one encoder and one decoder for the gateway's SSE dialect.
    """
    body = json.dumps(dict(payload), separators=(",", ":"))
    return f"event: {event}\ndata: {body}\n\n"


def parse_chunk(frame: object) -> Mapping[str, Any] | None:
    """The JSON payload of one provider SSE frame, or None when it carries none.

    The iterator yields whole ``data: ...\\n\\n`` frames, but a provider (or a
    proxy in front of it) may also emit comments, blank keep-alives or
    ``[DONE]``; those are not content and are skipped rather than guessed at.
    """
    if isinstance(frame, bytes):
        try:
            text = frame.decode("utf-8")
        except UnicodeDecodeError:
            return None
    elif isinstance(frame, str):
        text = frame
    else:
        return None

    payload: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(_DATA_PREFIX):
            payload = stripped[len(_DATA_PREFIX) :].strip()
    if payload is None:
        # A bare JSON chunk (no SSE framing) is still a chunk worth honouring.
        payload = text.strip() if text.strip().startswith("{") else None
    if not payload or payload == "[DONE]":
        return None

    try:
        decoded = json.loads(payload)
    except ValueError:
        return None
    return decoded if isinstance(decoded, Mapping) else None


def _error_event(error: Mapping[str, Any]) -> dict[str, Any]:
    """An Anthropic ``error`` event body for a provider error payload."""
    message = error.get("message")
    return {
        "type": "error",
        "error": {
            "type": "api_error",
            "message": message if isinstance(message, str) and message else "stream failed",
        },
    }


class _StreamState:
    """Bookkeeping for one Messages stream.

    The index counter is the part that matters: Anthropic numbers content blocks
    in the order they open, so text and each tool call take the next index and
    exactly one block is open at a time.
    """

    def __init__(self, *, requested_model: str) -> None:
        self.requested_model = requested_model
        self.next_index = 0
        self.open_index: int | None = None
        self.open_kind: str | None = None
        self.message_id = f"msg_{uuid4().hex}"
        self.output_tokens = 0
        self.finished = False

    def start(self) -> str:
        return sse_frame(
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": self.message_id,
                    "type": "message",
                    "role": "assistant",
                    "model": self.requested_model,
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 0, "output_tokens": 0},
                },
            },
        )

    def open_block(self, kind: str, block: Mapping[str, Any]) -> str:
        """Start a content block of ``kind`` at the next index."""
        if self.open_index is not None:
            raise RuntimeError("a content block is already open")
        self.open_index = self.next_index
        self.next_index += 1
        self.open_kind = kind
        return sse_frame(
            "content_block_start",
            {
                "type": "content_block_start",
                "index": self.open_index,
                "content_block": dict(block),
            },
        )

    def close_block(self) -> str | None:
        if self.open_index is None:
            return None
        event = sse_frame(
            "content_block_stop",
            {"type": "content_block_stop", "index": self.open_index},
        )
        self.open_index = None
        self.open_kind = None
        return event

    def finish(self, stop_reason: str) -> list[str]:
        events: list[str] = []
        closing = self.close_block()
        if closing is not None:
            events.append(closing)
        self.finished = True
        events.append(
            sse_frame(
                "message_delta",
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": stop_reason},
                    "usage": {"output_tokens": self.output_tokens},
                },
            )
        )
        events.append(sse_frame("message_stop", {"type": "message_stop"}))
        return events


def _text_events(state: _StreamState, text: str, *, role_only: bool) -> list[str]:
    events: list[str] = []
    if state.open_index is not None and state.open_kind != "text":
        closing = state.close_block()
        if closing is not None:
            events.append(closing)
    if role_only or not text:
        return events
    if state.open_index is None:
        events.append(state.open_block("text", {"type": "text", "text": ""}))
    events.append(
        sse_frame(
            "content_block_delta",
            {
                "type": "content_block_delta",
                "index": state.open_index,
                "delta": {"type": "text_delta", "text": text},
            },
        )
    )
    return events


def _tool_events(state: _StreamState, call: Mapping[str, Any]) -> list[str]:
    """One ``tool_calls`` delta. A new index opens a block; the rest extend it."""
    events: list[str] = []
    call_id = call.get("id")
    function = call.get("function")
    name = function.get("name") if isinstance(function, Mapping) else None
    arguments = function.get("arguments") if isinstance(function, Mapping) else None

    opening = isinstance(call_id, str) and call_id and isinstance(name, str) and name
    if opening:
        closing = state.close_block()
        if closing is not None:
            events.append(closing)
        events.append(
            state.open_block(
                "tool_use",
                {"type": "tool_use", "id": call_id, "name": name, "input": {}},
            )
        )

    if isinstance(arguments, str) and arguments and state.open_index is not None:
        events.append(
            sse_frame(
                "content_block_delta",
                {
                    "type": "content_block_delta",
                    "index": state.open_index,
                    "delta": {"type": "input_json_delta", "partial_json": arguments},
                },
            )
        )
    return events


async def to_messages_stream(
    frames: AsyncIterable[object], *, requested_model: str
) -> AsyncIterator[str]:
    """Re-frame provider chat-completions chunks as Anthropic stream events.

    ``frames`` is the gateway's own SSE iterator, so an abort or a provider
    failure propagates out of this generator the same way it does on
    ``/v1/chat/completions``: the transport closes and the client sees a short
    stream instead of a fabricated ending.
    """
    state = _StreamState(requested_model=requested_model)
    yield state.start()

    async for frame in frames:
        chunk = parse_chunk(frame)
        if chunk is None:
            continue

        error = chunk.get("error")
        if isinstance(error, Mapping):
            yield sse_frame("error", _error_event(error))
            return

        choices = chunk.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else None
        if not isinstance(choice, Mapping):
            continue

        delta = choice.get("delta")
        if isinstance(delta, Mapping):
            content = delta.get("content")
            if isinstance(content, str):
                for event in _text_events(
                    state, content, role_only=content == "" and "role" in delta
                ):
                    yield event
            tool_calls = delta.get("tool_calls")
            if isinstance(tool_calls, list):
                for call in tool_calls:
                    if isinstance(call, Mapping):
                        for event in _tool_events(state, call):
                            yield event

        finish_reason = choice.get("finish_reason")
        if isinstance(finish_reason, str) and finish_reason:
            usage = chunk.get("usage")
            if isinstance(usage, Mapping):
                completion_tokens = usage.get("completion_tokens")
                if isinstance(completion_tokens, int):
                    state.output_tokens = completion_tokens
            for event in state.finish(STOP_REASONS.get(finish_reason, "end_turn")):
                yield event
            return

    # The provider closed the stream without a finish_reason. Ending on a
    # message_delta/message_stop pair keeps the framing well-formed; the
    # stop_reason stays ``end_turn`` because no provider terminal said otherwise.
    if not state.finished:
        for event in state.finish("end_turn"):
            yield event
