"""Per-device telemetry batching by count, size and age."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from idp_domain import PendingTelemetrySample


@dataclass(slots=True)
class PendingBatch:
    """One device's samples waiting for an Outbox commit."""

    device_id: str
    first_added_monotonic: float
    samples: list[PendingTelemetrySample] = field(default_factory=list)
    estimated_bytes: int = 1024


class TelemetryBatcher:
    """Seal batches at 256 KiB, 500 samples or 100 ms by default."""

    def __init__(
        self,
        *,
        max_payload_bytes: int,
        max_samples: int,
        max_wait_ms: int,
    ) -> None:
        self.max_payload_bytes = max_payload_bytes
        self.max_samples = max_samples
        self.max_wait_seconds = max_wait_ms / 1000
        self._pending: dict[str, PendingBatch] = {}

    def add(
        self,
        sample: PendingTelemetrySample,
        *,
        monotonic_now: float | None = None,
    ) -> list[list[PendingTelemetrySample]]:
        """Add one sample and return any batches sealed by a hard limit."""
        now = monotonic_now if monotonic_now is not None else time.monotonic()
        sample_bytes = len(sample.model_dump_json().encode("utf-8")) + 2
        if sample_bytes + 1024 > self.max_payload_bytes:
            raise ValueError("one telemetry sample exceeds max_payload_bytes")
        batch = self._pending.get(sample.device_id)
        if batch is None:
            batch = PendingBatch(sample.device_id, now)
            self._pending[sample.device_id] = batch
        sealed: list[list[PendingTelemetrySample]] = []
        if batch.samples and (
            len(batch.samples) >= self.max_samples
            or batch.estimated_bytes + sample_bytes > self.max_payload_bytes
        ):
            sealed.append(self._pop(sample.device_id))
            batch = PendingBatch(sample.device_id, now)
            self._pending[sample.device_id] = batch
        batch.samples.append(sample)
        batch.estimated_bytes += sample_bytes
        if (
            len(batch.samples) >= self.max_samples
            or batch.estimated_bytes >= self.max_payload_bytes
        ):
            sealed.append(self._pop(sample.device_id))
        return sealed

    def flush_due(
        self,
        *,
        monotonic_now: float | None = None,
        force: bool = False,
    ) -> list[list[PendingTelemetrySample]]:
        """Seal batches whose first sample has waited long enough."""
        now = monotonic_now if monotonic_now is not None else time.monotonic()
        due = [
            device_id
            for device_id, batch in self._pending.items()
            if batch.samples
            and (force or now - batch.first_added_monotonic >= self.max_wait_seconds)
        ]
        return [self._pop(device_id) for device_id in due]

    def _pop(self, device_id: str) -> list[PendingTelemetrySample]:
        return self._pending.pop(device_id).samples
