"""P-1 slice 3 (phase 50) — CLI polish: key handling, JSON shape, help.

Spec ``docs/planning/parking-lot/P-1_automatic_model_onboarding.md`` §3-§4:

* ``--json`` output is stable-ordered and carries no secrets.
* The provider key is taken from an environment variable when the operator
  asks for it, so it never sits in argv or in JSON output.
* ``--help`` exits 0 and prints usage.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sabiroute.onboarding import run_models_discover


def _listing(tmp_path: Path) -> Path:
    path = tmp_path / "models.json"
    path.write_text(json.dumps({"data": [{"id": "gpt-new"}]}), encoding="utf-8")
    return path


def _config(tmp_path: Path) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(
        "model_list:\n"
        " - model_name: gpt-old\n"
        "   litellm_params:\n"
        "     model: gpt-old\n"
        "     api_base: https://upstream.example/v1\n",
        encoding="utf-8",
    )
    return path


def test_help_prints_usage_and_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_models_discover(["--help"]) == 0
    out = capsys.readouterr().out
    assert "usage:" in out
    assert "--api-key-env" in out


def test_json_names_the_provider_and_never_the_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run_models_discover(
        [
            "discover",
            "--input",
            str(_listing(tmp_path)),
            "--config",
            str(_config(tmp_path)),
            "--api-key",
            "sk-secret-123",
            "--json",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "sk-secret-123" not in out
    document = json.loads(out)
    assert document["provider"]["authenticated"] is True
    assert document["counts"]["new"] == 1
    # Stable key order: dumps of the same document are identical.
    assert json.dumps(document, indent=2, sort_keys=True) + "\n" == out


def test_json_reports_unauthenticated_without_a_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run_models_discover(
        [
            "discover",
            "--input",
            str(_listing(tmp_path)),
            "--config",
            str(_config(tmp_path)),
            "--json",
        ]
    )
    assert code == 0
    document = json.loads(capsys.readouterr().out)
    assert document["provider"]["authenticated"] is False


def test_key_from_env_var_is_used_and_not_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SABIROUTE_P1_TEST_KEY", "sk-from-env")
    code = run_models_discover(
        [
            "discover",
            "--input",
            str(_listing(tmp_path)),
            "--config",
            str(_config(tmp_path)),
            "--api-key-env",
            "SABIROUTE_P1_TEST_KEY",
            "--json",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "sk-from-env" not in out
    assert json.loads(out)["provider"]["authenticated"] is True


def test_missing_env_var_is_a_named_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("SABIROUTE_P1_MISSING_KEY", raising=False)
    code = run_models_discover(
        [
            "discover",
            "--input",
            str(_listing(tmp_path)),
            "--config",
            str(_config(tmp_path)),
            "--api-key-env",
            "SABIROUTE_P1_MISSING_KEY",
        ]
    )
    assert code == 2
    assert "SABIROUTE_P1_MISSING_KEY" in capsys.readouterr().err


def test_both_key_sources_are_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = run_models_discover(
        [
            "discover",
            "--input",
            str(_listing(tmp_path)),
            "--config",
            str(_config(tmp_path)),
            "--api-key",
            "sk-x",
            "--api-key-env",
            "SABIROUTE_P1_TEST_KEY",
        ]
    )
    assert code == 2
    assert "exclusive" in capsys.readouterr().err
