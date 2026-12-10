"""TBR-17: radar and the tool catalog — two read-only joins over state we hold.

Both endpoints answer a question the console could not answer without opening
four views: *what is every deployment's live state* (radar) and *which
deployments can actually do this* (tool catalog).

Composed, not stored. Every field comes from a source that already exists --
``ProviderRegistry`` for the declaration, ``HealthRegistry`` for the live
state, the config's cost block for the price, ``capabilities`` for the
declaration vocabulary. Nothing here writes, caches or persists, so a restart
loses nothing because nothing was kept.

Two honesty rules, both from the console's standing contract:

* an unobserved deployment is ``observed: false`` and ``healthy: null``, never
  a healthy claim;
* an unknown price is ``null`` and ``priced: false``, never ``0``.

A capability declared ``"unknown"`` is not an available capability. It is
reported in ``unknown`` and never appears in the catalog's ``available``
index, because "we have not checked" is not "yes".
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from sabiroute.capabilities import Capability

from ..security.auth import require_admin_key
from .admin import _health_status, _state
from .freshness import declare_freshness

#: Same boundary as every other admin route: the dependency is declared on the
#: router, so a new route here cannot be added without it.
router = APIRouter(
    prefix="/admin",
    tags=["admin-radar"],
    dependencies=[Depends(require_admin_key)],
)

#: Radar is a join over live in-process state, so it is as fresh as the poll
#: that produced it and no fresher. Same window the health view declares.
RADAR_MAX_AGE_SECONDS = 15


def _provider_of(upstream_model: str | None) -> str | None:
    """The provider prefix of a LiteLLM model string, or None.

    ``anthropic/claude-x`` is Anthropic; a bare ``gpt-4o`` names no provider,
    and this returns None rather than guessing one.
    """
    if not upstream_model or "/" not in upstream_model:
        return None
    prefix = upstream_model.split("/", 1)[0].strip()
    return prefix or None


def _price_of(deployment: Any) -> tuple[str | None, str | None]:
    """(input, output) per million tokens as strings, or (None, None).

    Strings because the registry holds Decimals and JSON has no decimal type;
    None because an unpriced deployment must not render as free.
    """
    input_price = getattr(deployment, "input_cost_per_million_tokens", None)
    output_price = getattr(deployment, "output_cost_per_million_tokens", None)
    return (
        str(input_price) if input_price is not None else None,
        str(output_price) if output_price is not None else None,
    )


def _capabilities_of(deployment: Any) -> tuple[dict[str, Any], list[str]]:
    """(declared, unknown) — every capability name mapped to true/false/unknown.

    The registry keeps two sets, supported and unsupported. A capability in
    neither is *unknown*, not false: the deployment has not said, and this
    module must not say it for them.
    """
    declared = getattr(deployment, "capabilities", None)
    supported: frozenset[Capability] = getattr(
        declared, "supported", frozenset()
    )
    unsupported: frozenset[Capability] = getattr(
        declared, "unsupported", frozenset()
    )
    out: dict[str, Any] = {}
    unknown: list[str] = []
    for capability in Capability:
        name = capability.value
        if capability in supported:
            out[name] = True
        elif capability in unsupported:
            out[name] = False
        else:
            out[name] = "unknown"
            unknown.append(name)
    return out, sorted(unknown)


def _radar_rows(state: Any) -> list[dict[str, Any]]:
    """One row per configured deployment, joined with its live health."""
    snapshot = state.health.snapshot()
    rows: list[dict[str, Any]] = []
    for deployment in state.registry.list_deployments():
        name = deployment.name
        health = snapshot.get(name, {})
        upstream = getattr(deployment, "model", None)
        input_price, output_price = _price_of(deployment)
        declared, unknown = _capabilities_of(deployment)
        rows.append(
            {
                "deployment": name,
                "upstream_model": upstream,
                "provider": _provider_of(upstream),
                "status": _health_status(health),
                "observed": bool(health.get("observed", False)),
                "healthy": health.get("healthy"),
                "available": health.get("available"),
                "consecutive_failures": health.get("consecutive_failures", 0),
                "total_successes": health.get("total_successes", 0),
                "total_failures": health.get("total_failures", 0),
                "last_failure_class": health.get("last_failure_class"),
                "cooldown_remaining_seconds": health.get("cooldown_remaining_seconds"),
                "input_per_million_tokens": input_price,
                "output_per_million_tokens": output_price,
                "priced": input_price is not None and output_price is not None,
                "currency": "USD",
                "capabilities": declared,
                "unknown_capabilities": unknown,
            }
        )
    rows.sort(key=lambda row: str(row["deployment"]))
    return rows


def _matches(
    row: dict[str, Any],
    *,
    capability: str | None,
    provider: str | None,
    status: str | None,
    priced: bool | None,
    q: str | None,
) -> bool:
    if capability is not None and row["capabilities"].get(capability) is not True:
        # Only a declared true is a match. "unknown" and false are not.
        return False
    if provider is not None and row["provider"] != provider:
        return False
    if status is not None and row["status"] != status:
        return False
    if priced is not None and row["priced"] is not priced:
        return False
    if q:
        needle = q.lower()
        haystack = f"{row['deployment']} {row['upstream_model'] or ''}".lower()
        if needle not in haystack:
            return False
    return True


def _concurrency_gates(state: Any) -> list[dict[str, Any]]:
    """Every bounded executor, one row each, never a summed total.

    The deep pass found OmniRoute's health page warning *"Counts overlap
    across gates; do not add them"* (§7.1). SabiRoute has the same shape: the
    store executor and the password executor are separate pools with separate
    limits, and a request can hold a slot in one without the other. Adding
    them would invent a number no limit applies to, so each is its own row.
    """
    gates: list[dict[str, Any]] = []
    for name, attribute in (
        ("store", "store_executor"),
        ("password hashing", "password_executor"),
    ):
        executor = getattr(state, attribute, None)
        if executor is None:
            continue
        gates.append(
            {
                "gate": name,
                "limit": getattr(executor, "max_concurrency", None),
                "in_use": getattr(executor, "in_use_count", None),
            }
        )
    return gates

@router.get("/radar")
async def radar(
    request: Request,
    response: Response,
    capability: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    status: str | None = Query(default=None),
    priced: bool | None = Query(default=None),
    q: str | None = Query(default=None),
) -> dict[str, Any]:
    """Every deployment's live state in one read: health, price, capabilities.

    Filters are exact and applied to the composed row. ``capability`` matches
    only a declared ``true``; a deployment that has not declared it, or has
    declared it ``unknown``, is not a match.
    """
    declare_freshness(response, RADAR_MAX_AGE_SECONDS)
    rows = _radar_rows(_state(request))
    items = [
        row
        for row in rows
        if _matches(
            row,
            capability=capability,
            provider=provider,
            status=status,
            priced=priced,
            q=q,
        )
    ]
    return {
        "count": len(items),
        "total": len(rows),
        "items": items,
        "concurrency": _concurrency_gates(_state(request)),
        "definitions": {
            "observed": "false means no success or failure has ever been recorded",
            "healthy": "null when unobserved; never a claim",
            "priced": "false means the price is unknown, and the price fields are null",
            "capabilities": "true, false, or unknown; only true is an available capability",
            "concurrency": (
                "One row per bounded executor, each with its own limit. The "
                "counts overlap across gates and must never be added."
            ),
        },
    }


@router.get("/tool-catalog")
async def tool_catalog(
    request: Request,
    response: Response,
    capability: Annotated[list[str] | None, Query()] = None,
    provider: str | None = Query(default=None),
    status: str | None = Query(default=None),
    priced: bool | None = Query(default=None),
    q: str | None = Query(default=None),
) -> dict[str, Any]:
    """Which deployments can do what, and what each costs.

    ``capability`` may be repeated; a deployment must declare every named
    capability ``true`` to match. The ``available`` index lists, per
    capability, the deployments that declare it true -- the same rule the
    filter applies, so the index and the filter cannot disagree.
    """
    declare_freshness(response, RADAR_MAX_AGE_SECONDS)
    rows = _radar_rows(_state(request))
    wanted = [name for name in (capability or []) if name]
    items = [
        row
        for row in rows
        if all(row["capabilities"].get(name) is True for name in wanted)
        and _matches(
            row,
            capability=None,
            provider=provider,
            status=status,
            priced=priced,
            q=q,
        )
    ]
    available: dict[str, list[str]] = {}
    unknown: dict[str, list[str]] = {}
    for row in rows:
        for name, value in row["capabilities"].items():
            if value is True:
                available.setdefault(name, []).append(str(row["deployment"]))
            elif value == "unknown":
                unknown.setdefault(name, []).append(str(row["deployment"]))
    return {
        "count": len(items),
        "total": len(rows),
        "items": items,
        "available": {name: sorted(names) for name, names in sorted(available.items())},
        "unknown": {name: sorted(names) for name, names in sorted(unknown.items())},
        "definitions": {
            "available": "deployments that declare the capability true",
            "unknown": "deployments that have not declared it; not an available capability",
            "priced": "false means the price is unknown, and the price fields are null",
        },
    }


__all__ = ["router", "RADAR_MAX_AGE_SECONDS"]
