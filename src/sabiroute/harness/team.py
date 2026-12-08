"""FS-008 S2 (§9): ``sabicrew.yaml`` format 1 — parse, validate, plan, run.

The team file is data, never code. This module is the pure policy core: it
parses and validates the document, resolves every seat against the manifest
registry and the capability gate, and produces a deterministic plan. It never
starts a process, issues a key or writes a file; the caller owns those.

Every rule in §9 is enforced here and named by a stable refusal code so a
caller can report exactly which rule refused the file:

``unsupported_format`` · ``unknown_field`` · ``duplicate_seat_name`` ·
``seat_name_collision`` · ``unknown_harness`` · ``capability_blocked`` ·
``team_budget_cap`` · ``secret_in_team_file`` · ``invalid_restart_policy`` ·
``invalid_budget`` · ``empty_team``
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from .errors import HarnessManifestError
from .loader import ManifestRegistry
from .model import HarnessManifest
from .seats import GateResult

#: The only format this module understands (D-5).
TEAM_FORMAT = 1
#: The file name the CLI looks for when ``--team`` names a directory.
TEAM_FILE_NAME = "sabicrew.yaml"

RESTART_POLICIES = ("none", "on-failure")

#: Fields allowed at each level. Anything else is refused by name (§9 rule 1).
FILE_FIELDS = frozenset({"format", "name", "project", "restart_policy", "seats"})
SEAT_FIELDS = frozenset(
    {
        "name",
        "harness",
        "model",
        "budget",
        "permissions",
        "cwd",
        "guidance",
        # §12.2 provenance, written by an OpenRig import.
        "status",
        "untested",
    }
)
#: The only provenance values a seat entry may carry.
SEAT_STATUSES = ("manifest", "local")
BUDGET_FIELDS = frozenset({"usd"})

#: A key-shaped token anywhere in the file is refused (§9 rule 6). The team
#: file never carries key material; keys are issued per seat at spawn time.
_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"\bsabiroute[_-]?sk[_-][A-Za-z0-9_\-]{8,}", re.IGNORECASE),
    re.compile(r"\bapi[_-]?key\s*[:=]", re.IGNORECASE),
    re.compile(r"\bsecret\s*[:=]", re.IGNORECASE),
    re.compile(r"\bbearer\s+[A-Za-z0-9._\-]{12,}", re.IGNORECASE),
)


class TeamSpecError(HarnessManifestError):
    """A team file was refused. ``code`` names the rule that refused it."""

    def __init__(self, code: str, detail: str, *, path: str | None = None) -> None:
        self.code = code
        self.detail = detail
        self.path = path
        location = path if path is not None else "<team>"
        super().__init__(f"{location}: {code}: {detail}")


@dataclass(frozen=True)
class TeamSeat:
    """One seat entry, validated but not yet resolved against the registry."""

    name: str
    harness: str
    model: str
    budget_usd: Decimal | None = None
    permissions: str | None = None
    cwd: str = "."
    guidance: str | None = None
    #: Provenance carried in by an OpenRig import (§12.2). ``local`` means the
    #: harness has no SabiRoute manifest; ``untested`` keeps the manifest's own
    #: flag. Both are annotations that surface as gate warnings at ``up`` time,
    #: never as a hidden pass, and neither changes what the plan does.
    status: str = "manifest"
    untested: bool = False


@dataclass(frozen=True)
class TeamSpec:
    """A validated format-1 team file."""

    format: int
    name: str
    project: str
    restart_policy: str
    seats: tuple[TeamSeat, ...]

    @property
    def total_budget_usd(self) -> Decimal:
        return sum(
            (seat.budget_usd for seat in self.seats if seat.budget_usd is not None),
            Decimal("0"),
        )


@dataclass(frozen=True)
class SeatPlan:
    """One seat's resolved plan: everything the dry run prints (§9 rule 7)."""

    name: str
    harness: str
    model: str
    manifest_sha256: str
    gate_allowed: bool
    gate_reason: str | None
    permission_profile: str
    budget_usd: Decimal | None
    cwd: str
    guidance: str | None
    rendered_files: tuple[str, ...]
    untested: bool
    #: §12.2 provenance: ``local`` when the entry came from an OpenRig import
    #: whose harness has no SabiRoute manifest. Surfaces as a gate warning.
    status: str = "manifest"


