"""FS-008 S1 lifecycle fixture: a stub seat harness process (§17).

Prints ``SEAT_READY`` on stdout once, then behaves per ``STUB_MODE``:

* ``sleep``  — stay alive until signalled (default);
* ``exit7``  — exit immediately with code 7;
* ``echo``   — echo stdin back to stdout (proves the attach relay).

Used by ``tests/test_fs008_supervisor_lifecycle.py`` to prove the real
``PtySpawner`` path (setsid, process-group teardown, exit capture) without
depending on any real harness binary being installed.
"""

from __future__ import annotations

import os
import sys
import time


def main() -> int:
    mode = os.environ.get("STUB_MODE", "sleep")
    print("SEAT_READY", flush=True)
    if mode == "exit7":
        return 7
    if mode == "echo":
        for line in sys.stdin:
            sys.stdout.write(line)
            sys.stdout.flush()
        return 0
    # Stay reachable for SIGTERM/process-group teardown.
    while True:
        time.sleep(0.1)

if __name__ == "__main__":
    sys.exit(main())