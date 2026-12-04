"""The capability contract: config may not claim what the evidence does not list.

Phase 11's failure mode was never a wrong number. It was a *claim*: a
`capabilities:` flag set from a model's marketing name, read by the router as
though it had been measured. This test makes the dated evidence artifact the
only source of a `true` for the aliases it covers.

Scope, stated rather than implied: aliases the artifact does not cover are out
of scope here. They keep their own evidence history, and this test does not
invent a verdict for them either way. What it does forbid is a covered alias
claiming a capability that its own matrix does not list as SUPPORTED -- a
`false` or `unknown` claim is fine, because neither routes traffic.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "artifacts" / "phase11-capability-matrix-2026-12-03.md"
CONFIG = ROOT / "config" / "config.yaml"

# Capabilities the matrix has a column for. A column name is the config flag.
MATRIX_CAPABILITIES = ("streaming", "json", "tool_use", "long_context", "vision")


def _matrix() -> dict[str, dict[str, str]]:
    """Parse the artifact's table into {alias: {capability: outcome}}.

    The artifact is prose around one machine-readable table; this parser is
    deliberately strict so a reformatted table fails loudly instead of silently
    matching nothing and passing every claim.
    """
    text = MATRIX.read_text(encoding="utf-8")
    header: list[str] | None = None
    rows: dict[str, dict[str, str]] = {}
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if set("".join(cells)) <= set("- "):
            continue
        row = dict(zip(header, cells, strict=False))
        alias = row.get("alias", "")
        if not alias.startswith("`sabiroute-"):
            continue
        # The artifact carries other tables with an ``alias`` column (the list
        # of flags changed, for one). Only the capability matrix has a column
        # for every capability; anything else must not overwrite a real row.
        if not all(cap in header for cap in MATRIX_CAPABILITIES):
            continue
        name = alias.strip("`")
        rows[name] = {
            cap: row.get(cap, "").split(" / ")[0].strip()
            for cap in MATRIX_CAPABILITIES
            if cap in row
        }
    return rows


def _deployments() -> dict[str, dict[str, object]]:
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    found: dict[str, dict[str, object]] = {}
    for entry in config.get("model_list") or []:
        name = entry.get("model_name")
        if not isinstance(name, str):
            continue
        capabilities = entry.get("capabilities")
        if isinstance(capabilities, dict):
            found[name] = capabilities
    return found


def test_the_artifact_lists_every_covered_alias_and_capability() -> None:
    matrix = _matrix()
    assert matrix, "no alias rows parsed from the evidence artifact"
    assert len(matrix) >= 6, f"the matrix covers only {len(matrix)} aliases"
    for alias, cells in matrix.items():
        missing = [cap for cap in MATRIX_CAPABILITIES if cap not in cells]
        assert not missing, f"{alias} has no column for {missing}"


def test_no_covered_alias_claims_a_capability_the_matrix_does_not_support() -> None:
    matrix = _matrix()
    deployments = _deployments()
    violations: list[str] = []
    for alias, cells in matrix.items():
        declared = deployments.get(alias)
        if declared is None:
            violations.append(f"{alias}: in the matrix but absent from config")
            continue
        for cap in MATRIX_CAPABILITIES:
            if declared.get(cap) is True and cells.get(cap) != "SUPPORTED":
                violations.append(
                    f"{alias}.{cap} is true in config but "
                    f"{cells.get(cap)!r} in the 2026-12-03 matrix"
                )
    assert not violations, (
        "config claims capabilities the dated evidence does not support: "
        + "; ".join(violations)
    )


def test_the_matrix_states_the_threshold_it_tested_for_long_context() -> None:
    text = MATRIX.read_text(encoding="utf-8")
    assert re.search(r"~?12k", text), (
        "the long_context claim must carry the threshold it was tested at; "
        "'supports long context' without a number is the claim this artifact "
        "exists to stop"
    )
    assert "PELICAN-7741" in text, (
        "the recall needle is gone, so a pass no longer means the context was used"
    )


def test_the_matrix_names_the_aliases_it_did_not_cover() -> None:
    text = MATRIX.read_text(encoding="utf-8")
    for blocked in ("openai", "gemini", "together"):
        assert blocked in text, (
            f"sabiroute-{blocked} is unreachable and must be named as uncovered "
            "rather than omitted"
        )
