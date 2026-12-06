"""TBR-01 — rankings are read-only, deterministic and honest about unprobed cells."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sabiroute.freepool.rankings import AliasRank, rank_from_probe, render, run_free_tiers


def _probe(matrix: dict[str, dict[str, str]]) -> dict[str, object]:
    return {"verdict": "PROBED", "probe": "capabilities", "matrix": matrix}


def test_errors_and_unsupported_never_score() -> None:
    ranked, unprobed = rank_from_probe(
        _probe(
            {
                "b": {"streaming": "SUPPORTED", "json": "ERROR_400"},
                "a": {"streaming": "SUPPORTED", "json": "UNSUPPORTED"},
            }
        )
    )

    assert [row.alias for row in ranked] == ["a", "b"]
    assert all(row.score == 1 for row in ranked)
    assert unprobed == []


def test_no_credential_is_unprobed_not_low_ranked() -> None:
    ranked, unprobed = rank_from_probe(
        _probe(
            {
                "keyed": {"streaming": "SUPPORTED"},
                "unkeyed": {"streaming": "NO_CREDENTIAL"},
            }
        )
    )

    assert [row.alias for row in ranked] == ["keyed"]
    assert unprobed == ["unkeyed"]


def test_ties_break_alphabetically() -> None:
    ranked, _ = rank_from_probe(
        _probe({"z": {"a": "SUPPORTED"}, "a": {"b": "SUPPORTED"}})
    )
    assert [row.alias for row in ranked] == ["a", "z"]


def test_not_applicable_does_not_count() -> None:
    ranked, _ = rank_from_probe(
        _probe({"v": {"vision": "NOT_APPLICABLE", "json": "SUPPORTED"}})
    )
    assert ranked == [AliasRank("v", 1, ("json",))]


def test_failed_or_partial_probe_is_rejected() -> None:
    with pytest.raises(ValueError):
        rank_from_probe({"verdict": "ENVIRONMENT"})
    with pytest.raises(ValueError):
        rank_from_probe(_probe({"alias": "not-a-mapping"}))


def test_render_is_deterministic_and_secret_free() -> None:
    ranked, unprobed = rank_from_probe(
        _probe({"b": {"json": "SUPPORTED"}, "a": {"streaming": "NO_CREDENTIAL"}})
    )
    assert render(ranked, unprobed) == (
        "alias supported capabilities\nb 1 json\nunprobed: a"
    )


def test_cli_writes_no_file_and_repeats_identical_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "probe.json"
    source.write_text(json.dumps(_probe({"a": {"json": "SUPPORTED"}})))
    before = sorted(path.name for path in tmp_path.iterdir())

    assert run_free_tiers(["--input", str(source)]) == 0
    first = capsys.readouterr().out
    assert run_free_tiers(["--input", str(source)]) == 0
    second = capsys.readouterr().out

    assert first == second
    assert before == sorted(path.name for path in tmp_path.iterdir())


def test_cli_rejects_missing_file_and_bad_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_free_tiers(["--input", "/no/such/probe.json"]) == 2
    assert "free-tiers:" in capsys.readouterr().err
    assert run_free_tiers([]) == 2
    assert "Usage:" in capsys.readouterr().err