@dataclass(frozen=True)
class TeamPlan:
    """The whole team's plan. Deterministic for identical input."""

    name: str
    project: str
    restart_policy: str
    seats: tuple[SeatPlan, ...]
    total_budget_usd: Decimal
    budget_cap_usd: Decimal | None

    @property
    def over_cap(self) -> bool:
        return (
            self.budget_cap_usd is not None
            and self.total_budget_usd > self.budget_cap_usd
        )


def _as_mapping(value: object, *, where: str, path: str | None) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TeamSpecError("invalid_structure", f"{where} must be a mapping", path=path)
    return value


def _refuse_unknown(
    mapping: Mapping[str, Any], allowed: frozenset[str], *, where: str, path: str | None
) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        names = ", ".join(repr(item) for item in unknown)
        raise TeamSpecError(
            "unknown_field", f"{where}: unknown field(s) {names}", path=path
        )


def _require_str(
    mapping: Mapping[str, Any], key: str, *, where: str, path: str | None
) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise TeamSpecError(
            "invalid_structure", f"{where}.{key} must be a non-empty string", path=path
        )
    return value.strip()


def _optional_str(
    mapping: Mapping[str, Any], key: str, *, where: str, path: str | None
) -> str | None:
    value = mapping.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise TeamSpecError(
            "invalid_structure", f"{where}.{key} must be a non-empty string", path=path
        )
    return value.strip()


def _parse_status(
    mapping: Mapping[str, Any], *, where: str, path: str | None
) -> str:
    """Read the §12.2 provenance annotation. Absent means ``manifest``."""

    value = mapping.get("status")
    if value is None:
        return "manifest"
    if value not in SEAT_STATUSES:
        raise TeamSpecError(
            "invalid_structure",
            f"{where}.status must be one of {list(SEAT_STATUSES)}",
            path=path,
        )
    return str(value)


def _parse_untested(
    mapping: Mapping[str, Any], *, where: str, path: str | None
) -> bool:
    """Read the §12.2 ``untested`` flag. Absent means not flagged."""

    value = mapping.get("untested")
    if value is None:
        return False
    if not isinstance(value, bool):
        raise TeamSpecError(
            "invalid_structure", f"{where}.untested must be a boolean", path=path
        )
    return value


def _parse_budget(value: object, *, where: str, path: str | None) -> Decimal | None:
    if value is None:
        return None
    mapping = _as_mapping(value, where=f"{where}.budget", path=path)
    _refuse_unknown(mapping, BUDGET_FIELDS, where=f"{where}.budget", path=path)
    raw = mapping.get("usd")
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        raise TeamSpecError(
            "invalid_budget", f"{where}.budget.usd must be a number", path=path
        )
    try:
        amount = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise TeamSpecError(
            "invalid_budget", f"{where}.budget.usd is not a number: {raw!r}", path=path
        ) from exc
    if amount < 0:
        raise TeamSpecError(
            "invalid_budget", f"{where}.budget.usd must not be negative", path=path
        )
    return amount


def _scan_for_secrets(document: object, *, path: str | None) -> None:
    """Refuse a file that carries key material anywhere (§9 rule 6)."""

    def walk(node: object) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                if isinstance(key, str) and key.lower() in ("key", "api_key", "token"):
                    raise TeamSpecError(
                        "secret_in_team_file",
                        f"field {key!r} is not allowed in a team file; keys are "
                        "issued per seat at spawn time",
                        path=path,
                    )
                walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)
        elif isinstance(node, str):
            for pattern in _SECRET_PATTERNS:
                if pattern.search(node):
                    raise TeamSpecError(
                        "secret_in_team_file",
                        "the file contains a key-shaped value; keys are issued per "
                        "seat at spawn time and never written to a team file",
                        path=path,
                    )

    walk(document)


