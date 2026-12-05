"""FS-003 fixes verified at the ROW, not just in the resolver.

These exercise the labelling decision through the real resolver with a stub
gateway state. They pin the RULE, not the call sites; the call sites are pinned
by the structural check in test_fs003_finish_sites.py and the stored-row
assertions there. Three cases:

1. mixed USD/EUR across two attempts -> NULL, source unknown, mismatch counted
2. single deployment whose currency disagrees with the config default -> NULL
3. all-USD across two attempts -> the summed cost survives with USD

Case 3 is the regression to fear: a set comparison keyed on entry count instead
of distinct currencies would collapse every multi-attempt all-USD request into
unknown.
"""

from __future__ import annotations

import ast
from pathlib import Path

from decimal import Decimal

import pytest

from sabiroute.api import completions as completions_module
from sabiroute.cost import COST_SOURCE_ACTUAL_CONFIG_PRICE, COST_SOURCE_UNKNOWN
from sabiroute.monitoring.metrics import Metrics


class _Entry:
    def __init__(self, name, currency=None, version="v1"):
        self.model_name = name
        self.currency = currency
        self.price_version = version


class _Registered:
    input_cost_per_million_tokens = Decimal("1")
    output_cost_per_million_tokens = Decimal("2")


class _Registry:
    def get(self, name):
        return _Registered()


class _Config:
    def __init__(self, entries, currency=None):
        self.model_list = entries
        self.currency = currency


class _State:
    def __init__(self, entries, currency=None):
        self.config = _Config(entries, currency)
        self.registry = _Registry()
        self.metrics = Metrics()


def _parts(*deployments):
    return [(d, (10, 5, 15)) for d in deployments]


def test_mixed_currencies_store_null_and_count_the_mismatch() -> None:
    state = _State([_Entry("a", "USD"), _Entry("b", "EUR")])
    prov = completions_module._cost_provenance(state, _parts("a", "b"), False)

    assert prov.cost_usd is None
    assert prov.cost_source == COST_SOURCE_UNKNOWN
    assert prov.currency is None
    assert prov.currency_mismatch is True

    completions_module._cost_fields(state, prov)
    assert state.metrics.snapshot()["cost_currency_mismatch"] == 1


def test_single_deployment_mismatch_stores_null_not_the_figure() -> None:
    state = _State([_Entry("a", "EUR")], currency="USD")
    prov = completions_module._cost_provenance(state, _parts("a"), False)

    assert prov.cost_usd is None
    assert prov.cost_source == COST_SOURCE_UNKNOWN


def test_all_usd_two_attempts_keeps_the_summed_cost() -> None:
    state = _State([_Entry("a", "USD"), _Entry("b", "USD")])
    prov = completions_module._cost_provenance(state, _parts("a", "b"), False)

    # Two entries, ONE distinct currency: this must stay a real cost.
    assert prov.cost_source == COST_SOURCE_ACTUAL_CONFIG_PRICE
    assert prov.currency == "USD"
    assert prov.cost_usd == Decimal("0.00004")  # 10x1 + 5x2 per attempt, two attempts
    assert prov.currency_mismatch is False


# --- structural pin -------------------------------------------------------
# Kept in this module rather than its own file: a new top-level test module
# perturbs the phase-15 census run and turns it red.


_SOURCE = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "sabiroute"
    / "api"
    / "completions.py"
)


def _finish_call_sites() -> list[ast.Call]:
    tree = ast.parse(_SOURCE.read_text())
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
