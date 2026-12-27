"""Spawn-safe, one-device-per-process Worker implementation."""

from __future__ import annotations

import asyncio
import contextlib
import multiprocessing
import queue
import time
from typing import Any
from uuid import uuid4

from idp_domain import Device, Point
from idp_driver_base import (
    DeviceDriver,
    DriverIssue,
    DriverWriteRequest,
    FatalDriverError,
    IssueScope,
    ReadBatchResult,
    WriteBatchResult,
    WriteItemResult,
)
from idp_driver_mock import MockDriver
from idp_driver_protocols import ModbusTcpReader, MqttReader, OpcUaReader, Pt100Reader

IPC_VERSION = 2


class WorkerError(RuntimeError):
    """Base exception for Worker lifecycle and request failures."""


class WorkerStartupError(WorkerError):
    """Worker failed before it became ready."""


class WorkerCrashed(WorkerError):
    """Worker process exited unexpectedly."""


class WorkerTimeout(WorkerError):
    """Worker did not answer within the request deadline."""


def _driver_for(device: Device, points: list[Point]) -> DeviceDriver:
    drivers: dict[str, type[DeviceDriver]] = {
        "mock": MockDriver,
        "opcua": OpcUaReader,
        "modbus_tcp": ModbusTcpReader,
        "modbus_pt100": Pt100Reader,
        "mqtt": MqttReader,
    }
    if device.driver_type not in drivers:
        raise ValueError(f"unsupported driver: {device.driver_type}")
    return drivers[device.driver_type](device, points)


async def _heartbeat_loop(heartbeats: Any, stop_event: Any, interval: float) -> None:
    while not stop_event.is_set():
        heartbeats.put(time.monotonic())
        await asyncio.sleep(interval)


