"""Telemetry batch count, size and age tests."""

from __future__ import annotations

import pytest
from idp_edge_agent.batching import TelemetryBatcher

from tests.conftest import make_pending


def test_batch_seals_on_sample_count() -> None:
    batcher = TelemetryBatcher(
        max_payload_bytes=262_144,
        max_samples=2,
        max_wait_ms=100,
    )
    assert batcher.add(make_pending(point_id="P1"), monotonic_now=1) == []
    sealed = batcher.add(make_pending(point_id="P2"), monotonic_now=1.01)
    assert len(sealed) == 1
    assert [sample.point_id for sample in sealed[0]] == ["P1", "P2"]


def test_batch_seals_on_age_and_force() -> None:
    batcher = TelemetryBatcher(
        max_payload_bytes=262_144,
        max_samples=500,
        max_wait_ms=100,
    )
    batcher.add(make_pending(), monotonic_now=1)
    assert batcher.flush_due(monotonic_now=1.05) == []
    assert len(batcher.flush_due(monotonic_now=1.1)) == 1
    batcher.add(make_pending(), monotonic_now=2)
    assert len(batcher.flush_due(monotonic_now=2, force=True)) == 1


def test_single_oversized_sample_is_rejected() -> None:
    batcher = TelemetryBatcher(
        max_payload_bytes=1100,
        max_samples=500,
        max_wait_ms=100,
    )
    with pytest.raises(ValueError, match="exceeds"):
        batcher.add(make_pending(value="x" * 5000))
