"""Shared deterministic fixtures for phase 0/1 tests."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from idp_config import EdgeRuntimeConfig, load_config
from idp_domain import (
    Device,
    PendingTelemetrySample,
    Point,
    PublishMode,
    QualityCode,
    SampleReason,
    ValueType,
)


@pytest.fixture
def example_config() -> EdgeRuntimeConfig:
    """Load the checked-in, fully sanitized Mock configuration."""
    path = Path(__file__).parents[1] / "config/examples/edge-mock.yaml"
    return load_config(path)


def make_device(device_id: str = "TEST.DEVICE01") -> Device:
    """Build a valid Mock device."""
    return Device(
        device_id=device_id,
        display_name=device_id,
        site_id="test-site",
        area_id="test-area",
        edge_node_id="test-edge",
        driver_type="mock",
        config_version=1,
    )


def make_point(
    *,
    point_id: str = "TEST.DEVICE01.POINT01",
    device_id: str = "TEST.DEVICE01",
    value_type: ValueType = ValueType.FLOAT64,
    publish_mode: PublishMode = PublishMode.CHANGE_OR_HEARTBEAT,
    mode: str = "constant",
    value: Any = 1.0,
    **overrides: Any,
) -> Point:
    """Build a valid point with optional policy overrides."""
    values: dict[str, Any] = {
        "point_id": point_id,
        "device_id": device_id,
        "display_name": point_id,
        "address": f"mock://{point_id}",
        "value_type": value_type,
        "poll_interval_ms": 100,
        "timeout_ms": 500,
        "deadband": 0.1,
        "stale_after_ms": 300,
        "publish_mode": publish_mode,
        "heartbeat_interval_ms": (
            1000 if publish_mode is PublishMode.CHANGE_OR_HEARTBEAT else None
        ),
        "driver_options": {"mode": mode, "value": value},
        "config_version": 1,
    }
    values.update(overrides)
    return Point.model_validate(values)


def make_pending(
    *,
    point_id: str = "TEST.DEVICE01.POINT01",
    device_id: str = "TEST.DEVICE01",
    value: Any = 1.0,
) -> PendingTelemetrySample:
    """Build a normalized sample waiting for sequence allocation."""
    return PendingTelemetrySample(
        tenant_id="test-company",
        site_id="test-site",
        area_id="test-area",
        edge_node_id="test-edge",
        device_id=device_id,
        point_id=point_id,
        value=value,
        value_type=ValueType.FLOAT64,
        quality=QualityCode.GOOD,
        sample_reason=SampleReason.INITIAL,
        source_time=datetime(2026, 7, 30, tzinfo=UTC),
        edge_time=datetime(2026, 7, 30, tzinfo=UTC),
        config_version=1,
    )
