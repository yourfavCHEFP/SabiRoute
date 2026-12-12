"""FS-016 S1: terminal providers for ``sabicrew terminal open``.

A provider opens one window/pane per running seat, each connected to
that seat's supervisor PTY relay (the socket ``attach --bridge`` uses).
Refusals are honest: a seat that cannot open is named with its state,
never silently skipped (FS-016 §3).

S1 ships the tmux provider only. Desktop providers (cmux/herdr/…)
slot behind this protocol in FS-016 S3; local-only per ADR-006.
"""

from __future__ import annotations

import shlex
import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

#: Display states that can be opened. Everything else is refused by name.
OPENABLE_STATES = frozenset({"up", "running", "starting"})

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


@dataclass(frozen=True)
class SeatTerminal:
    """One seat resolved for opening: name, relay socket, cwd, state."""

    name: str
    relay_path: str | None
    cwd: str | None
    state: str


@dataclass
class OpenResult:
    """Outcome of an open: what opened, what was refused, and how."""

    opened: list[str] = field(default_factory=list)
    refused: list[dict[str, str]] = field(default_factory=list)
    provider: str = "none"
    layout: str = "window"

    @property
    def exit_code(self) -> int:
        """FS-016 §3: 0 all opened, 3 partial, 2 none opened."""
        if self.opened and not self.refused:
            return 0
        if self.opened and self.refused:
            return 3
        return 2

    def as_dict(self) -> dict[str, object]:
        return {
            "opened": list(self.opened),
            "refused": list(self.refused),
            "provider": self.provider,
            "layout": self.layout,
            "counts": {"opened": len(self.opened), "refused": len(self.refused)},
        }


@dataclass(frozen=True)
class TmuxProvider:
    """tmux provider: one window, one pane per seat (FS-016 S1)."""

    runner: Runner = subprocess.run
    bridge_command: str = "sabicrew attach"

    @property
    def name(self) -> str:
        return "tmux"

    def available(self) -> bool:
        return shutil.which("tmux") is not None

    def open(
        self, seats: Sequence[SeatTerminal], *, layout: str = "window"
    ) -> OpenResult:
        result = OpenResult(provider=self.name, layout=layout)
        targets: list[SeatTerminal] = []
        for seat in seats:
            if seat.state not in OPENABLE_STATES:
                result.refused.append(
                    {"name": seat.name, "reason": f"state={seat.state}"}
                )
            elif not seat.relay_path:
                result.refused.append({"name": seat.name, "reason": "no relay"})
            else:
                targets.append(seat)
        if not targets:
            return result

        session = "sabicrew"
        # Reuse the session if present; otherwise create it with first pane.
        probe = self.runner(
            ["tmux", "has-session", "-t", session],
            capture_output=True,
            text=True,
            check=False,
        )
        first = targets[0]
        window_created = False
        if probe.returncode != 0:
            created = self.runner(
                [
                    "tmux", "new-session", "-d", "-s", session,
                    f"{self.bridge_command} {shlex.quote(first.name)} --bridge",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if created.returncode != 0:
                reason = (created.stderr or "tmux new-session failed").strip()
                for seat in targets:
                    result.refused.append({"name": seat.name, "reason": reason})
                return result
            result.opened.append(first.name)
            window_created = True
            rest = targets[1:]
        else:
            rest = targets

        for seat in rest:
            cmd = f"{self.bridge_command} {shlex.quote(seat.name)} --bridge"
            if not window_created:
                made = self.runner(
                    ["tmux", "new-window", "-t", session, cmd],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                window_created = True
            else:
                made = self.runner(
                    ["tmux", "split-window", "-t", session, cmd],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            if made.returncode == 0:
                result.opened.append(seat.name)
            else:
                reason = (made.stderr or "tmux pane failed").strip()
                result.refused.append({"name": seat.name, "reason": reason})
        return result


def select_provider(
    requested: str | None = None, *, runner: Runner = subprocess.run
) -> TmuxProvider | None:
    """Resolve a provider. Unknown/unavailable requested names refuse (None)."""
    if requested not in (None, "tmux"):
        return None
    provider = TmuxProvider(runner=runner)
    return provider if provider.available() else None


__all__ = [
    "OPENABLE_STATES",
    "OpenResult",
    "SeatTerminal",
    "TmuxProvider",
    "select_provider",
]
