"""Python V1 driver interface and result contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from enum import StrEnum
from typing import Any
from uuid import UUID

from idp_domain import CommandKind, Device, Point, QualityCode, UtcDatetime, ValueType
from pydantic import BaseModel, ConfigDict, Field


class DriverContractModel(BaseModel):
    """Strict base for messages crossing the Worker boundary."""

    model_config = ConfigDict(extra="forbid")


class IssueScope(StrEnum):
    """Scope affected by a driver issue."""

    DRIVER = "DRIVER"
    DEVICE = "DEVICE"
    POINT = "POINT"


class DriverManifest(DriverContractModel):
    """Capabilities and limits declared by a driver."""

    driver_id: str
    driver_version: str
    api_version: str = "1.0"
    capabilities: set[str] = Field(default_factory=set)
    supported_value_types: set[ValueType]
    supports_batch_read: bool
    supports_subscription: bool
    supports_source_timestamp: bool
    supports_write: bool = False
    max_batch_points: int = Field(ge=1)
    minimum_poll_interval_ms: int = Field(ge=100)


class DriverIssue(DriverContractModel):
    """Structured, non-secret driver failure."""

    code: str
    message: str
    scope: IssueScope
    device_id: str
    point_id: str | None = None
    retryable: bool
    protocol_code: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class ValidationResult(DriverContractModel):
    """Result returned by driver configuration validation."""

    valid: bool
    issues: list[DriverIssue] = Field(default_factory=list)


class RawDriverSample(DriverContractModel):
    """Raw typed value produced by a device driver."""

    point_id: str
    raw_value: Any
    quality: QualityCode = QualityCode.GOOD
    source_time: UtcDatetime | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class ReadBatchResult(DriverContractModel):
    """Partially successful batch read result."""

    samples: list[RawDriverSample] = Field(default_factory=list)
    issues: list[DriverIssue] = Field(default_factory=list)
    duration_ms: float = Field(ge=0)


class DriverWriteRequest(DriverContractModel):
    """One already-authorized write sent across the Worker boundary."""

    command_id: UUID
    point_id: str
    requested_value: Any
    expected_current_value: Any | None = None
    command_kind: CommandKind = CommandKind.SET_VALUE
    pulse_duration_ms: int | None = Field(default=None, ge=50, le=60_000)
    readback_required: bool = True
    readback_tolerance: float = Field(default=0, ge=0)


class WriteItemResult(DriverContractModel):
    """Protocol write and readback outcome for one command item."""

    command_id: UUID
    point_id: str
    success: bool
    verified: bool
    code: str
    message: str
    before_value: Any | None = None
    written_value: Any | None = None
    readback_value: Any | None = None
    protocol_code: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class WriteBatchResult(DriverContractModel):
    """Structured results for an explicitly authorized write batch."""

    results: list[WriteItemResult] = Field(default_factory=list)
    issues: list[DriverIssue] = Field(default_factory=list)
    duration_ms: float = Field(ge=0)


class DriverHealth(DriverContractModel):
    """Current health reported by a Worker-local driver."""

    connected: bool
    status: str
    last_error_code: str | None = None


class UnsupportedOperation(RuntimeError):
    """Raised for driver operations not supported by V1."""


class FatalDriverError(RuntimeError):
    """Deliberate fatal failure used to exercise Worker isolation."""


class _UnsupportedSubscription:
    def __aiter__(self) -> _UnsupportedSubscription:
        return self

    async def __anext__(self) -> RawDriverSample:
        raise UnsupportedOperation("subscription is not supported by this driver")


class DeviceDriver(ABC):
    """Internal async driver interface with default-deny writes."""

    def __init__(self, device: Device, points: list[Point]) -> None:
        self.device = device
        self.points = list(points)

    @classmethod
    @abstractmethod
    def manifest(cls) -> DriverManifest:
        """Return driver capabilities without connecting to a device."""

    @classmethod
    @abstractmethod
    def validate_config(cls, device: Device, points: list[Point]) -> ValidationResult:
        """Perform driver-specific semantic configuration validation."""

    @abstractmethod
    async def connect(self) -> None:
        """Connect to the configured device."""

    @abstractmethod
    async def read_batch(self, points: list[Point]) -> ReadBatchResult:
        """Read points with partial-success behavior."""

    def subscribe(self, points: list[Point]) -> AsyncIterator[RawDriverSample]:
        """Return a subscription stream when supported."""
        del points
        return _UnsupportedSubscription()

    @abstractmethod
    def health(self) -> DriverHealth:
        """Return the current Worker-local driver health."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Release all protocol resources."""

    async def write_batch(self, requests: list[DriverWriteRequest]) -> WriteBatchResult:
        """Reject writes unless a concrete driver implements them explicitly."""
        issue = DriverIssue(
            code="WRITE_UNSUPPORTED",
            message="driver does not implement controlled writes",
            scope=IssueScope.DEVICE,
            device_id=self.device.device_id,
            retryable=False,
        )
        return WriteBatchResult(
            results=[
                WriteItemResult(
                    command_id=request.command_id,
                    point_id=request.point_id,
                    success=False,
                    verified=False,
                    code=issue.code,
                    message=issue.message,
                )
                for request in requests
            ],
            issues=[issue],
            duration_ms=0,
        )
