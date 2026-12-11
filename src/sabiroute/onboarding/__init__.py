"""P-1 (phase 50): automatic model onboarding, read-only discovery.

This package never calls a provider, reads a credential, writes config or
influences routing. It compares a provider's ``/models`` listing against the
configured ``model_list`` and emits a proposed patch for the owner to review.
"""

from .discovery import (
    DiscoveryReport,
    ModelDiff,
    diff_models,
    render_report,
    run_models_discover,
)

__all__ = [
    "DiscoveryReport",
    "ModelDiff",
    "diff_models",
    "render_report",
    "run_models_discover",
]
