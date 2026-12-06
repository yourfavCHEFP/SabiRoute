"""Manifest loading and the built-in plus user registry (FS-007 H0).

The registry is two sources, in this order:

1. the **built-in** manifests shipped inside this package
   (``sabiroute/harness/manifests/*.harness.yaml``), which are byte-identical
   copies of the specification's examples and are checked for that by the
   test suite;
2. every **user** path in ``harness_plane.registry_paths`` (default ``[]``),
   each either one manifest file or a directory searched for
   ``*.harness.yaml`` / ``*.harness.yml``.

A manifest that fails validation is *quarantined*: it is recorded in
``registry.rejected`` with the sha256 of the exact bytes that were refused and
every rule it broke, and the rest of the registry still loads. That is the
FS-007 failure-mode contract — one bad manifest may not take the others down —
and it keeps the refusal explainable instead of a silent skip.

Every entry carries the sha256 of its source bytes. Nothing downstream may
re-parse a manifest from a path and trust it; that is what the checksum is for.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .errors import ManifestLoadError, ManifestValidationError
from .model import HarnessManifest
from .validator import validate_manifest

MANIFEST_SUFFIXES: tuple[str, ...] = (".harness.yaml", ".harness.yml")

#: The built-in registry, shipped with the package.
BUILTIN_REGISTRY_DIR = Path(__file__).resolve().parent / "manifests"

#: Where the specification's examples live, for tests that compare the two.
SPEC_EXAMPLES_DIR = (
    Path(__file__).resolve().parents[3]
    / "docs"
    / "planning"
    / "harness-plane"
    / "manifests"
    / "examples"
)


@dataclass(frozen=True)
class ManifestEntry:
    """One registry entry: the typed manifest plus where it came from."""

    manifest: HarnessManifest
    sha256: str
    path: str
    source: str  # "builtin" or "user"

    @property
    def id(self) -> str:
        return self.manifest.id


@dataclass(frozen=True)
class RejectedManifest:
    """A manifest that was refused, with the exact bytes' sha256 and reasons."""

    path: str
    sha256: str
    errors: tuple[str, ...]
    source: str


@dataclass
class ManifestRegistry:
    """The loaded registry: valid entries by id, plus every refusal.

    ``errors`` is non-empty only for refusals; constructed directly by
    :func:`load_registry`.
    """

    entries: dict[str, ManifestEntry] = field(default_factory=dict)
    rejected: list[RejectedManifest] = field(default_factory=list)
    builtin_dir: str | None = None
    user_paths: tuple[str, ...] = ()

    def __len__(self) -> int:
        return len(self.entries)

    def __contains__(self, manifest_id: object) -> bool:
        return manifest_id in self.entries

    def get(self, manifest_id: str) -> ManifestEntry | None:
        return self.entries.get(manifest_id)

    def ids(self) -> tuple[str, ...]:
        return tuple(sorted(self.entries))

    def resolve(self, manifest_id: str) -> ManifestEntry:
        """Return the entry for ``manifest_id`` or raise a clear error."""

        entry = self.entries.get(manifest_id)
        if entry is None:
            known = ", ".join(self.ids()) or "none"
            raise ManifestLoadError(
                f"unknown harness manifest id '{manifest_id}'; known ids: {known}"
            )
        return entry

    def status_counts(self) -> dict[str, int]:
        """How many manifests are ``tested`` versus ``untested``."""

        counts = {"tested": 0, "untested": 0}
        for entry in self.entries.values():
            status = entry.manifest.verified_against.status
            counts[status] = counts.get(status, 0) + 1
        return counts


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_manifest_document(path: Path) -> tuple[object, str]:
    """Read and YAML-parse one manifest file, returning ``(document, sha256)``.

    The sha256 covers the bytes exactly as they are on disk, including
    comments, so it identifies the manifest a reviewer actually read.
    """

    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ManifestLoadError(f"{path}: cannot read manifest: {exc}") from exc
    digest = _digest(data)
    try:
        document = yaml.safe_load(data)
    except yaml.YAMLError as exc:
        # The bytes exist even though they do not parse, so carry the digest:
        # FS-007:84 quarantines a failing manifest by its sha256, and an
        # unparseable file is exactly the case where the path may be the only
        # other stable handle.
        raise ManifestLoadError(
            f"{path}: cannot parse manifest YAML: {exc}", sha256=digest
        ) from exc
    return document, digest


def load_manifest(
    path: str | Path, *, source: str = "user"
) -> ManifestEntry:
    """Load, validate and digest one manifest file.

    Raises :class:`ManifestValidationError` (with ``path`` and ``sha256``) when
    the file is valid YAML but violates format 1, and
    :class:`ManifestLoadError` when the bytes cannot be read or parsed.
    """

    manifest_path = Path(path)
    document, digest = read_manifest_document(manifest_path)
    errors = validate_manifest(document)
    if errors:
        raise ManifestValidationError(
            errors, path=str(manifest_path), sha256=digest
        )
    manifest = HarnessManifest.from_mapping(
        document, source_path=str(manifest_path), sha256=digest
    )
    return ManifestEntry(
        manifest=manifest,
        sha256=digest,
        path=str(manifest_path),
        source=source,
    )


