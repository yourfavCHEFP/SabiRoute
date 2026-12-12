"""FS-016 S1/S2: terminal provider + ``sabicrew terminal open`` verb.

Provider-level: honest refusals (stopped seat, missing relay), exit
codes 0/3/2. Verb-level: unknown seat refused by name with candidates,
stopped seat refused, usage refused — all via injected fakes, no tmux.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from fs008_support import MODEL, PROJECT, Harness, make_harness, up_default

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness.loader import load_registry
from sabiroute.harness.terminal import SeatTerminal, TmuxProvider
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb


def _cli_deps(h: Harness, tmp_path: Path) -> SeatCliDependencies:
    return SeatCliDependencies(
        settings=HarnessPlaneSettings(enabled=True, registry_paths=[]),
        registry=load_registry(),
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path / PROJECT,
        gateway_url="http://127.0.0.1:8000",
        known_models=frozenset({MODEL}),
        now=h.clock.now,
    )


def _fake_runner(calls: list[list[str]]):
    def run(argv, **kwargs):  # noqa: ANN001
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    return run


def test_provider_opens_running_seat_and_refuses_stopped() -> None:
    calls: list[list[str]] = []
    provider = TmuxProvider(runner=_fake_runner(calls))  # type: ignore[arg-type]
    result = provider.open(
        [
            SeatTerminal("dev", "/tmp/dev.sock", "/tmp", "up"),
            SeatTerminal("old", None, "/tmp", "down"),
            SeatTerminal("bare", None, "/tmp", "up"),
        ]
    )
    assert result.exit_code == 3
    assert result.opened == ["dev"]
    reasons = {r["name"]: r["reason"] for r in result.refused}
    assert reasons["old"] == "state=down"
    assert reasons["bare"] == "no relay"


def test_provider_none_opened_exit_2() -> None:
    calls: list[list[str]] = []
    provider = TmuxProvider(runner=_fake_runner(calls))  # type: ignore[arg-type]
    result = provider.open([SeatTerminal("old", None, "/tmp", "down")])
    assert result.exit_code == 2
    assert result.opened == []
    assert calls == []


def test_terminal_open_unknown_seat_refuses_with_candidates(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["terminal", "open", "ghost"], cli)
    assert code == 2
    assert any("ghost" in line and "dev" in line for line in lines)


def test_terminal_open_usage_refused(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    assert run_supervisor_verb(["terminal"], cli) == 64
    assert run_supervisor_verb(["terminal", "open"], cli) == 64
    assert any("usage" in line for line in lines)


def _session_probe_runner(calls: list[list[str]], *, session_exists: bool):
    """Fake runner: ``has-session`` honours ``session_exists``; all else ok."""
    def run(argv, **kwargs):  # noqa: ANN001
        calls.append(list(argv))
        if "has-session" in argv:
            return subprocess.CompletedProcess(
                argv, 0 if session_exists else 1, stdout="", stderr=""
            )
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    return run


def test_provider_window_layout_creates_new_window_when_session_exists() -> None:
    calls: list[list[str]] = []
    provider = TmuxProvider(runner=_session_probe_runner(calls, session_exists=True))  # type: ignore[arg-type]
    result = provider.open(
        [
            SeatTerminal("lead", "/tmp/lead.sock", "/tmp", "up"),
            SeatTerminal("impl", "/tmp/impl.sock", "/tmp", "up"),
        ],
        layout="window",
    )
    assert result.exit_code == 0
    assert result.opened == ["lead", "impl"]
    joined = [" ".join(c) for c in calls]
    assert any("new-window" in c and "lead" in c for c in joined)
    assert any("split-window" in c and "impl" in c for c in joined)
    assert not any("new-session" in c for c in joined)


def test_provider_split_layout_uses_session_window() -> None:
    calls: list[list[str]] = []
    provider = TmuxProvider(runner=_session_probe_runner(calls, session_exists=True))  # type: ignore[arg-type]
    result = provider.open(
        [SeatTerminal("dev", "/tmp/dev.sock", "/tmp", "up")], layout="split"
    )
    assert result.exit_code == 0
    joined = [" ".join(c) for c in calls]
    assert any("new-window" in c and "dev" in c for c in joined)


def test_provider_window_layout_new_session_names_window() -> None:
    calls: list[list[str]] = []
    provider = TmuxProvider(runner=_session_probe_runner(calls, session_exists=False))  # type: ignore[arg-type]
    result = provider.open(
        [SeatTerminal("dev", "/tmp/dev.sock", "/tmp", "up")], layout="window"
    )
    assert result.exit_code == 0
    joined = [" ".join(c) for c in calls]
    assert any("new-session" in c and "-n sabicrew" in c for c in joined)


def test_terminal_open_team_partial_exit_3(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, name="lead")
    up_default(h, name="impl")
    # qa is in the team file but was never brought up: absent seats must
    # be named, never silently skipped (FS-016 S2 proof gate).
    # project_dir is the tmp project root (deps.project_dir).
    project = tmp_path / PROJECT
    project.mkdir(parents=True, exist_ok=True)
    (project / "sabicrew.yaml").write_text(
        "format: 1\n"
        "name: demo-team\n"
        "project: demo\n"
        "restart_policy: none\n"
        "seats:\n"
        "  - {name: lead, harness: opencode, model: sabiroute-coding}\n"
        "  - {name: impl, harness: opencode, model: sabiroute-coding}\n"
        "  - {name: qa, harness: opencode, model: sabiroute-coding}\n",
        encoding="utf-8",
    )
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path),
        stdout=lines.append,
        daemon=h.daemon,
        tmux_available=True,
    )
    # Scripted seats carry no relay sockets, so every seat is refused
    # by name and the exit is 2 (none opened) or 3 (partial) — never 0.
    code = run_supervisor_verb(["terminal", "open", "demo-team", "--window"], cli)
    assert code in {2, 3}
    text = "\n".join(lines)
    assert "lead" in text and "impl" in text and "qa" in text
    assert "terminal: opened=" in text


def test_terminal_open_window_and_split_conflict_is_usage(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    assert run_supervisor_verb(
        ["terminal", "open", "dev", "--window", "--split"], cli
    ) == 64
    assert any("mutually exclusive" in line for line in lines)


def test_terminal_views_lists_probed_providers(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["terminal", "views"], cli)
    assert code in {0, 3, 2}
    text = "\n".join(lines)
    # Every probed provider is named with its probe; tmux present always.
    assert "tmux:" in text and "probe:" in text
    assert "terminal views:" in text


def test_terminal_views_json_is_parseable(tmp_path: Path) -> None:
    import json

    h = make_harness(tmp_path)
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["terminal", "views", "--json"], cli)
    assert code in {0, 3, 2}
    payloads = [json.loads(line) for line in lines if line.startswith("{")]
    assert payloads
    providers = payloads[-1]["providers"]
    assert any(row["name"] == "tmux" for row in providers)


def test_terminal_open_json_emits_open_result(tmp_path: Path) -> None:
    import json

    h = make_harness(tmp_path)
    up_default(h, name="dev")
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path),
        stdout=lines.append,
        daemon=h.daemon,
        tmux_available=True,
        terminal_runner=_fake_runner([]),  # type: ignore[arg-type]
    )
    code = run_supervisor_verb(["terminal", "open", "dev", "--json"], cli)
    assert code in {0, 2, 3}
    payloads = [json.loads(line) for line in lines if line.startswith("{")]
    assert payloads
    result = payloads[-1]
    assert result["provider"] == "tmux"
    assert "opened" in result and "refused" in result and "counts" in result
    # --json suppresses the human text lines.
    assert not any(line.startswith("terminal: opened=") for line in lines)


def test_terminal_open_unavailable_provider_refused_by_name(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(
        ["terminal", "open", "dev", "--provider", "cmux"], cli
    )
    assert code == 2
    text = "\n".join(lines)
    assert "provider_unavailable" in text and "cmux" in text and "probe" in text
