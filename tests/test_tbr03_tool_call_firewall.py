"""TBR-03 — deny-by-default tool-call decisions, no server and no request hook."""

from __future__ import annotations

from sabiroute.security.tool_firewall import (
    REASON_ALLOWED,
    REASON_DUPLICATE,
    REASON_MALFORMED,
    REASON_NOT_ALLOWED,
    filter_tool_calls,
)


def test_empty_allowlist_denies_everything() -> None:
    calls = [{"id": "1", "name": "lookup", "arguments": {"q": "x"}}]

    accepted, decisions = filter_tool_calls(calls, frozenset())

    assert accepted == ()
    assert [(d.index, d.reason) for d in decisions] == [(0, REASON_NOT_ALLOWED)]


def test_allowed_call_passes_without_mutating_input() -> None:
    call = {"id": "1", "name": "lookup", "arguments": {"q": "x"}}

    accepted, decisions = filter_tool_calls([call], frozenset({"lookup"}))

    assert accepted == (call,)
    assert call == {"id": "1", "name": "lookup", "arguments": {"q": "x"}}
    assert decisions[0].reason == REASON_ALLOWED


def test_malformed_entries_are_denied_not_raised() -> None:
    calls = [None, {"id": "", "name": "lookup"}, {"id": "2"}, "text"]

    accepted, decisions = filter_tool_calls(calls, frozenset({"lookup"}))

    assert accepted == ()
    assert [d.reason for d in decisions] == [REASON_MALFORMED] * 4


def test_duplicate_id_is_denied_deterministically() -> None:
    calls = [
        {"id": "1", "name": "lookup"},
        {"id": "2", "name": "lookup"},
        {"id": "1", "name": "lookup"},
    ]

    accepted, decisions = filter_tool_calls(calls, frozenset({"lookup"}))

    assert len(accepted) == 2
    assert [d.reason for d in decisions] == [
        REASON_ALLOWED,
        REASON_ALLOWED,
        REASON_DUPLICATE,
    ]


def test_reasons_contain_no_tool_text() -> None:
    secretish_name = "lookup-with-a-long-secret-looking-name"

    _, decisions = filter_tool_calls(
        [{"id": "1", "name": secretish_name}], frozenset()
    )

    assert all(
        secretish_name not in d.reason for d in decisions
    )