def _manifest_files(directory: Path) -> list[Path]:
    return sorted(
        path
        for path in directory.iterdir()
        if path.is_file() and path.name.endswith(MANIFEST_SUFFIXES)
    )


def _expand_user_path(raw: str | Path) -> list[Path]:
    """Return the manifest files named by one registry path.

    A missing path is an error, not an empty registry: a typo in
    ``harness_plane.registry_paths`` must not read as "the user has no
    manifests".
    """

    path = Path(raw).expanduser()
    if not path.exists():
        raise ManifestLoadError(f"registry path does not exist: {path}")
    if path.is_dir():
        return _manifest_files(path)
    if path.is_file():
        if not path.name.endswith(MANIFEST_SUFFIXES):
            raise ManifestLoadError(
                f"registry file is not a harness manifest "
                f"({' or '.join(MANIFEST_SUFFIXES)}): {path}"
            )
        return [path]
    raise ManifestLoadError(f"registry path is neither a file nor a directory: {path}")


def load_registry(
    registry_paths: Iterable[str | Path] = (),
    *,
    builtin_dir: str | Path | None = None,
    allow_override: bool = False,
) -> ManifestRegistry:
    """Load the built-in registry and every user path.

    ``registry_paths`` is ``harness_plane.registry_paths`` as configured; the
    default empty sequence means built-in only.

    ``allow_override`` lets a user manifest replace a built-in manifest with
    the same id. It is off by default, so an id collision is a loud error
    rather than a silent behaviour change for that harness.

    Invalid manifests never raise from here: they are quarantined in
    ``registry.rejected``. Unreadable paths and id collisions do raise, because
    those are configuration faults rather than manifest content.
    """

    builtin_path = Path(builtin_dir) if builtin_dir is not None else BUILTIN_REGISTRY_DIR
    registry = ManifestRegistry(
        builtin_dir=str(builtin_path) if builtin_path.exists() else None,
        user_paths=tuple(str(Path(p).expanduser()) for p in registry_paths),
    )

    if builtin_path.exists():
        for path in _manifest_files(builtin_path):
            _add(registry, path, source="builtin", allow_override=False)

    for raw in registry.user_paths:
        for path in _expand_user_path(raw):
            _add(registry, path, source="user", allow_override=allow_override)

    return registry


def _add(
    registry: ManifestRegistry,
    path: Path,
    *,
    source: str,
    allow_override: bool,
) -> None:
    try:
        entry = load_manifest(path, source=source)
    except ManifestValidationError as exc:
        registry.rejected.append(
            RejectedManifest(
                path=str(path),
                sha256=exc.sha256 or "",
                errors=exc.errors,
                source=source,
            )
        )
        return
    except ManifestLoadError as exc:
        registry.rejected.append(
            RejectedManifest(
                path=str(path),
                sha256=exc.sha256 or "",
                errors=(str(exc),),
                source=source,
            )
        )
        return

    existing = registry.entries.get(entry.id)
    if existing is not None and not (allow_override and source == "user"):
        raise ManifestLoadError(
            f"duplicate harness manifest id '{entry.id}': {existing.path} "
            f"({existing.source}) and {entry.path} ({source})"
        )
    registry.entries[entry.id] = entry


def registry_from_config(config: Any) -> ManifestRegistry:
    """Build a registry from the ``harness_plane`` config block.

    Accepts the whole ``SabiRouteConfig``, the typed ``HarnessPlaneSettings``,
    a mapping of the settings, or a mapping of the whole config, so the loader
    stays usable before the config object exists and after it does.

    Passing the wrong object is an error, not an empty registry: an object
    with neither ``harness_plane`` nor ``registry_paths`` used to read as
    "no user paths" and silently drop every user manifest. The flag is
    deliberately not consulted — loading a registry has no behaviour of its
    own, and the gate belongs to whoever would launch a seat.
    """

    if config is None:
        return load_registry()

    if isinstance(config, Mapping):
        if "harness_plane" in config:
            config = config.get("harness_plane") or {}
            if not isinstance(config, Mapping):
                raise ManifestLoadError(
                    "harness_plane must be a mapping when building a registry"
                )
        paths = config.get("registry_paths") or ()
    else:
        # The whole config object first, then the settings object.
        settings = getattr(config, "harness_plane", None)
        holder = settings if settings is not None else config
        if not hasattr(holder, "registry_paths"):
            raise ManifestLoadError(
                "cannot read harness_plane.registry_paths from "
                f"{type(config).__name__}: expected SabiRouteConfig, "
                "HarnessPlaneSettings or a mapping"
            )
        paths = holder.registry_paths or ()

    if not isinstance(paths, (list, tuple)):
        raise ManifestLoadError("harness_plane.registry_paths must be a list of paths")
    return load_registry(paths)
