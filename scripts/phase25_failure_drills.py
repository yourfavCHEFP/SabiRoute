#!/usr/bin/env python3
"""FS-004 failure-drill runner.

Runs the scenario matrix in-process against an injected client and writes the
JSON artifact plus a Markdown summary. No network, no provider keys.

    python scripts/phase25_failure_drills.py --json out.json --markdown out.md
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The drill package lives beside the test suite and reuses its fakes, so both
# the repository src and tests/ must be importable before anything else loads.
for extra in (ROOT / "src", ROOT / "tests"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))


def _git_head() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    args = parser.parse_args()

    from drills.runner import DRILL_COOLDOWN_SECONDS, run_all  # noqa: E402
    from drills.scenarios import fixture_digest  # noqa: E402

    results = run_all()
    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "commit": _git_head(),
        "python": platform.python_version(),
        "fixture_sha256": fixture_digest(),
        "cooldown_substitution_s": DRILL_COOLDOWN_SECONDS,
        "environment": "in-process, no network",
        "machine": platform.platform(),
        "config": "conftest.make_config(): primary -> secondary fallback chain",
        "seed": results.get("seed"),
        "seed_note": results.get("seed_note"),
        "claim_boundary": "synthetic drill, not live-provider evidence",
        **results,
    }

    if args.json:
        args.json.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")

    if args.markdown:
        args.markdown.write_text(_markdown(payload))

    unknowns = sum(1 for s in payload["scenarios"] if s["verdict"] == "unknown")
    failures = sum(1 for s in payload["scenarios"] if s["verdict"] == "fail")
    print(
        f"{len(payload['scenarios'])} request scenarios, "
        f"{len(payload['breaker'])} breaker drills; "
        f"{failures} failed, {unknowns} unknown"
    )
    return 0


def _markdown(payload: dict) -> str:
    lines = [
        "# Failure-drill results",
        "",
        f"Commit `{payload['commit']}` · fixture `{payload['fixture_sha256'][:16]}` · "
        f"Python {payload['python']} · `{payload['environment']}`",
        "",
        f"**Claim boundary:** {payload['claim_boundary']}.",
        f"**Cooldown substitution:** drills ran with a "
        f"{payload['cooldown_substitution_s']}s cooldown, not the shipped 30s.",
        "",
        "| Scenario | Status | Attempts | Deployments | Verdict |",
        "|---|---|---|---|---|",
    ]
    for s in payload["scenarios"]:
        lines.append(
            f"| `{s['scenario']}` | {s['http_status']} | {s['attempts_per_request']} | "
            f"{', '.join(s['deployments_attempted']) or '—'} | {s['verdict']} |"
        )
    lines += ["", "| Breaker drill | Verdict |", "|---|---|"]
    for b in payload["breaker"]:
        lines.append(f"| `{b['scenario']}` | {b['verdict']} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
