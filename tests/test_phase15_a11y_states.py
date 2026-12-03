"""Phase 15 accessibility state coverage.

Runs ``scripts/phase15_a11y_states_verify.mjs``: the empty ledger, a single
failing provider, the narrow spine at 900px, and aria-pressed selection. These
are the states ``PHASE-15-A11Y-TREE-2026-12-03.md`` §6 listed as unexercised.

Skips when Node or Chrome is unavailable.
"""

from __future__ import annotations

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
        pytest.skip(proc.stdout.strip())
    summary = [line for line in proc.stdout.splitlines() if line.startswith("SUMMARY")]
    if proc.returncode != 0:
        failures = [line for line in proc.stdout.splitlines() if line.startswith("FAIL")]
        pytest.fail(
            "accessibility state coverage failed\n"
            + "\n".join(failures)
            + f"\n--- stdout ---\n{proc.stdout[-3000:]}\n--- stderr ---\n{proc.stderr[-1000:]}"
        )
    assert summary and summary[0].strip().endswith("/10") or summary, (
        "the probe did not report a SUMMARY line"
    )
    passed, total = summary[0].split()[1].split("/")
    assert passed == total, summary[0]
