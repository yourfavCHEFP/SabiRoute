"""A-A11: interactive target size, measured rather than asserted from CSS.

`STAGE-5-UI-SPEC-2026-11-30.md` §8 A-A11 reads "Interactive targets ≥44px; the
drawn node may stay 34px with a padded hit area". The scorecard's complaint
about the previous attempt was that it "pins selectors and not an inventory,
and that is exactly how a guard stops guarding" — a test that grows a selector
list until it goes green cannot notice a control nobody listed.

So this suite does not test selectors. It drives the shipped bundle in headless
Chrome (the `targets` scenario of ``scripts/phase15_console_table_probe.mjs``),
walks all five views, enumerates every interactive element the browser can see,
and measures the effective target as the element's box unioned with the region
that actually resolves to it under ``document.elementFromPoint``.

The union matters in both directions. A control may carry its 44px in a
pseudo-element (``.copy::after``) that no rect can show, so a rect-only check
fails it wrongly. And a rect can be large while a sibling overlays part of it,
which a rect-only check passes wrongly. Measuring what a finger actually reaches
is the only form that gets both right.

There is no allowlist. Instead the probe injects a 24x24 button and requires the
same code path to report it as undersized — so "everything passes" cannot be
confused with "the measurement stopped measuring".
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "scripts" / "phase15_console_table_probe.mjs"

VIEWS = ("overview", "routing", "latency", "errors", "tokens")

# 71 measured 2026-12-04. A drop means the walk or the selector broke, not that
# the page got simpler.
MIN_TARGETS = 71


def _run_targets() -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    if not PROBE.exists():
        pytest.fail(f"probe missing: {PROBE}")
    proc = subprocess.run(
        [node, str(PROBE), "--scenario", "targets", "--root", str(ROOT)],
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode == 2 and "SKIP" in proc.stderr:
        # Same rule as the state tests: a missing browser is a FAILURE, because
        # a skipped census is indistinguishable from a silent one. The skip is
        # kept only for a deliberately-marked local run.
        if os.environ.get("SABIROUTE_ALLOW_NO_CHROME") == "1":
            pytest.skip(proc.stderr.strip())
        pytest.fail(
            "no browser found: the target-size census never ran.\n"
            "Set PHASE15_CHROME to a Chrome/Chromium binary, or set "
            "SABIROUTE_ALLOW_NO_CHROME=1 to skip this deliberately.\n"
            + proc.stderr.strip()
        )
    # Exit 1 means a check failed; the inventory is still printed, and this
    # suite needs the data to say which target. Only stderr with no JSON at all
    # is a hard failure.
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        pytest.fail(
            f"probe produced no inventory (exit {proc.returncode})\n"
            f"--- stdout ---\n{proc.stdout[-2000:]}\n--- stderr ---\n{proc.stderr[-2000:]}"
        )


@pytest.fixture(scope="module")
def inventory() -> dict:
    return _run_targets()


def _checks(result: dict) -> dict:
    return {c["id"]: c for c in result.get("checks", [])}


def _undersized(result: dict) -> dict:
    found = {}
    for view, payload in result["perView"].items():
        for target in payload["targets"]:
            if not target["ok"]:
                found[(view, target["desc"])] = tuple(target["hitArea"])
    return found


def test_inventory_enumerates_every_view(inventory: dict) -> None:
    checks = _checks(inventory)
    assert "enumerated-targets" in checks, "probe did not report an inventory"
    assert checks["enumerated-targets"]["ok"], checks["enumerated-targets"]["detail"]
    assert checks["all-views-rendered"]["ok"], checks["all-views-rendered"]["detail"]
    for view in VIEWS:
        assert view in inventory["perView"], f"view {view!r} was never walked"
        assert inventory["perView"][view]["targets"], f"view {view!r} yielded no targets"


def test_inventory_is_not_trivially_small(inventory: dict) -> None:
    assert inventory["total"] >= MIN_TARGETS, (
        f"only {inventory['total']} targets measured, expected at least {MIN_TARGETS}"
    )


def test_every_target_meets_the_44px_floor(inventory: dict) -> None:
    under = _undersized(inventory)
    assert not under, f"targets under the 44px floor: {under}"


def test_measurement_can_still_fail(inventory: dict) -> None:
    """A census that cannot fail is not a census.

    The probe injects a 24x24 control and measures it through the same path.
    If this passes, the floor test above means something; if it ever fails, the
    walk has stopped measuring and every other assertion here is worthless.
    """
    check = _checks(inventory)["measurement-catches-a-24px-control"]
    assert check["ok"], check["detail"]
