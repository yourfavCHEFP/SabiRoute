"""FS-002: signed event webhooks.

The load-bearing test here is ``test_emit_never_performs_io``: if delivery
ever became synchronous, a slow receiver would slow a model request. The
mutation that must break it is calling ``drain()`` from ``emit``.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import pytest

from sabiroute.config.models import (
    SabiRouteConfig,
    WebhookEndpointConfig,
    WebhooksConfig,
)
from sabiroute.config.validation import ConfigValidationError, validate_config
from sabiroute.monitoring.webhooks import (
    DEAD,
    DELIVERED,
    RETRYING,
    WebhookConfigError,
    WebhookDispatcher,
    classify_exception,
    classify_status,
    disabled_dispatcher,
    signature_header,
)


def _endpoint(**overrides: Any) -> WebhookEndpointConfig:
    payload: dict[str, Any] = {
        "name": "ops",
        "url": "https://hooks.example.com/sabiroute",
        "secret_env": "SABIROUTE_TEST_WEBHOOK_SECRET",
        "events": ("request.failed", "budget.exhausted", "deployment.cooldown"),
    }
    payload.update(overrides)
    return WebhookEndpointConfig(**payload)


def _dispatcher(**overrides: Any) -> WebhookDispatcher:
    config = WebhooksConfig(
        enabled=overrides.pop("enabled", True),
        endpoints=(_endpoint(**overrides.pop("endpoint", {})),),
        max_attempts=overrides.pop("max_attempts", 4),
        queue_capacity=overrides.pop("queue_capacity", 1000),
        **overrides,
    )
    return WebhookDispatcher(
        config=config,
        _resolve_secret=lambda _name: "shhh-test-secret",
        retry_backoff_seconds=0.0,
    )


# -- signature -----------------------------------------------------------


def test_signature_is_sha256_of_the_exact_bytes() -> None:
    body = b'{"event":"request.failed"}'
    header = signature_header("secret", body)
    assert header.startswith("sha256=")
    assert len(header) == len("sha256=") + 64
    # A different body must produce a different signature: the signature is
    # over the bytes sent, not over a canonicalised payload.
    assert signature_header("secret", body + b" ") != header


def test_signature_is_verifiable_by_a_receiver() -> None:
    import hashlib
    import hmac

    body = b"payload"
    expected = hmac.new(b"k", body, hashlib.sha256).hexdigest()
    assert signature_header("k", body) == f"sha256={expected}"


# -- configuration -------------------------------------------------------


def _config(**webhook_overrides: Any) -> SabiRouteConfig:
    raw: dict[str, Any] = {
        "model_list": [
            {
                "model_name": "primary",
                "litellm_params": {"model": "openai/gpt-4o-mini"},
            }
        ],
        "webhooks": webhook_overrides,
    }
    return SabiRouteConfig.from_mapping(raw)


def test_a_literal_secret_is_a_configuration_error() -> None:
    # extra="forbid": a literal secret cannot be admitted by any code path.
    with pytest.raises(Exception) as excinfo:
        _config(
            endpoints=[
                {
                    "name": "ops",
                    "url": "https://example.com/h",
                    "secret": "literal-should-be-rejected",
                    "events": ["request.failed"],
                }
            ]
        )
    assert "secret" in str(excinfo.value)


def test_plain_http_endpoint_is_rejected() -> None:
    config = _config(
        enabled=True,
        endpoints=[
            {
                "name": "ops",
                "url": "http://example.com/h",
                "secret_env": "SABIROUTE_WEBHOOK_SECRET",
                "events": ["request.failed"],
            }
        ],
    )
    with pytest.raises(ConfigValidationError) as excinfo:
        validate_config(config)
    assert "https" in str(excinfo.value)


def test_unknown_event_name_is_rejected() -> None:
    config = _config(
        enabled=True,
        endpoints=[
            {
                "name": "ops",
                "url": "https://example.com/h",
                "secret_env": "SABIROUTE_WEBHOOK_SECRET",
                "events": ["request.failed", "request.succeeded"],
            }
        ],
    )
    with pytest.raises(ConfigValidationError) as excinfo:
        validate_config(config)
    assert "request.succeeded" in str(excinfo.value)


def test_enabled_without_endpoints_is_rejected() -> None:
    with pytest.raises(ConfigValidationError):
        validate_config(_config(enabled=True))


def test_a_missing_secret_environment_variable_fails_construction() -> None:
    with pytest.raises(WebhookConfigError):
        WebhookDispatcher(
            config=WebhooksConfig(enabled=True, endpoints=(_endpoint(),)),
            _resolve_secret=lambda _name: None,
        )


# -- the request path ----------------------------------------------------


def test_a_disabled_dispatcher_records_nothing() -> None:
    dispatcher = _dispatcher(enabled=False)
    dispatcher.emit("request.failed", request_id="r-1")
    assert dispatcher.snapshot()["emitted"] == {}
    assert dispatcher.snapshot()["queue_depth"] == 0


def test_emit_never_performs_io() -> None:
    """The off-path property: emit is a deque append, never a delivery.

    A receiver that would block is never consulted, so the time emit takes
    cannot depend on it. Mutating emit to await delivery breaks this.
    """
    calls: list[bytes] = []

    def blocking_send(url: str, body: bytes, headers: Any) -> int:
        calls.append(body)
        time.sleep(0.5)
        return 200

    dispatcher = _dispatcher()
    dispatcher._send = blocking_send

    started = time.perf_counter()
    for index in range(50):
        dispatcher.emit("request.failed", request_id=f"r-{index}")
    elapsed = time.perf_counter() - started

    assert elapsed < 0.1, f"emit took {elapsed:.3f}s; delivery leaked onto the caller"
    assert calls == []
    assert dispatcher.snapshot()["queue_depth"] == 50


def test_unsubscribed_events_are_not_queued() -> None:
    dispatcher = _dispatcher(endpoint={"events": ("request.failed",)})
    dispatcher.emit("deployment.cooldown", deployment="primary")
    assert dispatcher.snapshot()["queue_depth"] == 0


# -- delivery ------------------------------------------------------------


def _drain(dispatcher: WebhookDispatcher) -> int:
    return asyncio.run(dispatcher.drain())


def _state_for(dispatcher: WebhookDispatcher, event: str) -> dict[str, Any]:
    """The delivery state for one event, selected by name.

    Deliveries are ordered by (endpoint, event), so indexing [0] would pick
    ``budget.exhausted`` for a ``request.failed`` emit.
    """

    for endpoint in dispatcher.snapshot()["endpoints"]:
        for delivery in endpoint["deliveries"]:
            if delivery["event"] == event:
                return delivery
    raise AssertionError(f"no delivery state recorded for {event}")


def test_delivery_signs_the_exact_body() -> None:
    seen: dict[str, Any] = {}

    def send(url: str, body: bytes, headers: Any) -> int:
        seen.update(url=url, body=body, headers=dict(headers))
        return 204

    dispatcher = _dispatcher()
    dispatcher._send = send
    dispatcher.emit("request.failed", request_id="r-1", status=503)
    assert _drain(dispatcher) == 1

    assert seen["url"] == "https://hooks.example.com/sabiroute"
    assert seen["headers"]["X-SabiRoute-Event"] == "request.failed"
    assert seen["headers"]["X-SabiRoute-Signature"] == signature_header(
        "shhh-test-secret", seen["body"]
    )
    payload = json.loads(seen["body"])
    assert payload["event"] == "request.failed"
    assert payload["request_id"] == "r-1"
    assert payload["status"] == 503
    assert dispatcher.snapshot()["delivered"] == {"request.failed": 1}


def test_retry_then_success() -> None:
    attempts: list[int] = []

    def send(url: str, body: bytes, headers: Any) -> int:
        attempts.append(1)
        return 503 if len(attempts) < 3 else 200

    dispatcher = _dispatcher()
    dispatcher._send = send
    dispatcher.emit("request.failed", request_id="r-1")
    _drain(dispatcher)

    state = _state_for(dispatcher, "request.failed")
    assert len(attempts) == 3
    assert state["status"] == DELIVERED
    assert state["error_class"] is None


def test_exhausted_retries_end_dead_with_a_named_class() -> None:
    def send(url: str, body: bytes, headers: Any) -> int:
        return 503

    dispatcher = _dispatcher()
    dispatcher._send = send
    dispatcher.emit("request.failed", request_id="r-1")
    _drain(dispatcher)

    state = _state_for(dispatcher, "request.failed")
    assert state["status"] == DEAD
    assert state["error_class"] == "http_5xx"
    assert state["attempts"] == 4


def test_a_timeout_is_classified_not_swallowed() -> None:
    import httpx

    def send(url: str, body: bytes, headers: Any) -> int:
        raise httpx.ReadTimeout("slow receiver")

    dispatcher = _dispatcher(max_attempts=1)
    dispatcher._send = send
    dispatcher.emit("request.failed", request_id="r-1")
    _drain(dispatcher)

    state = _state_for(dispatcher, "request.failed")
    assert state["status"] == DEAD
    assert state["error_class"] == "timeout"


def test_overflow_drops_the_oldest_and_counts_it() -> None:
    dispatcher = _dispatcher(queue_capacity=3)
    for index in range(6):
        dispatcher.emit("request.failed", request_id=f"r-{index}")

    snapshot = dispatcher.snapshot()
    assert snapshot["queue_depth"] == 3
    assert snapshot["dropped"] == 3
    assert snapshot["emitted"] == {"request.failed": 6}

    # The surviving three are the newest ones.
    bodies: list[dict[str, Any]] = []

    def send(url: str, body: bytes, headers: Any) -> int:
        bodies.append(json.loads(body))
        return 200

    dispatcher._send = send
    _drain(dispatcher)
    assert [body["request_id"] for body in bodies] == ["r-3", "r-4", "r-5"]


# -- redaction -----------------------------------------------------------


def test_payloads_carry_no_prompt_or_response_text() -> None:
    captured: list[bytes] = []

    def send(url: str, body: bytes, headers: Any) -> int:
        captured.append(body)
        return 200

    dispatcher = _dispatcher()
    dispatcher._send = send
    dispatcher.emit(
        "request.failed",
        request_id="r-1",
        deployment="primary",
        status=503,
        failure_class="server",
        protocol="chat_completions",
    )
    _drain(dispatcher)

    payload = json.loads(captured[0])
    assert set(payload) == {
        "event",
        "at",
        "request_id",
        "deployment",
        "status",
        "failure_class",
        "protocol",
    }
    for forbidden in ("prompt", "messages", "content", "response", "body"):
        assert forbidden not in payload


# -- classification ------------------------------------------------------


def test_classification_never_returns_an_unknown_class() -> None:
    assert classify_status(404) == "http_4xx"
    assert classify_status(503) == "http_5xx"
    assert classify_exception(RuntimeError("boom")) == "network"
    assert classify_exception(TimeoutError()) == "timeout"


def test_retrying_is_distinct_from_dead() -> None:
    assert RETRYING != DEAD != DELIVERED


def test_disabled_dispatcher_is_inert() -> None:
    dispatcher = disabled_dispatcher()
    assert dispatcher.enabled is False
    dispatcher.emit("request.failed")
    assert dispatcher.snapshot()["enabled"] is False
    assert dispatcher.snapshot()["endpoints"] == []
