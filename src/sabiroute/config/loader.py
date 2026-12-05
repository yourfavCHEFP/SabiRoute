"""Utilities for loading and validating the SabiRoute configuration."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, cast

import yaml
from dotenv import find_dotenv, load_dotenv

from .models import SabiRouteConfig
from .validation import ConfigValidationError, validate_config

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "config.yaml"
DEFAULT_ENV_PATH = REPO_ROOT / ".env"


class ConfigLoadError(ValueError):
    """Raised when a configuration file cannot be loaded or parsed."""


class _DuplicateAwareDict(dict[str, Any]):
    """A mapping that remembers which of its keys appeared twice.

    ``yaml.safe_load`` keeps the last value of a duplicate key and says
    nothing, so a repeated alias in ``protocol_aliases`` would silently
    override the earlier one. FS-007 requires an in-protocol duplicate to be
    a startup error, which means the duplicate has to survive parsing to be
    seen. Only the ``protocol_aliases`` section is checked against this
    record; every other section keeps its previous last-wins behaviour.
    """

    seen_duplicate_keys: tuple[str, ...] = ()


class _DuplicateAwareLoader(yaml.SafeLoader):  # type: ignore[misc]
    """SafeLoader whose mappings record duplicate keys instead of hiding them.

    Subclasses ``yaml.SafeLoader`` deliberately: only the safe constructors
    are registered, so a ``!!python/object`` tag is refused exactly as it is
    by ``safe_load``. The only change is that a repeated key is recorded.
    """


def _construct_mapping(loader: _DuplicateAwareLoader, node: Any) -> _DuplicateAwareDict:
    loader.flatten_mapping(node)
    mapping = _DuplicateAwareDict()
    duplicates: list[str] = []
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in mapping:
            duplicates.append(key)
        mapping[key] = loader.construct_object(value_node, deep=True)
    mapping.seen_duplicate_keys = tuple(duplicates)
    return mapping


_DuplicateAwareLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


def _reject_duplicate_protocol_aliases(
    raw_config: dict[str, Any], config_file: Path
) -> None:
    """Fail load on a repeated alias (or protocol key) inside protocol_aliases.

    Naming the file, the protocol and the alias is the point: the operator
    learns which of two values was about to win, not merely that something
    is wrong.
    """
    section = raw_config.get("protocol_aliases")
    if not isinstance(section, dict):
        return
    if isinstance(section, _DuplicateAwareDict):
        for protocol in section.seen_duplicate_keys:
            raise ConfigLoadError(
                f"{config_file}: protocol_aliases declares {protocol!r} twice."
            )
    for protocol, aliases in section.items():
        if not isinstance(aliases, dict):
            continue
        if isinstance(aliases, _DuplicateAwareDict):
            for alias in aliases.seen_duplicate_keys:
                raise ConfigLoadError(
                    f"{config_file}: protocol_aliases.{protocol} declares the "
                    f"alias {alias!r} twice."
                )


def _load_environment_file() -> None:
    """Load environment variables from the project root .env file when present."""

    env_path = DEFAULT_ENV_PATH
    if env_path.exists():
        load_dotenv(env_path, override=False)
        return

    dotenv_path = find_dotenv(usecwd=True)
    if dotenv_path:
        load_dotenv(dotenv_path, override=False)


def _resolve_os_environ_value(value: Any) -> Any:
    """Convert strings like 'os.environ/OPENAI_API_KEY' into the real value."""

    if not isinstance(value, str):
        return value

    prefix = "os.environ/"
    if not value.startswith(prefix):
        return value

    env_name = value.removeprefix(prefix)
    if not env_name:
        raise ConfigLoadError("Environment references must include a variable name.")

    resolved = os.getenv(env_name)
    if resolved is None:
        raise ConfigLoadError(
            f"Environment variable '{env_name}' is not set but is required by the config."
        )

    return resolved


def _resolve_environment_variables(value: Any) -> Any:
    """Recursively resolve environment-variable references in config mappings."""

    if isinstance(value, dict):
        return {
            key: _resolve_environment_variables(item) for key, item in value.items()
        }

    if isinstance(value, list):
        return [_resolve_environment_variables(item) for item in value]

    if isinstance(value, tuple):
        return tuple(_resolve_environment_variables(item) for item in value)

    return _resolve_os_environ_value(value)


def load_raw_config(
    config_path: str | Path | None = None,
    *,
    resolve_env: bool = False,
) -> dict[str, Any]:
    """Load a raw YAML config file and return the parsed mapping.

    By default ``os.environ/NAME`` references are preserved as-is: the
    LiteLLM proxy resolves them in its own config file, and the SDK
    boundary resolves them lazily (``ProviderDeployment.as_litellm_params``).
    Pass ``resolve_env=True`` to resolve them eagerly instead.
    """

    _load_environment_file()

    config_file = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    if not config_file.exists():
        raise ConfigLoadError(f"Configuration file not found: {config_file}")

    with config_file.open("r", encoding="utf-8") as file:
        raw_config = yaml.load(file, Loader=_DuplicateAwareLoader) or {}

    if not isinstance(raw_config, dict):
        raise ConfigLoadError(
            "Configuration file must contain a YAML mapping at the root."
        )

    # FS-007: a repeated alias would otherwise be silently resolved by YAML
    # last-wins, which is exactly the silent shadow an operator cannot debug.
    _reject_duplicate_protocol_aliases(raw_config, config_file)

    if resolve_env:
        resolved = _resolve_environment_variables(raw_config)
        if not isinstance(resolved, dict):
            raise ConfigLoadError("Resolved configuration must remain a mapping.")
        return cast(dict[str, Any], resolved)

    return raw_config


def load_config(config_path: str | Path | None = None) -> SabiRouteConfig:
    """Load and validate the application config from YAML."""

    raw_config = load_raw_config(config_path)
    config = SabiRouteConfig.from_mapping(raw_config)
    return validate_config(config)


__all__ = [
    "ConfigLoadError",
    "ConfigValidationError",
    "DEFAULT_CONFIG_PATH",
    "REPO_ROOT",
    "load_config",
    "load_raw_config",
]
