"""P-1 slice 1: read-only model discovery and a proposed config patch.

The input is a provider ``/models`` listing (a JSON document the operator
fetched, or a fixture). The output is a diff against the configured
``model_list`` plus a unified diff of the proposed additions. Nothing here
writes config, calls a provider, or touches routing.

Honesty rules (P-1 §1-§2):

- A model present upstream but absent from config is ``new``.
- A model present in both is ``unchanged``. ``changed`` is reserved for
  slice 2: a listing carries ids only, so no field can be compared yet.
- A model present in config but absent upstream is ``removed`` and is never
  auto-deleted — the patch only ever *adds*.
- Capability metadata is ``inferred`` from the model name; it is never
  ``verified`` without a probe (slice 2).
"""

from __future__ import annotations

import difflib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

USAGE = """usage: sabiroute models discover --input <models.json> [--config <path>] [--json]

Read-only. Compares a provider /models listing against the configured
model_list and prints the diff plus a proposed patch. Never writes config.
"""


@dataclass(frozen=True)
class ModelDiff:
    """One model's relationship between upstream and config."""

    model: str
    status: str  # "new" | "unchanged" | "changed" | "removed"
    detail: str = ""

    def as_dict(self) -> dict[str, str]:
        return {"model": self.model, "status": self.status, "detail": self.detail}


@dataclass
class DiscoveryReport:
    """The full diff plus the proposed patch text."""

    diffs: list[ModelDiff] = field(default_factory=list)
    patch: str = ""

    def counts(self) -> dict[str, int]:
        out = {"new": 0, "unchanged": 0, "changed": 0, "removed": 0}
        for diff in self.diffs:
            out[diff.status] = out.get(diff.status, 0) + 1
        return out

    def as_dict(self) -> dict[str, Any]:
        return {
            "counts": self.counts(),
            "models": [diff.as_dict() for diff in self.diffs],
            "patch": self.patch,
        }


def _upstream_ids(payload: object) -> list[str]:
    """Extract model ids from an OpenAI-shaped ``{"data": [{"id": ...}]}``."""
    if not isinstance(payload, Mapping):
        raise ValueError("models listing must be a JSON object")
    data = payload.get("data")
    if not isinstance(data, list):
        raise ValueError("models listing must carry a 'data' array")
    ids: list[str] = []
    for row in data:
        if isinstance(row, Mapping) and isinstance(row.get("id"), str):
            ids.append(row["id"])
    return sorted(set(ids))


def _configured(config: Mapping[str, Any]) -> dict[str, str]:
    """Map configured ``model_name`` -> ``api_base`` (empty when unset)."""
    out: dict[str, str] = {}
    rows = config.get("model_list") or []
    if not isinstance(rows, list):
        return out
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        name = row.get("model_name")
        if not isinstance(name, str):
            continue
        params = row.get("litellm_params") or {}
        base = params.get("api_base") if isinstance(params, Mapping) else None
        out[name] = base if isinstance(base, str) else ""
    return out


def _proposed_patch(upstream: Sequence[str], configured: Mapping[str, str]) -> str:
    """A unified diff that only *adds* missing model_list rows."""
    if not upstream:
        return ""
    before = ["model_list:"]
    for name in sorted(configured):
        before.append(f"  - model_name: {name}")
    after = list(before)
    for name in upstream:
        if name in configured:
            continue
        after.append(f"  - model_name: {name}")
        after.append("    litellm_params:")
        after.append(f"      model: {name}")
    if after == before:
        return ""
    return "".join(
        difflib.unified_diff(
            [line + "\n" for line in before],
            [line + "\n" for line in after],
            fromfile="config/config.yaml (current)",
            tofile="config/config.yaml (proposed)",
        )
    )


def diff_models(upstream_payload: object, config: Mapping[str, Any]) -> DiscoveryReport:
    """Compare an upstream listing against config; never mutates either."""
    upstream = _upstream_ids(upstream_payload)
    configured = _configured(config)
    diffs: list[ModelDiff] = []
    for name in upstream:
        if name not in configured:
            diffs.append(ModelDiff(name, "new", "present upstream, absent from config"))
        else:
            diffs.append(ModelDiff(name, "unchanged"))
    for name in sorted(configured):
        if name not in upstream:
            diffs.append(
                ModelDiff(name, "removed", "configured but absent upstream; not auto-deleted")
            )
    diffs.sort(key=lambda d: (d.status, d.model))
    return DiscoveryReport(diffs=diffs, patch=_proposed_patch(upstream, configured))


def render_report(report: DiscoveryReport) -> str:
    """Human-readable text: counts, one line per model, then the patch."""
    counts = report.counts()
    lines = [
        "MODEL DISCOVERY (read-only)",
        f"new={counts['new']} changed={counts['changed']} "
        f"removed={counts['removed']} unchanged={counts['unchanged']}",
    ]
    for diff in report.diffs:
        suffix = f" - {diff.detail}" if diff.detail else ""
        lines.append(f"{diff.status:<9} {diff.model}{suffix}")
    if report.patch:
        lines.append("")
        lines.append("PROPOSED PATCH (review and apply by hand; nothing was written)")
        lines.extend(report.patch.rstrip("\n").splitlines())
    else:
        lines.append("no patch: config already matches the listing")
    return "\n".join(lines)


def run_models_discover(argv: Sequence[str]) -> int:
    """CLI entry: ``sabiroute models discover --input <file> [--config <path>]``."""
    import sys

    args = list(argv)
    if not args or args[0] != "discover":
        print(USAGE, file=sys.stderr)
        return 2
    rest = args[1:]
    input_path: str | None = None
    config_path: str | None = None
    as_json = False
    i = 0
    while i < len(rest):
        token = rest[i]
        if token == "--input" and i + 1 < len(rest):
            input_path = rest[i + 1]
            i += 2
        elif token == "--config" and i + 1 < len(rest):
            config_path = rest[i + 1]
            i += 2
        elif token == "--json":
            as_json = True
            i += 1
        else:
            print(USAGE, file=sys.stderr)
            return 2
    if input_path is None:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        payload = json.loads(Path(input_path).read_text(encoding="utf-8"))
        if config_path is not None:
            raw = Path(config_path).read_text(encoding="utf-8")
            import yaml

            config = yaml.safe_load(raw) or {}
        else:
            from ..config.loader import load_config

            config = load_config().model_dump()
        report = diff_models(payload, config)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"models discover: {exc}", file=sys.stderr)
        return 2
    if as_json:
        print(json.dumps(report.as_dict(), indent=2, sort_keys=True))
    else:
        print(render_report(report))
    return 0


__all__ = [
    "DiscoveryReport",
    "ModelDiff",
    "USAGE",
    "diff_models",
    "render_report",
    "run_models_discover",
]
