"""FS-007 H0: the harness manifest plane.

A *harness manifest* is declarative YAML data that teaches SabiRoute how to
connect one coding harness to the gateway. This package holds the format-1
model, the validator, the registry loader and the JSON Schema export. The
normative specification is
``docs/planning/harness-plane/HARNESS_MANIFEST_SPEC_v1.md``.

Nothing here executes a harness, renders a file, issues a key or touches the
network. Seat keys, isolation and the change journal are later milestones
(H1/H2); see ``docs/planning/reports/PHASE29-2026-12-05.md`` for the boundary
of what these modules actually enforce.
"""

from __future__ import annotations

from .errors import HarnessManifestError, ManifestLoadError, ManifestValidationError
from .loader import ManifestRegistry, load_manifest, load_registry
from .model import (
    PROTOCOL_KINDS,
    PROTOCOLS,
    TEMPLATE_VARIABLES,
    HarnessManifest,
    parse_argv,
    template_variables,
)
from .render import (
    Journal,
    RenderRefused,
    RenderResult,
    SeatContext,
    atomic_write,
    render_manifest,
    render_text,
    resolve_target,
    seat_environment,
)
from .schema import MANIFEST_SCHEMA, export_schema
from .validator import EXTRA_RULES, validate_manifest

__all__ = [
    "EXTRA_RULES",
    "MANIFEST_SCHEMA",
    "PROTOCOLS",
    "PROTOCOL_KINDS",
    "TEMPLATE_VARIABLES",
    "HarnessManifest",
    "HarnessManifestError",
    "ManifestLoadError",
    "ManifestRegistry",
    "Journal",
    "ManifestValidationError",
    "RenderRefused",
    "RenderResult",
    "SeatContext",
    "atomic_write",
    "export_schema",
    "render_manifest",
    "render_text",
    "resolve_target",
    "seat_environment",
    "load_manifest",
    "load_registry",
    "parse_argv",
    "template_variables",
    "validate_manifest",
]
