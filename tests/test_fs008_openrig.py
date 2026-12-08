"""FS-008 S3 (§12): OpenRig export and import.

Export writes a community-harness preset whose command is a bare argv; import
reads a subset of a rig spec and reports everything it did not carry. Both
re-check the pinned release's license, and neither claims a pass it did not
perform.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from sabiroute.harness.openrig import (
    PINNED_LICENSE,
    PRESET_SCHEMA_REF,
    OpenRigError,
    PresetSeat,
    build_preset,
    check_license,
    export_presets,
    preset_command,
    read_rig_spec,
    render_preset,
    render_sabicrew,
)
from sabiroute.harness.team import parse_team_spec

APACHE = "Apache License\nVersion 2.0, January 2004\n"


# --- §12.1 export -----------------------------------------------------------


def test_preset_command_is_a_bare_argv() -> None:
    """OpenRig refuses shell syntax, so the command is one argv, no shell."""

    assert preset_command("alpha") == "sabiroute seat exec alpha"


@pytest.mark.parametrize("seat", ["a;rm -rf /", "a|b", "$(id)", "a b", "a`id`"])
def test_preset_command_refuses_shell_syntax(seat: str) -> None:
    with pytest.raises(OpenRigError) as excinfo:
        preset_command(seat)
    assert excinfo.value.code == "openrig_shell_syntax"


def test_preset_carries_only_openrig_fields() -> None:
    export = build_preset("crew", PresetSeat(name="alpha", harness="claude"))
    assert export.document == {
        "format": 1,
        "command": "sabiroute seat exec alpha",
        "maintainer": "sabiroute",
    }
    # The model is not placed: OpenRig does not place models (§12.1).
    assert "model" not in export.document
    assert export.preset_schema_ref == PRESET_SCHEMA_REF


def test_export_reports_untested_when_openrig_is_absent() -> None:
    """Never a silent pass: no validator run means ``untested``."""

    exports = export_presets(
        "crew", [PresetSeat(name="alpha", harness="claude")], validator="untested"
    )
    assert exports[0].validator == "untested"
    assert exports[0].as_dict()["validator"] == "untested"


def test_export_one_preset_per_seat() -> None:
    exports = export_presets(
        "crew",
        [
            PresetSeat(name="alpha", harness="claude"),
            PresetSeat(name="beta", harness="codex"),
        ],
    )
    assert [item.seat for item in exports] == ["alpha", "beta"]
    assert [item.document["command"] for item in exports] == [
        "sabiroute seat exec alpha",
        "sabiroute seat exec beta",
    ]


def test_rendered_preset_round_trips() -> None:
    export = build_preset("crew", PresetSeat(name="alpha", harness="claude"))
    assert yaml.safe_load(render_preset(export)) == export.document


# --- D-09 license check -----------------------------------------------------


def test_license_unchanged_passes() -> None:
    check = check_license(APACHE)
    assert check.ok
    assert check.license_id == PINNED_LICENSE


def test_missing_license_is_untested_not_a_pass() -> None:
    check = check_license(None)
    assert check.checked is False
    assert check.ok  # absence does not block, but it is recorded as untested
    assert "untested" in check.detail


def test_changed_license_refuses_the_export() -> None:
    check = check_license("MIT License\n\nPermission is hereby granted...")
    assert not check.ok
    with pytest.raises(OpenRigError) as excinfo:
        export_presets(
            "crew", [PresetSeat(name="alpha", harness="claude")], license_check=check
        )
    assert excinfo.value.code == "openrig_license_changed"


# --- §12.2 import -----------------------------------------------------------


def _rig(**overrides: object) -> dict[str, object]:
    document: dict[str, object] = {
        "format": 1,
        "name": "crew",
        "seats": [
            {"name": "alpha", "harness": "claude", "model": "primary"},
            {"name": "beta", "harness": "codex", "model": "secondary"},
        ],
    }
    document.update(overrides)
    return document


def test_import_reads_the_supported_subset() -> None:
    imported = read_rig_spec(_rig(), known_harnesses=["claude", "codex"])
    assert [seat.name for seat in imported.seats] == ["alpha", "beta"]
    assert [seat.model for seat in imported.seats] == ["primary", "secondary"]
    assert imported.ignored == ()


def test_import_reports_unsupported_fields() -> None:
    """Unsupported fields are reported, never silently dropped."""

    document = _rig()
    document["tmux"] = {"layout": "tiled"}
    document["seats"][0]["guidance"] = "be brief"  # type: ignore[index]
    imported = read_rig_spec(document, known_harnesses=["claude", "codex"])
    assert imported.ignored == ("tmux", "seats[0].guidance")


def test_import_writes_ignored_fields_as_a_comment_header() -> None:
    document = _rig()
    document["tmux"] = {"layout": "tiled"}
    imported = read_rig_spec(document, known_harnesses=["claude", "codex"])
    text = render_sabicrew(imported)
    assert text.startswith("# Fields present in the rig spec and not carried over:")
    assert "#   tmux" in text


def test_import_marks_unknown_harness_local() -> None:
    imported = read_rig_spec(_rig(), known_harnesses=["claude"])
    by_name = {seat.name: seat for seat in imported.seats}
    assert by_name["alpha"].status == "manifest"
    assert by_name["beta"].status == "local"


def test_import_keeps_the_untested_flag() -> None:
    imported = read_rig_spec(
        _rig(), known_harnesses=["claude", "codex"], untested_harnesses=["codex"]
    )
    by_name = {seat.name: seat for seat in imported.seats}
    assert by_name["beta"].untested is True
    assert by_name["alpha"].untested is False


def test_import_output_parses_as_a_team_file() -> None:
    """The generated file is a valid format-1 team file, provenance included."""

    imported = read_rig_spec(_rig(), known_harnesses=["claude"])
    document = yaml.safe_load(render_sabicrew(imported))
    spec = parse_team_spec(document)
    assert spec.format == 1
    by_name = {seat.name: seat for seat in spec.seats}
    assert by_name["alpha"].status == "manifest"
    assert by_name["beta"].status == "local"


def test_import_refuses_an_empty_rig() -> None:
    with pytest.raises(OpenRigError) as excinfo:
        read_rig_spec({"format": 1, "name": "crew", "seats": []})
    assert excinfo.value.code == "openrig_empty_rig"


def test_import_refuses_a_seat_without_a_model() -> None:
    document = {"format": 1, "name": "crew", "seats": [{"name": "a", "harness": "c"}]}
    with pytest.raises(OpenRigError) as excinfo:
        read_rig_spec(document)
    assert excinfo.value.code == "openrig_bad_seat"


def test_import_refuses_a_duplicate_seat_name() -> None:
    document = {
        "format": 1,
        "name": "crew",
        "seats": [
            {"name": "a", "harness": "c", "model": "m"},
            {"name": "a", "harness": "c", "model": "m"},
        ],
    }
    with pytest.raises(OpenRigError) as excinfo:
        read_rig_spec(document)
    assert excinfo.value.code == "openrig_bad_seat"


def test_import_refuses_a_changed_license() -> None:
    check = check_license("MIT License")
    with pytest.raises(OpenRigError) as excinfo:
        read_rig_spec(_rig(), license_check=check)
    assert excinfo.value.code == "openrig_license_changed"


# --- CLI verbs --------------------------------------------------------------


def test_import_verb_writes_a_team_file(tmp_path: Path) -> None:
    from fs008_support import make_harness

    from sabiroute.seat_supervisor_cli import (
        SupervisorCliDependencies,
        run_supervisor_verb,
    )

    harness = make_harness(tmp_path)
    spec_path = tmp_path / "rig.yaml"
    spec_path.write_text(yaml.safe_dump(_rig()), encoding="utf-8")
    out_path = tmp_path / "sabicrew.yaml"

    lines: list[str] = []
    deps = SupervisorCliDependencies(
        deps=_seat_deps(tmp_path, harness), stdout=lines.append
    )
    code = run_supervisor_verb(
        ["import", "--rig-spec", str(spec_path), "--out", str(out_path)], deps
    )
    assert code == 0
    assert out_path.exists()
    document = yaml.safe_load(out_path.read_text(encoding="utf-8"))
    assert document["format"] == 1
    assert [seat["name"] for seat in document["seats"]] == ["alpha", "beta"]


def test_export_verb_writes_one_preset_per_live_seat(tmp_path: Path) -> None:
    from fs008_support import make_harness

    from sabiroute.seat_supervisor_cli import (
        SupervisorCliDependencies,
        run_supervisor_verb,
    )

    harness = make_harness(tmp_path)
    out_dir = tmp_path / "presets"
    lines: list[str] = []
    deps = SupervisorCliDependencies(
        deps=_seat_deps(tmp_path, harness), stdout=lines.append
    )
    # No live seats: the export succeeds and writes nothing, rather than
    # inventing a preset for a seat that does not exist.
    code = run_supervisor_verb(
        ["export", "--rig", "crew", "--out", str(out_dir)], deps
    )
    assert code == 0
    assert not out_dir.exists() or list(out_dir.iterdir()) == []


def _seat_deps(tmp_path: Path, harness):  # noqa: ANN001, ANN202
    from test_fs008_sabicrew import _registry

    from sabiroute.seat_cli import SeatCliDependencies

    return SeatCliDependencies(
        settings=harness.daemon.options.settings,
        registry=_registry(),
        seat_service=harness.service,
        telemetry_store=harness.telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path,
        gateway_url="http://127.0.0.1:4000",
        known_models=frozenset({"gpt-6.2-astra"}),
    )
