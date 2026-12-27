"""Monotonic, grouped polling scheduler."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

from idp_domain import Point
from idp_driver_base import ReadBatchResult

from idp_edge_agent.supervisor import Supervisor


@dataclass(slots=True)
class ScheduleEntry:
    """One device and poll-interval batch."""

    device_id: str
    interval_ms: int
    points: list[Point]
    next_due: float


@dataclass(slots=True)
class ScheduledRead:
    """Result or isolated failure for a scheduled batch."""

    device_id: str
    points: list[Point]
    result: ReadBatchResult | None
    error: Exception | None
    jitter_seconds: float


class PollingScheduler:
    """Schedule batches without creating one permanent loop per point."""

    def __init__(
        self,
        supervisor: Supervisor,
        points: list[Point],
        *,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.supervisor = supervisor
        self._monotonic = monotonic
        now = self._monotonic()
        grouped: dict[tuple[str, int], list[Point]] = {}
        for point in points:
            grouped.setdefault((point.device_id, point.poll_interval_ms), []).append(point)
        self.entries = [
            ScheduleEntry(
                device_id=device_id,
                interval_ms=interval_ms,
                points=batch,
                next_due=now,
            )
            for (device_id, interval_ms), batch in sorted(grouped.items())
        ]
        self.missed_deadlines = 0

    async def run_due(self, *, force: bool = False) -> list[ScheduledRead]:
        """Run all currently due batches concurrently across devices."""
        now = self._monotonic()
        due = [entry for entry in self.entries if force or entry.next_due <= now]
        if not due:
            return []
        tasks = [asyncio.create_task(self._read(entry, now)) for entry in due]
        reads = await asyncio.gather(*tasks)
        for entry in due:
            interval = entry.interval_ms / 1000
            if now - entry.next_due > interval:
                self.missed_deadlines += 1
            entry.next_due = now + interval
        return list(reads)

    def seconds_until_next_due(self) -> float:
        """Return a bounded sleep duration for the next schedule tick."""
        if not self.entries:
            return 0.1
        return max(0.0, min(entry.next_due for entry in self.entries) - self._monotonic())

    async def _read(self, entry: ScheduleEntry, scheduled_at: float) -> ScheduledRead:
        timeout_ms = max(
            (point.timeout_ms or point.poll_interval_ms for point in entry.points),
            default=entry.interval_ms,
        )
        try:
            result = await self.supervisor.read_device(
                entry.device_id,
                [point.point_id for point in entry.points],
                timeout_ms,
            )
            error: Exception | None = None
        except Exception as caught:
            result = None
            error = caught
        return ScheduledRead(
            device_id=entry.device_id,
            points=entry.points,
            result=result,
            error=error,
            jitter_seconds=max(0.0, self._monotonic() - scheduled_at),
        )
