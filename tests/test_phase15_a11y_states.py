"""Phase 15 accessibility state coverage.

Runs ``scripts/phase15_a11y_states_verify.mjs``: the empty ledger, a single
failing provider, the narrow spine at 900px, and aria-pressed selection. These
are the states ``PHASE-15-A11Y-TREE-2026-12-03.md`` §6 listed as unexercised.

Skips when Node or Chrome is unavailable.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "phase15_a11y_states_verify.mjs"


def test_accessibility_states() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    if not SCRIPT.exists():
        pytest.fail(f"script missing: {SCRIPT}")
    proc = subprocess.run(
        [node, str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=240,
    )
    if proc.returncode == 2 and "SKIP" in proc.stdout:
        # A missing browser is a FAILURE, not a skip. Skipping is precisely how
        # the browser runs came to never execute in CI while the suite stayed
        # green — six of the eight attacks in a11y-test-attack-2026-12-04 went
        # unnoticed for that reason. The skip survives only for a deliberately
        # marked local run.
        if os.environ.get("SABIROUTE_ALLOW_NO_CHROME") == "1":
            pytest.skip(proc.stdout.strip())
        pytest.fail(
            "no browser found: the accessibility states were never exercised.\n"
            "Set PHASE15_CHROME to a Chrome/Chromium binary, or set "
            "SABIROUTE_ALLOW_NO_CHROME=1 to skip this deliberately.\n"
            + proc.stdout.strip()
        )
    summary = [line for line in proc.stdout.splitlines() if line.startswith("SUMMARY")]
    if proc.returncode != 0:
        failures = [line for line in proc.stdout.splitlines() if line.startswith("FAIL")]
        pytest.fail(
            "accessibility state coverage failed\n"
            + "\n".join(failures)
            + f"\n--- stdout ---\n{proc.stdout[-3000:]}\n--- stderr ---\n{proc.stderr[-1000:]}"
        )
    assert summary, "the probe did not report a SUMMARY line"
    passed, total = summary[0].split()[1].split("/")

    # Derive the denominator from the records the probe actually emitted. The
    # old form was
    #     assert summary and summary[0].strip().endswith("/10") or summary
    # which is dead: `or summary` makes the whole expression truthy whenever a
    # SUMMARY line exists, so the "/10" half was never evaluated, and 10 was a
    # hardcoded count that would survive the probe growing or losing a check.
    # Both halves are gone now — the count is measured, not asserted.
    first = proc.stdout.find("{")
    try:
        payload, _ = json.JSONDecoder().raw_decode(proc.stdout[first:])
    except ValueError as exc:  # pragma: no cover - only on malformed output
        pytest.fail(f"could not read the record list from the probe: {exc}")
    recorded = len(payload.get("results", []))
    assert int(total) == recorded, (
        f"SUMMARY claims {total} checks but the record list has {recorded}"
    )
    assert int(passed) == recorded, summary[0]
