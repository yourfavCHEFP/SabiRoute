"""P-1 slice 1 — model discovery is read-only, additive and honest about removals."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sabiroute.onboarding import (
    DiscoveryReport,
    ModelDiff,
    diff_models,
    render_report,
    run_models_discover,
)


def _listing(*ids: str) -> dict[str, object]:
    return {"data": [{"id": model} for model in ids]}


def _config(*names: str) -> dict[str, object]:
    return {
        "model_list": [
            {"model_name": name, "litellm_params": {"api_base": "http://upstream"}}
            for name in names
        ]
    }


def test_new_unchanged_and_removed_are_classified() -> None:
    report = diff_models(_listing("a", "b"), _config("b", "c"))

    assert report.counts() == {"new": 1, "unchanged": 1, "changed": 0, "removed": 1}
    by_model = {diff.model: diff.status for diff in report.diffs}
    assert by_model == {"a": "new", "b": "unchanged", "c": "removed"}


def test_removed_models_are_named_but_never_deleted() -> None:
    report = diff_models(_listing("a"), _config("gone"))

    removed = [diff for diff in report.diffs if diff.status == "removed"]
    assert [diff.model for diff in removed] == ["gone"]
    assert "not auto-deleted" in removed[0].detail
    # The patch is additive: no line ever removes a configured row.
    removals = [
        line
        for line in report.patch.splitlines()
        if line.startswith("-") and not line.startswith("---")
    ]
    assert removals == []


def test_patch_adds_only_missing_rows() -> None:
    report = diff_models(_listing("a", "b"), _config("b"))

    added = [line for line in report.patch.splitlines() if line.startswith("+")]
    assert any("model_name: a" in line for line in added)
    assert not any("model_name: b" in line for line in added)


def test_matching_config_proposes_no_patch() -> None:
    report = diff_models(_listing("a", "b"), _config("a", "b"))

    assert report.patch == ""
    assert report.counts()["new"] == 0
    assert "no patch" in render_report(report)


def test_empty_listing_proposes_no_patch() -> None:
    report = diff_models(_listing(), _config("a"))

    assert report.patch == ""
    assert report.counts()["removed"] == 1


def test_duplicate_upstream_ids_collapse() -> None:
    report = diff_models(_listing("a", "a"), _config())

    assert [diff.model for diff in report.diffs] == ["a"]


@pytest.mark.parametrize(
    "payload",
    [[], "not-an-object", {"data": "not-a-list"}, {"models": []}],
)
def test_malformed_listing_is_rejected(payload: object) -> None:
    with pytest.raises(ValueError):
        diff_models(payload, _config())


def test_report_serialises_counts_models_and_patch() -> None:
    payload = diff_models(_listing("a"), _config()).as_dict()

    assert payload["counts"]["new"] == 1
    assert payload["models"] == [
        {
            "model": "a",
            "status": "new",
            "detail": "present upstream, absent from config",
            "capability": "unknown",
        }
    ]
    assert "model_name: a" in payload["patch"]


def test_render_report_states_nothing_was_written() -> None:
    text = render_report(diff_models(_listing("a"), _config()))

    assert "MODEL DISCOVERY (read-only)" in text
    assert "nothing was written" in text


def test_model_diff_and_report_defaults() -> None:
    assert ModelDiff("a", "new").as_dict() == {
        "model": "a",
        "status": "new",
        "detail": "",
        "capability": "unknown",
    }
    assert DiscoveryReport().counts() == {
        "new": 0,
        "unchanged": 0,
        "changed": 0,
        "removed": 0,
    }


def test_cli_reads_listing_and_config_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listing = tmp_path / "models.json"
    listing.write_text(json.dumps(_listing("a", "b")), encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(
        "model_list:\n  - model_name: b\n    litellm_params:\n      api_base: http://x\n",
        encoding="utf-8",
    )
    before = config.read_text(encoding="utf-8")
    entries = sorted(path.name for path in tmp_path.iterdir())

    assert run_models_discover(["discover", "--input", str(listing), "--config", str(config)]) == 0
    out = capsys.readouterr().out

    assert "new=1" in out
    assert "model_name: a" in out
    assert config.read_text(encoding="utf-8") == before
    assert sorted(path.name for path in tmp_path.iterdir()) == entries


def test_cli_json_output_is_deterministic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listing = tmp_path / "models.json"
    listing.write_text(json.dumps(_listing("a")), encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text("model_list: []\n", encoding="utf-8")

    assert (
        run_models_discover(
            ["discover", "--input", str(listing), "--config", str(config), "--json"]
        )
        == 0
    )
    first = capsys.readouterr().out
    assert (
        run_models_discover(
            ["discover", "--input", str(listing), "--config", str(config), "--json"]
        )
        == 0
    )
    second = capsys.readouterr().out

    assert first == second
    assert json.loads(first)["counts"]["new"] == 1


def test_cli_rejects_bad_usage_and_bad_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_models_discover([]) == 2
    assert "usage:" in capsys.readouterr().err

    assert run_models_discover(["discover"]) == 2
    assert "usage:" in capsys.readouterr().err

    assert run_models_discover(["discover", "--bogus"]) == 2
    assert "usage:" in capsys.readouterr().err

    assert run_models_discover(["discover", "--input", "/no/such/models.json"]) == 2
    assert "models discover:" in capsys.readouterr().err

    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert run_models_discover(["discover", "--input", str(broken)]) == 2
    assert "models discover:" in capsys.readouterr().err


def test_main_dispatches_models_before_starting_the_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sabiroute import main as main_module

    calls: list[list[str]] = []

    def fake_run(argv: list[str]) -> int:
        calls.append(list(argv))
        return 0

    monkeypatch.setattr("sabiroute.onboarding.run_models_discover", fake_run, raising=True)

    with pytest.raises(SystemExit) as excinfo:
        main_module.main(["models", "discover", "--input", "models.json"])

    assert excinfo.value.code == 0
    assert calls == [["discover", "--input", "models.json"]]


def test_usage_lists_the_models_verb() -> None:
    from sabiroute.main import CLI_USAGE

    assert "models Discover provider models" in CLI_USAGE
