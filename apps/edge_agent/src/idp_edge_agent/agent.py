"""Composition root for the phase 1 Mock reliable loop."""

from __future__ import annotations

import asyncio
import hashlib
import time
from pathlib import Path

from idp_config import EdgeRuntimeConfig
from idp_domain import Device, PendingTelemetrySample, Point, utc_now
from idp_driver_base import DriverIssue, IssueScope

from idp_edge_agent.batching import TelemetryBatcher
from idp_edge_agent.normalizer import NormalizationDecision, Normalizer
from idp_edge_agent.outbox import EdgeStore, PayloadTooLarge
from idp_edge_agent.publisher import ConsolePublisher
from idp_edge_agent.scheduler import PollingScheduler, ScheduledRead
from idp_edge_agent.supervisor import Supervisor, SupervisorSettings


class EdgeAgent:
    """Run Mock collection through normalization and the durable Outbox."""

    def __init__(
        self,
        config: EdgeRuntimeConfig,
        *,
        data_dir: Path,
        publisher: ConsolePublisher | None = None,
    ) -> None:
        self.config = config
        self.devices = config.domain_devices()
        self.points = config.domain_points()
        self.devices_by_id: dict[str, Device] = {
            device.device_id: device for device in self.devices
        }
        self.points_by_id: dict[str, Point] = {point.point_id: point for point in self.points}
        self.store = EdgeStore(
            data_dir / config.outbox.database_filename,
            edge_node_id=config.edge_node_id,
            software_version=config.software_version,
            config_version=config.config_version,
            busy_timeout_ms=config.outbox.busy_timeout_ms,
            max_payload_bytes=config.outbox.max_payload_bytes,
        )
        config_json = config.model_dump_json()
        self.store.save_config_snapshot(
            config_version=config.config_version,
            schema_version=config.schema_version,
            config_json=config_json,
            checksum=hashlib.sha256(config_json.encode("utf-8")).hexdigest(),
        )
        self.normalizer = Normalizer(
            tenant_id=config.tenant_id,
            site_id=config.site_id,
            edge_node_id=config.edge_node_id,
            config_version=config.config_version,
            states=self.store.load_point_states(),
        )
        settings = SupervisorSettings(
            startup_timeout_seconds=config.worker_startup_timeout_seconds,
            heartbeat_interval_seconds=config.worker_heartbeat_interval_seconds,
            heartbeat_timeout_seconds=config.worker_heartbeat_timeout_seconds,
            restart_limit=config.worker_restart_limit,
            restart_window_seconds=config.worker_restart_window_seconds,
            restart_backoff_seconds=config.worker_restart_backoff_seconds,
        )
        self.supervisor = Supervisor(self.devices, self.points, settings)
        self.scheduler = PollingScheduler(self.supervisor, self.points)
        self.batcher = TelemetryBatcher(
            max_payload_bytes=config.outbox.max_payload_bytes,
            max_samples=config.outbox.max_samples,
            max_wait_ms=config.outbox.max_wait_ms,
        )
        self.publisher = publisher or ConsolePublisher(self.store)

    async def run_cycles(self, cycles: int) -> None:
        """Run a deterministic number of forced collection cycles."""
        if cycles < 1:
            raise ValueError("cycles must be positive")
        completed = False
        self.supervisor.start()
        try:
            for _ in range(cycles):
                reads = await self.scheduler.run_due(force=True)
                self._process_reads(reads)
                self._process_stale()
                self._flush_batches(force=True)
                if self.config.publisher.enabled:
                    self.publisher.drain()
                await self.supervisor.monitor()
            completed = True
        finally:
            self.supervisor.stop()
            if completed:
                self.store.mark_clean_shutdown()

    async def run_for(self, duration_seconds: float) -> None:
        """Run the monotonic scheduler for a bounded duration."""
        if duration_seconds <= 0:
            raise ValueError("duration_seconds must be positive")
        completed = False
        deadline = time.monotonic() + duration_seconds
        self.supervisor.start()
        try:
            while time.monotonic() < deadline:
                reads = await self.scheduler.run_due()
                self._process_reads(reads)
                self._process_stale()
                self._flush_batches(force=False)
                if self.config.publisher.enabled:
                    self.publisher.drain()
                await self.supervisor.monitor()
                await asyncio.sleep(min(0.05, self.scheduler.seconds_until_next_due()))
            self._flush_batches(force=True)
            if self.config.publisher.enabled:
                self.publisher.drain()
            completed = True
        finally:
            self.supervisor.stop()
            if completed:
                self.store.mark_clean_shutdown()

    def close(self) -> None:
        """Release the Edge store after the Agent has stopped."""
        self.store.close()

    def _process_reads(self, reads: list[ScheduledRead]) -> None:
        monotonic_now = time.monotonic()
        edge_time = utc_now()
        for scheduled in reads:
            device = self.devices_by_id[scheduled.device_id]
            if scheduled.error is not None:
                issues = {
                    point.point_id: DriverIssue(
                        code="BAD_DRIVER",
                        message=type(scheduled.error).__name__,
                        scope=IssueScope.POINT,
                        device_id=device.device_id,
                        point_id=point.point_id,
                        retryable=True,
                    )
                    for point in scheduled.points
                }
                samples = {}
            else:
                result = scheduled.result
                if result is None:
                    continue
                samples = {sample.point_id: sample for sample in result.samples}
                issues = {
                    issue.point_id: issue for issue in result.issues if issue.point_id is not None
                }
            for point in scheduled.points:
                if point.point_id in samples:
                    decision = self.normalizer.normalize(
                        device=device,
                        point=point,
                        raw=samples[point.point_id],
                        monotonic_now=monotonic_now,
                        edge_time=edge_time,
                    )
                    self._record_decision(decision, monotonic_now)
                elif point.point_id in issues:
                    decision = self.normalizer.normalize_issue(
                        device=device,
                        point=point,
                        issue=issues[point.point_id],
                        monotonic_now=monotonic_now,
                        edge_time=edge_time,
                    )
                    self._record_decision(decision, monotonic_now)

    def _process_stale(self) -> None:
        monotonic_now = time.monotonic()
        edge_time = utc_now()
        for point in self.points:
            decision = self.normalizer.stale_transition(
                device=self.devices_by_id[point.device_id],
                point=point,
                monotonic_now=monotonic_now,
                edge_time=edge_time,
            )
            if decision is not None:
                self._record_decision(decision, monotonic_now)

    def _record_decision(
        self,
        decision: NormalizationDecision,
        monotonic_now: float,
    ) -> None:
        self.store.save_point_state(decision.state)
        if decision.sample is None:
            return
        for batch in self.batcher.add(decision.sample, monotonic_now=monotonic_now):
            self._commit_batch(batch)

    def _flush_batches(self, *, force: bool) -> None:
        for batch in self.batcher.flush_due(force=force):
            self._commit_batch(batch)

    def _commit_batch(self, batch: list[PendingTelemetrySample]) -> None:
        try:
            committed = self.store.commit_telemetry_batch(batch)
        except PayloadTooLarge:
            if len(batch) == 1:
                raise
            midpoint = len(batch) // 2
            self._commit_batch(batch[:midpoint])
            self._commit_batch(batch[midpoint:])
            return
        published_at = utc_now()
        for sample in committed.samples:
            self.normalizer.mark_published(
                sample.point_id,
                published_at=published_at,
                sequence=sample.sequence,
            )
            self.store.save_point_state(self.normalizer.states[sample.point_id])
