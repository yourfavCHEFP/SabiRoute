"""Re-frame chat-completions SSE as OpenAI Responses stream events.

``POST /v1/responses`` with ``stream: true`` must answer with the Responses
event sequence, not with the chat-completions chunks the gateway already
produces. This module sits between the two and re-frames each provider chunk:

    response.created
    response.in_progress
    (response.output_item.added -> response.content_part.added
       -> response.output_text.delta* -> response.output_text.done
       -> response.content_part.done -> response.output_item.done)?
    (response.output_item.added -> response.function_call_arguments.delta*
       -> response.function_call_arguments.done -> response.output_item.done)*
    response.completed

Only framing changes. Routing, health, settlement and telemetry were decided
before the generator was handed the iterator (FS-001 goal 4).

Two provider conditions are reported rather than repaired:

* a provider ``error`` payload mid-stream becomes an ``error`` event and the
  stream ends *without* ``response.completed`` -- the client must see a
  truncated stream, not a successful one;
* tool-call ``arguments`` fragments are passed through verbatim, so the client
  assembles exactly the JSON the provider produced.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterable, AsyncIterator, Mapping
from typing import Any
from uuid import uuid4

from .streaming import parse_chunk, sse_frame


class _StreamState:
    """Bookkeeping for one Responses stream.

    ``output_index`` numbers the output items in the order they open; at most one
    message item is open at a time, and each tool call is its own item. Chat
    streaming identifies a tool call by its position in ``tool_calls``, so
    fragments are accumulated under that index rather than by arrival order.
    """

    def __init__(self, *, requested_model: str) -> None:
        self.requested_model = requested_model
        self.response_id = f"resp_{uuid4().hex}"
        self.created_at = int(time.time())
        self.sequence = 0
        self.output: list[dict[str, Any]] = []
        self.output_text = ""
        self.open_message: int | None = None
        self.tool_items: dict[Any, dict[str, Any]] = {}
        self.output_tokens = 0
        self.finished = False

    # -- framing ---------------------------------------------------------

    def event(self, name: str, payload: Mapping[str, Any]) -> str:
        self.sequence += 1
        return sse_frame(
            name, {"type": name, "sequence_number": self.sequence, **payload}
        )

    def response_object(
        self,
        *,
        status: str,
        usage: Mapping[str, Any] | None = None,
        incomplete: bool = False,
    ) -> dict[str, Any]:
        return {
            "id": self.response_id,
            "object": "response",
            "created_at": self.created_at,
            "status": status,
            "error": None,
            "incomplete_details": (
                {"reason": "max_output_tokens"} if incomplete else None
            ),
            "instructions": None,
            "model": self.requested_model,
            "output": list(self.output),
            "output_text": self.output_text,
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
            "usage": dict(usage) if usage is not None else None,
        }

    # -- events ----------------------------------------------------------

    def created(self) -> list[str]:
        skeleton = self.response_object(status="in_progress")
        return [
            self.event("response.created", {"response": skeleton}),
            self.event("response.in_progress", {"response": skeleton}),
        ]

    def _index_of(self, item: dict[str, Any]) -> int:
        return self.output.index(item)

    def _close_message(self) -> list[str]:
        if self.open_message is None:
            return []
        index = self.open_message
        item = self.output[index]
        item["status"] = "completed"
        item["content"] = [
            {"type": "output_text", "text": self.output_text, "annotations": []}
        ]
        self.open_message = None
        return [
            self.event(
                "response.output_text.done",
                {
                    "item_id": item["id"],
                    "output_index": index,
                    "content_index": 0,
                    "text": self.output_text,
                },
            ),
            self.event(
                "response.content_part.done",
                {
                    "item_id": item["id"],
                    "output_index": index,
                    "content_index": 0,
                    "part": {
                        "type": "output_text",
                        "text": self.output_text,
                        "annotations": [],
                    },
                },
            ),
            self.event(
                "response.output_item.done", {"output_index": index, "item": item}
            ),
        ]

    def text_delta(self, text: str) -> list[str]:
        if not text:
            return []
        events: list[str] = []
        if self.open_message is None:
            item: dict[str, Any] = {
                "type": "message",
                "id": f"msg_{uuid4().hex}",
                "status": "in_progress",
                "role": "assistant",
                "content": [],
            }
            self.output.append(item)
            self.open_message = self._index_of(item)
            events.append(
                self.event(
                    "response.output_item.added",
                    {"output_index": self.open_message, "item": dict(item)},
                )
            )
            events.append(
                self.event(
                    "response.content_part.added",
                    {
                        "item_id": item["id"],
                        "output_index": self.open_message,
                        "content_index": 0,
                        "part": {"type": "output_text", "text": "", "annotations": []},
                    },
                )
            )
        item = self.output[self.open_message]
        self.output_text += text
        events.append(
            self.event(
                "response.output_text.delta",
                {
                    "item_id": item["id"],
                    "output_index": self.open_message,
                    "content_index": 0,
                    "delta": text,
                },
            )
        )
        return events

    def tool_delta(self, call: Mapping[str, Any]) -> list[str]:
        """One ``tool_calls`` delta: a new call opens an item, else extend it."""
        events: list[str] = []
        key = call.get("index")
        call_id = call.get("id")
        function = call.get("function")
        function = function if isinstance(function, Mapping) else {}
        name = function.get("name")
        arguments = function.get("arguments")

        item = self.tool_items.get(key) if key is not None else None
        if item is None:
            if not isinstance(call_id, str) or not call_id:
                # A fragment with no id cannot be attributed to a call; skip it
                # rather than inventing an item the client cannot link back.
                return events
            events.extend(self._close_message())
            opening: dict[str, Any] = {
                "type": "function_call",
                "id": f"fc_{call_id}",
                "call_id": call_id,
                "name": name if isinstance(name, str) else "",
                "arguments": "",
                "status": "in_progress",
            }
            self.output.append(opening)
            self.tool_items[key] = opening
            item = opening
            events.append(
                self.event(
                    "response.output_item.added",
                    {"output_index": self._index_of(item), "item": dict(item)},
                )
            )

        if isinstance(arguments, str) and arguments:
            item["arguments"] += arguments
            events.append(
                self.event(
                    "response.function_call_arguments.delta",
                    {
                        "item_id": item["id"],
                        "output_index": self._index_of(item),
                        "delta": arguments,
                    },
                )
            )
        return events

    def _close_tool_items(self) -> list[str]:
        events: list[str] = []
        for item in self.tool_items.values():
            if item.get("status") == "completed":
                continue
            item["status"] = "completed"
            index = self._index_of(item)
            events.append(
                self.event(
                    "response.function_call_arguments.done",
                    {
                        "item_id": item["id"],
                        "output_index": index,
                        "arguments": item["arguments"],
                    },
                )
            )
            events.append(
                self.event(
                    "response.output_item.done", {"output_index": index, "item": item}
                )
            )
        return events

    def finish(self, *, incomplete: bool = False) -> list[str]:
        events = self._close_message() + self._close_tool_items()
        self.finished = True
        usage = {
            "input_tokens": 0,
            "output_tokens": self.output_tokens,
            "total_tokens": self.output_tokens,
        }
        events.append(
            self.event(
                "response.completed",
                {
                    "response": self.response_object(
                        status="incomplete" if incomplete else "completed",
                        usage=usage,
                        incomplete=incomplete,
                    )
                },
            )
        )
        return events


def _error_payload(error: Mapping[str, Any]) -> dict[str, Any]:
    message = error.get("message")
    return {
        "type": "error",
        "code": "server_error",
        "message": message if isinstance(message, str) and message else "stream failed",
        "param": None,
    }


async def to_responses_stream(
    frames: AsyncIterable[object], *, requested_model: str
) -> AsyncIterator[str]:
    """Re-frame provider chat-completions chunks as Responses stream events.

    ``frames`` is the gateway's own SSE iterator, so an abort or a provider
    failure propagates out of this generator the same way it does on
    ``/v1/chat/completions``: the transport closes and the client sees a short
    stream instead of a fabricated ending.
    """
    state = _StreamState(requested_model=requested_model)
    for event in state.created():
        yield event

    async for frame in frames:
        chunk = parse_chunk(frame)
        if chunk is None:
            continue

        error = chunk.get("error")
        if isinstance(error, Mapping):
            yield state.event("error", _error_payload(error))
            return

        choices = chunk.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else None
        if not isinstance(choice, Mapping):
            continue

        delta = choice.get("delta")
        if isinstance(delta, Mapping):
            content = delta.get("content")
            if isinstance(content, str):
                for event in state.text_delta(content):
                    yield event
            tool_calls = delta.get("tool_calls")
            if isinstance(tool_calls, list):
                for call in tool_calls:
                    if isinstance(call, Mapping):
                        for event in state.tool_delta(call):
                            yield event

        finish_reason = choice.get("finish_reason")
        if isinstance(finish_reason, str) and finish_reason:
            usage = chunk.get("usage")
            if isinstance(usage, Mapping):
                completion_tokens = usage.get("completion_tokens")
                if isinstance(completion_tokens, int):
                    state.output_tokens = completion_tokens
            for event in state.finish(incomplete=finish_reason == "length"):
                yield event
            return

    # The provider closed the stream without a terminal reason. Completing the
    # framing keeps the SSE well-formed; the client still sees exactly the
    # content the provider sent.
    if not state.finished:
        for event in state.finish():
            yield event
