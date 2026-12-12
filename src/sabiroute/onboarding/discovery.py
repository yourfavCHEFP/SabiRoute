"""P-1 slices 1-2: model discovery (fixture or live), probe, reviewed apply.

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

from .live import (
    CapabilityLevel,
    ProbeResult,
    ProbeTransport,
    ProviderError,
    fetch_models,
    probe_model,
)

USAGE = """usage: sabiroute models discover [--input <models.json> | --live --base-url <url>]
                                 [--api-key <key>] [--probe] [--config <path>]
                                 [--json] [--apply --yes]

Read-only by default. Compares a provider /models listing (a fixture, or a
live fetch with --live) against the configured model_list and prints the
diff plus a proposed patch.

 --api-key-env <VAR> read the provider key from environment variable VAR
            (preferred; the key never appears in argv or JSON output).
 --help  print this usage and exit 0.
  --probe   send one minimal real request per new model; only a successful
            probe may label a model "verified". Costs a token per model.
  --apply   write the proposed patch to the config file, after taking a
            timestamped backup. Requires --yes; rolls back on any error.
"""


@dataclass(frozen=True)
class ModelDiff:
    """One model's relationship between upstream and config."""

    model: str
    status: str  # "new" | "unchanged" | "changed" | "removed"
    detail: str = ""
    capability: str = "unknown"

    def as_dict(self) -> dict[str, str]:
        return {
            "model": self.model,
            "status": self.status,
            "detail": self.detail,
            "capability": self.capability,
        }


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


def _proposed_patch(
    upstream: Sequence[str],
    configured: Mapping[str, str],
    api_base: str | None = None,
) -> str:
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
        if api_base:
            after.append(f"      api_base: {api_base}")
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


def _capability_of(
    capabilities: Mapping[str, CapabilityLevel | ProbeResult] | None,
    name: str,
) -> str:
    if not capabilities or name not in capabilities:
        return "unknown"
    value = capabilities[name]
    if isinstance(value, ProbeResult):
        return value.level.value
    return value.value


def _normalise_base(url: str) -> str:
    """Compare base URLs without a trailing slash or a case difference."""
    return url.strip().rstrip("/").lower()


def _first_api_base(config: Mapping[str, Any]) -> str | None:
    """The first configured ``litellm_params.api_base``, if any."""
    for entry in config.get("model_list") or []:
        if isinstance(entry, Mapping):
            params = entry.get("litellm_params") or {}
            if isinstance(params, Mapping):
                base = params.get("api_base")
                if isinstance(base, str) and base:
                    return base
    return None


def diff_models(
    upstream_payload: object,
    config: Mapping[str, Any],
    capabilities: Mapping[str, CapabilityLevel | ProbeResult] | None = None,
    base_url: str | None = None,
) -> DiscoveryReport:
    """Compare an upstream listing against config; never mutates either.

    ``base_url`` is the provider the listing came from. When it is known, a
    configured model pointing at a *different* ``api_base`` is ``changed``:
    that is a real field comparison, not a guess. Without it, a listing
    carries ids only, so nothing can be compared and no model is ``changed``.
    """
    upstream = _upstream_ids(upstream_payload)
    configured = _configured(config)
    diffs: list[ModelDiff] = []
    for name in upstream:
        capability = _capability_of(capabilities, name)
        if name not in configured:
            diffs.append(
                ModelDiff(
                    name,
                    "new",
                    "present upstream, absent from config",
                    capability=capability,
                )
            )
        elif (
            base_url
            and configured[name]
            and _normalise_base(configured[name]) != (_normalise_base(base_url))
        ):
            diffs.append(
                ModelDiff(
                    name,
                    "changed",
                    f"configured api_base {configured[name]} differs from {base_url}",
                    capability=capability,
                )
            )
        else:
            diffs.append(ModelDiff(name, "unchanged", capability=capability))
    for name in sorted(configured):
        if name not in upstream:
            diffs.append(
                ModelDiff(
                    name,
                    "removed",
                    "configured but absent upstream; not auto-deleted",
                    capability=_capability_of(capabilities, name),
                )
            )
    diffs.sort(key=lambda d: (d.status, d.model))
    return DiscoveryReport(
        diffs=diffs,
        patch=_proposed_patch(upstream, configured, api_base=_first_api_base(config)),
    )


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


#: Name fragments that make a capability guess worth recording as INFERRED.
#: A guess is never VERIFIED; only a successful probe is.
_INFERENCE_HINTS: tuple[tuple[str, str], ...] = (
    ("embed", "embeddings"),
    ("rerank", "rerank"),
    ("whisper", "audio-transcription"),
    ("tts", "audio-speech"),
    ("vision", "image-input"),
    ("vl", "image-input"),
    ("image", "image-generation"),
    ("code", "code"),
    ("coder", "code"),
)


def infer_capability(model: str) -> CapabilityLevel:
    """A name-based guess. INFERRED when the name says something, else UNKNOWN."""
    lowered = model.lower()
    for fragment, _label in _INFERENCE_HINTS:
        if fragment in lowered:
            return CapabilityLevel.INFERRED
    return CapabilityLevel.UNKNOWN


def infer_capability_label(model: str) -> str:
    """The human label behind ``infer_capability``; empty when unknown."""
    lowered = model.lower()
    for fragment, label in _INFERENCE_HINTS:
        if fragment in lowered:
            return label
    return ""


