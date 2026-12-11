"""P-4 (phase 52) slice 2 — the read-only, chronological distillation export.

Slice 1 decided *whether* a pair may be captured. This slice turns captured
rows into a file an operator can hand to a future training run — and does
nothing else. The Phase 13 ML gate stays closed (D-P4-C): this module never
trains, never labels, and never invents a field the store did not record.

Honesty rules:

- **Read-only.** The export reads rows and writes one file. It never inserts,
  updates or deletes a row.
- **Chronological.** Rows are ordered by ``recorded_at`` then ``created_at``,
  the store's own order, so the file is a timeline and not a sample.
- **No invented labels.** A row carries the outcome the store recorded. A
  missing field is ``null``, never a default that looks like data.
- **No invented propensities.** There is no selection weight, no sampling
  probability and no timestamp the store did not record.
- **No content.** The FS-011 store refuses content fields, so the export
  carries references and digests only. A row that somehow carried a content
  field is refused rather than exported.
- **Opt-in.** An export runs only when ``distillation.enabled`` is set; a
  disabled config exports nothing and says why.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..config.models import DistillationSettings
from ..outcomes import CONTENT_FIELDS
from .distillation import CAPTURE_SOURCE

#: The export file's own format version. Bumped only for a breaking change.
EXPORT_FORMAT = 1

#: Fields the export carries per row. Every one is a column the store has.
EXPORT_FIELDS: tuple[str, ...] = (
    "outcome_id",
    "logical_request_id",
    "source",
    "outcome",
    "error_class",
    "latency_ms",
    "attempts",
    "tokens",
    "cost_usd",
    "cost_basis",
    "fallback_used",
    "user_signal",
    "recorded_at",
    "created_at",
)

#: Sorts after any real timestamp, so an undated row is never presented as
#: the oldest thing in the timeline.
_UNDATED = "￿"


class ExportError(RuntimeError):
    """A refused export. Carries a stable kind, never row content."""

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True)
class ExportRow:
    """One captured row, as the store recorded it. No invented fields."""

    values: Mapping[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {name: self.values.get(name) for name in EXPORT_FIELDS}


@dataclass
class ExportResult:
    """What an export produced, and why it produced nothing when it did not."""

    rows: list[ExportRow] = field(default_factory=list)
    reason: str | None = None
    path: Path | None = None

    @property
    def exported(self) -> bool:
        return self.reason is None

    def as_dict(self) -> dict[str, Any]:
        return {
            "format": EXPORT_FORMAT,
            "exported": self.exported,
            "reason": self.reason,
            "rows": len(self.rows),
            "path": str(self.path) if self.path is not None else None,
        }


def _refuse_content(values: Mapping[str, Any]) -> None:
    """A row carrying a content field is refused, never stripped (D-2)."""
    for name in CONTENT_FIELDS:
        if name in values:
            raise ExportError("content_not_permitted", name)


def _sort_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    """Chronological order: recorded_at, then created_at, then id."""
    recorded = row.get("recorded_at")
    created = row.get("created_at")
    return (
        str(recorded) if recorded else _UNDATED,
        str(created) if created else _UNDATED,
        str(row.get("outcome_id") or ""),
    )


def build_export(
    rows: Iterable[Mapping[str, Any]],
    *,
    source: str = CAPTURE_SOURCE,
) -> list[ExportRow]:
    """Filter to captured rows and order them chronologically.

    ``rows`` is whatever the caller read from the store. This function does
    no I/O, so the ordering and the refusals are testable without a database.
    """
    selected: list[Mapping[str, Any]] = []
    for row in rows:
        _refuse_content(row)
        if row.get("source") != source:
            continue
        selected.append(row)
    selected.sort(key=_sort_key)
    return [ExportRow(values=row) for row in selected]


def export_document(
    rows: Iterable[ExportRow], *, generated_at: datetime
) -> dict[str, Any]:
    """The export file's JSON document. Deterministic for a given input."""
    return {
        "format": EXPORT_FORMAT,
        "generated_at": generated_at.astimezone(UTC).isoformat(),
        "source": CAPTURE_SOURCE,
        "training_authorized": False,
        "labels": None,
        "propensities": None,
        "rows": [row.as_dict() for row in rows],
    }


def write_export(
    rows: Iterable[ExportRow],
    path: str | Path,
    *,
    generated_at: datetime | None = None,
) -> Path:
    """Write the export document to ``path``; return the path written.

    The file is written whole and then renamed into place, so a reader never
    sees a half-written export.
    """
    target = Path(path)
    document = export_document(rows, generated_at=generated_at or datetime.now(UTC))
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".partial")
    temporary.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(target)
    return target


def export_distillation(
    config: DistillationSettings,
    rows: Iterable[Mapping[str, Any]],
    *,
    path: str | Path | None = None,
    generated_at: datetime | None = None,
) -> ExportResult:
    """The whole export, gated on the config.

    A disabled config exports nothing and names the reason. An enabled one
    with no captured rows writes no file and says so, rather than producing
    an empty file that looks like a dataset.
    """
    if not config.enabled:
        return ExportResult(reason="disabled")
    selected = build_export(rows)
    if not selected:
        return ExportResult(reason="no_rows")
    if path is None:
        return ExportResult(rows=selected)
    written = write_export(selected, path, generated_at=generated_at)
    return ExportResult(rows=selected, path=written)


__all__ = [
    "EXPORT_FIELDS",
    "EXPORT_FORMAT",
    "ExportError",
    "ExportResult",
    "ExportRow",
    "build_export",
    "export_distillation",
    "export_document",
    "write_export",
]
