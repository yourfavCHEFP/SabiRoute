"""FS-008 S3 (§12): OpenRig interop — export a preset, import a rig spec.

Two directions, and they are deliberately asymmetric (D-7: export first).

**Export (§12.1).** For each seat, write an OpenRig *community-harness preset*
whose ``command`` is the bare executable ``sabiroute seat exec <seat>``. That
command is a single argv token with no shell syntax, because OpenRig refuses
shell metacharacters in preset commands. The wrapper connects the seat and
launches the harness, so OpenRig supplies the terminal and team features while
SabiRoute supplies models, keys, budget and telemetry.

**Import (§12.2).** Read a *subset* of an OpenRig rig spec — seats (name,
harness, model) — and emit a ``sabicrew.yaml`` format 1. Unsupported fields are
reported, never silently dropped: every ignored field is listed in the command
output and as a comment header in the generated file. Manifest provenance is
carried through, so a harness with no SabiRoute manifest becomes ``status:
local`` and an ``untested`` harness keeps its flag; both surface at ``up`` time
as gate warnings rather than as a hidden pass.

**D-09.** No OpenRig code or text is copied into the preset or this repository.
Field names follow OpenRig's public schema only. The pinned release's license
and notice files are re-checked at export and import time; a changed license
fails the operation with ``openrig_license_changed`` pending owner review.

Refusal codes are stable so a caller can report exactly which rule refused:

``openrig_license_changed`` · ``openrig_shell_syntax`` · ``openrig_unknown_field``
· ``openrig_unsupported_format`` · ``openrig_empty_rig`` · ``openrig_bad_seat``
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .errors import HarnessManifestError

#: The OpenRig release this module was written against. Recorded in every
#: export as ``preset_schema_ref`` so a reader can tell which schema the
#: generated preset claims to conform to.
PINNED_OPENRIG_VERSION = "0.7.24"
PINNED_OPENRIG_COMMIT = "be696ea4c254dd9367f967cdb9e1d6c7ea4ae937"
PRESET_SCHEMA_REF = (
    f"openrig@{PINNED_OPENRIG_VERSION}/docs/reference/community-harness-presets.md"
)

#: The pinned release's license, as recorded in the teardown. A different
#: value at check time means the pin moved and an owner must look at it.
PINNED_LICENSE = "Apache-2.0"

#: Community-harness preset format this module emits.
PRESET_FORMAT = 1

#: Fields a community-harness preset may carry (OpenRig's public schema).
PRESET_FIELDS = frozenset(
    {
        "format",
        "command",
        "maintainer",
        "limits",
        "launch_result",
        "names_conversation",
        "resume",
        "startup_assisted",
        "first_input",
        "runner",
        "passes_model",
        "launch_wrapper",
    }
)

#: Shell syntax OpenRig refuses in a preset command. The command we emit is a
#: bare argv, so this is a guard on our own output, not on user input.
_SHELL_SYNTAX = re.compile(r"[|&;<>$`(){}\[\]*?~\\\n\r]")

#: Rig-spec fields this importer understands. Everything else is reported.
RIG_TOP_FIELDS = frozenset({"format", "name", "seats"})
RIG_SEAT_FIELDS = frozenset({"name", "harness", "model"})


class OpenRigError(HarnessManifestError):
    """An OpenRig operation was refused. ``code`` names the rule."""

    def __init__(self, code: str, detail: str, *, path: str | None = None) -> None:
        self.code = code
        self.detail = detail
        self.path = path
        location = path if path is not None else "<openrig>"
        super().__init__(f"{location}: {code}: {detail}")


# ---------------------------------------------------------------------------
# License / notice check (D-09), shared by both directions
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LicenseCheck:
    """The outcome of re-checking the pinned release's license at run time.

    ``checked`` is False when no license file could be read at all — the
    operation still proceeds, but the record says ``untested`` rather than
    claiming a pass it did not perform.
    """

    license_id: str | None
    checked: bool
    detail: str

    @property
    def ok(self) -> bool:
        return not self.checked or self.license_id == PINNED_LICENSE

    def as_dict(self) -> dict[str, object]:
        return {
            "license": self.license_id,
            "expected": PINNED_LICENSE,
            "checked": self.checked,
            "ok": self.ok,
            "detail": self.detail,
        }


def check_license(license_text: str | None) -> LicenseCheck:
    """Re-check the pinned release's license from its text.

    A missing text is ``untested``, never a silent pass. A text that does not
    name the pinned license fails the operation: the pin moved, and an owner
    has to decide whether the new terms still allow this interop.
    """

    if license_text is None:
        return LicenseCheck(
            license_id=None,
            checked=False,
            detail="no license file was readable; recorded as untested",
        )
    if "Apache License" in license_text and "Version 2.0" in license_text:
        return LicenseCheck(
            license_id=PINNED_LICENSE,
            checked=True,
            detail="pinned release license unchanged",
        )
    return LicenseCheck(
        license_id="unknown",
        checked=True,
        detail=(
            f"pinned release license is no longer {PINNED_LICENSE}; "
            "owner review required before interop continues"
        ),
    )


def _require_license(check: LicenseCheck) -> None:
    if not check.ok:
        raise OpenRigError("openrig_license_changed", check.detail)


# ---------------------------------------------------------------------------
# §12.1 Export
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PresetSeat:
    """One seat to export. ``name`` is the seat name OpenRig will show."""

    name: str
    harness: str


@dataclass(frozen=True)
class PresetExport:
    """A generated community-harness preset plus what was and was not checked."""

    rig: str
    seat: str
    document: dict[str, Any]
    preset_schema_ref: str = PRESET_SCHEMA_REF
    #: ``passed`` when OpenRig's own validator ran and accepted the preset,
    #: ``untested`` when OpenRig is not installed. Never a silent pass.
    validator: str = "untested"
    license: LicenseCheck = field(
        default_factory=lambda: check_license(None)
    )

    def as_dict(self) -> dict[str, object]:
        return {
            "rig": self.rig,
            "seat": self.seat,
            "preset": self.document,
            "preset_schema_ref": self.preset_schema_ref,
            "validator": self.validator,
            "license": self.license.as_dict(),
        }


def preset_command(seat: str) -> str:
    """The bare argv OpenRig types into the seat's pane.

    One executable and two arguments, no shell syntax anywhere: OpenRig
    refuses metacharacters, and a wrapper that needed a shell would be a
    command injection surface in someone else's terminal.
    """

    if not seat or _SHELL_SYNTAX.search(seat) or any(c.isspace() for c in seat):
        raise OpenRigError(
            "openrig_shell_syntax",
            f"seat name {seat!r} cannot be expressed as a bare argv token",
        )
    return f"sabiroute seat exec {seat}"


def build_preset(
    rig: str,
    seat: PresetSeat,
    *,
    maintainer: str = "sabiroute",
    license_check: LicenseCheck | None = None,
) -> PresetExport:
    """Build one community-harness preset for ``seat``.

    The preset carries only fields OpenRig's public schema defines. It does
    not carry the model: OpenRig does not place models, and the seat's model
    is SabiRoute's to supply through the wrapper.
    """

    check = license_check if license_check is not None else check_license(None)
    _require_license(check)
    command = preset_command(seat.name)
    document: dict[str, Any] = {
        "format": PRESET_FORMAT,
        "command": command,
        "maintainer": maintainer,
    }
    unknown = set(document) - PRESET_FIELDS
    if unknown:  # pragma: no cover - guards this module's own output
        raise OpenRigError(
            "openrig_unknown_field",
            f"preset carries fields OpenRig does not define: {sorted(unknown)}",
        )
    return PresetExport(
        rig=rig,
        seat=seat.name,
        document=document,
        license=check,
    )


def export_presets(
    rig: str,
    seats: Iterable[PresetSeat],
    *,
    maintainer: str = "sabiroute",
    license_check: LicenseCheck | None = None,
    validator: str = "untested",
) -> list[PresetExport]:
    """Build one preset per seat. An empty team exports nothing, not a stub."""

    check = license_check if license_check is not None else check_license(None)
    _require_license(check)
    exports = [
        build_preset(rig, seat, maintainer=maintainer, license_check=check)
        for seat in seats
    ]
    if validator not in {"passed", "untested"}:
        raise OpenRigError(
            "openrig_unknown_field", f"unknown validator state {validator!r}"
        )
    return [
        PresetExport(
            rig=item.rig,
            seat=item.seat,
            document=item.document,
            preset_schema_ref=item.preset_schema_ref,
            validator=validator,
            license=item.license,
        )
        for item in exports
    ]


def render_preset(export: PresetExport) -> str:
    """Render a preset as YAML text, deterministically."""

    import yaml

    text: str = yaml.safe_dump(
        export.document, sort_keys=False, default_flow_style=False
    )
    return text


# ---------------------------------------------------------------------------
# §12.2 Import
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ImportedSeat:
    """One seat read out of a rig spec, with its manifest provenance."""

    name: str
    harness: str
    model: str
    #: ``local`` when the harness has no SabiRoute manifest, else ``manifest``.
    status: str = "manifest"
    #: Carried through from the manifest: an untested harness stays untested.
    untested: bool = False


@dataclass(frozen=True)
class RigImport:
    """The result of reading a rig spec: the seats plus everything ignored."""

    name: str
    seats: tuple[ImportedSeat, ...]
    #: Every field that was read and not carried, as ``path`` strings.
    ignored: tuple[str, ...] = ()
    license: LicenseCheck = field(default_factory=lambda: check_license(None))

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "seats": [
                {
                    "name": seat.name,
                    "harness": seat.harness,
                    "model": seat.model,
                    "status": seat.status,
                    "untested": seat.untested,
                }
                for seat in self.seats
            ],
            "ignored": list(self.ignored),
            "license": self.license.as_dict(),
        }


def _as_mapping(value: object, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise OpenRigError(
            "openrig_unsupported_format", f"{where} must be a mapping"
        )
    return value


def read_rig_spec(
    document: object,
    *,
    known_harnesses: Sequence[str] = (),
    untested_harnesses: Sequence[str] = (),
    license_check: LicenseCheck | None = None,
) -> RigImport:
    """Read the supported subset of a rig spec.

    ``known_harnesses`` are the manifest ids SabiRoute can resolve; a seat
    whose harness is absent from it is marked ``status: local`` so ``up``
    reports a gate warning instead of pretending the harness is known.
    ``untested_harnesses`` keeps the manifest's own ``untested`` flag.
    """

    check = license_check if license_check is not None else check_license(None)
    _require_license(check)
    root = _as_mapping(document, "rig spec")
    ignored: list[str] = []
    for key in root:
        if key not in RIG_TOP_FIELDS:
            ignored.append(str(key))

    raw_seats = root.get("seats")
    if not isinstance(raw_seats, Sequence) or isinstance(raw_seats, (str, bytes)):
        raise OpenRigError(
            "openrig_unsupported_format", "rig spec must carry a 'seats' list"
        )
    if not raw_seats:
        raise OpenRigError("openrig_empty_rig", "rig spec carries no seats")

    known = set(known_harnesses)
    untested = set(untested_harnesses)
    seats: list[ImportedSeat] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_seats):
        entry = _as_mapping(raw, f"seats[{index}]")
        for key in entry:
            if key not in RIG_SEAT_FIELDS:
                ignored.append(f"seats[{index}].{key}")
        name = entry.get("name")
        harness = entry.get("harness")
        model = entry.get("model")
        if not isinstance(name, str) or not name:
            raise OpenRigError(
                "openrig_bad_seat", f"seats[{index}] has no usable name"
            )
        if not isinstance(harness, str) or not harness:
            raise OpenRigError(
                "openrig_bad_seat", f"seats[{index}] ({name}) has no harness"
            )
        if not isinstance(model, str) or not model:
            raise OpenRigError(
                "openrig_bad_seat", f"seats[{index}] ({name}) has no model"
            )
        if name in seen:
            raise OpenRigError(
                "openrig_bad_seat", f"seat name {name!r} appears twice"
            )
        seen.add(name)
        seats.append(
            ImportedSeat(
                name=name,
                harness=harness,
                model=model,
                status="manifest" if harness in known else "local",
                untested=harness in untested,
            )
        )

    rig_name = root.get("name")
    return RigImport(
        name=rig_name if isinstance(rig_name, str) and rig_name else "imported",
        seats=tuple(seats),
        ignored=tuple(ignored),
        license=check,
    )


def render_sabicrew(imported: RigImport) -> str:
    """Render the import as a ``sabicrew.yaml`` format 1 document.

    Ignored fields are written as a comment header, so the file itself says
    what was dropped rather than leaving that only in the command output.
    """

    import yaml

    lines: list[str] = []
    if imported.ignored:
        lines.append("# Fields present in the rig spec and not carried over:")
        lines.extend(f"#   {path}" for path in imported.ignored)
        lines.append("")
    document: dict[str, Any] = {
        "format": 1,
        "name": imported.name,
        "project": imported.name,
        "restart_policy": "none",
        "seats": [
            {
                "name": seat.name,
                "harness": seat.harness,
                "model": seat.model,
                **({"status": "local"} if seat.status == "local" else {}),
                **({"untested": True} if seat.untested else {}),
            }
            for seat in imported.seats
        ],
    }
    lines.append(yaml.safe_dump(document, sort_keys=False, default_flow_style=False))
    return "".join(lines)
