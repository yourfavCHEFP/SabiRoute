"""TBR-09 — bounded in-process batch worker, disabled by default.

The worker never calls LiteLLM. It submits an ordinary chat-completions body
to the gateway's own request function with the tenant's existing key identity,
so rate limits, budgets, tool filtering and accounting are the same code path
a normal v1 caller uses. Failed jobs stay terminal; there is no retry loop.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from fastapi import Request
from fastapi.responses import Response

from .batch import ACCEPTED, JobQueue, JobState
from .store import JobRecord, JobStore

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

Pipeline = Callable[[Any, Request], Awaitable[Response]]


@dataclass(frozen=True, slots=True)
class WorkerSettings:
    enabled: bool = False
    concurrency: int = 2
    poll_interval_seconds: float = 1.0

    def __post_init__(self) -> None:
        if not 1 <= self.concurrency <= 2:
            raise ValueError("worker concurrency must be 1 or 2")
        if self.poll_interval_seconds <= 0:
            raise ValueError("poll interval must be positive")


class JobWorker:
    """Poll persisted jobs, execute at most ``concurrency`` at once."""

    def __init__(
        self,
        *,
        queue: JobQueue,
        store: JobStore,
        tenant_id: str,
        pipeline: Pipeline,
        request_factory: Callable[[str], Request],
        model: str,
        settings: WorkerSettings | None = None,
    ) -> None:
        self.queue = queue
        self.store = store
        self.tenant_id = tenant_id
        self.pipeline = pipeline
        self.request_factory = request_factory
        self.model = model
        self.settings = settings or WorkerSettings()
        self.failure_categories: dict[str, str] = {}
        self._stop = asyncio.Event()
        self._running: set[asyncio.Task[None]] = set()

    async def tick(self) -> int:
        """Claim up to the free concurrency slots, oldest job first."""
        free = self.settings.concurrency - len(self._running)
        if free <= 0:
            return 0
        claimed = 0
        for record in self.store.list(self.tenant_id):
            if free <= 0:
                break
            if record.state is not JobState.PENDING:
                continue
            if self.queue.start(record.job_id) != ACCEPTED:
                continue
            free -= 1
            claimed += 1
            task = asyncio.create_task(self._execute(record))
            self._running.add(task)
            task.add_done_callback(self._running.discard)
        return claimed

    async def run_forever(self) -> None:
        while not self._stop.is_set():
            await self.tick()
            try:
                await asyncio.wait_for(
                    self._stop.wait(), self.settings.poll_interval_seconds
                )
            except TimeoutError:
                pass
        if self._running:
            await asyncio.gather(*self._running)

    def stop(self) -> None:
        self._stop.set()

    async def _execute(self, record: JobRecord) -> None:
        from ..api.completions import ChatCompletionRequest

        payload = ChatCompletionRequest(
            model=self.model,
            messages=[{"role": "user", "content": record.spec}],
        )
        try:
            response = await self.pipeline(payload, self.request_factory(self.tenant_id))
        except Exception as exc:  # noqa: BLE001 - a worker must not die on one job
            logger.warning("batch job failed: %s", type(exc).__name__)
            self._fail(record.job_id, "sabiroute_internal")
            return
        if response.status_code == 200:
            self.queue.succeed(record.job_id)
            return
        self._fail(record.job_id, self._error_type(response))

    @staticmethod
    def _error_type(response: Response) -> str:
        try:
            body = json.loads(bytes(response.body))
            category = body.get("error", {}).get("type")
            if isinstance(category, str) and category:
                return category
        except Exception:  # pragma: no cover - malformed gateway error
            pass
        return "sabiroute_internal"

    def _fail(self, job_id: str, category: str) -> None:
        self.failure_categories[job_id] = category
        self.queue.fail(job_id)


__all__ = ["JobWorker", "Pipeline", "WorkerSettings"]
