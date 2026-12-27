"""Console Publisher and grouped scheduler tests."""

from __future__ import annotations

import io
from datetime import timedelta

import pytest
from idp_domain import utc_now
from idp_driver_base import ReadBatchResult
from idp_edge_agent.outbox import EdgeStore
from idp_edge_agent.publisher import ConsolePublisher
from idp_edge_agent.scheduler import PollingScheduler

from tests.conftest import make_pending, make_point


class RecordingSupervisor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[str], int]] = []

    async def read_device(
        self,
        device_id: str,
        point_ids: list[str],
        timeout_ms: int,
    ) -> ReadBatchResult:
        self.calls.append((device_id, point_ids, timeout_ms))
        return ReadBatchResult(duration_ms=1)


class FailingStream(io.StringIO):
    def write(self, value: str) -> int:
        del value
        raise OSError("fault injection")


@pytest.mark.asyncio
async def test_scheduler_groups_by_device_and_interval() -> None:
    supervisor = RecordingSupervisor()
    clock = [10.0]
    points = [
        make_point(point_id="P1", poll_interval_ms=100),
        make_point(point_id="P2", poll_interval_ms=100),
        make_point(point_id="P3", poll_interval_ms=500),
    ]
    scheduler = PollingScheduler(supervisor, points, monotonic=lambda: clock[0])  # type: ignore[arg-type]
    reads = await scheduler.run_due()
    assert len(reads) == 2
    assert len(supervisor.calls) == 2
    assert {tuple(call[1]) for call in supervisor.calls} == {("P1", "P2"), ("P3",)}
    assert await scheduler.run_due() == []
    clock[0] = 10.6
    assert len(await scheduler.run_due()) == 2
    assert scheduler.missed_deadlines == 1


def test_console_publisher_marks_sent_and_preserves_failures(tmp_path) -> None:
    store = EdgeStore(
        tmp_path / "edge.db",
        edge_node_id="test-edge",
        software_version="0.1.0",
        config_version=1,
    )
    store.commit_telemetry_batch([make_pending()])
    output = io.StringIO()
    publisher = ConsolePublisher(store, stream=output)
    assert publisher.drain() == 1
    assert '"schema":"idp.telemetry.v1"' in output.getvalue()
    assert store.status_counts()["SENT"] == 1

    store.commit_telemetry_batch([make_pending(point_id="P2")])
    failing = ConsolePublisher(store, stream=FailingStream())
    assert failing.publish_once()
    assert store.status_counts()["FAILED"] == 1
    assert store.claim_next() is None

    future = utc_now() + timedelta(minutes=2)
    assert store.claim_next(now=future) is not None
