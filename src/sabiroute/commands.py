"""Subcommand dispatch for `sabiroute config ...` and `sabiroute setup ...`.

Kept out of `main.py` so the server entry point stays a server entry point, and
so these paths can be exercised without importing uvicorn's runtime.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .policy import PolicyError
from .setup_cli import SetupError, setup_dry_run, setup_write

EXIT_OK = 0
EXIT_POLICY = 2
EXIT_USAGE = 64


def _usage() -> str:
    return (
        "usage:\n"
        "  sabiroute config validate --file <path>\n"
        "  sabiroute config diff --file <path> --against <path>\n"
        "  sabiroute config apply --file <path> [--write]\n"
        "  sabiroute setup <client> [--write <path>] [--base-url <url>]\n"
        " sabiroute outcomes export\n"
    )


def _option(args: list[str], name: str) -> str | None:
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return None


def _refusal_code(exc: Exception) -> str:
    """The stable code naming why a start would refuse this config."""
    code = getattr(exc, "code", None)
    if code is not None:
        return str(code)
    from .config.loader import CODE_CONFIG_SCHEMA

    return CODE_CONFIG_SCHEMA


def dispatch(argv: list[str]) -> int:
    command = argv[0]
    rest = argv[1:]

    if command == "setup":
        return _setup(rest)
    if command == "config":
        return _config(rest)
    if command == "outcomes":
        return _outcomes(rest)

    print(_usage(), file=sys.stderr)
    return EXIT_USAGE


def _outcomes(args: list[str]) -> int:
    """`sabiroute outcomes export` -- metadata-only JSON lines (FS-011)."""
    if not args or args[0] != "export":
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is required for outcomes export", file=sys.stderr)
        return EXIT_POLICY
    from sqlalchemy import create_engine

    from . import outcomes

    engine = create_engine(url)
    try:
        sys.stdout.write(outcomes.export_jsonl(engine))
    except Exception as exc:  # noqa: BLE001 - a CLI reports, it does not trace
        print(f"export failed: {exc}", file=sys.stderr)
        return EXIT_POLICY
    finally:
        engine.dispose()
    return EXIT_OK


def _setup(args: list[str]) -> int:
    if not args:
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE
    client = args[0]
    base_url = _option(args, "--base-url") or "http://127.0.0.1:8000"
    write_to = _option(args, "--write")

    try:
        if write_to is None:
            # Dry run is the default: print and start nothing.
            sys.stdout.write(setup_dry_run(client, base_url))
            return EXIT_OK

        result = setup_write(client, base_url, Path(write_to))
        print(f"wrote {result['written']}")
        if result["backup"]:
            print(f"backup {result['backup']}")
        print(f"template {result['provenance']}")
        print("next: restart the service, then point your client at the base URL")
        return EXIT_OK
    except (SetupError, OSError) as exc:
        print(f"setup failed: {exc}", file=sys.stderr)
        return EXIT_POLICY


def _config(args: list[str]) -> int:
    if not args:
        print(_usage(), file=sys.stderr)
        return EXIT_USAGE
    action = args[0]
    path = _option(args, "--file")
    if path is None:
        print("--file is required", file=sys.stderr)
        return EXIT_USAGE

    from .gateway import DEFAULT_ROUTES_PATH
    from .policy import (
        config_routing_table,
        policy_routing_table,
        shipped_policy_names,
    )
    from .setup_cli import config_apply, config_diff, config_validate

    # Cross-check inputs, loaded the way a real start loads them. Without these
    # the subcommand was blind to every code that needs config.yaml to decide:
    # unknown_alias, unknown_policy, missing_deployment and conflict.
    try:
        from .config.loader import ConfigLoadError, load_config

        # A start reads SABIROUTE_CONFIG_PATH when it is set (gateway.py:231),
        # so the cross-check must read the same file the service would.
        payload = load_config(os.environ.get("SABIROUTE_CONFIG_PATH") or None)
        base = config_routing_table(payload)
        cross = {
            "config_aliases": set(base),
            "known_deployments": set(base.values()),
            "known_policies": shipped_policy_names(Path(DEFAULT_ROUTES_PATH)),
        }
    except (ConfigLoadError, PolicyError) as exc:
        # The same refusal a start gives: a clean code and exit 2, not a
        # traceback. A bad SABIROUTE_POLICY_FILE lands here.
        print(f"{_refusal_code(exc)}: {exc}", file=sys.stderr)
        return EXIT_POLICY

    try:
        if action == "validate":
            loaded = config_validate(Path(path), **cross)
            # The merge itself is what raises `conflict`, and a start performs
            # it, so validation must perform it too.
            policy_routing_table(loaded, base)
            print(
                f"ok  {loaded.document.policy_name}@"
                f"{loaded.document.schema_version}  "
                f"{len(loaded.document.routes)} routes  0 warnings"
            )
            print(f"digest {loaded.digest}")
            return EXIT_OK

        if action == "diff":
            against_path = _option(args, "--against")
            against: dict[str, str] = {}
            if against_path:
                against = config_validate(Path(against_path), **cross).routing_table
            loaded, lines = config_diff(Path(path), against, base=base, **cross)
            for line in lines:
                print(line)
            print(f"digest {loaded.digest}")
            return EXIT_OK

        if action == "apply":
            loaded, (outcome, target) = config_apply(
                Path(path), write="--write" in args, base=base, **cross
            )
            state = {
                "written": f"written to {target}",
                "present": f"already in place, nothing written ({target})",
                "checked": "check-only, nothing written",
                "nowhere": "no destination resolved, nothing written",
            }[outcome]
            print(
                f"ok  {loaded.document.policy_name}@"
                f"{loaded.document.schema_version}  {len(loaded.document.routes)} routes"
                f"  {state}"
            )
            print(f"digest {loaded.digest}")
            if outcome == "written":
                print("restart the service to load the new policy")
            elif outcome != "present":
                print("pass --write to apply, then restart the service")
            return EXIT_OK
    except PolicyError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return EXIT_POLICY

    print(_usage(), file=sys.stderr)
    return EXIT_USAGE
