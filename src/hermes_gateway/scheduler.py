"""Minimal cron-like scheduler used by the gateway.

Each Job has a `next_run()` callable and a coroutine to execute. This is a
deliberately small implementation — enough to wire jobs into the event loop
without pulling in a cron dependency.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Awaitable, Callable, List

log = logging.getLogger("hermes.scheduler")

JobFn = Callable[[], Awaitable[None]]


@dataclass
class Job:
    name: str
    interval_seconds: float
    run: JobFn


class Scheduler:
    def __init__(self) -> None:
        self._jobs: List[Job] = []
        self._tasks: List[asyncio.Task] = []

    def add(self, job: Job) -> None:
        self._jobs.append(job)

    async def start(self) -> None:
        for job in self._jobs:
            self._tasks.append(asyncio.create_task(self._loop(job), name=f"job:{job.name}"))
        log.info("scheduler started with %d job(s)", len(self._jobs))

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks.clear()
        log.info("scheduler stopped")

    async def _loop(self, job: Job) -> None:
        while True:
            try:
                await job.run()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("job %s failed; will retry", job.name)
            await asyncio.sleep(job.interval_seconds)