def derive_capabilities(
    upstream_ids: Sequence[str],
    probes: Mapping[str, ProbeResult] | None = None,
) -> dict[str, CapabilityLevel]:
    """Capability per model: a probe result wins, else the name heuristic."""
    out: dict[str, CapabilityLevel] = {}
    for name in upstream_ids:
        probed = (probes or {}).get(name)
        if probed is not None:
            out[name] = probed.level
        else:
            out[name] = infer_capability(name)
    return out


def probe_models(
    api_base: str,
    models: Sequence[str],
    *,
    api_key: str | None = None,
    transport: ProbeTransport | None = None,
) -> dict[str, ProbeResult]:
    """Probe each model in turn. A failure is recorded, never raised."""
    out: dict[str, ProbeResult] = {}
    for name in models:
        inferred = infer_capability(name) is CapabilityLevel.INFERRED
        out[name] = probe_model(
            api_base, name, api_key=api_key, transport=transport, inferred=inferred
        )
    return out


def run_models_discover(argv: Sequence[str]) -> int:
    """CLI entry: ``sabiroute models discover [--input <file> | --live ...]``."""
    import sys

    args = list(argv)
    if args and args[0] in ("--help", "-h"):
        print(USAGE)
        return 0
    if not args or args[0] != "discover":
        print(USAGE, file=sys.stderr)
        return 2
    rest = args[1:]
    input_path: str | None = None
    config_path: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    api_key_env: str | None = None
    as_json = False
    live = False
    do_probe = False
    do_apply = False
    confirmed = False
    i = 0
    while i < len(rest):
        token = rest[i]
        if token == "--input" and i + 1 < len(rest):
            input_path = rest[i + 1]
            i += 2
        elif token == "--config" and i + 1 < len(rest):
            config_path = rest[i + 1]
            i += 2
        elif token == "--base-url" and i + 1 < len(rest):
            base_url = rest[i + 1]
            i += 2
        elif token == "--api-key" and i + 1 < len(rest):
            api_key = rest[i + 1]
            i += 2
        elif token == "--api-key-env" and i + 1 < len(rest):
            api_key_env = rest[i + 1]
            i += 2
        elif token == "--json":
            as_json = True
            i += 1
        elif token == "--live":
            live = True
            i += 1
        elif token == "--probe":
            do_probe = True
            i += 1
        elif token == "--apply":
            do_apply = True
            i += 1
        elif token == "--yes":
            confirmed = True
            i += 1
        else:
            print(USAGE, file=sys.stderr)
            return 2
    if api_key and api_key_env:
        print("models discover: --api-key and --api-key-env are exclusive", file=sys.stderr)
        return 2
    if api_key_env:
        import os

        api_key = os.environ.get(api_key_env)
        if not api_key:
            print(
                f"models discover: environment variable {api_key_env!r} is not set", file=sys.stderr
            )
            return 2
    if live and input_path is not None:
        print("models discover: --live and --input are exclusive", file=sys.stderr)
        return 2
    if live and base_url is None:
        print("models discover: --live requires --base-url", file=sys.stderr)
        return 2
    if not live and input_path is None:
        print(USAGE, file=sys.stderr)
        return 2
    if do_apply and not confirmed:
        print("models discover: --apply requires --yes", file=sys.stderr)
        return 2
    if do_apply and config_path is None:
        print("models discover: --apply requires --config", file=sys.stderr)
        return 2
    try:
        if live:
            payload: object = fetch_models(base_url or "", api_key=api_key)
        else:
            payload = json.loads(Path(input_path or "").read_text(encoding="utf-8"))
        if config_path is not None:
            raw = Path(config_path).read_text(encoding="utf-8")
            import yaml

            config = yaml.safe_load(raw) or {}
        else:
            from ..config.loader import load_config

            config = load_config().model_dump()
        capabilities: dict[str, CapabilityLevel] | None = None
        if do_probe:
            if base_url is None:
                base_url = _first_api_base(config)
            if base_url is None:
                print("models discover: --probe needs --base-url", file=sys.stderr)
                return 2
            upstream = _upstream_ids(payload)
            configured = _configured(config)
            targets = [name for name in upstream if name not in configured]
            capabilities = derive_capabilities(
                upstream, probe_models(base_url, targets, api_key=api_key)
            )
        report = diff_models(payload, config, capabilities=capabilities, base_url=base_url)
    except (OSError, ValueError, json.JSONDecodeError, ProviderError) as exc:
        print(f"models discover: {exc}", file=sys.stderr)
        return 2
    if do_apply:
        from .apply import ApplyError, apply_patch

        try:
            written = apply_patch(config_path or "", report.patch)
        except ApplyError as exc:
            print(f"models discover: apply failed: {exc}", file=sys.stderr)
            return 1
        if as_json:
            print(json.dumps(report.as_dict(), indent=2, sort_keys=True))
        else:
            print(render_report(report))
        print(f"applied to {written}")
        return 0
    if as_json:
        document = report.as_dict()
        document["provider"] = {"api_base": base_url, "authenticated": bool(api_key)}
        print(json.dumps(document, indent=2, sort_keys=True))
    else:
        print(render_report(report))
    return 0
