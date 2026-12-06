"""Generate the harness compatibility matrix from validated manifests.

The generated rows are the only part of the public matrix that claims a
status. Human notes live outside the markers and are never rewritten.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))  # noqa: E402 - tool run from the repository root

from sabiroute.harness.loader import load_registry  # noqa: E402

BEGIN = "<!-- BEGIN GENERATED COMPATIBILITY ROWS -->"
END = "<!-- END GENERATED COMPATIBILITY ROWS -->"
DEFAULT_OUTPUT = ROOT / "docs/planning/harness-plane/reference/HARNESS_COMPAT_MATRIX.md"
DEFAULT_MANIFESTS = SRC / "sabiroute/harness/manifests"

HEADER = (
    """# Harness compatibility matrix

Generated from the validated harness manifests. A row reads **tested** only
when its manifest says verified_against.status: tested with a concrete
harness version, date and protocols. Anything else is **untested**.

"""
    + BEGIN
    + """
"""
)

FOOTER = (
    END
    + """

## Human notes

Human-authored context stays outside the generated section. Nothing here may
be used to upgrade a generated status; edit the manifest and regenerate.
"""
)


def generated_rows(registry: object) -> str:
    lines = [
        "| Harness | Manifest id | Protocol | Status | Harness version | "
        "Verified date | Protocols tested | Source |",
        "|---|---|---|---|---|---|---|---|",
    ]
    entries = registry.entries  # type: ignore[attr-defined]
    for entry in sorted(entries.values(), key=lambda item: item.id):
        manifest = entry.manifest
        verified = manifest.verified_against
        status = "**tested**" if verified.is_tested else "untested"
        version = verified.harness_version or "unknown"
        protocols = ", ".join(verified.protocols_tested) or "none"
        source = "built-in" if entry.source == "builtin" else "user"
        lines.append(
            f"| {manifest.name} | {manifest.id} | {', '.join(manifest.protocols)} "
            f"| {status} | {version} | {verified.date} | {protocols} | {source} |"
        )
    return "\n".join(lines) + "\n"


def render_document(existing: str, rows: str) -> str:
    if BEGIN in existing and END in existing:
        before, remainder = existing.split(BEGIN, 1)
        _, after = remainder.split(END, 1)
        return before + BEGIN + "\n" + rows + END + after
    return HEADER + rows + FOOTER


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--manifest-dir", type=Path, default=DEFAULT_MANIFESTS)
    parser.add_argument("--registry-path", action="append", default=[])
    parser.add_argument("--check", action="store_true", help="fail if the output is stale")
    args = parser.parse_args(argv)

    registry = load_registry(args.registry_path, builtin_dir=args.manifest_dir)
    if registry.rejected:
        for rejected in registry.rejected:
            print(
                f"rejected manifest {rejected.path}: {'; '.join(rejected.errors)}", file=sys.stderr
            )
        return 1

    existing = args.output.read_text(encoding="utf-8") if args.output.exists() else ""
    rendered = render_document(existing, generated_rows(registry))
    if args.check:
        if existing != rendered:
            print(f"{args.output} is stale; regenerate it", file=sys.stderr)
            return 1
        return 0

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")
    print(f"wrote {args.output}: {len(registry.entries)} manifests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
