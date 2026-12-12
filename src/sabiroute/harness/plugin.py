"""SabiCrew plugin boundary: the harness plane as a loadable plugin.

SabiCrew is SabiRoute's connector plugin for external coding harnesses
(OpenCode, Claude Code, Codex). The implementation still lives in this
package for now -- extracting it into a separately distributed package is a
later step -- but it is registered and discovered exactly like an external
plugin would be:

- the built-in descriptor is published under the
  ``sabiroute.harness_plugins`` entry-point group in ``pyproject.toml``;
- :func:`discover_plugins` loads that group, so a third-party distribution
  can register its own descriptor there and SabiRoute will find it;
- the ``sabicrew`` console script is the plugin's own entry point, distinct
  from the ``sabiroute`` server entry point.

The normative boundary (what is inside the plugin, what stays in the
gateway, and what an external plugin may rely on) is
``docs/planning/harness-plane/SABICREW_PLUGIN_BOUNDARY.md``.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib.metadata import EntryPoint, entry_points
from pathlib import Path
from typing import Any

ENTRY_POINT_GROUP = "sabiroute.harness_plugins"
PLUGIN_API_VERSION = 1


class HarnessPluginError(RuntimeError):
    """A discovered harness plugin is malformed or incompatible."""


@dataclass(frozen=True)
class HarnessPlugin:
    """Descriptor a harness-plane plugin registers under the entry-point group.

    ``cli_command`` is the host subcommand the plugin serves (``seat`` for
    the built-in SabiCrew). ``api_version`` must equal
    :data:`PLUGIN_API_VERSION`; anything else is refused at discovery.
    """

    name: str
    version: str
    api_version: int
    cli_command: str
    description: str = ""

    def __post_init__(self) -> None:
        for field in ("name", "version", "cli_command"):
            if not getattr(self, field).strip():
                raise HarnessPluginError(f"plugin field {field!r} must be non-empty")


def _package_version() -> str:
    from importlib.metadata import version

    try:
        return version("sabiroute")
    except Exception:  # noqa: BLE001 - uninstalled checkout: fall back to source
        return "0.1.0"


BUILTIN_PLUGIN = HarnessPlugin(
    name="sabicrew",
    version=_package_version(),
    api_version=PLUGIN_API_VERSION,
    cli_command="seat",
    description="SabiRoute harness connector: seats for OpenCode, Claude Code, Codex",
)


def sabicrew_plugin() -> HarnessPlugin:
    """Entry-point factory for the built-in SabiCrew plugin."""
    return BUILTIN_PLUGIN


def _coerce(candidate: Any, source: str) -> HarnessPlugin:
    """Resolve one loaded entry point to a descriptor, or refuse it closed."""
    if isinstance(candidate, HarnessPlugin):
        descriptor = candidate
    elif hasattr(candidate, "SABIROUTE_HARNESS_PLUGIN"):
        descriptor = candidate.SABIROUTE_HARNESS_PLUGIN
    elif hasattr(candidate, "get_harness_plugin"):
        descriptor = candidate.get_harness_plugin()
    elif callable(candidate):
        descriptor = candidate()
    else:
        raise HarnessPluginError(
            f"{source}: entry point must be a HarnessPlugin, a factory returning "
            "one, or a module exposing SABIROUTE_HARNESS_PLUGIN / "
            "get_harness_plugin()"
        )
    if not isinstance(descriptor, HarnessPlugin):
        raise HarnessPluginError(f"{source}: did not resolve to a HarnessPlugin")
    if descriptor.api_version != PLUGIN_API_VERSION:
        raise HarnessPluginError(
            f"{source}: plugin api_version {descriptor.api_version} is not "
            f"supported (host supports {PLUGIN_API_VERSION})"
        )
    return descriptor


def discover_plugins(
    discovered: Iterable[EntryPoint] | None = None,
) -> tuple[HarnessPlugin, ...]:
    """Return the built-in plugin plus every registered harness plugin.

    Registration is by entry point (``sabiroute.harness_plugins``). A broken
    or incompatible entry point fails discovery loudly rather than being
    skipped: a silently missing connector looks exactly like a connector
    that works but has nothing to say.
    """
    found: dict[str, HarnessPlugin] = {BUILTIN_PLUGIN.name: BUILTIN_PLUGIN}
    points = entry_points(group=ENTRY_POINT_GROUP) if discovered is None else discovered
    for point in points:
        try:
            loaded = point.load()
        except Exception as exc:  # noqa: BLE001 - re-raised closed below
            raise HarnessPluginError(f"{point.name}: failed to load: {exc}") from exc
        descriptor = _coerce(loaded, point.name)
        existing = found.get(descriptor.name)
        if existing is not None and existing != descriptor:
            raise HarnessPluginError(
                f"{descriptor.name}: conflicting plugin registrations "
                f"({existing.version} vs {descriptor.version})"
            )
        found[descriptor.name] = descriptor
    return tuple(sorted(found.values(), key=lambda plugin: plugin.name))


def plugins_root() -> Path:
    """Tier 2 (SC-T2-01): repo ``plugins/`` folder, walked up from this file."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file():
            return parent / "plugins"
    return here.parents[2] / "plugins" if len(here.parents) > 2 else Path("plugins")


