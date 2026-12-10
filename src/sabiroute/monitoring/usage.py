from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class UsageRecord:
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    #: When the record was taken. Stamped at ``record()`` time so a windowed
    #: read is a filter over what was actually recorded, never a second
    #: aggregate that could drift from the all-time one.
    recorded_at: datetime = field(default_factory=lambda: datetime.now(UTC))

@dataclass
class UsageTracker:
    records: list[UsageRecord] = field(default_factory=list)

    def record(
        self,
        model: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> None:
        self.records.append(
            UsageRecord(
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            )
        )

    def totals(self, *, since: datetime | None = None) -> dict[str, int]:
        """Per-model token totals, optionally floored at ``since``.

        ``since=None`` is the all-time read and is what the endpoint returned
        before windows existed. A window is applied here, over the same
        records, so the two can never disagree about a record they both count.
        """
        result: dict[str, int] = {}

        for record in self.records:
            if since is not None and record.recorded_at < since:
                continue
            result[record.model] = result.get(record.model, 0) + record.total_tokens

        return result
