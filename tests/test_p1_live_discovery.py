"""P-1 slice 2 — live fetch, capability probe, and reviewed apply.

Every test here injects a fake transport: no test in this file touches a
network, and no test writes outside ``tmp_path``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sabiroute.onboarding import (
    ApplyError,
    CapabilityLevel,
    ProbeResult,
    ProviderError,
    apply_patch,
    derive_capabilities,
    diff_models,
    fetch_models,
    infer_capability,
    probe_model,
    probe_models,
    run_models_discover,
)
from sabiroute.onboarding.apply import backup_path_for

_CONFIG_TEXT = """model_list:
  - model_name: known
    litellm_params:
      model: known
      api_base: http://upstream
"""


def _listing(*ids: str) -> dict[str, object]:
    return {"data": [{"id": model} for model in ids]}


def _config(*names: str) -> dict[str, object]:
    return {
        "model_list": [
            {"model_name": name, "litellm_params": {"api_base": "http://upstream"}}
            for name in names
        ]
    }


# --- live fetch -----------------------------------------------------------


def test_fetch_models_parses_a_listing_through_the_transport() -> None:
    seen: list[tuple[str, dict[str, str]]] = []

    def transport(url: str, headers: dict[str, str]) -> str:
        seen.append((url, dict(headers)))
        return json.dumps(_listing("a", "b"))

    payload = fetch_models("http://upstream/v1/", api_key="k", transport=transport)

    assert payload == _listing("a", "b")
    assert seen[0][0] == "http://upstream/v1/models"
    assert seen[0][1]["Authorization"] == "Bearer k"


def test_fetch_models_omits_authorization_without_a_key() -> None:
    seen: list[dict[str, str]] = []

    def transport(url: str, headers: dict[str, str]) -> str:
        seen.append(dict(headers))
        return json.dumps(_listing("a"))

    fetch_models("http://upstream", transport=transport)

    assert "Authorization" not in seen[0]


@pytest.mark.parametrize("body", ["not json", "[]", '"text"'])
def test_fetch_models_rejects_a_body_that_is_not_a_listing(body: str) -> None:
    with pytest.raises(ProviderError) as excinfo:
        fetch_models("http://upstream", transport=lambda url, headers: body)

    assert excinfo.value.kind == "invalid_listing"


def test_fetch_models_names_a_transport_failure_without_leaking_it() -> None:
    def transport(url: str, headers: dict[str, str]) -> str:
        raise TimeoutError("secret-token-in-message")

    with pytest.raises(ProviderError) as excinfo:
        fetch_models("http://upstream", transport=transport)

    assert excinfo.value.kind == "fetch_failed"
    assert "secret-token-in-message" not in str(excinfo.value)


# --- probe ----------------------------------------------------------------


def test_a_successful_probe_is_the_only_path_to_verified() -> None:
    def transport(url: str, headers: dict[str, str], payload: dict[str, object]):
        assert url == "http://upstream/chat/completions"
        assert payload["max_tokens"] == 1
        return 200, json.dumps({"choices": [{"message": {"content": "ok"}}]})

    result = probe_model("http://upstream", "m", transport=transport)

    assert result.level is CapabilityLevel.VERIFIED
    assert result.detail == "probe_ok"


@pytest.mark.parametrize(
    ("status", "body", "detail"),
    [
        (401, "{}", "probe_http_401"),
        (200, "not json", "probe_invalid_body"),
        (200, json.dumps({"object": "chat"}), "probe_invalid_body"),
    ],
)
def test_a_failed_probe_never_upgrades_capability(status: int, body: str, detail: str) -> None:
    result = probe_model(
        "http://upstream", "m", transport=lambda url, headers, payload: (status, body)
    )

    assert result.level is CapabilityLevel.UNKNOWN
    assert result.detail == detail


def test_a_failed_probe_keeps_an_inferred_guess_but_not_as_verified() -> None:
    result = probe_model(
        "http://upstream",
        "text-embedding-3-small",
        transport=lambda url, headers, payload: (500, ""),
        inferred=True,
    )

    assert result.level is CapabilityLevel.INFERRED
    assert result.detail == "probe_http_500"


def test_a_raising_probe_transport_is_recorded_not_raised() -> None:
    def transport(url: str, headers: dict[str, str], payload: dict[str, object]):
        raise OSError("boom")

    result = probe_model("http://upstream", "m", transport=transport)

    assert result.level is CapabilityLevel.UNKNOWN
    assert result.detail == "probe_failed:OSError"


# --- capability derivation ------------------------------------------------


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("text-embedding-3-small", CapabilityLevel.INFERRED),
        ("bge-reranker-v2", CapabilityLevel.INFERRED),
        ("gpt-4o-vision", CapabilityLevel.INFERRED),
        ("some-unknown-model", CapabilityLevel.UNKNOWN),
    ],
)
def test_infer_capability_is_a_name_heuristic_only(model: str, expected: CapabilityLevel) -> None:
    assert infer_capability(model) is expected


def test_derive_capabilities_prefers_a_probe_over_the_heuristic() -> None:
    probes = {
        "text-embedding-3-small": ProbeResult("text-embedding-3-small", CapabilityLevel.VERIFIED)
    }

    derived = derive_capabilities(["text-embedding-3-small", "plain"], probes)

    assert derived["text-embedding-3-small"] is CapabilityLevel.VERIFIED
    assert derived["plain"] is CapabilityLevel.UNKNOWN


def test_probe_models_probes_each_model_and_keeps_failures() -> None:
    calls: list[str] = []

    def transport(url: str, headers: dict[str, str], payload: dict[str, object]):
        calls.append(str(payload["model"]))
        if payload["model"] == "bad":
            return 404, "{}"
        return 200, json.dumps({"choices": []})

    results = probe_models("http://upstream", ["good", "bad"], transport=transport)

    assert calls == ["good", "bad"]
    assert results["good"].level is CapabilityLevel.VERIFIED
    assert results["bad"].level is CapabilityLevel.UNKNOWN


def test_diff_models_carries_capability_into_the_report() -> None:
    report = diff_models(
        _listing("text-embedding-3-small"),
        _config(),
        capabilities=derive_capabilities(["text-embedding-3-small"]),
    )

    assert report.diffs[0].capability == "inferred"
    assert report.as_dict()["models"][0]["capability"] == "inferred"


def test_diff_models_without_capabilities_reports_unknown() -> None:
    report = diff_models(_listing("a"), _config())

    assert report.diffs[0].capability == "unknown"


# --- apply ----------------------------------------------------------------


def _write_config(tmp_path: Path, text: str = _CONFIG_TEXT) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_apply_writes_the_patch_and_keeps_a_backup(tmp_path: Path) -> None:
    path = _write_config(tmp_path)
    patch = diff_models(_listing("known", "fresh"), _config("known")).patch

    backup = apply_patch(path, patch, now=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC))

    assert backup.name == "config.yaml.bak.20260102T030405Z"
    assert backup.read_text(encoding="utf-8") == _CONFIG_TEXT
    assert "model_name: fresh" in path.read_text(encoding="utf-8")


def test_apply_of_an_empty_patch_writes_nothing(tmp_path: Path) -> None:
    path = _write_config(tmp_path)

    backup = apply_patch(path, "")

    assert not backup.exists()
    assert path.read_text(encoding="utf-8") == _CONFIG_TEXT


def test_apply_refuses_a_config_that_does_not_load(tmp_path: Path) -> None:
    path = _write_config(tmp_path, "model_list: not-a-list\n")

    with pytest.raises(ApplyError):
        apply_patch(path, diff_models(_listing("a"), _config()).patch)

    assert path.read_text(encoding="utf-8") == "model_list: not-a-list\n"


def test_apply_refuses_a_missing_config(tmp_path: Path) -> None:
    with pytest.raises(ApplyError):
        apply_patch(tmp_path / "absent.yaml", "x")


def test_apply_rolls_back_when_the_write_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write_config(tmp_path)
    patch = diff_models(_listing("known", "fresh"), _config("known")).patch
    real_write = Path.write_text

    def failing_write(self: Path, data: str, *args: object, **kwargs: object) -> int:
        if self == path:
            real_write(self, "corrupted: true\n", encoding="utf-8")
            raise OSError("disk full")
        return real_write(self, data, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "write_text", failing_write)

    with pytest.raises(ApplyError) as excinfo:
        apply_patch(path, patch)

    assert "rolled back" in str(excinfo.value)
    monkeypatch.undo()
    assert path.read_text(encoding="utf-8") == _CONFIG_TEXT


def test_backup_path_is_a_sibling_with_a_utc_stamp() -> None:
    path = Path("/etc/sabiroute/config.yaml")

    backup = backup_path_for(path, now=datetime(2026, 5, 6, 7, 8, 9, tzinfo=UTC))

    assert backup == Path("/etc/sabiroute/config.yaml.bak.20260506T070809Z")


# --- CLI ------------------------------------------------------------------


def test_cli_defaults_to_read_only_and_never_fetches(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listing = tmp_path / "models.json"
    listing.write_text(json.dumps(_listing("a")), encoding="utf-8")
    config = _write_config(tmp_path)

    code = run_models_discover(["discover", "--input", str(listing), "--config", str(config)])

    assert code == 0
    assert "MODEL DISCOVERY (read-only)" in capsys.readouterr().out
    assert config.read_text(encoding="utf-8") == _CONFIG_TEXT


def test_cli_rejects_live_without_a_base_url(capsys: pytest.CaptureFixture[str]) -> None:
    code = run_models_discover(["discover", "--live"])

    assert code == 2
    assert "--base-url" in capsys.readouterr().err


def test_cli_rejects_live_together_with_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listing = tmp_path / "models.json"
    listing.write_text(json.dumps(_listing("a")), encoding="utf-8")

    code = run_models_discover(
        ["discover", "--live", "--base-url", "http://upstream", "--input", str(listing)]
    )

    assert code == 2
    assert "exclusive" in capsys.readouterr().err


def test_cli_apply_requires_yes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    listing = tmp_path / "models.json"
    listing.write_text(json.dumps(_listing("a")), encoding="utf-8")
    config = _write_config(tmp_path)

    code = run_models_discover(
        ["discover", "--input", str(listing), "--config", str(config), "--apply"]
    )

    assert code == 2
    assert "--yes" in capsys.readouterr().err
    assert config.read_text(encoding="utf-8") == _CONFIG_TEXT


def test_cli_apply_with_yes_writes_and_reports_the_backup(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listing = tmp_path / "models.json"
    listing.write_text(json.dumps(_listing("known", "fresh")), encoding="utf-8")
    config = _write_config(tmp_path)

    code = run_models_discover(
        [
            "discover",
            "--input",
            str(listing),
            "--config",
            str(config),
            "--apply",
            "--yes",
        ]
    )

    assert code == 0
    assert "applied to" in capsys.readouterr().out
    assert "model_name: fresh" in config.read_text(encoding="utf-8")
    assert list(tmp_path.glob("config.yaml.bak.*"))


def test_cli_reports_a_provider_error_without_a_traceback(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_fetch(api_base: str, *, api_key: str | None = None, transport=None):
        raise ProviderError("http_401")

    monkeypatch.setattr("sabiroute.onboarding.discovery.fetch_models", failing_fetch)

    code = run_models_discover(["discover", "--live", "--base-url", "http://upstream"])

    assert code == 2
    assert "http_401" in capsys.readouterr().err


# --- changed detection ----------------------------------------------------


def test_a_model_pointing_elsewhere_is_changed_not_unchanged() -> None:
    report = diff_models(_listing("known"), _config("known"), base_url="http://elsewhere")

    assert report.diffs[0].status == "changed"
    assert "differs from" in report.diffs[0].detail
    assert report.counts()["changed"] == 1


def test_a_matching_base_url_is_unchanged() -> None:
    report = diff_models(_listing("known"), _config("known"), base_url="http://upstream/")

    assert report.diffs[0].status == "unchanged"


def test_without_a_base_url_nothing_is_claimed_changed() -> None:
    report = diff_models(_listing("known"), _config("known"))

    assert report.diffs[0].status == "unchanged"
    assert report.counts()["changed"] == 0


def test_a_changed_model_is_never_rewritten_by_the_patch() -> None:
    report = diff_models(_listing("known"), _config("known"), base_url="http://elsewhere")

    assert report.patch == ""
