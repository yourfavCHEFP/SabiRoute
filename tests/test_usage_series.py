"""Semantics of the daily ledger aggregate, tested without a database.

These tests pin the definitions that make a time series honest: what counts as
a request, what ``unfinished`` means, why a missing token sum is ``None`` and
not ``0``, and whose day the bucket belongs to.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from sabiroute.monitoring.usage_series import (
    RECENT_REQUEST_FIELDS,
    UnknownTimezoneError,
    aggregate_daily_usage,
    day_window_utc,
    project_recent_requests,
    recent_request_item,
    resolve_timezone,
)
from sabiroute.security.keys import RequestUsageEvent

START = datetime(2026, 11, 1, tzinfo=UTC)
END = datetime(2026, 12, 1, tzinfo=UTC)


def make_event(
    *,
    request_id: str = "r1",
    created_at: datetime = datetime(2026, 11, 24, 12, 0, tzinfo=UTC),
    final_status: int | None = 200,
    total_tokens: int | None = 10,
    prompt_tokens: int | None = 4,
    completion_tokens: int | None = 6,
    key_id: str = "key-1",
    requested_alias: str = "sabiroute-openai",
    final_deployment: str | None = "sabiroute-openai",
    failure_category: str | None = None,
) -> RequestUsageEvent:
    return RequestUsageEvent(
        request_id=request_id,
        key_id=key_id,
        project_id="project-1",
        created_at=created_at,
        requested_alias=requested_alias,
        final_deployment=final_deployment,
        final_status=final_status,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        failure_category=failure_category,
    )


def aggregate(events, *, start=START, end=END, tz="UTC"):
    return aggregate_daily_usage(events, start=start, end=end, timezone_name=tz)


# --- empty ledger ---------------------------------------------------------


def test_empty_ledger_produces_no_buckets():
    assert aggregate([]) == []


def test_empty_ledger_is_not_zero_filled():
    """A quiet month must not invent 30 days of zeros."""
    assert aggregate([]) == []


# --- single day -----------------------------------------------------------


def test_single_day_counts_by_outcome():
    events = [
        make_event(request_id="a", final_status=200),
        make_event(request_id="b", final_status=201),
        make_event(request_id="c", final_status=500, failure_category="server"),
        make_event(request_id="d", final_status=None),
    ]
    [bucket] = aggregate(events)
    assert bucket.day == date(2026, 11, 24)
    assert bucket.requests == 4
    assert bucket.succeeded == 2
    assert bucket.failed == 1
    assert bucket.unfinished == 1


def test_requests_always_equals_sum_of_outcomes():
    events = [
        make_event(request_id="a", final_status=200),
        make_event(request_id="b", final_status=429),
        make_event(request_id="c", final_status=None),
    ]
    [bucket] = aggregate(events)
    assert bucket.requests == bucket.succeeded + bucket.failed + bucket.unfinished


def test_3xx_and_4xx_are_failures_not_successes():
    events = [
        make_event(request_id="a", final_status=302),
        make_event(request_id="b", final_status=404),
    ]
    [bucket] = aggregate(events)
    assert (bucket.succeeded, bucket.failed) == (0, 2)


# --- window boundaries ----------------------------------------------------


def test_row_exactly_at_start_is_included():
    [bucket] = aggregate([make_event(created_at=START)])
    assert bucket.day == date(2026, 11, 1)


def test_row_exactly_at_end_is_excluded():
    assert aggregate([make_event(created_at=END)]) == []


def test_row_just_before_end_is_included():
    [bucket] = aggregate([make_event(created_at=END - timedelta(seconds=1))])
    assert bucket.day == date(2026, 11, 30)


def test_rows_outside_window_are_dropped():
    events = [
        make_event(request_id="before", created_at=START - timedelta(days=1)),
        make_event(request_id="inside"),
        make_event(request_id="after", created_at=END + timedelta(days=1)),
    ]
    [bucket] = aggregate(events)
    assert bucket.requests == 1


# --- NULL token columns ---------------------------------------------------


def test_tokens_are_none_when_no_request_recorded_usage():
    """Unknown is not zero: a day with no usage data reports None."""
    events = [
        make_event(
            request_id="a",
            total_tokens=None,
            prompt_tokens=None,
            completion_tokens=None,
        )
    ]
    [bucket] = aggregate(events)
    assert bucket.total_tokens is None
    assert bucket.prompt_tokens is None
    assert bucket.requests_with_token_usage == 0


def test_tokens_sum_only_recorded_values():
    events = [
        make_event(request_id="a", total_tokens=100, prompt_tokens=40, completion_tokens=60),
        make_event(
            request_id="b",
            total_tokens=None,
            prompt_tokens=None,
            completion_tokens=None,
        ),
        make_event(request_id="c", total_tokens=50, prompt_tokens=20, completion_tokens=30),
    ]
    [bucket] = aggregate(events)
    assert bucket.total_tokens == 150
    assert bucket.requests_with_token_usage == 2
    # Coverage is visible: 3 requests, 2 with usage.
    assert bucket.requests == 3


def test_missing_usage_on_a_successful_request_does_not_become_zero():
    """A 200 with no usage object is a real state, not a zero-token request."""
    events = [make_event(final_status=200, total_tokens=None)]
    [bucket] = aggregate(events)
    assert bucket.succeeded == 1
    assert bucket.total_tokens is None


# --- NULL final_status ----------------------------------------------------


def test_null_final_status_is_unfinished_not_success_nor_failure():
    events = [make_event(final_status=None)]
    [bucket] = aggregate(events)
    assert (bucket.succeeded, bucket.failed, bucket.unfinished) == (0, 0, 1)


def test_unfinished_rows_still_count_as_requests():
    events = [make_event(request_id="a", final_status=None)]
    [bucket] = aggregate(events)
    assert bucket.requests == 1


# --- timezone and day boundary -------------------------------------------


def test_unknown_timezone_is_refused():
    with pytest.raises(UnknownTimezoneError):
        resolve_timezone("Not/AZone")


def test_fixed_offset_string_is_refused():
    with pytest.raises(UnknownTimezoneError):
        resolve_timezone("+01:00")


def test_day_is_attributed_in_the_requested_timezone():
    """23:30 UTC is already the next day in Tokyo."""
    events = [make_event(created_at=datetime(2026, 11, 24, 23, 30, tzinfo=UTC))]
    [utc_bucket] = aggregate(events, tz="UTC")
    [tokyo_bucket] = aggregate(events, tz="Asia/Tokyo")
    assert utc_bucket.day == date(2026, 11, 24)
    assert tokyo_bucket.day == date(2026, 11, 25)


def test_window_is_computed_from_local_midnight():
    start, end = day_window_utc(
        start=date(2026, 11, 24), end=date(2026, 11, 25), timezone_name="Asia/Tokyo"
    )
    assert start == datetime(2026, 11, 23, 15, 0, tzinfo=UTC)
    assert end == datetime(2026, 11, 24, 15, 0, tzinfo=UTC)


def test_window_handles_a_dst_transition():
    """Europe/London spring-forward day is 23 hours, not 24."""
    start, end = day_window_utc(
        start=date(2026, 3, 29), end=date(2026, 3, 30), timezone_name="Europe/London"
    )
    assert (end - start) == timedelta(hours=23)


def test_admission_time_decides_the_day():
    """created_at is admission time; a late-night request stays on its start day."""
    late = datetime(2026, 11, 24, 23, 58, tzinfo=UTC)
    events = [make_event(created_at=late, final_status=None)]
    [bucket] = aggregate(events)
    assert bucket.day == date(2026, 11, 24)


# --- recent requests ------------------------------------------------------


def test_recent_requests_are_newest_first():
    events = [
        make_event(request_id="old", created_at=datetime(2026, 11, 1, tzinfo=UTC)),
        make_event(request_id="new", created_at=datetime(2026, 11, 20, tzinfo=UTC)),
        make_event(request_id="mid", created_at=datetime(2026, 11, 10, tzinfo=UTC)),
    ]
    items = project_recent_requests(events, limit=3)
    assert [item["created_at"] for item in items] == [
        datetime(2026, 11, 20, tzinfo=UTC),
        datetime(2026, 11, 10, tzinfo=UTC),
        datetime(2026, 11, 1, tzinfo=UTC),
    ]


def test_recent_requests_respect_limit():
    events = [
        make_event(request_id=f"r{i}", created_at=datetime(2026, 11, 1 + i, tzinfo=UTC))
        for i in range(5)
    ]
    assert len(project_recent_requests(events, limit=2)) == 2


def test_recent_request_item_exposes_identity_and_carries_no_body_content():
    item = recent_request_item(make_event())
    assert set(item) == set(RECENT_REQUEST_FIELDS)
    # Seven fields: the six data fields plus the request identifier. The rule is
    # about content classes, not a literal count.
    assert len(RECENT_REQUEST_FIELDS) == 7
    assert "request_id" in RECENT_REQUEST_FIELDS


def test_same_millisecond_rows_stay_distinguishable_and_stably_ordered():
    """The sort tie-breaks on request_id, so the projection must expose it.

    Without request_id, two requests admitted in the same millisecond project to
    byte-identical objects: the UI cannot key rows stably, and a re-render can
    merge or reorder them.
    """
    same_instant = datetime(2026, 11, 24, 12, 0, 0, 500_000, tzinfo=UTC)
    events = [
        make_event(request_id="aaa", created_at=same_instant),
        make_event(request_id="bbb", created_at=same_instant),
    ]

    items = project_recent_requests(events, limit=10)

    assert len(items) == 2
    # Distinguishable: the two projections are not identical objects.
    assert items[0] != items[1]
    assert {items[0]["request_id"], items[1]["request_id"]} == {"aaa", "bbb"}
    # Stable: request_id descending within the shared timestamp.
    assert [item["request_id"] for item in items] == ["bbb", "aaa"]


def test_same_millisecond_order_is_independent_of_input_order():
    same_instant = datetime(2026, 11, 24, 12, 0, 0, 500_000, tzinfo=UTC)
    events = [
        make_event(request_id="aaa", created_at=same_instant),
        make_event(request_id="bbb", created_at=same_instant),
    ]
    forward = [item["request_id"] for item in project_recent_requests(events, limit=10)]
    backward = [
        item["request_id"] for item in project_recent_requests(reversed(events), limit=10)
    ]
    assert forward == backward == ["bbb", "aaa"]


def test_recent_requests_never_carry_prompt_or_feature_content():
    """Acceptance A13: no prompt text, and no content-derived features."""
    item = recent_request_item(make_event())
    for forbidden in (
        "routing_decisions",
        "pre_routing_features",
        "messages",
        "prompt",
        "content",
        "response",
    ):
        assert forbidden not in item
