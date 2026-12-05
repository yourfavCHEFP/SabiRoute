"""Every finalize call site that settles a cost must also pass its labels.

The defect r1 rejected on was not a wrong answer in the resolver; it was a call
site that computed a cost and stored it without provenance. A real-request test
only pins the sites it happens to exercise, so this walks the source instead and
fails if any ``finish(...)`` call passes ``actual_cost=`` without
``cost_fields=``.

``_cancelled_finish`` is exempt by design: a cancelled request settles no cost,
so it passes neither.
"""

from __future__ import annotations

import ast
import pathlib

SOURCE = (
    pathlib.Path(__file__).resolve().parents[1]
    / "src"
    / "sabiroute"
    / "api"
    / "completions.py"
)


def _finish_call_sites() -> list[ast.Call]:
    tree = ast.parse(SOURCE.read_text())
    sites = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"finish", "_finish"}:
                sites.append(node)
    return sites


def test_every_settling_finish_site_passes_cost_fields() -> None:
    sites = _finish_call_sites()
    assert sites, "no finish() call sites found; the walker is broken"

    offenders = []
    for site in sites:
        keywords = {kw.arg: kw.value for kw in site.keywords if kw.arg}
        # ``actual_cost=None`` settles nothing, so it needs no labels.
        settles = "actual_cost" in keywords and not (
            isinstance(keywords["actual_cost"], ast.Constant)
            and keywords["actual_cost"].value is None
        )
        labels = "cost_fields" in keywords
        if settles and not labels:
            offenders.append(f"line {site.lineno}")

    assert not offenders, (
        "finish() call sites compute a cost but pass no provenance: "
        + ", ".join(offenders)
        + " -- a cost with no labels is the defect this feature removes"
    )
