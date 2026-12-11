"""P-1 (phase 50): automatic model onboarding.

Slice 1 compared an operator-fetched listing against the configured
``model_list`` and emitted a proposed patch. Slice 2 adds a live fetch, an
opt-in capability probe, and a reviewed apply that backs up and rolls back.

Nothing here influences routing. A provider is contacted only when the
caller asks (``--live`` / ``--probe``); config is written only with
``--apply --yes``.
"""

from .apply import ApplyError, apply_patch
from .discovery import (
    DiscoveryReport,
    ModelDiff,
    derive_capabilities,
    diff_models,
    infer_capability,
    probe_models,
    render_report,
    run_models_discover,
)
from .live import CapabilityLevel, ProbeResult, ProviderError, fetch_models, probe_model

__all__ = [
    "ApplyError",
    "CapabilityLevel",
    "DiscoveryReport",
    "ModelDiff",
    "ProbeResult",
    "ProviderError",
    "apply_patch",
    "derive_capabilities",
    "diff_models",
    "fetch_models",
    "infer_capability",
    "probe_model",
    "probe_models",
    "render_report",
    "run_models_discover",
]
