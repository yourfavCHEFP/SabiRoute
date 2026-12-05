"""FS-001 M4: `sabiroute setup <client>`.

The properties that matter, in the order a broken implementation would break
them: a dry run touches nothing; a write backs up before replacing; a second
write refuses rather than eating the first backup; and no key — real or
placeholder-shaped — ever lands in the written file.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sabiroute.setup_cli import (
    CLIENTS,
    MESSAGES_FLAG,
    RESPONSES_FLAG,
    TEMPLATE_DATE,
    SetupError,
    render,
    run_setup,
    write_template,
)


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = run_setup(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


# --- the templates ----------------------------------------------------------


@pytest.mark.parametrize("client", sorted(CLIENTS))
def test_every_template_states_its_date_and_that_it_is_unverified(client: str) -> None:
    text = render(client, "http://localhost:8000")

    assert TEMPLATE_DATE.isoformat() in text
    assert "Not run against a" in text


def test_the_claude_code_template_points_at_the_base_url_and_names_the_flag() -> None:
    text = render("claude-code", "http://gw.local:8000/")

    assert 'ANTHROPIC_BASE_URL="http://gw.local:8000"' in text
    assert "ANTHROPIC_AUTH_TOKEN" in text
    assert MESSAGES_FLAG in text


def test_the_codex_template_uses_the_responses_wire_api() -> None:
    text = render("codex", "http://gw.local:8000")

    assert 'base_url = "http://gw.local:8000/v1"' in text
    assert 'wire_api = "responses"' in text
    assert RESPONSES_FLAG in text


def test_a_trailing_slash_is_not_doubled() -> None:
    assert "8000//v1" not in render("codex", "http://gw.local:8000/")


def test_no_template_leaves_a_placeholder_unfilled() -> None:
    """An unfilled ``{name}`` would raise on the operator's machine, not ours."""
    for client in CLIENTS:
        assert "{" not in render(client, "http://localhost:8000")


def test_an_unknown_client_is_an_error_naming_the_known_ones() -> None:
    with pytest.raises(SetupError) as excinfo:
        render("emacs", "http://localhost:8000")

    message = str(excinfo.value)
    assert "emacs" in message
    assert "claude-code" in message and "codex" in message


# --- dry run ----------------------------------------------------------------


def test_the_default_is_a_dry_run_that_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    before = sorted(p.name for p in tmp_path.iterdir())
    code, out, _ = _run(capsys, "claude-code")

    assert code == 0
    assert "ANTHROPIC_BASE_URL" in out
    # The suite's own fixture writes .env here; the command must add nothing.
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_help_prints_the_clients_and_exits_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, _ = _run(capsys, "--help")

    assert code == 0
    assert "claude-code" in out and "codex" in out


def test_no_arguments_prints_usage_to_stderr_and_exits_two(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, _, err = _run(capsys)

    assert code == 2
    assert "Usage: sabiroute setup" in err


def test_an_unknown_option_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = _run(capsys, "codex", "--nope")

    assert code == 2
    assert "--nope" in err


def test_an_unknown_client_exits_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = _run(capsys, "emacs", "--write", str(tmp_path / "x"))

    assert code == 1
    assert "Unknown client" in err
    assert not (tmp_path / "x").exists()


# --- write mode -------------------------------------------------------------


def test_write_creates_the_file_and_never_contains_a_key(tmp_path: Path) -> None:
    target = tmp_path / "setup.sh"

    backup, written = write_template("claude-code", "http://localhost:8000", target)

    assert backup is None
    assert written == target
    text = target.read_text(encoding="utf-8")
    assert "ANTHROPIC_BASE_URL" in text
    assert "<your SabiRoute API key>" in text
    # The placeholder asks the person to supply one; nothing key-shaped is here.
    assert "sr_live_" not in text
    assert "sk-" not in text


def test_write_backs_up_an_existing_file_before_replacing_it(tmp_path: Path) -> None:
    target = tmp_path / "config.toml"
    target.write_text("original contents", encoding="utf-8")

    backup, _ = write_template("codex", "http://localhost:8000", target)

    assert backup == tmp_path / "config.toml.bak"
    assert backup.read_text(encoding="utf-8") == "original contents"
    assert "model_providers.sabiroute" in target.read_text(encoding="utf-8")


def test_a_second_write_refuses_rather_than_overwriting_the_first_backup(
    tmp_path: Path,
) -> None:
    target = tmp_path / "config.toml"
    target.write_text("first", encoding="utf-8")
    write_template("codex", "http://localhost:8000", target)

    with pytest.raises(SetupError) as excinfo:
        write_template("codex", "http://localhost:8000", target)

    assert "already exists" in str(excinfo.value)
    # Nothing was lost: the backup still holds the pre-first-write contents.
    assert (tmp_path / "config.toml.bak").read_text(encoding="utf-8") == "first"


def test_writing_to_a_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SetupError):
        write_template("codex", "http://localhost:8000", tmp_path)


def test_write_reports_what_it_did(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "setup.sh"
    target.write_text("old", encoding="utf-8")

    code, out, _ = _run(capsys, "claude-code", "--write", str(target))

    assert code == 0
    assert f"wrote {target}" in out
    assert f"backed up the previous file to {target}.bak" in out
    assert "No key was written" in out


# --- the entry point --------------------------------------------------------


def test_the_main_entry_point_routes_setup(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`sabiroute setup codex` must not start uvicorn."""
    from sabiroute.main import main

    with pytest.raises(SystemExit) as excinfo:
        main(["setup", "codex"])

    assert excinfo.value.code == 0
    out, _ = capsys.readouterr()
    assert "model_providers.sabiroute" in out
