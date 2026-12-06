"""TBR-01 — read-only rankings over recorded capability probes.

This module never calls a provider, reads a credential, changes config or
influences routing. It turns a probe JSON document into a deterministic table.
A cell that says ``NO_CREDENTIAL`` means *unprobed*, not unsupported: the
distinction is the point of this module.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SUPPORTED = "SUPPORTED"
NO_CREDENTIAL = "NO_CREDENTIAL"

USAGE = "Usage: sabiroute free-tiers --input PATH"


@dataclass(frozen=True, slots=True)
class AliasRank:
    """One alias's observed capability coverage."""

    alias: str
    score: int
    supported: tuple[str, ...]
    state: str = "ranked"


def _outcome(cell: Any) -> str:
    if isinstance(cell, dict):
        return str(cell.get("outcome", ""))
    return str(cell)


def rank_from_probe(payload: Any) -> tuple[list[AliasRank], list[str]]:
    """Return (ranked aliases, unprobed aliases) from one probe document.

    Raises ``ValueError`` on a document that is not a completed probe, so a
    partial or failed run can never be presented as a ranking.
    """
    if not isinstance(payload, dict) or payload.get("verdict") != "PROBED":
        raise ValueError("not a completed capability probe")
    matrix = payload.get("matrix")
    if not isinstance(matrix, dict):
        raise ValueError("probe has no capability matrix")
    ranked: list[AliasRank] = []
    unprobed: list[str] = []
    for alias, cells in matrix.items():
        if not isinstance(alias, str) or not isinstance(cells, dict):
            raise ValueError("malformed capability matrix")
        outcomes = {str(k): _outcome(v) for k, v in cells.items()}
        if NO_CREDENTIAL in outcomes.values():
            unprobed.append(alias)
            continue
        supported = tuple(sorted(k for k, v in outcomes.items() if v == SUPPORTED))
        ranked.append(AliasRank(alias=alias, score=len(supported), supported=supported))
    ranked.sort(key=lambda row: (-row.score, row.alias))
    return ranked, sorted(unprobed)


def render(ranked: list[AliasRank], unprobed: list[str]) -> str:
    """Deterministic, secret-free text table."""
    lines = ["alias supported capabilities"]
    for row in ranked:
        detail = ",".join(row.supported) or "-"
        lines.append(f"{row.alias} {row.score} {detail}")
    if unprobed:
        lines.append("unprobed: " + ",".join(unprobed))
    return "\n".join(lines)


def run_free_tiers(argv: list[str]) -> int:
    """CLI entry point. Reads one file, writes nothing."""
    if len(argv) != 2 or argv[0] != "--input":
        print(USAGE, file=sys.stderr)
        return 2
    try:
        payload = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        ranked, unprobed = rank_from_probe(payload)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"free-tiers: {exc}", file=sys.stderr)
        return 2
    print(render(ranked, unprobed))
    return 0


__all__ = ["AliasRank", "USAGE", "rank_from_probe", "render", "run_free_tiers"]