def parse_team_spec(document: object, *, path: str | None = None) -> TeamSpec:
    """Validate a parsed YAML document and return the typed team spec.

    Raises :class:`TeamSpecError` naming the rule that refused the file.
    """
    _scan_for_secrets(document, path=path)
    root = _as_mapping(document, where="team file", path=path)
    _refuse_unknown(root, FILE_FIELDS, where="team file", path=path)

    raw_format = root.get("format")
    if raw_format != TEAM_FORMAT or isinstance(raw_format, bool):
        raise TeamSpecError(
            "unsupported_format",
            f"format must be {TEAM_FORMAT}, got {raw_format!r}",
            path=path,
        )

    name = _require_str(root, "name", where="team file", path=path)
    project = _require_str(root, "project", where="team file", path=path)

    restart_policy = root.get("restart_policy", "none")
    if restart_policy not in RESTART_POLICIES:
        raise TeamSpecError(
            "invalid_restart_policy",
            f"restart_policy must be one of {', '.join(RESTART_POLICIES)}; "
            f"got {restart_policy!r}",
            path=path,
        )

    raw_seats = root.get("seats")
    if not isinstance(raw_seats, Sequence) or isinstance(raw_seats, (str, bytes)):
        raise TeamSpecError("invalid_structure", "seats must be a list", path=path)
    if not raw_seats:
        raise TeamSpecError("empty_team", "the team has no seats", path=path)

    seats: list[TeamSeat] = []
    seen: set[str] = set()
    for index, raw_seat in enumerate(raw_seats):
        where = f"seats[{index}]"
        seat_map = _as_mapping(raw_seat, where=where, path=path)
        _refuse_unknown(seat_map, SEAT_FIELDS, where=where, path=path)
        seat_name = _require_str(seat_map, "name", where=where, path=path)
        if seat_name in seen:
            raise TeamSpecError(
                "duplicate_seat_name",
                f"{where}: seat name {seat_name!r} is used more than once",
                path=path,
            )
        seen.add(seat_name)
        seats.append(
            TeamSeat(
                name=seat_name,
                harness=_require_str(seat_map, "harness", where=where, path=path),
                model=_require_str(seat_map, "model", where=where, path=path),
                budget_usd=_parse_budget(
                    seat_map.get("budget"), where=where, path=path
                ),
                permissions=_optional_str(
                    seat_map, "permissions", where=where, path=path
                ),
                cwd=_optional_str(seat_map, "cwd", where=where, path=path) or ".",
                guidance=_optional_str(seat_map, "guidance", where=where, path=path),
                status=_parse_status(seat_map, where=where, path=path),
                untested=_parse_untested(seat_map, where=where, path=path),
            )
        )

    return TeamSpec(
        format=TEAM_FORMAT,
        name=name,
        project=project,
        restart_policy=restart_policy,
        seats=tuple(seats),
    )


