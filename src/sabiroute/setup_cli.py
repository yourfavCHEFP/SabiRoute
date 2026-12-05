"""FS-001 M4 — ``sabiroute setup <client>``: print a client's configuration.

Dry run by default: the template goes to stdout and nothing is touched.
``--write PATH`` makes a backup of an existing file first, then writes, and the
file it writes refers to the key by **environment-variable name** — SabiRoute
never writes, echoes or embeds a key, and has no way to read one from here.

Every template states the client and the date it was written, and says plainly
that it has not been run against that client's binary. A template presented as
verified would be a claim nobody checked; the compatibility matrix in FS-001's
acceptance criteria is what would replace this line, and those client contract
tests have not run.

Scope, deliberately narrow (owner decision 2026-12-05, D5): two clients, two
formats, no network, no credential handling, no config discovery. Adding a
client is one entry in ``CLIENTS``.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

#: Written 2026-12-05. The date is part of the output, not a comment here, so a
#: stale template is visible to the person reading it.
TEMPLATE_DATE = date(2026, 12, 5)

MESSAGES_FLAG = "SABIROUTE_ANTHROPIC_MESSAGES_ENABLED"
RESPONSES_FLAG = "SABIROUTE_OPENAI_RESPONSES_ENABLED"


@dataclass(frozen=True)
class ClientTemplate:
    """One client's configuration, rendered from a base URL."""

    key: str
    title: str
    #: Environment the client must point at SabiRoute, and what it must be set to.
    server_env: tuple[tuple[str, str], ...]
    #: How the client is expected to be configured. Never a fact beyond the date.
    caveat: str
    #: Template body; ``{base_url}`` and ``{flag}`` are substituted.
    body: str

    def render(self, base_url: str, flag: str) -> str:
        return self.body.format(base_url=base_url.rstrip("/"), flag=flag)


CLIENTS: dict[str, ClientTemplate] = {
    "claude-code": ClientTemplate(
        key="claude-code",
        title="Claude Code (Anthropic Messages protocol)",
        server_env=((MESSAGES_FLAG, "1"),),
        caveat=(
            "Template written 2026-12-05 from the protocol documentation. "
            "Not run against a Claude Code binary."
        ),
        body="""\
# Claude Code -> SabiRoute
# Set these in the shell that starts `claude`, or in your shell profile.
# The key stays in your environment; this file never contains it.
export ANTHROPIC_BASE_URL="{base_url}"
export ANTHROPIC_AUTH_TOKEN="<your SabiRoute API key>"

# SabiRoute must serve the Messages route; it is off by default:
#   {flag}=1
""",
    ),
    "codex": ClientTemplate(
        key="codex",
        title="Codex (OpenAI Responses protocol)",
        server_env=((RESPONSES_FLAG, "1"),),
        caveat=(
            "Template written 2026-12-05. Codex's WireApi enum has one variant, "
            'Responses; wire_api = "chat" is a hard parse error. Not run '
            "against a Codex binary."
        ),
        body="""\
# Codex -> SabiRoute. Append to ~/.codex/config.toml

[model_providers.sabiroute]
name = "SabiRoute"
base_url = "{base_url}/v1"
wire_api = "responses"
# The key is read from the environment variable named here, never written
# into this file.
env_key = "SABIROUTE_API_KEY"

# SabiRoute must serve the Responses route; it is off by default:
#   {flag}=1
""",
    ),
}


class SetupError(Exception):
    """A setup request that cannot be carried out. Printed, never raised raw."""


def render(key: str, base_url: str) -> str:
    """The full output for one client: header, server flags, template, caveat."""
    template = CLIENTS.get(key)
    if template is None:
        raise SetupError(
            f"Unknown client {key!r}; known clients: " + ", ".join(sorted(CLIENTS))
        )

    flag = template.server_env[0][0] if template.server_env else ""
    lines = [
        f"# {template.title}",
        f"# SabiRoute setup template, {TEMPLATE_DATE.isoformat()}",
        f"# {template.caveat}",
    ]
    if template.server_env:
        lines.append("# SabiRoute-side settings:")
        lines.extend(f"#   {name}={value}" for name, value in template.server_env)
    lines.append("")
    return "\n".join(lines) + template.render(base_url, flag)


def write_template(key: str, base_url: str, path: Path) -> tuple[Path | None, Path]:
    """Write the template to ``path``, backing up an existing file first.

    Returns ``(backup_path_or_None, written_path)``. The backup is a byte copy
    beside the original with a ``.bak`` suffix; a second write would overwrite
    the first backup, so an existing ``.bak`` stops the write instead. Losing
    somebody's config to a silent second backup is worse than stopping.
    """
    if path.is_dir():
        raise SetupError(f"{path} is a directory; pass a file path to write")

    backup: Path | None = None
    if path.exists():
        backup = path.with_name(path.name + ".bak")
        if backup.exists():
            raise SetupError(
                f"{backup} already exists from an earlier write; move it aside first"
            )
        shutil.copy2(path, backup)

    rendered = render(key, base_url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")
    return backup, path


USAGE = """Usage: sabiroute setup <client> [--base-url URL] [--write PATH]

Print a client configuration that points at SabiRoute. Dry run by default:
nothing is written and no key is ever read or printed.

Clients: {clients}

Options:
  --base-url URL   The SabiRoute address the client will call.
                   Default: http://localhost:8000
  --write PATH     Write the template to PATH. An existing file is copied to
                   PATH.bak first; a second write refuses rather than
                   overwriting that backup.
"""


def run_setup(argv: Sequence[str]) -> int:
    """Run ``sabiroute setup``. Returns a process exit code."""
    args = list(argv)
    if not args or args[0] in ("-h", "--help"):
        if not args:
            print(USAGE.format(clients=", ".join(sorted(CLIENTS))), file=sys.stderr)
            return 2
        print(USAGE.format(clients=", ".join(sorted(CLIENTS))))
        return 0

    key = args[0]
    base_url = "http://localhost:8000"
    write_path: Path | None = None

    rest = args[1:]
    while rest:
        token = rest.pop(0)
        if token == "--base-url":
            if not rest:
                print("--base-url needs a value", file=sys.stderr)
                return 2
            base_url = rest.pop(0)
        elif token == "--write":
            if not rest:
                print("--write needs a path", file=sys.stderr)
                return 2
            write_path = Path(rest.pop(0))
        else:
            print(f"Unknown option {token!r}\n", file=sys.stderr)
            print(USAGE.format(clients=", ".join(sorted(CLIENTS))), file=sys.stderr)
            return 2

    try:
        if write_path is None:
            print(render(key, base_url))
            return 0
        backup, written = write_template(key, base_url, write_path)
    except SetupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"wrote {written}")
    if backup is not None:
        print(f"backed up the previous file to {backup}")
    print("No key was written. The template names the environment variable to set.")
    return 0


__all__ = [
    "CLIENTS",
    "MESSAGES_FLAG",
    "RESPONSES_FLAG",
    "ClientTemplate",
    "SetupError",
    "TEMPLATE_DATE",
    "USAGE",
    "render",
    "run_setup",
    "write_template",
]
