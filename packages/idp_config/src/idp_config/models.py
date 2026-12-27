"""Pydantic configuration models for the phase 0/1 Edge runtime."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

import yaml
from idp_domain import (
    AccessMode,
    Device,
    Point,
    PublishMode,
    StableId,
    ValueType,
    WritePolicy,
)
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictConfigModel(BaseModel):
    """Configuration base that rejects unknown fields."""

    model_config = ConfigDict(extra="forbid")


class Environment(StrEnum):
    """Supported runtime environment modes."""

    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class MockMode(StrEnum):
    """Fault and value modes supported by the Mock driver."""

    CONSTANT = "constant"
    COUNTER = "counter"
    RANDOM = "random"
    SINE = "sine"
    BOOLEAN_TOGGLE = "boolean_toggle"
    TIMEOUT = "timeout"
    COMMUNICATION_ERROR = "communication_error"
    BAD_ADDRESS = "bad_address"
    PARTIAL_FAILURE = "partial_failure"
    STALE = "stale"
    CRASH = "crash"


class MockWriteMode(StrEnum):
    """Deterministic physical-write outcomes exposed by the Mock driver."""

    SUCCESS = "success"
    REJECT = "reject"
    TIMEOUT = "timeout"
    VERIFY_MISMATCH = "verify_mismatch"


class MockPointOptions(StrictConfigModel):
    """Per-point behavior for the deterministic Mock driver."""

    mode: MockMode = MockMode.CONSTANT
    value: Any = 0
    step: float = 1.0
    seed: int = 0
    minimum: float = 0.0
    maximum: float = 100.0
    amplitude: float = 1.0
    center: float = 0.0
    period_reads: int = Field(default=20, ge=1)
    delay_ms: int = Field(default=0, ge=0, le=600_000)
    write_mode: MockWriteMode = MockWriteMode.SUCCESS
    write_delay_ms: int = Field(default=0, ge=0, le=600_000)
    readback_offset: float = 1.0

    @model_validator(mode="after")
    def validate_range(self) -> MockPointOptions:
        """Reject inverted random ranges."""
        if self.minimum > self.maximum:
            raise ValueError("minimum cannot exceed maximum")
        return self


class PointConfig(StrictConfigModel):
    """A point definition nested under one device."""

    point_id: StableId
    display_name: str
    address: str
    value_type: ValueType
    access: AccessMode = AccessMode.READ_ONLY
    write_policy: WritePolicy | None = None
    poll_interval_ms: int = Field(default=1000, ge=100)
    timeout_ms: int | None = Field(default=1000, ge=1)
    unit: str | None = None
    scale: float = 1.0
    offset: float = 0.0
    deadband: float | None = Field(default=None, ge=0)
    stale_after_ms: int = Field(default=3000, ge=100)
    publish_mode: PublishMode = PublishMode.CHANGE_OR_HEARTBEAT
    heartbeat_interval_ms: int | None = Field(default=60_000, ge=100)
    enabled: bool = True
    driver_options: MockPointOptions = Field(default_factory=MockPointOptions)
    tags: dict[str, str] = Field(default_factory=dict)

    def to_domain(self, *, device_id: str, config_version: int) -> Point:
        """Convert this validated configuration to the canonical Point model."""
        return Point(
            point_id=self.point_id,
            device_id=device_id,
            display_name=self.display_name,
            address=self.address,
            value_type=self.value_type,
            access=self.access,
            write_policy=self.write_policy,
            poll_interval_ms=self.poll_interval_ms,
            timeout_ms=self.timeout_ms,
            unit=self.unit,
            scale=self.scale,
            offset=self.offset,
            deadband=self.deadband,
            stale_after_ms=self.stale_after_ms,
            publish_mode=self.publish_mode,
            heartbeat_interval_ms=self.heartbeat_interval_ms,
            enabled=self.enabled,
            driver_options=self.driver_options.model_dump(mode="python"),
            tags=self.tags,
            config_version=config_version,
        )


class DeviceConfig(StrictConfigModel):
    """A Mock device and its point list."""

    device_id: StableId
    display_name: str
    area_id: StableId
    line_id: StableId | None = None
    driver_type: Literal["mock"] = "mock"
    enabled: bool = True
    connection: dict[str, Any] = Field(default_factory=dict)
    driver_options: dict[str, Any] = Field(default_factory=dict)
    tags: dict[str, str] = Field(default_factory=dict)
    points: list[PointConfig] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_points(self) -> DeviceConfig:
        """Require point IDs to be unique within a device."""
        point_ids = [point.point_id for point in self.points]
        if len(point_ids) != len(set(point_ids)):
            raise ValueError("point_id values must be unique within a device")
        return self

    def to_domain(
        self,
        *,
        site_id: str,
        edge_node_id: str,
        config_version: int,
    ) -> Device:
        """Convert this validated configuration to the canonical Device model."""
        return Device(
            device_id=self.device_id,
            display_name=self.display_name,
            site_id=site_id,
            area_id=self.area_id,
            line_id=self.line_id,
            edge_node_id=edge_node_id,
            driver_type=self.driver_type,
            enabled=self.enabled,
            connection=self.connection,
            driver_options=self.driver_options,
            tags=self.tags,
            config_version=config_version,
        )


class OutboxConfig(StrictConfigModel):
    """SQLite Outbox batching and retention limits."""

    database_filename: str = Field(default="edge.db", pattern=r"^[A-Za-z0-9._-]+$")
    busy_timeout_ms: int = Field(default=5000, ge=1)
    max_payload_bytes: int = Field(default=256 * 1024, ge=4096)
    max_samples: int = Field(default=500, ge=1, le=5000)
    max_wait_ms: int = Field(default=100, ge=1, le=10_000)
    sent_retention_seconds: int = Field(default=3600, ge=60)
    cleanup_batch_size: int = Field(default=500, ge=1, le=10_000)


class CommandPlaneConfig(StrictConfigModel):
    """Local command execution gate; live device writes remain opt-in."""

    enabled: bool = False
    allow_live_writes: bool = False
    default_timeout_ms: int = Field(default=3000, ge=100, le=120_000)


class ConsolePublisherConfig(StrictConfigModel):
    """Stage 1 publisher configuration."""

    type: Literal["console"] = "console"
    enabled: bool = True


class EdgeRuntimeConfig(StrictConfigModel):
    """Complete immutable configuration package consumed by the Edge Agent."""

    schema_version: Literal["1.1.0"] = "1.1.0"
    config_version: int = Field(ge=1)
    environment: Environment = Environment.DEVELOPMENT
    tenant_id: StableId
    site_id: StableId
    edge_node_id: StableId
    software_version: str = "0.1.0"
    worker_startup_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    worker_heartbeat_interval_seconds: float = Field(default=0.5, gt=0, le=30)
    worker_heartbeat_timeout_seconds: float = Field(default=3.0, gt=0, le=120)
    worker_restart_limit: int = Field(default=5, ge=0, le=100)
    worker_restart_window_seconds: float = Field(default=60.0, gt=0)
    worker_restart_backoff_seconds: float = Field(default=0.1, ge=0, le=60)
    outbox: OutboxConfig = Field(default_factory=OutboxConfig)
    commands: CommandPlaneConfig = Field(default_factory=CommandPlaneConfig)
    publisher: ConsolePublisherConfig = Field(default_factory=ConsolePublisherConfig)
    devices: list[DeviceConfig] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_runtime(self) -> EdgeRuntimeConfig:
        """Enforce identity uniqueness and stage 1 safety boundaries."""
        device_ids = [device.device_id for device in self.devices]
        if len(device_ids) != len(set(device_ids)):
            raise ValueError("device_id values must be unique")
        all_point_ids = [point.point_id for device in self.devices for point in device.points]
        if len(all_point_ids) != len(set(all_point_ids)):
            raise ValueError("point_id values must be globally unique on an Edge")
        writable_points = [
            point
            for device in self.devices
            for point in device.points
            if point.access is not AccessMode.READ_ONLY
        ]
        if writable_points and not self.commands.enabled:
            raise ValueError("commands.enabled must be true when writable points are configured")
        if self.environment is Environment.PRODUCTION:
            raise ValueError("the stage 1 Console Publisher cannot run in production")
        return self

    def domain_devices(self) -> list[Device]:
        """Build canonical Device objects for enabled configuration entries."""
        return [
            item.to_domain(
                site_id=self.site_id,
                edge_node_id=self.edge_node_id,
                config_version=self.config_version,
            )
            for item in self.devices
            if item.enabled
        ]

    def domain_points(self) -> list[Point]:
        """Build canonical Point objects for enabled devices and points."""
        points: list[Point] = []
        for device in self.devices:
            if not device.enabled:
                continue
            points.extend(
                point.to_domain(
                    device_id=device.device_id,
                    config_version=self.config_version,
                )
                for point in device.points
                if point.enabled
            )
        return points


def load_config(path: Path) -> EdgeRuntimeConfig:
    """Load and validate an Edge YAML configuration file."""
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    if not isinstance(raw, dict):
        raise ValueError("configuration root must be a mapping")
    return EdgeRuntimeConfig.model_validate(raw)


def validate_secret_reference(value: str) -> str:
    """Validate a supported secret reference without resolving it."""
    allowed_prefixes = ("secret://env/", "secret://file/")
    if not value.startswith(allowed_prefixes):
        raise ValueError("secret must use secret://env/ or secret://file/")
    name = value.split("/", maxsplit=3)[-1]
    if not name or any(character.isspace() for character in name):
        raise ValueError("secret reference name must be non-empty and contain no whitespace")
    return value
