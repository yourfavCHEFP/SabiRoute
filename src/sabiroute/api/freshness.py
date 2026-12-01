"""One owner for the dashboard freshness contract.

Every admin read endpoint that feeds the console states two things on the
response itself:

``X-Snapshot-At``
    When this snapshot was produced, on the server's clock.
``X-Snapshot-Max-Age``
    How long, in seconds, the snapshot stays current.

The client displays the stated instant and measures elapsed time against the
stated max age. It never derives either from its own poll interval. That
split is the point: the server owns the *policy* (how old is too old), the
client owns the *measurement* (how long have I held this), so a skewed
browser clock cannot make a fresh panel look stale or a stale one look
fresh. Changing the console's poll frequency cannot silently change what
"stale" means for a panel, because the threshold is no longer in the client.

The metadata travels in headers rather than the body because
``GET /admin/health`` is keyed by deployment name. A ``since`` field in that
payload would collide with a deployment that happens to be called ``since``,
and the console reads deployment names verbatim.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Response

SNAPSHOT_AT_HEADER = "X-Snapshot-At"
SNAPSHOT_MAX_AGE_HEADER = "X-Snapshot-Max-Age"

#: The console polls health every 15s. Two intervals is the point at which a
#: figure stops describing the present.
HEALTH_MAX_AGE_SECONDS = 30

#: The usage ledger rolls once a calendar day; a minute-old aggregate is still
#: a current reading of the same day.
USAGE_MAX_AGE_SECONDS = 60

#: The recent-request ring is process-local and grows with traffic, so it goes
#: out of date faster than the daily aggregate does.
RECENT_MAX_AGE_SECONDS = 15

#: Cumulative counters since process start. They move only when a request is
#: served, so a couple of poll intervals still describes the present.
COUNTER_MAX_AGE_SECONDS = 30

#: Rolling aggregates (per-model latency, per-model usage totals). They are
#: derived over a window rather than incremented, so they change more slowly
#: than the counters the same traffic also produces.
AGGREGATE_MAX_AGE_SECONDS = 60

#: Lifecycle capability flags. They follow configuration, not traffic, so the
#: only thing that makes them wrong is a config change -- but the console
#: enables Restart and Shut down from them, so they are re-read every poll and
#: must not be allowed to age indefinitely.
CAPABILITIES_MAX_AGE_SECONDS = 60


def declare_freshness(response: Response, max_age_seconds: int) -> None:
    """Stamp the response with when it was produced and how long it stays good."""
    produced = datetime.now(UTC).isoformat(timespec="seconds")
    response.headers[SNAPSHOT_AT_HEADER] = produced
    response.headers[SNAPSHOT_MAX_AGE_HEADER] = str(int(max_age_seconds))