def folder_plugins(root: Path | None = None) -> dict[str, dict[str, Any]]:
    """Tier 2 (SC-T2-01/04): catalogue entries from ``plugins/<name>/`` folders.

    Each folder may carry ``plugin.json`` with ``name``, ``version`` and
    ``description``; ``README.md`` presence is reported, never required.
    A malformed folder is reported, not hidden — but it never breaks
    entry-point discovery.
    """
    base = root if root is not None else plugins_root()
    found: dict[str, dict[str, Any]] = {}
    if not base.is_dir():
        return found
    for folder in sorted(p for p in base.iterdir() if p.is_dir()):
        name = folder.name
        entry: dict[str, Any] = {
            "name": name,
            "folder": folder.name,
            "readme": "README.md" if (folder / "README.md").is_file() else None,
            "plugin_json": None,
            "error": None,
        }
        manifest = folder / "plugin.json"
        if manifest.is_file():
            try:
                payload = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                entry["error"] = f"{manifest}: {exc}"
            else:
                if isinstance(payload, dict):
                    entry["plugin_json"] = payload
                    if isinstance(payload.get("name"), str) and payload["name"].strip():
                        entry["name"] = payload["name"]
                else:
                    entry["error"] = f"{manifest}: plugin.json must be an object"
        found[name] = entry
    return found


def plugin_catalogue(
    discovered: Iterable[EntryPoint] | None = None,
    *,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    """Entry-point plugins merged with folder plugins (Tier 2, SC-T2-04).

    Folder-only plugins (present in ``plugins/`` but not yet installed)
    appear with ``registered: false`` so they are visible, not hidden.
    """
    folders = folder_plugins(root)
    by_name = {entry["name"]: entry for entry in folders.values()}
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for plugin in discover_plugins(discovered):
        seen.add(plugin.name)
        folder = folders.get(plugin.name) or by_name.get(plugin.name)
        row: dict[str, Any] = {
            "name": plugin.name,
            "version": plugin.version,
            "api_version": plugin.api_version,
            "cli_command": plugin.cli_command,
            "description": plugin.description,
            "registered": True,
            "folder": folder["folder"] if folder else None,
            "readme": folder["readme"] if folder else None,
            "error": folder["error"] if folder else None,
        }
        if folder and isinstance(folder.get("plugin_json"), dict):
            meta = folder["plugin_json"]
            if isinstance(meta.get("version"), str) and meta["version"].strip():
                row["folder_version"] = meta["version"]
        rows.append(row)
    for folder_name, entry in folders.items():
        if entry["name"] in seen or folder_name in seen:
            continue
        raw_meta = entry.get("plugin_json")
        folder_meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        rows.append(
            {
                "name": entry["name"],
                "version": folder_meta.get("version")
                if isinstance(folder_meta.get("version"), str)
                else None,
                "api_version": None,
                "cli_command": folder_meta.get("cli_command")
                if isinstance(folder_meta.get("cli_command"), str)
                else None,
                "description": folder_meta.get("description")
                if isinstance(folder_meta.get("description"), str)
                else "",
                "registered": False,
                "folder": entry["folder"],
                "readme": entry["readme"],
                "error": entry["error"],
            }
        )
    return sorted(rows, key=lambda r: str(r["name"]))


def run_seat(argv: Sequence[str] | None = None) -> int:
    """Serve the plugin's ``seat`` command (lazy import avoids a cycle)."""
    from .host import run_seat_cli as run

    return run(argv)


def sabicrew_main(argv: Sequence[str] | None = None) -> int:
    """``sabicrew`` console script: the plugin's standalone entry point."""
    return run_seat(argv)


def run_plugins_command(argv: Sequence[str] | None = None) -> int:
    """``sabiroute plugins``: list discovered harness plugins."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print("Usage: sabiroute plugins [--json]\n\nList harness-plane plugins.")
        return 0
    if args not in ([], ["--json"]):
        print(f"plugins: unknown arguments: {' '.join(args)}", file=sys.stderr)
        return 2
    try:
        catalogue = plugin_catalogue()
    except HarnessPluginError as exc:
        print(f"plugins: {exc}", file=sys.stderr)
        return 2
    if args == ["--json"]:
        print(json.dumps(catalogue, indent=2, sort_keys=True))
        return 0
    for plugin in catalogue:
        status = "registered" if plugin["registered"] else "folder-only"
        version = plugin["version"] or "-"
        api = plugin["api_version"] if plugin["api_version"] is not None else "-"
        command = plugin["cli_command"] or "-"
        readme = plugin["readme"] or "-"
        print(
            f"{plugin['name']}\t{version}\tapi={api}"
            f"\tcommand={command}\t{status}\treadme={readme}\t{plugin['description']}"
        )
    return 0
