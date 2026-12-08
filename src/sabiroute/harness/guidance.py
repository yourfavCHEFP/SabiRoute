"""FS-008 S2 (§10): role guidance inside a marked managed block.

Guidance is per-seat instructions, never project knowledge (ADR-001). The
writer touches only the bytes between two fixed marker lines. Everything
outside them is never read into the block, never journaled as content and
never overwritten.

Two refusals protect the owner's file:

``guidance_outside_block``
    The write would change bytes outside the markers. The caller asked to
    replace the whole file; this module only ever replaces the block.

``markers_moved``
    The marker lines differ from the ones recorded in the last journal entry.
    Moving or removing a marker is an owner-approved edit, so the writer stops
    and points at ``seat undo`` instead of guessing which block was meant.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

BEGIN_MARKER = "<!-- SABIROUTE MANAGED BLOCK: BEGIN -->"
END_MARKER = "<!-- SABIROUTE MANAGED BLOCK: END -->"


class GuidanceRefused(Exception):
    """A guidance write was refused. ``code`` names the rule that refused it."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


@dataclass(frozen=True)
class GuidanceBlock:
    """The located block: its line numbers and the text on each side."""

    before: str
    body: str
    after: str
    begin_line: int
    end_line: int

    @property
    def marker_sha256(self) -> str:
        """Digest of the two marker lines, for the journal's marker record."""

        payload = f"{BEGIN_MARKER}\n{END_MARKER}\n".encode()
        return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class GuidanceWrite:
    """The result of a block write: the new text and what to journal."""

    text: str
    begin_line: int
    end_line: int
    marker_sha256: str
    body_sha256: str


def _lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def locate_block(text: str) -> GuidanceBlock | None:
    """Find the managed block, or ``None`` when the file has no markers.

    A file with exactly one of the two markers is a malformed block and is
    refused rather than repaired: repairing it would mean guessing which
    bytes the owner meant to protect.
    """
    lines = _lines(text)
    begins = [i for i, line in enumerate(lines) if line.strip() == BEGIN_MARKER]
    ends = [i for i, line in enumerate(lines) if line.strip() == END_MARKER]

    if not begins and not ends:
        return None
    if len(begins) != 1 or len(ends) != 1:
        raise GuidanceRefused(
            "markers_moved",
            "the file must contain exactly one BEGIN and one END marker; "
            f"found {len(begins)} BEGIN and {len(ends)} END. Restore the markers "
            "by hand or run `seat undo`.",
        )
    begin, end = begins[0], ends[0]
    if end < begin:
        raise GuidanceRefused(
            "markers_moved",
            "the END marker appears before the BEGIN marker. Restore the markers "
            "by hand or run `seat undo`.",
        )
    return GuidanceBlock(
        before="".join(lines[: begin + 1]),
        body="".join(lines[begin + 1 : end]),
        after="".join(lines[end:]),
        begin_line=begin + 1,
        end_line=end + 1,
    )


def render_block(body: str) -> str:
    """Render a fresh managed block. The body is normalised to one trailing NL."""

    normalised = body.rstrip("\n")
    return f"{BEGIN_MARKER}\n{normalised}\n{END_MARKER}\n"


def apply_guidance(
    text: str,
    body: str,
    *,
    recorded_marker_sha256: str | None = None,
) -> GuidanceWrite:
    """Write ``body`` into the managed block and return the new text.

    ``recorded_marker_sha256`` is the marker digest from the last journal
    entry. When it is present and differs from the markers now on disk, the
    markers were moved or removed by someone else and the write is refused.
    """
    block = locate_block(text)

    if block is None:
        # No block yet: append one. Nothing existing is touched.
        prefix = text
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        if prefix:
            prefix += "\n"
        new_text = prefix + render_block(body)
        begin_line = len(_lines(prefix)) + 1
        end_line = begin_line + 2
        return GuidanceWrite(
            text=new_text,
            begin_line=begin_line,
            end_line=end_line,
            marker_sha256=GuidanceBlock("", "", "", 0, 0).marker_sha256,
            body_sha256=hashlib.sha256(body.rstrip("\n").encode()).hexdigest(),
        )

    if (
        recorded_marker_sha256 is not None
        and recorded_marker_sha256 != block.marker_sha256
    ):
        raise GuidanceRefused(
            "markers_moved",
            "the managed-block markers changed since the last journal entry. "
            "Moving or removing a marker is an owner-approved edit; run "
            "`seat undo` to restore the previous block.",
        )

    new_text = block.before + body.rstrip("\n") + "\n" + block.after
    return GuidanceWrite(
        text=new_text,
        begin_line=block.begin_line,
        end_line=block.end_line,
        marker_sha256=block.marker_sha256,
        body_sha256=hashlib.sha256(body.rstrip("\n").encode()).hexdigest(),
    )


def assert_outside_unchanged(original: str, updated: str) -> None:
    """Refuse a write that changed bytes outside the managed block.

    The caller uses this when it has a candidate whole-file replacement (for
    example a template render) and wants the block-only guarantee enforced.
    """
    before = locate_block(original)
    after = locate_block(updated)
    if before is None or after is None:
        raise GuidanceRefused(
            "guidance_outside_block",
            "a whole-file replacement must keep the managed block; the block is "
            "missing on one side of the write",
        )
    if before.before != after.before or before.after != after.after:
        raise GuidanceRefused(
            "guidance_outside_block",
            "the write would change content outside the managed block; only the "
            "block may be written",
        )


__all__ = [
    "BEGIN_MARKER",
    "END_MARKER",
    "GuidanceBlock",
    "GuidanceRefused",
    "GuidanceWrite",
    "apply_guidance",
    "assert_outside_unchanged",
    "locate_block",
    "render_block",
]
