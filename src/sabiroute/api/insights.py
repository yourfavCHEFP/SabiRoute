"""TBR-02 — pure aggregation of existing read-only console snapshots.

Nothing here calls a provider, runs a tool or writes state. The builder takes
already-computed scenario, health and tool-state dictionaries and presents them
with their original status words, so an "unobserved" deployment cannot become a
"healthy" one by being displayed.
"""

from __future__ import annotations

from typing import Any

SECTIONS = ("playground", "radar", "tools")


def build_insights(
    scenarios: dict[str, Any],
    health: dict[str, Any],
    tool_state: dict[str, str],
) -> dict[str, Any]:
    """Combine three snapshots into one read-only response."""
    scenario_items = scenarios.get("items", [])
    if not isinstance(scenario_items, list):
        raise ValueError("scenario snapshot has no item list")
    health_items = health.get("items", [])
    if not isinstance(health_items, list):
        raise ValueError("health snapshot has no item list")

    playground = [
        {
            "name": str(item.get("name", "")),
            "protocol": str(item.get("protocol", "")),
            "passed": bool(item.get("passed")),
        }
        for item in scenario_items
        if isinstance(item, dict)
    ]
    radar = [
        {
            "deployment": str(item.get("deployment", "")),
            "status": str(item.get("status", "unobserved")),
        }
        for item in health_items
        if isinstance(item, dict)
    ]
    tools = [{"name": name, "state": state} for name, state in sorted(tool_state.items())]
    return {
        "playground": {
            "count": len(playground),
            "passed": sum(1 for item in playground if item["passed"]),
            "items": playground,
        },
        "radar": {
            "count": len(radar),
            "statuses": {
                word: sum(1 for item in radar if item["status"] == word)
                for word in ("healthy", "half_open", "cooling_down", "unobserved")
            },
            "items": radar,
        },
        "tools": {"count": len(tools), "items": tools},
        "definitions": {
            "passed": "A fixed translator scenario parsed and projected; no provider call.",
            "unobserved": "No success or failure recorded. Not a health claim.",
            "state": "Declared implementation state, not a claim that filtering is active.",
        },
    }


__all__ = ["SECTIONS", "build_insights"]
