"""Host contracts available to the SabiCrew harness plane.

The harness implementation consumes a small set of gateway-owned value
types. Centralising those imports keeps the physical plugin-extraction
boundary auditable (and, eventually, severable) in one module instead of
spread across seats, telemetry, conformance, and supervisor code.

These are deliberately re-exports, not copies: key/budget/evidence types
must retain identity with the gateway's own types so host stores, issuers,
and evidence providers interoperate without adapters.
"""

from __future__ import annotations

from collections.abc import Sequence

from ..config.models import HarnessPlaneSettings
from ..evidence import CapabilityEvidence, CapabilityResolution, EvidenceRecord
from ..security.keys import ApiKeyBudget, ApiKeyRateLimit, ApiKeyRecord

__all__ = [
    "ApiKeyBudget",
    "ApiKeyRateLimit",
    "ApiKeyRecord",
    "CapabilityEvidence",
    "CapabilityResolution",
    "EvidenceRecord",
    "HarnessPlaneSettings",
    "run_seat_cli",
]


def run_seat_cli(argv: Sequence[str] | None = None) -> int:
    """Run the host ``seat`` CLI handler.

    This is the plugin's command surface. The import is lazy: ``seat_cli``
    itself imports this package, so a module-level import would cycle.
    Keeping the single gateway reachability point here means physical
    extraction severs only this module.
    """
    from ..seat_cli import run

    return run(argv)