def plan_team(
    spec: TeamSpec,
    *,
    registry: ManifestRegistry,
    gate: Callable[[HarnessManifest, str], GateResult],
    live_seat_names: Iterable[str] = (),
    budget_cap_usd: Decimal | None = None,
    path: str | None = None,
) -> TeamPlan:
    """Resolve every seat and build the deterministic plan (§9 rules 3-5, 7).

    The whole file is refused before any seat starts if any seat fails: there
    is no partial crew. ``gate`` is the caller's capability gate, so this
    module stays free of evidence and clock dependencies.
    """
    live = set(live_seat_names)
    plans: list[SeatPlan] = []

    for seat in spec.seats:
        if seat.name in live:
            raise TeamSpecError(
                "seat_name_collision",
                f"seat {seat.name!r} already exists in project {spec.project!r}",
                path=path,
            )
        entry = registry.get(seat.harness)
        if entry is None:
            known = ", ".join(registry.ids()) or "none"
            raise TeamSpecError(
                "unknown_harness",
                f"seat {seat.name!r}: harness {seat.harness!r} is not in the "
                f"registry; known ids: {known}",
                path=path,
            )
        manifest = entry.manifest

        if seat.permissions is not None and manifest.mode(seat.permissions) is None:
            raise TeamSpecError(
                "unknown_permission_profile",
                f"seat {seat.name!r}: permission profile {seat.permissions!r} "
                f"does not exist in harness {seat.harness!r}",
                path=path,
            )

        result = gate(manifest, seat.model)
        if not result.allowed:
            reasons = "; ".join(block.reason for block in result.blocks)
            raise TeamSpecError(
                "capability_blocked",
                f"seat {seat.name!r}: model {seat.model!r} is blocked: {reasons}",
                path=path,
            )

        plans.append(
            SeatPlan(
                name=seat.name,
                harness=seat.harness,
                model=seat.model,
                manifest_sha256=entry.sha256,
                gate_allowed=True,
                gate_reason=None,
                permission_profile=seat.permissions or manifest.permissions_default,
                budget_usd=seat.budget_usd,
                cwd=seat.cwd,
                guidance=seat.guidance,
                rendered_files=tuple(
                    sorted(item.path for item in manifest.connect_files)
                ),
                untested=not manifest.verified_against.is_tested,
                status=seat.status,
            )
        )

    total = sum(
        (plan.budget_usd for plan in plans if plan.budget_usd is not None),
        Decimal("0"),
    )
    if budget_cap_usd is not None and total > budget_cap_usd:
        raise TeamSpecError(
            "team_budget_cap",
            f"total budget {total} exceeds the cap {budget_cap_usd}",
            path=path,
        )

    return TeamPlan(
        name=spec.name,
        project=spec.project,
        restart_policy=spec.restart_policy,
        seats=tuple(plans),
        total_budget_usd=total,
        budget_cap_usd=budget_cap_usd,
    )


def render_plan(plan: TeamPlan) -> str:
    """Render the dry-run plan. Byte-stable for identical input (§9 rule 7)."""

    cap = plan.budget_cap_usd if plan.budget_cap_usd is not None else "none"
    lines = [
        f"team: {plan.name}",
        f"project: {plan.project}",
        f"restart_policy: {plan.restart_policy}",
        f"seats: {len(plan.seats)}",
        f"total_budget_usd: {plan.total_budget_usd}",
        f"budget_cap_usd: {cap}",
        "",
    ]
    for seat in plan.seats:
        budget = seat.budget_usd if seat.budget_usd is not None else "none"
        guidance = seat.guidance if seat.guidance is not None else "none"
        lines.extend(
            [
                f"seat: {seat.name}",
                f"  harness: {seat.harness}",
                f"  manifest_sha256: {seat.manifest_sha256}",
                f"  model: {seat.model}",
                f"  gate: {'allowed' if seat.gate_allowed else 'blocked'}",
                f"  permissions: {seat.permission_profile}",
                f"  budget_usd: {budget}",
                f"  cwd: {seat.cwd}",
                f"  guidance: {guidance}",
                f"  untested: {'yes' if seat.untested else 'no'}",
                "  files:",
            ]
        )
        if seat.rendered_files:
            lines.extend(f"    - {item}" for item in seat.rendered_files)
        else:
            lines.append("    (none)")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


__all__ = [
    "BUDGET_FIELDS",
    "FILE_FIELDS",
    "RESTART_POLICIES",
    "SEAT_FIELDS",
    "TEAM_FILE_NAME",
    "TEAM_FORMAT",
    "SeatPlan",
    "TeamPlan",
    "TeamSeat",
    "TeamSpec",
    "TeamSpecError",
    "parse_team_spec",
    "plan_team",
    "render_plan",
]