async def _worker_loop(
    device_data: dict[str, Any],
    point_data: list[dict[str, Any]],
    requests: Any,
    responses: Any,
    heartbeats: Any,
    ready_event: Any,
    stop_event: Any,
    heartbeat_interval: float,
) -> None:
    device = Device.model_validate(device_data)
    points = [Point.model_validate(item) for item in point_data]
    points_by_id = {point.point_id: point for point in points}
    driver = _driver_for(device, points)
    heartbeat_task: asyncio.Task[None] | None = None
    try:
        await driver.connect()
        responses.put({"type": "ready", "device_id": device.device_id})
        ready_event.set()
        heartbeat_task = asyncio.create_task(
            _heartbeat_loop(heartbeats, stop_event, heartbeat_interval)
        )
        while not stop_event.is_set():
            request = await asyncio.to_thread(requests.get)
            if request.get("type") == "stop":
                break
            request_id = str(request.get("request_id", ""))
            if (
                request.get("message_version") != IPC_VERSION
                or request.get("device_id") != device.device_id
            ):
                responses.put(
                    {
                        "type": "protocol_error",
                        "request_id": request_id,
                        "error": "invalid IPC identity or version",
                    }
                )
                continue
            timeout_seconds = max(0.001, float(request["timeout_ms"]) / 1000)
            request_type = request.get("type")
            if request_type == "read":
                selected = [
                    points_by_id[point_id]
                    for point_id in request.get("point_ids", [])
                    if point_id in points_by_id
                ]
                try:
                    read_result = await asyncio.wait_for(
                        driver.read_batch(selected),
                        timeout=timeout_seconds,
                    )
                except TimeoutError:
                    read_result = ReadBatchResult(
                        samples=[],
                        issues=[
                            DriverIssue(
                                code="BAD_TIMEOUT",
                                message="Worker read deadline exceeded",
                                scope=IssueScope.POINT,
                                device_id=device.device_id,
                                point_id=point.point_id,
                                retryable=True,
                            )
                            for point in selected
                        ],
                        duration_ms=timeout_seconds * 1000,
                    )
                except FatalDriverError:
                    raise
                except (RuntimeError, TypeError, ValueError) as error:
                    read_result = ReadBatchResult(
                        samples=[],
                        issues=[
                            DriverIssue(
                                code="BAD_DRIVER",
                                message=type(error).__name__,
                                scope=IssueScope.POINT,
                                device_id=device.device_id,
                                point_id=point.point_id,
                                retryable=True,
                            )
                            for point in selected
                        ],
                        duration_ms=0,
                    )
                responses.put(
                    {
                        "type": "read_result",
                        "request_id": request_id,
                        "device_id": device.device_id,
                        "result": read_result.model_dump(mode="python"),
                    }
                )
                continue
            if request_type == "write":
                write_requests = [
                    DriverWriteRequest.model_validate(item) for item in request.get("writes", [])
                ]
                try:
                    write_result = await asyncio.wait_for(
                        driver.write_batch(write_requests),
                        timeout=timeout_seconds,
                    )
                except TimeoutError:
                    write_result = WriteBatchResult(
                        results=[
                            WriteItemResult(
                                command_id=item.command_id,
                                point_id=item.point_id,
                                success=False,
                                verified=False,
                                code="EXECUTION_UNKNOWN",
                                message="Worker write deadline exceeded; device state is unknown",
                            )
                            for item in write_requests
                        ],
                        duration_ms=timeout_seconds * 1000,
                    )
                except FatalDriverError:
                    raise
                except (RuntimeError, TypeError, ValueError) as error:
                    write_result = WriteBatchResult(
                        results=[
                            WriteItemResult(
                                command_id=item.command_id,
                                point_id=item.point_id,
                                success=False,
                                verified=False,
                                code="BAD_DRIVER",
                                message=type(error).__name__,
                            )
                            for item in write_requests
                        ],
                        duration_ms=0,
                    )
                responses.put(
                    {
                        "type": "write_result",
                        "request_id": request_id,
                        "device_id": device.device_id,
                        "result": write_result.model_dump(mode="python"),
                    }
                )
                continue
            responses.put(
                {
                    "type": "protocol_error",
                    "request_id": request_id,
                    "error": f"unsupported request type: {request_type}",
                }
            )
    except (RuntimeError, TypeError, ValueError) as error:
        if not ready_event.is_set():
            responses.put(
                {
                    "type": "startup_error",
                    "device_id": device.device_id,
                    "error": type(error).__name__,
                }
            )
            ready_event.set()
        raise
    finally:
        stop_event.set()
        if heartbeat_task is not None:
            heartbeat_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat_task
        with contextlib.suppress(RuntimeError):
            await driver.disconnect()


def _worker_main(
    device_data: dict[str, Any],
    point_data: list[dict[str, Any]],
    requests: Any,
    responses: Any,
    heartbeats: Any,
    ready_event: Any,
    stop_event: Any,
    heartbeat_interval: float,
) -> None:
    asyncio.run(
        _worker_loop(
            device_data,
            point_data,
            requests,
            responses,
            heartbeats,
            ready_event,
            stop_event,
            heartbeat_interval,
        )
    )


