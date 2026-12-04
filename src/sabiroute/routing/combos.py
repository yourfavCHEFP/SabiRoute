"""A1 — named, user-authored fallback chains.

A combo is an ordered list of deployments that a client may name in the ``model``
field instead of naming a policy. Where a policy is an operator's *class* of route
(``fast``, ``cheap``), a combo is an explicit chain someone wrote down:
"try claude-sonnet, then gpt-5, then deepseek".

The design constraint is that this adds **no second routing path**. A combo
resolves to the same two inputs ``_resolve_target`` already produces for a policy
— an ordered candidate list and a ``RoutingPolicy`` — so capability filtering,
health filtering, deterministic scoring, bounded fallback and every explanation
field run unchanged. A combo is an ordering input, not a policy engine.

What is enforced here, and nothing more:

* order — hops are tried in the order written;
* ``max_attempts`` — bounded by the hop count, exactly as routes are;
* deployment existence — every hop must name a configured deployment.

Deliberately **not** modelled: per-hop timeouts and per-hop retry counts. The
execution client takes no per-attempt timeout (``LiteLLMClient.chat_completion``
forwards ``**extra`` into the request body), so a timeout field here would be
configuration nothing reads. Unexecuted configuration is the one thing this
repository's protocol forbids more than a missing feature.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ..providers.registry import ProviderRegistry


@dataclass(frozen=True)
class Combo:
    """An ordered fallback chain a client may name as its model."""

    name: str
    deployments: tuple[str, ...]
    strategy: str = "priority"
    max_attempts: int = 1

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "deployments": list(self.deployments),
            "strategy": self.strategy,
            "max_attempts": self.max_attempts,
        }


class ComboRegistry:
    """Validated combos, resolved by name.

    Empty by default. A gateway with no ``config/combos`` directory behaves
    exactly as it did before this module existed.
    """

    def __init__(self, combos: dict[str, Combo] | None = None) -> None:
        self._combos: dict[str, Combo] = dict(combos or {})

    def has(self, name: str) -> bool:
        return name in self._combos

    def get(self, name: str) -> Combo:
        try:
            return self._combos[name]
        except KeyError as exc:
            raise ValueError(f"Unknown combo: {name}") from exc

    def list(self) -> list[Combo]:
        return list(self._combos.values())

    def register(self, combo: Combo) -> None:
        self._combos[combo.name] = combo

    @classmethod
    def from_directory(
        cls,
        directory: str | Path,
        registry: ProviderRegistry,
    ) -> ComboRegistry:
        """Load ``*.yaml`` combos and validate every hop against the catalog."""
        combo_dir = Path(directory)
        if not combo_dir.is_dir():
            raise ValueError(f"Combo configuration directory does not exist: {combo_dir}")

        combos: dict[str, Combo] = {}
        for path in sorted(combo_dir.glob("*.yaml")):
            with path.open("r", encoding="utf-8") as stream:
                raw: Any = yaml.safe_load(stream)
            if not isinstance(raw, dict):
                raise ValueError(f"Combo file must contain a YAML mapping: {path}")

            name = raw.get("name", path.stem)
            hops = raw.get("deployments")
            strategy = raw.get("strategy", "priority")
            max_attempts = raw.get("max_attempts")

            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"Combo name must be a non-empty string: {path}")
            name = name.strip().lower()
            if name in combos:
                raise ValueError(f"Duplicate combo name: {name}")
            if not isinstance(hops, list) or not hops:
                raise ValueError(f"Combo {name!r} must define at least one deployment.")
            if any(not isinstance(item, str) or not item.strip() for item in hops):
                raise ValueError(f"Combo {name!r} contains an invalid deployment name.")
            if len(set(hops)) != len(hops):
                raise ValueError(f"Combo {name!r} contains duplicate deployments.")
            try:
                validated = registry.validate_candidates(hops)
            except (KeyError, ValueError) as exc:
                raise ValueError(f"Invalid deployment in combo {name!r}: {exc}") from exc
            if strategy not in {"priority", "measured"}:
                raise ValueError(f"Combo {name!r} uses unsupported strategy {strategy!r}.")
            if max_attempts is None:
                max_attempts = len(validated)
            if isinstance(max_attempts, bool) or not isinstance(max_attempts, int):
                raise ValueError(f"Combo {name!r} max_attempts must be an integer.")
            if max_attempts < 1 or max_attempts > len(validated):
                raise ValueError(
                    f"Combo {name!r} max_attempts must be between 1 and its hop count."
                )

            combos[name] = Combo(
                name=name,
                deployments=tuple(validated),
                strategy=strategy,
                max_attempts=max_attempts,
            )

        return cls(combos)


__all__ = ["Combo", "ComboRegistry"]
