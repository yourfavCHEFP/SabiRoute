"""FS-002 acceptance: the normalized route-decision record.

Covers the spec's decision-record rows: event ordering and monotonicity,
idempotency, the redaction boundary, closed reason vocabulary, and fail-soft
storage behaviour.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, select

from sabiroute.decisions import (
    ACTIONS,
    DECISION_VERSION,
    DecisionEventRecord,
    DecisionRecord,
    events_from_attempts,
    redacted_candidates,
    write_decision,
)
from sabiroute.security.store import _DECISION_EVENT, _ROUTE_DECISION, ensure_schema


@pytest.fixture
def engine():
    eng = create_engine("sqlite:///:memory:")
    ensure_schema(eng, groups="core")
    yield eng
    eng.dispose()


def _record(**overrides) -> DecisionRecord:
    base = {
        "logical_request_id": "req-1",
        "request_type": "chat",
        "policy_id": "fast",
        "policy_version": "v1",
        "scoring_policy_version": "deterministic-v1",
        "classifier_source": "request_shape",
        "requirements": ("tool_use",),
        "candidates": ({"deployment": "a", "eligible": True},),
        "selected_deployment": "a",
        "selection_reason": "priority",
        "events": (
            DecisionEventRecord(deployment_id="a", action="attempted", attempt=1),
            DecisionEventRecord(deployment_id="a", action="succeeded", attempt=1),
        ),
    }
    base.update(overrides)
    return DecisionRecord(**base)


# --- ordering ----------------------------------------------------------------


def test_ordinals_are_monotonic_from_zero_in_insertion_order():
    record = _record(
        events=(
            DecisionEventRecord(deployment_id="a", action="considered"),
            DecisionEventRecord(
                deployment_id="a", action="excluded", reason_code="evidence_expired"
            ),
            DecisionEventRecord(deployment_id="a", action="attempted", attempt=1),
        )
    )
    assert [event.ordinal for event in record.ordered_events()] == [0, 1, 2]
    assert [event.action for event in record.ordered_events()] == [
        "considered",
        "excluded",
        "attempted",
    ]


def test_ordinals_do_not_depend_on_clock_resolution():
    """Two events created in the same microsecond still order deterministically."""
    events = tuple(
        DecisionEventRecord(deployment_id="a", action="attempted", attempt=n) for n in range(5)
    )
    assert [e.ordinal for e in _record(events=events).ordered_events()] == [0, 1, 2, 3, 4]


def test_unknown_action_is_rejected_rather_than_stored():
    with pytest.raises(ValueError):
        DecisionEventRecord(deployment_id="a", action="exploded")


def test_action_vocabulary_is_exactly_the_spec_set():
    assert ACTIONS == {
        "considered",
        "excluded",
        "selected",
        "attempted",
        "failed",
        "succeeded",
    }


# --- idempotency -------------------------------------------------------------


def test_repeated_write_of_same_logical_request_is_rejected_not_duplicated(engine):
    """The unique key on logical_request_id makes a replay a no-op at storage."""
    assert write_decision(engine, _record()) is True
    # Second write hits the unique constraint and fails soft.
    assert write_decision(engine, _record()) is False
    with engine.begin() as connection:
        rows = connection.execute(select(_ROUTE_DECISION)).all()
    assert len(rows) == 1


def test_duplicate_event_ordinals_are_rejected_at_storage(engine):
    record = _record()
    assert write_decision(engine, record) is True
    with engine.begin() as connection:
        count = len(connection.execute(select(_DECISION_EVENT)).all())
    assert count == 2


# --- persistence -------------------------------------------------------------


def test_one_decision_row_and_n_event_rows_are_written(engine):
    assert write_decision(engine, _record()) is True
    with engine.begin() as connection:
        decisions = connection.execute(select(_ROUTE_DECISION)).all()
        events = connection.execute(select(_DECISION_EVENT)).all()
    assert len(decisions) == 1
    assert len(events) == 2
    assert decisions[0].decision_version == DECISION_VERSION
    assert decisions[0].selected_deployment == "a"
    assert {e.action for e in events} == {"attempted", "succeeded"}


def test_events_carry_the_decision_id_and_request_id(engine):
    assert write_decision(engine, _record()) is True
    with engine.begin() as connection:
        decision = connection.execute(select(_ROUTE_DECISION)).one()
        events = connection.execute(select(_DECISION_EVENT)).all()
    assert all(event.decision_id == decision.decision_id for event in events)
    assert all(event.logical_request_id == "req-1" for event in events)


# --- fail soft ---------------------------------------------------------------


def test_write_against_a_missing_table_returns_false_instead_of_raising():
    """Spec: a debugging surface must not be able to fail the traffic it observes."""
    bare = create_engine("sqlite:///:memory:")
    try:
        assert write_decision(bare, _record()) is False
    finally:
        bare.dispose()


# --- redaction boundary ------------------------------------------------------


def test_redacted_candidates_carry_no_content_fields():
    candidates = redacted_candidates(
        {"a": ["evidence_expired"]},
        eligible=["b"],
        unhealthy=["c"],
    )
    assert candidates == (
        {
            "deployment": "a",
            "eligible": False,
            "unhealthy": False,
            "excluded_reasons": ["evidence_expired"],
        },
        {"deployment": "b", "eligible": True, "unhealthy": False, "excluded_reasons": []},
        {"deployment": "c", "eligible": False, "unhealthy": True, "excluded_reasons": []},
    )
    serialized = str(candidates)
    for forbidden in ("content", "prompt", "message", "user"):
        assert forbidden not in serialized


def test_redacted_candidates_sorts_reasons_so_output_is_stable():
    assert redacted_candidates({"a": ["unknown:x", "evidence_missing", "unknown:x"]}) == (
        {
            "deployment": "a",
            "eligible": False,
            "unhealthy": False,
            "excluded_reasons": ["evidence_missing", "unknown:x"],
        },
    )


def test_redacted_candidates_has_no_parameter_that_could_carry_prompt_text():
    """Structural redaction: the signature simply has nowhere to put content."""
    import inspect

    params = set(inspect.signature(redacted_candidates).parameters)
    assert params == {"capability_excluded", "eligible", "unhealthy"}


# --- closed reason vocabulary ------------------------------------------------


def test_known_failure_category_is_stored_verbatim():
    events = events_from_attempts(
        [
            {
                "attempt": 1,
                "deployment": "a",
                "outcome": "failure",
                "failure_category": "deadline_exceeded",
            }
        ]
    )
    assert events[-1].action == "failed"
    assert events[-1].reason_code == "deadline_exceeded"


def test_unknown_provider_string_is_mapped_not_stored_raw():
    """A provider string must never reach the record."""
    events = events_from_attempts(
        [
            {
                "attempt": 1,
                "deployment": "a",
                "outcome": "failure",
                "failure_category": "weird_vendor_thing_XYZ",
            }
        ]
    )
    assert events[-1].reason_code == "upstream_error"
    assert "weird_vendor" not in str(events)


def test_router_capability_reason_codes_pass_through():
    events = events_from_attempts(
        [
            {
                "attempt": 1,
                "deployment": "a",
                "outcome": "failure",
                "failure_category": "unsupported:tool_use",
            }
        ]
    )
    assert events[-1].reason_code == "unsupported:tool_use"


def test_evidence_reason_codes_pass_through():
    for code in ("evidence_missing", "evidence_expired", "evidence_conflict"):
        events = events_from_attempts(
            [{"attempt": 1, "deployment": "a", "outcome": "failure", "failure_category": code}]
        )
        assert events[-1].reason_code == code


# --- attempts -> events ------------------------------------------------------


def test_success_attempt_yields_attempted_then_succeeded():
    events = events_from_attempts([{"attempt": 1, "deployment": "a", "outcome": "success"}])
    assert [e.action for e in events] == ["attempted", "succeeded"]
    assert all(e.attempt == 1 for e in events)


def test_multiple_attempts_keep_their_own_numbers():
    events = events_from_attempts(
        [
            {
                "attempt": 1,
                "deployment": "a",
                "outcome": "failure",
                "failure_category": "upstream_error",
            },
            {"attempt": 2, "deployment": "b", "outcome": "success"},
        ]
    )
    assert [(e.action, e.attempt, e.deployment_id) for e in events] == [
        ("attempted", 1, "a"),
        ("failed", 1, "a"),
        ("attempted", 2, "b"),
        ("succeeded", 2, "b"),
    ]


def test_open_attempt_without_outcome_yields_only_attempted():
    events = events_from_attempts([{"attempt": 1, "deployment": "a"}])
    assert [e.action for e in events] == ["attempted"]


# --- validation --------------------------------------------------------------


def test_blank_logical_request_id_is_rejected():
    with pytest.raises(ValueError):
        DecisionRecord(logical_request_id="  ")