class DeviceWorker:
    """Parent-side handle for one spawn-created device Worker."""

    def __init__(
        self,
        device: Device,
        points: list[Point],
        *,
        heartbeat_interval: float,
    ) -> None:
        self.device = device
        self.points = list(points)
        self.heartbeat_interval = heartbeat_interval
        self._context = multiprocessing.get_context("spawn")
        self._requests: Any = self._context.Queue()
        self._responses: Any = self._context.Queue()
        self._heartbeats: Any = self._context.Queue()
        self._ready_event: Any = self._context.Event()
        self._stop_event: Any = self._context.Event()
        self._process: Any | None = None
        self._last_heartbeat = time.monotonic()
        self._request_lock = asyncio.Lock()

    @property
    def exit_code(self) -> int | None:
        """Return the process exit code when available."""
        return None if self._process is None else self._process.exitcode

    def start(self, timeout: float) -> None:
        """Start the Worker and wait for a positive readiness response."""
        if self._process is not None:
            raise WorkerStartupError("Worker has already been started")
        process = self._context.Process(
            target=_worker_main,
            name=f"idp-worker-{self.device.device_id}",
            args=(
                self.device.model_dump(mode="python"),
                [point.model_dump(mode="python") for point in self.points],
                self._requests,
                self._responses,
                self._heartbeats,
                self._ready_event,
                self._stop_event,
                self.heartbeat_interval,
            ),
        )
        self._process = process
        process.start()
        if not self._ready_event.wait(timeout):
            self.stop()
            raise WorkerStartupError("Worker readiness deadline exceeded")
        try:
            message = self._responses.get(timeout=0.5)
        except queue.Empty as error:
            self.stop()
            raise WorkerStartupError("Worker returned no readiness result") from error
        if message.get("type") != "ready":
            self.stop()
            raise WorkerStartupError(str(message.get("error", "Worker startup failed")))
        self._last_heartbeat = time.monotonic()

    def is_alive(self) -> bool:
        """Return whether the underlying process is alive."""
        return self._process is not None and self._process.is_alive()

    async def read(self, point_ids: list[str], timeout_ms: int) -> ReadBatchResult:
        """Request one versioned batch read and await its matching response."""
        message = await self._request(
            request_type="read",
            timeout_ms=timeout_ms,
            payload={"point_ids": list(point_ids)},
            expected_response="read_result",
        )
        return ReadBatchResult.model_validate(message["result"])

    async def write(
        self,
        requests: list[DriverWriteRequest],
        timeout_ms: int,
    ) -> WriteBatchResult:
        """Send authorized writes through the same serial device Worker."""
        message = await self._request(
            request_type="write",
            timeout_ms=timeout_ms,
            payload={"writes": [request.model_dump(mode="python") for request in requests]},
            expected_response="write_result",
        )
        return WriteBatchResult.model_validate(message["result"])

    async def _request(
        self,
        *,
        request_type: str,
        timeout_ms: int,
        payload: dict[str, Any],
        expected_response: str,
    ) -> dict[str, Any]:
        """Serialize parent-side requests so responses cannot be consumed out of order."""
        if not self.is_alive():
            raise WorkerCrashed(f"Worker exited with code {self.exit_code}")
        async with self._request_lock:
            request_id = str(uuid4())
            self._requests.put(
                {
                    "message_version": IPC_VERSION,
                    "type": request_type,
                    "request_id": request_id,
                    "device_id": self.device.device_id,
                    "timeout_ms": timeout_ms,
                    **payload,
                }
            )
            deadline = time.monotonic() + timeout_ms / 1000 + 0.25
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise WorkerTimeout(f"Worker request {request_id} timed out")
                try:
                    message = await asyncio.to_thread(
                        self._responses.get,
                        True,
                        min(0.1, remaining),
                    )
                except queue.Empty:
                    if not self.is_alive():
                        raise WorkerCrashed(f"Worker exited with code {self.exit_code}") from None
                    continue
                if message.get("request_id") != request_id:
                    continue
                if message.get("type") != expected_response:
                    raise WorkerError(str(message.get("error", "invalid Worker response")))
                return dict(message)

    def heartbeat_age(self, now: float | None = None) -> float:
        """Drain heartbeat observations and return their current age."""
        while True:
            try:
                self._last_heartbeat = float(self._heartbeats.get_nowait())
            except queue.Empty:
                break
        return (now or time.monotonic()) - self._last_heartbeat

    def stop(self, timeout: float = 2.0) -> None:
        """Stop, then force-terminate if the Worker does not exit."""
        process = self._process
        if process is None:
            return
        if process.is_alive():
            self._requests.put({"type": "stop"})
            self._stop_event.set()
            process.join(timeout)
        if process.is_alive():
            process.terminate()
            process.join(timeout)
        for channel in (self._requests, self._responses, self._heartbeats):
            channel.close()
            channel.join_thread()
