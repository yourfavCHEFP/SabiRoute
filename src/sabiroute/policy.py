"""Config-as-code policy file (FS-005).

A versioned, schema-checked YAML document that describes routing policy. It is
validated before it is merged over `config.yaml`, and conflicts are errors in v1
(spec Q1's safe default) rather than silent overrides.

Every failure carries a stable code so CI and tooling can branch on it without
parsing prose.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

SCHEMA_VERSION = 1

#: Stable error codes. These are a contract: they appear in CLI exit paths and
#: in tests, so they change only deliberately.
CODE_SCHEMA_VERSION = "schema_version"
CODE_SCHEMA = "schema"
CODE_UNKNOWN_ALIAS = "unknown_alias"
CODE_DUPLICATE_ROUTE = "duplicate_route"
CODE_MISSING_DEPLOYMENT = "missing_deployment"
CODE_CONFLICT = "conflict"
CODE_UNKNOWN_POLICY = "unknown_policy"


class PolicyError(Exception):
    """A policy file that cannot be used, with a stable machine code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


class RoutePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alias: str
    policy: str
    deployment: str | None = None


class PolicyDocument(BaseModel):
    """The policy file's shape."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int
    policy_name: str
    routes: list[RoutePolicy] = Field(default_factory=list)
    defaults: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class LoadedPolicy:
    document: PolicyDocument
    digest: str
    path: Path

    @property
    def routing_table(self) -> dict[str, str]:
        """Alias -> policy name, which is what a request resolves through."""
        return {route.alias: route.policy for route in self.document.routes}

    @property
    def deployment_table(self) -> dict[str, str]:
        """Alias -> deployment, for routes that pin one."""
        return {
            route.alias: route.deployment
            for route in self.document.routes
            if route.deployment
        }


def normalize(document: PolicyDocument) -> str:
    """Canonical text the digest is taken over.

    Sorted keys and a stable separator, so a whitespace or reordering edit to
    the file does not change the digest but a semantic edit does.
    """
    payload = document.model_dump(mode="json")
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def digest_of(document: PolicyDocument) -> str:
    return hashlib.sha256(normalize(document).encode("utf-8")).hexdigest()


def load_policy(
    path: Path,
    *,
    known_deployments: set[str] | None = None,
    known_policies: set[str] | None = None,
    config_aliases: set[str] | None = None,
) -> LoadedPolicy:
    """Read, validate and digest a policy file.

    `known_deployments` and `config_aliases` are supplied when the caller can
    cross-check against `config.yaml`; omitted, the file is validated on its own
    shape only.
    """
    if not path.exists():
        raise PolicyError(CODE_SCHEMA, f"policy file not found: {path}")

    try:
        raw = yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise PolicyError(CODE_SCHEMA, f"policy file is not valid YAML: {exc}") from exc

    if not isinstance(raw, dict):
        raise PolicyError(CODE_SCHEMA, "policy file must be a mapping at the top level")

    version = raw.get("schema_version")
    if version != SCHEMA_VERSION:
        raise PolicyError(
            CODE_SCHEMA_VERSION,
            f"unsupported schema_version {version!r}; this build supports {SCHEMA_VERSION}",
        )

    try:
        document = PolicyDocument.model_validate(raw)
    except ValidationError as exc:
        raise PolicyError(CODE_SCHEMA, str(exc)) from exc

    seen: set[str] = set()
    for route in document.routes:
        if route.alias in seen:
            raise PolicyError(
                CODE_DUPLICATE_ROUTE, f"alias {route.alias!r} is routed twice"
            )
        seen.add(route.alias)

    if config_aliases is not None:
        unknown = sorted(seen - config_aliases)
        if unknown:
            raise PolicyError(
                CODE_UNKNOWN_ALIAS,
                "aliases not present in config.yaml: " + ", ".join(unknown),
            )

    if known_policies is not None:
        unknown_policies = sorted(
            {route.policy for route in document.routes} - known_policies
        )
        if unknown_policies:
            raise PolicyError(
                CODE_UNKNOWN_POLICY,
                "routes name policies that do not exist: "
                + ", ".join(unknown_policies)
                + "; known: "
                + ", ".join(sorted(known_policies)),
            )

    if known_deployments is not None:
        missing = sorted(
            {
                route.deployment
                for route in document.routes
                if route.deployment and route.deployment not in known_deployments
            }
        )
        if missing:
            raise PolicyError(
                CODE_MISSING_DEPLOYMENT,
                "routes name deployments that do not exist: " + ", ".join(missing),
            )

    return LoadedPolicy(document=document, digest=digest_of(document), path=path)


def unified_diff(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """Order-stable diff of two routing tables.

    Sorted by alias so the output is deterministic: the same pair of tables must
    always produce the same lines, in the same order.
    """
    lines: list[str] = []
    for alias in sorted(set(before) | set(after)):
        old = before.get(alias)
        new = after.get(alias)
        if old == new:
            continue
        if old is not None:
            lines.append(f"- route {alias}  policy={old}")
        if new is not None:
            lines.append(f"+ route {alias}  policy={new}")
    return lines


# --- startup integration ---------------------------------------------------

#: Where the runtime looks for a policy file when none is named.
POLICY_ENV_VAR = "SABIROUTE_POLICY_FILE"


def configured_policy_path(default: Path | None = None) -> Path | None:
    """The policy file the runtime should load, or None when there is none.

    Absent is a legitimate state: a deployment that has not adopted
    config-as-code keeps working exactly as before.
    """
    import os

    named = os.environ.get(POLICY_ENV_VAR, "").strip()
    if named:
        return Path(named)
    return default


def config_routing_table(config: Any) -> dict[str, str]:
    """The alias -> deployment table a gateway gets from `config.yaml` alone."""
    table: dict[str, str] = {}
    for deployment in getattr(config, "model_list", ()) or ():
        params = getattr(deployment, "litellm_params", None)
        route = getattr(params, "model", None) or getattr(deployment, "model_name", "")
        table[deployment.model_name] = str(route)
    return table


def policy_routing_table(loaded: LoadedPolicy, base: dict[str, str]) -> dict[str, str]:
    """The effective table after the policy is merged over `config.yaml`.

    v1 precedence (spec Q1's safe default): the policy may add an alias only for
    a deployment that already exists, and a conflicting redefinition is an
    error, never a silent override.
    """
    merged = dict(base)
    for route in loaded.document.routes:
        if route.deployment is None:
            continue
        if route.deployment not in base.values():
            raise PolicyError(
                CODE_MISSING_DEPLOYMENT,
                f"route {route.alias!r} names deployment {route.deployment!r}, "
                "which config.yaml does not declare",
            )
        existing = merged.get(route.alias)
        if existing is not None and existing != route.deployment:
            raise PolicyError(
                CODE_CONFLICT,
                f"route {route.alias!r} is {existing!r} in config.yaml but "
                f"{route.deployment!r} in the policy file; conflicts are errors in v1",
            )
        merged[route.alias] = route.deployment
    return merged


def shipped_policy_names(routes_dir: Path) -> set[str]:
    """Policy names declared by the route files on disk.

    Read from the files themselves rather than through PolicyRegistry, so
    validation can happen during config load without constructing a provider
    registry just to refuse a typo.
    """
    names: set[str] = set()
    if not routes_dir.is_dir():
        return names
    for path in sorted(routes_dir.glob("*.yaml")):
        try:
            raw = yaml.safe_load(path.read_text())
        except yaml.YAMLError:
            continue
        if isinstance(raw, dict) and isinstance(raw.get("name"), str):
            names.add(raw["name"])
        else:
            names.add(path.stem)
    return names
