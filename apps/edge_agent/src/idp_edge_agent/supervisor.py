"""Device Worker lifecycle, restart and quarantine supervision."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass, field
from enum import StrEnum

from idp_domain import Device, Point
from idp_driver_base import DriverWriteRequest, ReadBatchResult, WriteBatchResult

from idp_edge_agent.worker import DeviceWorker, WorkerError


class WorkerStatus(StrEnum):
    """Supervisor-visible Worker state."""

    RUNNING = "RUNNING"
    BACKOFF = "BACKOFF"
    QUARANTINED = "QUARANTINED"
    STOPPED = "STOPPED"


@dataclass(frozen=True, slots=True)
class SupervisorSettings:
    """Cross-platform Worker restart policy."""

    startup_timeout_seconds: float
    heartbeat_interval_seconds: float
    heartbeat_timeout_seconds: float
    restart_limit: int
    restart_window_seconds: float
    restart_backoff_seconds: float


@dataclass(slots=True)
class WorkerRuntime:
    """Mutable state owned by the Supervisor for one device."""

    device: Device
    points: list[Point]
    worker: DeviceWorker
    status: WorkerStatus = WorkerStatus.STOPPED
    restart_times: deque[float] = field(default_factory=deque)
    last_error: str | None = None


class WorkerQuarantined(WorkerError):
    """The restart limit has been exceeded for one device."""


class Supervisor:
    """Own and isolate one Worker process per enabled device."""

    def __init__(
        self,
        devices: list[Device],
        points: list[Point],
        settings: SupervisorSettings,
    ) -> None:
        self.settings = settings
        points_by_device: dict[str, list[Point]] = {}
        for point in points:
            points_by_device.setdefault(point.device_id, []).append(point)
        self._runtimes: dict[str, WorkerRuntime] = {}
        for device in devices:
            device_points = points_by_device.get(device.device_id, [])
            worker = self._new_worker(device, device_points)
            self._runtimes[device.device_id] = WorkerRuntime(
                device=device,
                points=device_points,
                worker=worker,
            )

    def start(self) -> None:
        """Start all configured Workers."""
        started: list[WorkerRuntime] = []
        try:
            for runtime in self._runtimes.values():
                runtime.worker.start(self.settings.startup_timeout_seconds)
                runtime.status = WorkerStatus.RUNNING
                started.append(runtime)
        except WorkerError:
            for runtime in started:
                runtime.worker.stop()
                runtime.status = WorkerStatus.STOPPED
            raise

    async def read_device(
        self,
        device_id: str,
        point_ids: list[str],
        timeout_ms: int,
    ) -> ReadBatchResult:
        """Read one device and restart only its Worker after failure."""
        runtime = self._runtimes[device_id]
        if runtime.status is WorkerStatus.QUARANTINED:
            raise WorkerQuarantined(f"Worker {device_id} is quarantined")
        try:
            return await runtime.worker.read(point_ids, timeout_ms)
        except WorkerError as error:
            runtime.last_error = type(error).__name__
            await self._restart(runtime)
            raise

    async def write_device(
        self,
        device_id: str,
        requests: list[DriverWriteRequest],
        timeout_ms: int,
    ) -> WriteBatchResult:
        """Write one device and quarantine/restart only after Worker failure."""
        runtime = self._runtimes[device_id]
        if runtime.status is WorkerStatus.QUARANTINED:
            raise WorkerQuarantined(f"Worker {device_id} is quarantined")
        try:
            return await runtime.worker.write(requests, timeout_ms)
        except WorkerError as error:
            runtime.last_error = type(error).__name__
            await self._restart(runtime)
            raise

    async def monitor(self) -> None:
        """Restart crashed or heartbeat-stale Workers."""
        for runtime in self._runtimes.values():
            if runtime.status is not WorkerStatus.RUNNING:
                continue
            if (
                not runtime.worker.is_alive()
                or runtime.worker.heartbeat_age() > self.settings.heartbeat_timeout_seconds
            ):
                runtime.last_error = (
                    "PROCESS_EXITED" if not runtime.worker.is_alive() else "HEARTBEAT_TIMEOUT"
                )
                await self._restart(runtime)

    def stop(self) -> None:
        """Stop every Worker without allowing one failure to block others."""
        for runtime in self._runtimes.values():
            runtime.worker.stop()
            runtime.status = WorkerStatus.STOPPED

    def status(self, device_id: str) -> WorkerStatus:
        """Return the current status for one device Worker."""
        return self._runtimes[device_id].status

    def restart_count(self, device_id: str) -> int:
        """Return restarts retained in the current policy window."""
        runtime = self._runtimes[device_id]
        self._expire_restart_history(runtime, time.monotonic())
        return len(runtime.restart_times)

    def unquarantine(self, device_id: str) -> None:
        """Manually clear quarantine and start a fresh Worker."""
        runtime = self._runtimes[device_id]
        if runtime.status is not WorkerStatus.QUARANTINED:
            return
        runtime.restart_times.clear()
        runtime.worker = self._new_worker(runtime.device, runtime.points)
        runtime.worker.start(self.settings.startup_timeout_seconds)
        runtime.status = WorkerStatus.RUNNING
        runtime.last_error = None

    async def _restart(self, runtime: WorkerRuntime) -> None:
        now = time.monotonic()
        runtime.worker.stop()
        runtime.restart_times.append(now)
        self._expire_restart_history(runtime, now)
        if len(runtime.restart_times) > self.settings.restart_limit:
            runtime.status = WorkerStatus.QUARANTINED
            return
        runtime.status = WorkerStatus.BACKOFF
        if self.settings.restart_backoff_seconds:
            await asyncio.sleep(self.settings.restart_backoff_seconds)
        runtime.worker = self._new_worker(runtime.device, runtime.points)
        try:
            runtime.worker.start(self.settings.startup_timeout_seconds)
        except WorkerError:
            runtime.status = WorkerStatus.QUARANTINED
            raise
        runtime.status = WorkerStatus.RUNNING

    def _new_worker(self, device: Device, points: list[Point]) -> DeviceWorker:
        return DeviceWorker(
            device,
            points,
            heartbeat_interval=self.settings.heartbeat_interval_seconds,
        )

    def _expire_restart_history(self, runtime: WorkerRuntime, now: float) -> None:
        cutoff = now - self.settings.restart_window_seconds
        while runtime.restart_times and runtime.restart_times[0] < cutoff:
            runtime.restart_times.popleft()
