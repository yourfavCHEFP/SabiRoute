"""What may be queued (FS-013 §1, §6).

Every refusal here returns a stable code and leaves the caller's original
error untouched. The queue is allowed to say "no"; it is never allowed to say
"yes" on the caller's behalf about something that cannot be replayed honestly.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Refusal codes, in the order the spec's failure table lists them.
QUEUE_FULL = "queue_full"
BODY_TOO_LARGE = "body_too_large"
IDEMPOTENCY_KEY_REQUIRED = "idempotency_key_required"
STREAM_NOT_QUEUEABLE = "stream_not_queueable"
TOOL_CALLS_NOT_REPLAY_SAFE = "tool_calls_not_replay_safe"


@dataclass(frozen=True, slots=True)
class Eligibility:
    """The facts the gate needs, gathered by the caller."""

    idempotency_key: str | None
    stream: bool
    has_tool_calls: bool
    replay_safe: bool
    body_bytes: int


def check_eligibility(
    request: Eligibility,
    *,
    max_body_bytes: int,
    max_entries: int,
    current_entries: int,
) -> str | None:
    """Return the refusal code, or ``None`` when the request may be queued."""
    if current_entries >= max_entries:
        return QUEUE_FULL
    if request.body_bytes > max_body_bytes:
        return BODY_TOO_LARGE
    if not request.idempotency_key:
        # Without a key, replay cannot be deduplicated, so replay would be a
        # guess about how many times the user meant to ask (D-2).
        return IDEMPOTENCY_KEY_REQUIRED
    if request.stream:
        # The caller is gone by the time a stream could be replayed (D-3).
        return STREAM_NOT_QUEUEABLE
    if request.has_tool_calls and not request.replay_safe:
        # Tool calls have side effects; replaying them is the client's call
        # to make, explicitly (D-4).
        return TOOL_CALLS_NOT_REPLAY_SAFE
    return None
