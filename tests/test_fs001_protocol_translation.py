"""FS-001 M1 conformance: Anthropic Messages -> internal -> chat completions.

These tests exist because translation bugs are *silent*. A dropped cache marker or a
reordered parallel tool call still returns HTTP 200 with plausible text, so the
assertions compare whole projected bodies rather than sampling fields.

Every "rejected" test here pins FS-001's non-goal: unsupported content must produce a
protocol-native 400, never be silently dropped.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from sabiroute.protocols import (
    ProtocolError,
    parse_messages_request,
    to_chat_completions_body,
)
from sabiroute.protocols.projection import (
    cache_markers,
    projection_stats,
    to_messages_error,
    to_messages_response,
)


def _text_request(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": "sabi-fast",
        "max_tokens": 64,
        "messages": [{"role": "user", "content": "hello"}],
    }
    body.update(overrides)
    return body


# --- the happy path ---------------------------------------------------------


def test_text_only_request_projects_to_a_single_user_message() -> None:
    request = parse_messages_request(_text_request())

    assert request.model == "sabi-fast"
    assert request.max_tokens == 64
    assert request.stream is False
    body = to_chat_completions_body(request)
    assert projection_stats(request, body) == {
        "cache_markers_sent": 0,
        "cache_markers_forwarded": 0,
        "cache_markers_dropped": 0,
    }
    assert body == {
        "model": "sabi-fast",
        "messages": [{"role": "user", "content": "hello"}],
        "max_tokens": 64,
    }


def test_string_and_block_content_produce_the_same_request() -> None:
    as_string = parse_messages_request(_text_request())
    as_blocks = parse_messages_request(
        _text_request(messages=[{"role": "user", "content": [{"type": "text", "text": "hello"}]}])
    )

    assert to_chat_completions_body(as_string) == to_chat_completions_body(as_blocks)


def test_multi_turn_conversation_keeps_its_order() -> None:
    request = parse_messages_request(
        _text_request(
            messages=[
                {"role": "user", "content": "first"},
                {"role": "assistant", "content": "second"},
                {"role": "user", "content": "third"},
            ]
        )
    )

    assert [m["role"] for m in to_chat_completions_body(request)["messages"]] == [
        "user",
        "assistant",
        "user",
    ]


def test_multiple_text_blocks_join_with_a_blank_line() -> None:
    request = parse_messages_request(
        _text_request(
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "one"},
                        {"type": "text", "text": "two"},
                    ],
                }
            ]
        )
    )

    assert to_chat_completions_body(request)["messages"] == [
        {"role": "user", "content": "one\n\ntwo"}
    ]


# --- system prompts: the field canonical.py could not represent -------------


def test_system_string_becomes_a_leading_system_message() -> None:
    request = parse_messages_request(_text_request(system="be brief"))

    assert to_chat_completions_body(request)["messages"] == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "hello"},
    ]


def test_system_blocks_join_in_order() -> None:
    request = parse_messages_request(
        _text_request(
            system=[{"type": "text", "text": "a"}, {"type": "text", "text": "b"}],
        )
    )

    assert to_chat_completions_body(request)["messages"][0] == {
        "role": "system",
        "content": "a\n\nb",
    }


def test_cache_marker_on_the_system_prompt_survives_translation() -> None:
    """The most valuable marker a coding agent sends — losing it would be silent."""
    request = parse_messages_request(
        _text_request(
            system=[{"type": "text", "text": "big prompt", "cache_control": {"type": "ephemeral"}}],
        )
    )

    markers = cache_markers(request)

    assert len(markers) == 1
    assert markers[0].cache_control is not None
    assert markers[0].cache_control.type == "ephemeral"


def test_cache_marker_on_a_message_block_survives_translation() -> None:
    request = parse_messages_request(
        _text_request(
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "hello", "cache_control": {"type": "ephemeral"}}
                    ],
                }
            ]
        )
    )

    assert len(cache_markers(request)) == 1


# --- tools: represented at M1 even though M1 does not serve them ------------


def test_tool_definitions_project_to_openai_function_tools() -> None:
    request = parse_messages_request(
        _text_request(
            tools=[
                {
                    "name": "read_file",
                    "description": "Read a file",
                    "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}},
                }
            ]
        )
    )

    assert to_chat_completions_body(request)["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read a file",
                "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
            },
        }
    ]


@pytest.mark.parametrize(
    ("anthropic_choice", "expected"),
    [
        ({"type": "auto"}, "auto"),
        ({"type": "any"}, "required"),
        ({"type": "none"}, "none"),
        (
            {"type": "tool", "name": "read_file"},
            {"type": "function", "function": {"name": "read_file"}},
        ),
    ],
)
def test_tool_choice_modes_map_to_chat_completions(
    anthropic_choice: dict[str, Any], expected: Any
) -> None:
    request = parse_messages_request(
        _text_request(
            tools=[{"name": "read_file", "input_schema": {"type": "object"}}],
            tool_choice=anthropic_choice,
        )
    )

    assert to_chat_completions_body(request)["tool_choice"] == expected


def test_assistant_tool_use_projects_to_tool_calls_with_json_arguments() -> None:
    request = parse_messages_request(
        _text_request(
            messages=[
                {"role": "user", "content": "read it"},
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "reading"},
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "read_file",
                            "input": {"path": "/tmp/a"},
                        },
                    ],
                },
            ]
        )
    )

    projected = to_chat_completions_body(request)["messages"][1]

    assert projected["role"] == "assistant"
    assert projected["content"] == "reading"
    assert projected["tool_calls"] == [
        {
            "id": "toolu_1",
            "type": "function",
            "function": {"name": "read_file", "arguments": json.dumps({"path": "/tmp/a"})},
        }
    ]


def test_parallel_tool_calls_keep_their_order_and_ids() -> None:
    request = parse_messages_request(
        _text_request(
            messages=[
                {
                    "role": "assistant",
                    "content": [
                        {"type": "tool_use", "id": "a", "name": "one", "input": {}},
                        {"type": "tool_use", "id": "b", "name": "two", "input": {}},
                        {"type": "tool_use", "id": "c", "name": "three", "input": {}},
                    ],
                }
            ]
        )
    )

    calls = to_chat_completions_body(request)["messages"][0]["tool_calls"]

    assert [call["id"] for call in calls] == ["a", "b", "c"]


def test_tool_results_become_role_tool_messages_keyed_by_id() -> None:
    request = parse_messages_request(
        _text_request(
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": "a", "content": "result a"},
                        {"type": "tool_result", "tool_use_id": "b", "content": "result b"},
                    ],
                }
            ]
        )
    )

    projected = to_chat_completions_body(request)["messages"]

    assert projected == [
        {"role": "tool", "tool_call_id": "a", "content": "result a"},
        {"role": "tool", "tool_call_id": "b", "content": "result b"},
    ]


def test_mixed_tool_results_and_text_keep_results_first_then_text() -> None:
    request = parse_messages_request(
        _text_request(
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": "a", "content": "r"},
                        {"type": "text", "text": "now continue"},
                    ],
                }
            ]
        )
    )

    projected = to_chat_completions_body(request)["messages"]

    assert projected[0] == {"role": "tool", "tool_call_id": "a", "content": "r"}
    assert projected[1] == {"role": "user", "content": "now continue"}


def test_tool_result_block_content_is_flattened_from_text_blocks() -> None:
    request = parse_messages_request(
        _text_request(
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "a",
                            "content": [{"type": "text", "text": "line one"}],
                        }
                    ],
                }
            ]
        )
    )

    assert to_chat_completions_body(request)["messages"][0]["content"] == "line one"


def test_requires_tools_is_true_for_tool_definitions_and_tool_blocks() -> None:
    with_tools = parse_messages_request(
        _text_request(tools=[{"name": "t", "input_schema": {}}])
    )
    with_blocks = parse_messages_request(
        _text_request(
            messages=[
                {
                    "role": "assistant",
                    "content": [{"type": "tool_use", "id": "a", "name": "t", "input": {}}],
                }
            ]
        )
    )
    text_only = parse_messages_request(_text_request())

    assert with_tools.requires_tools() is True
    assert with_blocks.requires_tools() is True
    assert text_only.requires_tools() is False


# --- rejections: never silently dropped -------------------------------------


def test_image_block_is_rejected_with_a_protocol_native_400() -> None:
    with pytest.raises(ProtocolError) as raised:
        parse_messages_request(
            _text_request(
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "image", "source": {"type": "base64", "data": "..."}},
                            {"type": "text", "text": "what is this"},
                        ],
                    }
                ]
            )
        )

    assert raised.value.status_code == 400
    assert raised.value.error_type == "invalid_request_error"
    assert "image" in raised.value.message
    assert raised.value.to_body()["type"] == "error"


def test_document_block_is_rejected() -> None:
    with pytest.raises(ProtocolError, match="document"):
        parse_messages_request(
            _text_request(
                messages=[
                    {"role": "user", "content": [{"type": "document", "source": {}}]},
                ]
            )
        )


def test_image_inside_a_tool_result_is_rejected_not_flattened() -> None:
    with pytest.raises(ProtocolError, match="tool result"):
        parse_messages_request(
            _text_request(
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": "a",
                                "content": [{"type": "image", "source": {}}],
                            }
                        ],
                    }
                ]
            )
        )


def test_thinking_is_rejected() -> None:
    with pytest.raises(ProtocolError, match="thinking"):
        parse_messages_request(_text_request(thinking={"type": "enabled", "budget_tokens": 1024}))


def test_top_k_is_rejected() -> None:
    with pytest.raises(ProtocolError, match="top_k"):
        parse_messages_request(_text_request(top_k=5))


def test_system_role_inside_messages_is_rejected() -> None:
    with pytest.raises(ProtocolError, match="top-level system"):
        parse_messages_request(_text_request(messages=[{"role": "system", "content": "x"}]))


@pytest.mark.parametrize("max_tokens", [None, 0, -1, "64", True])
def test_max_tokens_must_be_a_positive_integer(max_tokens: Any) -> None:
    with pytest.raises(ProtocolError, match="max_tokens"):
        parse_messages_request(_text_request(max_tokens=max_tokens))


def test_missing_messages_is_rejected() -> None:
    body = _text_request()
    del body["messages"]

    with pytest.raises(ProtocolError, match="messages"):
        parse_messages_request(body)


def test_empty_messages_is_rejected() -> None:
    with pytest.raises(ProtocolError, match="messages"):
        parse_messages_request(_text_request(messages=[]))


def test_non_object_message_is_rejected() -> None:
    with pytest.raises(ProtocolError, match="must be an object"):
        parse_messages_request(_text_request(messages=["hello"]))


def test_unknown_top_level_field_is_ignored() -> None:
    """The one knowingly asymmetric rule, pinned so it is a decision not a drift.

    Refusing every unrecognised field would make each additive protocol change a
    breaking one; the forwarded body is re-validated downstream by the provider
    credential guard in ``completions.py``, which is the control that matters.
    """
    request = parse_messages_request(_text_request(some_future_field={"x": 1}))

    assert request.model == "sabi-fast"


# --- optional parameters only travel when the client set them ---------------


def test_unset_parameters_are_omitted_not_defaulted() -> None:
    body = to_chat_completions_body(parse_messages_request(_text_request()))

    for absent in ("temperature", "top_p", "stop", "stream"):
        assert absent not in body


def test_set_parameters_travel() -> None:
    request = parse_messages_request(
        _text_request(temperature=0.2, top_p=0.9, stop_sequences=["END"], stream=True)
    )

    body = to_chat_completions_body(request)

    assert body["temperature"] == 0.2
    assert body["top_p"] == 0.9
    assert body["stop"] == ["END"]
    assert body["stream"] is True


# --- the response direction -------------------------------------------------


def _chat_success(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "chatcmpl-1",
        "model": "upstream-deployment",
        "choices": [
            {
                "message": {"role": "assistant", "content": "hi there"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3},
    }
    body.update(overrides)
    return body


def test_success_projects_to_a_messages_response() -> None:
    projected = to_messages_response(_chat_success(), requested_model="sabi-fast")

    assert projected == {
        "id": "msg_chatcmpl-1",
        "type": "message",
        "role": "assistant",
        "model": "sabi-fast",
        "content": [{"type": "text", "text": "hi there"}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 7, "output_tokens": 3},
    }


@pytest.mark.parametrize(
    ("finish_reason", "stop_reason"),
    [
        ("stop", "end_turn"),
        ("length", "max_tokens"),
        ("tool_calls", "tool_use"),
        ("function_call", "tool_use"),
        ("something_new", "end_turn"),
    ],
)
def test_finish_reason_maps_to_anthropic_stop_reason(
    finish_reason: str, stop_reason: str
) -> None:
    body = _chat_success(
        choices=[
            {
                "message": {"role": "assistant", "content": "x"},
                "finish_reason": finish_reason,
            }
        ]
    )

    assert to_messages_response(body, requested_model="m")["stop_reason"] == stop_reason


def _tool_calls(*calls: dict[str, Any], content: str | None = None) -> dict[str, Any]:
    return _chat_success(
        choices=[
            {
                "message": {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": list(calls),
                },
                "finish_reason": "tool_calls",
            }
        ]
    )


def _call(call_id: str, name: str, arguments: Any) -> dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


def test_tool_calls_project_to_tool_use_blocks() -> None:
    body = _tool_calls(
        _call("call_1", "lookup", '{"q":"x"}'),
        _call("call_2", "lookup", "{}"),
    )

    projected = to_messages_response(body, requested_model="m")

    assert projected["stop_reason"] == "tool_use"
    assert projected["content"] == [
        {"type": "tool_use", "id": "call_1", "name": "lookup", "input": {"q": "x"}},
        {"type": "tool_use", "id": "call_2", "name": "lookup", "input": {}},
    ]


def test_arguments_already_an_object_are_accepted() -> None:
    body = _tool_calls(_call("call_1", "lookup", {"q": "x"}))

    projected = to_messages_response(body, requested_model="m")

    assert projected["content"] == [
        {"type": "tool_use", "id": "call_1", "name": "lookup", "input": {"q": "x"}}
    ]


def test_text_precedes_tool_use() -> None:
    body = _tool_calls(_call("call_1", "lookup", "{}"), content="thinking out loud")

    projected = to_messages_response(body, requested_model="m")

    assert [block["type"] for block in projected["content"]] == ["text", "tool_use"]


def test_malformed_tool_arguments_raise() -> None:
    body = _tool_calls(_call("call_1", "lookup", "{not json"))

    with pytest.raises(ValueError, match="valid JSON"):
        to_messages_response(body, requested_model="m")


def test_tool_call_without_an_id_raises() -> None:
    body = _tool_calls(_call("", "lookup", "{}"))

    with pytest.raises(ValueError, match="no id"):
        to_messages_response(body, requested_model="m")


def test_missing_usage_defaults_to_zero_tokens() -> None:
    body = _chat_success()
    body.pop("usage")

    assert to_messages_response(body, requested_model="m")["usage"] == {
        "input_tokens": 0,
        "output_tokens": 0,
    }


def test_empty_content_projects_to_an_empty_block_list() -> None:
    body = _chat_success(
        choices=[{"message": {"role": "assistant", "content": ""}, "finish_reason": "stop"}]
    )

    assert to_messages_response(body, requested_model="m")["content"] == []


@pytest.mark.parametrize(
    ("status_code", "error_type"),
    [
        (400, "invalid_request_error"),
        (401, "authentication_error"),
        (403, "permission_error"),
        (404, "not_found_error"),
        (413, "request_too_large"),
        (429, "rate_limit_error"),
        (500, "api_error"),
        (502, "api_error"),
    ],
)
def test_gateway_errors_map_to_anthropic_error_types(
    status_code: int, error_type: str
) -> None:
    projected = to_messages_error(
        status_code, {"error": {"message": "nope", "type": "whatever"}}
    )

    assert projected == {
        "type": "error",
        "error": {"type": error_type, "message": "nope"},
    }


def test_error_without_a_gateway_message_still_projects() -> None:
    projected = to_messages_error(502, {})

    assert projected["type"] == "error"
    assert projected["error"]["type"] == "api_error"
    assert projected["error"]["message"]
