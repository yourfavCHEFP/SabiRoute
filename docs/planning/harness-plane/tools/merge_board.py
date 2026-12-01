#!/usr/bin/env python3
"""merge_board.py [--apply] [--readme PATH] [--addendum PATH]
Appends the Harness Plane rows from BOARD_ADDENDUM.md to the status board in docs/planning/README.md.
Dry run by default. With --apply: writes README.md.bak first, appends once (idempotent). Stdlib only."""
import argparse, os, re, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
def rows_from(path):
    rows = []
    for line in open(path):
        if re.match(r"^\| (R-\d+b?|L-[6-9]) \|", line): rows.append(line.rstrip("\n"))
    return rows

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--readme", default=os.path.join(HERE, "..", "..", "README.md"))
    ap.add_argument("--addendum", default=os.path.join(HERE, "..", "BOARD_ADDENDUM.md"))
    a = ap.parse_args()
    rows = rows_from(a.addendum)
    if not rows: print("no rows found in addendum"); return 2
    lines = open(a.readme).read().split("\n")
    if any(re.match(r"^\| R-0 \|", l) for l in lines): print("board already contains R-0; nothing to do"); return 0
    last = max((i for i, l in enumerate(lines) if re.match(r"^\| (L-5|B-3) \|", l)), default=None)
    if last is None: print("could not find the board's last row (L-5 or B-3); not changing anything"); return 2
    print(f"would insert {len(rows)} rows after line {last + 1} of {a.readme}:")
    for r in rows: print("  " + r[:110])
    if not a.apply: print("\n(dry run; use --apply to write)"); return 0
    shutil.copy(a.readme, a.readme + ".bak")
    lines[last + 1:last + 1] = rows
    open(a.readme, "w").write("\n".join(lines))
    print(f"\napplied. backup: {a.readme}.bak"); return 0

if __name__ == "__main__": sys.exit(main())
