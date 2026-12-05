"""Errors raised by the harness manifest plane (FS-007 H0)."""

from __future__ import annotations


class HarnessManifestError(ValueError):
    """Base class for every harness-manifest fault."""


class ManifestValidationError(HarnessManifestError):
    """A manifest was parsed but violates the format-1 specification.

    ``errors`` carries every rule violation found in one pass, not just the
    first, so an author fixes the whole file in one go. ``path`` names the
    file when the caller knows it; ``sha256`` identifies the rejected bytes
    even when the path is unknown, which is what the registry quarantines by.
    """

    def __init__(
        self,
        errors: list[str],
        *,
        path: str | None = None,
        sha256: str | None = None,
    ) -> None:
        self.errors = tuple(errors)
        self.path = path
        self.sha256 = sha256
        location = path if path is not None else "<manifest>"
        detail = "; ".join(self.errors) if self.errors else "no detail"
        super().__init__(f"{location}: invalid harness manifest: {detail}")


class ManifestLoadError(HarnessManifestError):
    """A manifest file could not be read, decoded or parsed as YAML.

    This is distinct from :class:`ManifestValidationError`: the bytes were
    never understood, so there is nothing to validate. It also covers a
    registry path that does not exist, which is a configuration fault rather
    than an empty registry.

    ``sha256`` is set whenever the bytes were actually read — a file that
    parses badly is still a file whose exact content can be named, and
    FS-007:84 quarantines a failing manifest by that digest. It is ``None``
    only when there were no bytes to digest (unreadable file, bad path).
    """

    def __init__(self, message: str, *, sha256: str | None = None) -> None:
        self.sha256 = sha256
        super().__init__(message)
