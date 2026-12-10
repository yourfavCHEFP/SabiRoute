"""TBR-18 slice 3: the restart-scoped flag register.

The deep pass found OmniRoute's feature-flags page grouped by area with every
switch flagged **Requires Restart** (§7.1). That is the honest shape for
SabiRoute too, and it is the whole point of this module: the gateway resolves
its configuration once at startup and never re-reads it mid-request, so a
switch shown here is a statement about *this process*, not a control.

Two rules, both from the console's standing contract:

* **Read-only.** §7.2 forbids a console write into configuration. This module
  reports; it never flips. A switchable register is a different design and a
  different spec.
* **Derived, never invented.** Every row is read from the loaded config at
  call time. A switch whose config field is absent does not appear, because a
  row for a field that does not exist would be a claim about nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

#: The groups the deep pass observed, in its order. The *names* of the switches
#: are ours; only the grouping vocabulary is borrowed.
FLAG_GROUPS: tuple[str, ...] = (
    "Security",
    "Network",
    "Policies",
    "Runtime",
    "CLI",
    "Health",
)

@dataclass(frozen=True, slots=True)
class FlagSpec:
    """One switch: where it lives in the config and which group it belongs to."""

    group: str
    name: str
    path: tuple[str, ...]

#: Every switch this gateway actually has. Adding a row here without adding the
#: config field is harmless — the resolver skips a path that does not resolve —
#: but adding a config field without a row here means the register under-reports,
#: so this list is the place to look when a new flag ships.
FLAG_SPECS: tuple[FlagSpec, ...] = (
    FlagSpec("Security", "console_writes_enabled", ("console", "writes_enabled")),
    FlagSpec("Security", "tool_firewall_enabled", ("tool_firewall", "enabled")),
    FlagSpec("Network", "webhooks_enabled", ("webhooks", "enabled")),
    FlagSpec("Network", "otel_export_enabled", ("otel", "enabled")),
    FlagSpec("Network", "a2a_enabled", ("agent_protocols", "a2a", "enabled")),
    FlagSpec("Network", "acp_enabled", ("agent_protocols", "acp", "enabled")),
    FlagSpec("Policies", "drop_unsupported_params", ("litellm_settings", "drop_params")),
    FlagSpec("Runtime", "response_cache_enabled", ("response_cache", "enabled")),
    FlagSpec("Runtime", "media_cache_enabled", ("media_cache", "enabled")),
    FlagSpec("Runtime", "conversations_enabled", ("conversations", "enabled")),
    FlagSpec("Runtime", "batch_worker_enabled", ("batch_worker", "enabled")),
    FlagSpec("Runtime", "playground_enabled", ("playground", "enabled")),
    FlagSpec("CLI", "harness_plane_enabled", ("harness_plane", "enabled")),
    FlagSpec("Health", "verbose_litellm_logging", ("litellm_settings", "set_verbose")),
)

_MISSING = object()

def _resolve(config: Any, path: tuple[str, ...]) -> Any:
    """Walk ``path`` on the config, returning ``_MISSING`` if it does not exist."""
    node: Any = config
    for part in path:
        if node is None:
            return _MISSING
        node = getattr(node, part, _MISSING)
        if node is _MISSING:
            return _MISSING
    return node

def flag_register(config: Any) -> dict[str, Any]:
    """The register, grouped, derived from the loaded config at call time.

    A switch that is not a boolean in the config is skipped rather than
    coerced: ``"unknown"`` is not ``False``, and a register that guessed would
    be worse than one that is short.
    """
    groups: dict[str, list[dict[str, Any]]] = {name: [] for name in FLAG_GROUPS}
    for spec in FLAG_SPECS:
        value = _resolve(config, spec.path)
        if value is _MISSING or not isinstance(value, bool):
            continue
        groups[spec.group].append(
            {
                "name": spec.name,
                "value": value,
                "source": ".".join(spec.path),
                # Every switch here is read once at startup and frozen for the
                # life of the process. That is not a limitation to apologise
                # for; it is the property that makes a mid-request flip
                # impossible, and the page says so.
                "requires_restart": True,
            }
        )
    return {
        "groups": [
            {"group": name, "flags": groups[name]}
            for name in FLAG_GROUPS
            if groups[name]
        ],
        "count": sum(len(flags) for flags in groups.values()),
        "definitions": {
            "requires_restart": (
                "Always true. The gateway resolves its config once at startup "
                "and never re-reads it mid-request, so changing a switch means "
                "editing config and restarting."
            ),
            "value": (
                "The value this process loaded. It is not a control: this "
                "register reports switches and never flips them."
            ),
            "source": "The config path the value was read from.",
        },
    }
