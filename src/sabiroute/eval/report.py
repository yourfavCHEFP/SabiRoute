"""Report rendering and storage (FS-012 §3, §5).

Two rules shape this module:

* every rendering shows ``evidence: synthetic``, so a report cannot be quoted
  as production evidence by dropping a header;
* routes are listed in the order they were run and never sorted by pass rate.
  The report gives a reader numbers; it does not give them a ranking.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

#: Where runs are written. Git-ignored: a report is an artefact of a run, not
#: source. The corpus it names is the reviewable part.
RUNS_DIR = Path(".sabiroute") / "eval" / "runs"


def _rate(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _ms(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0f}ms"


def render_report(report: dict[str, Any]) -> str:
    """Render a report as text. Never ranks, never omits the evidence line."""
    lines = [
        f"shadow evaluation {report['run_id']}",
        f"evidence: {report['evidence']}",
        f"corpus: {report['corpus']} ({report['corpus_cases']} cases)",
        f"corpus_sha256: {report['corpus_sha256']}",
        f"started_at: {report['started_at']}",
    ]
    if report.get("truncated"):
        lines.append(
            f"TRUNCATED at {report.get('truncation_reason')}: "
            f"{report.get('unrun_cases')} case(s) not run"
        )
    lines.append("")
    header = (
        f"{'route':<24} {'cases':>5} {'pass':>5} {'fail':>5} {'unk':>4} "
        f"{'denom':>5} {'rate':>7} {'cost':>10} {'p50':>8} {'p95':>8}"
    )
    lines.append(header)
    lines.append("-" * len(header))
    for row in report["routes"]:
        lines.append(
            f"{row['route']:<24} {row['cases']:>5} {row['passed']:>5} "
            f"{row['failed']:>5} {row['unknown']:>4} {row['denominator']:>5} "
            f"{_rate(row['pass_rate']):>7} {row['cost_usd']:>10.4f} "
            f"{_ms(row['latency_p50_ms']):>8} {_ms(row['latency_p95_ms']):>8}"
        )
    lines.append("")
    lines.append(
        "unknown cases are excluded from the pass-rate denominator; "
        "a route with no evaluable case reports n/a, never 0%."
    )
    lines.append(
        "this report does not rank routes: pass rate, cost and latency are "
        "reported separately for a human to weigh."
    )
    return "\n".join(lines)


def write_run(report: dict[str, Any], root: Path | None = None) -> Path:
    """Write ``<root>/<run_id>.json`` and its per-case file; return the path."""
    base = (root or RUNS_DIR) / str(report["run_id"])
    base.mkdir(parents=True, exist_ok=True)
    path = base / "report.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (base / "cases.jsonl").write_text(
        "".join(json.dumps(case, sort_keys=True) + "\n" for case in report["cases"])
    )
    return path


def load_run(run_id: str, root: Path | None = None) -> dict[str, Any]:
    """Read a stored run, or raise ``FileNotFoundError``.

    F43-2: a run_id is a single path component. Anything carrying a separator
    or a ``..`` segment is refused here rather than silently resolving
    outside the runs directory.
    """
    if not run_id or Path(run_id).name != run_id or run_id in {".", ".."}:
        raise ValueError(f"invalid run_id: {run_id!r}")
    path = (root or RUNS_DIR) / run_id / "report.json"
    loaded: dict[str, Any] = json.loads(path.read_text())
    return loaded


def compare_corpora(left: dict[str, Any], right: dict[str, Any]) -> str:
    """State whether two reports are comparable, showing both digests (§5)."""
    same = left["corpus_sha256"] == right["corpus_sha256"]
    verdict = (
        "same corpus"
        if same
        else "DIFFERENT CORPORA -- pass rates are not comparable"
    )
    return (
        f"{left['run_id']}: {left['corpus']} {left['corpus_sha256']}\n"
        f"{right['run_id']}: {right['corpus']} {right['corpus_sha256']}\n"
        f"{verdict}"
    )
