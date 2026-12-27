"""Cross-process Worker and Supervisor integration tests."""

from __future__ import annotations

import pytest
from idp_domain import AccessMode, WritePolicy
from idp_driver_base import DriverWriteRequest
from idp_edge_agent.supervisor import (
    Supervisor,
    SupervisorSettings,
    WorkerStatus,
)
from idp_edge_agent.worker import DeviceWorker, WorkerError

from tests.conftest import make_device, make_point


@pytest.mark.asyncio
async def test_spawn_worker_reads_and_stops() -> None:
    device = make_device()
    point = make_point(mode="counter")
    worker = DeviceWorker(device, [point], heartbeat_interval=0.05)
    worker.start(timeout=5)
    assert worker.is_alive()
    result = await worker.read([point.point_id], timeout_ms=1000)
    assert result.samples[0].point_id == point.point_id
    assert worker.heartbeat_age() < 2
    worker.stop()
    assert not worker.is_alive()


@pytest.mark.asyncio
async def test_spawn_worker_serializes_controlled_write_and_readback() -> None:
    device = make_device()
    point = make_point(
        access=AccessMode.READ_WRITE,
        write_policy=WritePolicy(minimum=20, maximum=100),
        driver_options={"mode": "constant", "value": 50, "write_mode": "success"},
    )
    worker = DeviceWorker(device, [point], heartbeat_interval=0.05)
    worker.start(timeout=5)
    try:
        written = await worker.write(
            [
                DriverWriteRequest(
                    command_id="00000000-0000-0000-0000-000000000004",
                    point_id=point.point_id,
                    requested_value=53.0,
                    expected_current_value=50.0,
                    readback_tolerance=0.05,
                )
            ],
            timeout_ms=1000,
        )
        assert written.results[0].verified
        readback = await worker.read([point.point_id], timeout_ms=1000)
        assert readback.samples[0].raw_value == 53.0
    finally:
        worker.stop()


@pytest.mark.asyncio
async def test_crashing_device_is_restarted_then_quarantined_without_other_device() -> None:
    healthy_device = make_device("TEST.HEALTHY")
    crash_device = make_device("TEST.CRASH")
    healthy_point = make_point(
        point_id="TEST.HEALTHY.P1",
        device_id=healthy_device.device_id,
        mode="counter",
    )
    crash_point = make_point(
        point_id="TEST.CRASH.P1",
        device_id=crash_device.device_id,
        mode="crash",
    )
    supervisor = Supervisor(
        [healthy_device, crash_device],
        [healthy_point, crash_point],
        SupervisorSettings(
            startup_timeout_seconds=5,
            heartbeat_interval_seconds=0.05,
            heartbeat_timeout_seconds=1,
            restart_limit=1,
            restart_window_seconds=30,
            restart_backoff_seconds=0,
        ),
    )
    supervisor.start()
    try:
        healthy = await supervisor.read_device(
            healthy_device.device_id,
            [healthy_point.point_id],
            1000,
        )
        assert healthy.samples
        with pytest.raises(WorkerError):
            await supervisor.read_device(
                crash_device.device_id,
                [crash_point.point_id],
                1000,
            )
        assert supervisor.status(crash_device.device_id) is WorkerStatus.RUNNING
        with pytest.raises(WorkerError):
            await supervisor.read_device(
                crash_device.device_id,
                [crash_point.point_id],
                1000,
            )
        assert supervisor.status(crash_device.device_id) is WorkerStatus.QUARANTINED
        assert supervisor.status(healthy_device.device_id) is WorkerStatus.RUNNING
        assert (
            await supervisor.read_device(
                healthy_device.device_id,
                [healthy_point.point_id],
                1000,
            )
        ).samples
    finally:
        supervisor.stop()
