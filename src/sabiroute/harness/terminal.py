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
    """tmux provider: one window, one pane per seat (FS-016 S1/S2).

    ``layout`` is ``"split"`` by default (panes in the shared session
    window) and ``"window"`` with ``--window`` (a fresh tmux window,
    named after the session, holding one pane per seat).
    """

    runner: Runner = subprocess.run
    bridge_command: str = "sabicrew attach"
    session: str = "sabicrew"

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

        session = self.session
        window = layout == "window"
        # Reuse the session if present; otherwise create it with first pane.
        probe = self.runner(
            ["tmux", "has-session", "-t", session],
            capture_output=True,
            text=True,
            check=False,
        )
        first = targets[0]
        # In --window layout the seats go into a brand-new window of the
        # session (named after it), so the team has its own window even
        # when the session already exists for other seats.
        # A fresh window still has to be created in an existing session;
        # only panes 2..n of a window layout split into that window.
        window_created = False
        if probe.returncode != 0:
            argv = ["tmux", "new-session", "-d", "-s", session]
            if window:
                argv += ["-n", session]
            argv.append(f"{self.bridge_command} {shlex.quote(first.name)} --bridge")
            created = self.runner(argv, capture_output=True, text=True, check=False)
            if created.returncode != 0:
                reason = (created.stderr or "tmux new-session failed").strip()
                for seat in targets:
                    result.refused.append({"name": seat.name, "reason": reason})
                return result
            result.opened.append(first.name)
            window_created = window
            rest = targets[1:]
        else:
            rest = targets

        for seat in rest:
            cmd = f"{self.bridge_command} {shlex.quote(seat.name)} --bridge"
            if not window_created:
                made = self.runner(
                    ["tmux", "new-window", "-t", session, "-n", session, cmd],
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


#: Desktop adapters probed in S3 (spec §2): probed, never assumed.
#: ``(name, binary)`` — available() is ``shutil.which(binary) is not None``.
DESKTOP_PROBES: tuple[tuple[str, str], ...] = (
    ("cmux", "cmux"),
    ("herdr", "herdr"),
)


def probe_providers(
    *, which: Callable[[str], str | None] = shutil.which
) -> list[dict[str, object]]:
    """FS-016 S3: probe every known provider; views list matches probes.

    Returns one row per provider (tmux first, then desktops, then the
    degraded foreground fallback) with the probe result named, so an
    unavailable ``--provider`` refusal can cite exactly what was probed.
    """
    rows: list[dict[str, object]] = [
        {
            "name": "tmux",
            "available": which("tmux") is not None,
            "probe": "which tmux",
            "layouts": ["window", "split"],
        }
    ]
    for name, binary in DESKTOP_PROBES:
        rows.append(
            {
                "name": name,
                "available": which(binary) is not None,
                "probe": f"which {binary}",
                "layouts": ["window"],
            }
        )
    rows.append(
        {
            "name": "foreground",
            "available": True,
            "probe": "always (degraded attach fallback)",
            "layouts": ["split"],
        }
    )
    return rows


def select_provider(
    requested: str | None = None, *, runner: Runner = subprocess.run
) -> TmuxProvider | None:
    """Resolve a provider. Unknown/unavailable requested names refuse (None)."""
    if requested not in (None, "tmux"):
        return None
    provider = TmuxProvider(runner=runner)
    return provider if provider.available() else None


def resolve_targets(
    rows: Sequence[dict[str, object]],
    team_seats: Sequence[str] | None,
    name: str,
) -> list[SeatTerminal] | None:
    """FS-016 S2 target resolution (§1): live seat → team → refused.

    ``rows`` are ``daemon.ps()`` dicts; relay paths are filled from the
    ``relay``/``relay_path`` key when present (the CLI fills them from
    ``daemon._relay_path``). ``team_seats`` is the roster of the team
    named ``name`` (``None`` when no such team exists). Returns ``None``
    when neither a live seat nor a team matches (refuse with candidates).
    Ambiguity (a live seat shadowing a team name) resolves to the seat,
    never guessed (FS-016 §1 last bullet).
    """
    by_name = {str(r.get("name")): r for r in rows}
    def build(seat_name: str, row: dict[str, object] | None) -> SeatTerminal:
        if row is None:
            return SeatTerminal(seat_name, None, None, "absent")
        relay = row.get("relay") or row.get("relay_path")
        return SeatTerminal(
            seat_name,
            str(relay) if relay else None,
            str(row.get("seat_home") or row.get("cwd") or "") or None,
            str(row.get("state") or "unknown"),
        )
    if name in by_name:
        return [build(name, by_name[name])]
    if team_seats:
        # ``name`` is the team name; resolve_targets is called with the
        # team name, so team_seats is the roster for that team.
        return [build(s, by_name.get(s)) for s in team_seats]
    return None


__all__ = [
    "DESKTOP_PROBES",
    "OPENABLE_STATES",
    "probe_providers",
    "OpenResult",
    "SeatTerminal",
    "TmuxProvider",
    "resolve_targets",
    "select_provider",
]
