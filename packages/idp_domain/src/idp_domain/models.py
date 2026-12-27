"""Canonical IDP V1 domain models and enums."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID, uuid4

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
)

StableId = Annotated[
    str,
    Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$",
    ),
]


def ensure_utc(value: datetime) -> datetime:
    """Reject naive datetimes and normalize aware values to UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must include a UTC offset")
    return value.astimezone(UTC)


def format_utc(value: datetime) -> str:
    """Serialize a datetime as UTC RFC3339 with millisecond precision."""
    normalized = ensure_utc(value)
    return normalized.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def utc_now() -> datetime:
    """Return an aware current UTC time."""
    return datetime.now(UTC)


UtcDatetime = Annotated[
    datetime,
    AfterValidator(ensure_utc),
    PlainSerializer(format_utc, return_type=str, when_used="json"),
]


class StrictModel(BaseModel):
    """Base model that rejects unknown configuration and wire fields."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        ser_json_bytes="base64",
        val_json_bytes="base64",
    )


class EdgeNodeStatus(StrEnum):
    """Lifecycle and health status of an Edge node."""

    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
    MAINTENANCE = "MAINTENANCE"
    UNKNOWN = "UNKNOWN"


class AccessMode(StrEnum):
    """Point access mode enforced by the command plane and every driver."""

    READ_ONLY = "READ_ONLY"
    READ_WRITE = "READ_WRITE"
    COMMAND = "COMMAND"


class CommandKind(StrEnum):
    """Physical write semantics for a writable point."""

    SET_VALUE = "SET_VALUE"
    PULSE = "PULSE"


class ApprovalPolicy(StrEnum):
    """Minimum approval required before a command can reach a device."""

    NONE = "NONE"
    ENGINEER = "ENGINEER"
    ADMIN = "ADMIN"


class CommandRole(StrEnum):
    """Roles recorded on command requests and approvals."""

    VIEWER = "VIEWER"
    ENGINEER = "ENGINEER"
    ADMIN = "ADMIN"
    SERVICE = "SERVICE"


class CommandStatus(StrEnum):
    """Durable lifecycle for one requested physical write."""

    REQUESTED = "REQUESTED"
    VALIDATED = "VALIDATED"
    APPROVED = "APPROVED"
    DISPATCHED = "DISPATCHED"
    WRITTEN = "WRITTEN"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    VERIFY_FAILED = "VERIFY_FAILED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    EXECUTION_UNKNOWN = "EXECUTION_UNKNOWN"


class PublishMode(StrEnum):
    """Per-point publication policy."""

    ALL = "ALL"
    CHANGE = "CHANGE"
    CHANGE_OR_HEARTBEAT = "CHANGE_OR_HEARTBEAT"


class ValueType(StrEnum):
    """Value types supported by the unified V1 data model."""

    BOOLEAN = "BOOLEAN"
    INT8 = "INT8"
    UINT8 = "UINT8"
    INT16 = "INT16"
    UINT16 = "UINT16"
    INT32 = "INT32"
    UINT32 = "UINT32"
    INT64 = "INT64"
    UINT64 = "UINT64"
    FLOAT32 = "FLOAT32"
    FLOAT64 = "FLOAT64"
    STRING = "STRING"
    BYTES = "BYTES"
    DATETIME = "DATETIME"


class WritePolicy(StrictModel):
    """Default-deny limits and verification rules for one writable point."""

    command_kind: CommandKind = CommandKind.SET_VALUE
    minimum: float | None = None
    maximum: float | None = None
    allowed_values: list[Any] = Field(default_factory=list)
    step: float | None = Field(default=None, gt=0)
    maximum_change_per_command: float | None = Field(default=None, gt=0)
    cooldown_seconds: float = Field(default=0, ge=0)
    require_fresh_data_ms: int = Field(default=3000, ge=100)
    require_remote_mode: bool = False
    remote_mode_point_id: StableId | None = None
    remote_mode_expected_value: Any | None = None
    readback_required: bool = True
    readback_tolerance: float = Field(default=0, ge=0)
    approval_policy: ApprovalPolicy = ApprovalPolicy.ENGINEER
    pulse_duration_ms: int | None = Field(default=None, ge=50, le=60_000)

    @model_validator(mode="after")
    def validate_write_policy(self) -> WritePolicy:
        """Reject contradictory safety limits and incomplete interlocks."""
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("write minimum cannot exceed maximum")
        if self.require_remote_mode and self.remote_mode_point_id is None:
            raise ValueError("remote_mode_point_id is required when remote mode is enforced")
        if self.command_kind is CommandKind.PULSE and self.pulse_duration_ms is None:
            raise ValueError("pulse_duration_ms is required for PULSE commands")
        if self.command_kind is CommandKind.SET_VALUE and self.pulse_duration_ms is not None:
            raise ValueError("pulse_duration_ms is only valid for PULSE commands")
        return self


class QualityCode(StrEnum):
    """Unified point quality codes."""

    GOOD = "GOOD"
    UNCERTAIN = "UNCERTAIN"
    STALE = "STALE"
    BAD_COMMUNICATION = "BAD_COMMUNICATION"
    BAD_TIMEOUT = "BAD_TIMEOUT"
    BAD_CONFIGURATION = "BAD_CONFIGURATION"
    BAD_ADDRESS = "BAD_ADDRESS"
    BAD_DATA_TYPE = "BAD_DATA_TYPE"
    BAD_DEVICE = "BAD_DEVICE"
    BAD_DRIVER = "BAD_DRIVER"
    BAD_NOT_CONNECTED = "BAD_NOT_CONNECTED"
    BAD_DISABLED = "BAD_DISABLED"
    BAD_RESOURCE = "BAD_RESOURCE"


class SampleReason(StrEnum):
    """Reason why a sample is being published."""

    INITIAL = "INITIAL"
    POLL = "POLL"
    VALUE_CHANGE = "VALUE_CHANGE"
    HEARTBEAT = "HEARTBEAT"
    QUALITY_CHANGE = "QUALITY_CHANGE"
    RECOVERY = "RECOVERY"


class EventSeverity(StrEnum):
    """Severity of a device or Edge event."""

    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class EdgeNode(StrictModel):
    """An Edge runtime identity and its current metadata."""

    tenant_id: StableId
    edge_node_id: StableId
    name: str = Field(min_length=1, max_length=200)
    site_id: StableId
    hostname: str = Field(min_length=1, max_length=253)
    ip_address: str | None = None
    status: EdgeNodeStatus = EdgeNodeStatus.UNKNOWN
    software_version: str = Field(min_length=1, max_length=64)
    config_version: int = Field(ge=1)
    last_seen_at: UtcDatetime | None = None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class Device(StrictModel):
    """A stable, soft-deletable industrial device definition."""

    device_id: StableId
    display_name: str = Field(min_length=1, max_length=200)
    site_id: StableId
    area_id: StableId
    line_id: StableId | None = None
    edge_node_id: StableId
    driver_type: StableId
    enabled: bool = True
    connection: dict[str, Any] = Field(default_factory=dict)
    driver_options: dict[str, Any] = Field(default_factory=dict)
    tags: dict[str, str] = Field(default_factory=dict)
    config_version: int = Field(ge=1)
    deleted_at: UtcDatetime | None = None


class Point(StrictModel):
    """A stable point definition with explicit read/write safety policy."""

    point_id: StableId
    device_id: StableId
    display_name: str = Field(min_length=1, max_length=200)
    address: str = Field(min_length=1, max_length=512)
    value_type: ValueType
    access: AccessMode = AccessMode.READ_ONLY
    write_policy: WritePolicy | None = None
    poll_interval_ms: int = Field(default=1000, ge=100)
    timeout_ms: int | None = Field(default=None, ge=1)
    unit: str | None = Field(default=None, max_length=64)
    scale: float = 1.0
    offset: float = 0.0
    deadband: float | None = Field(default=None, ge=0)
    stale_after_ms: int = Field(default=3000, ge=100)
    publish_mode: PublishMode = PublishMode.CHANGE_OR_HEARTBEAT
    heartbeat_interval_ms: int | None = Field(default=60_000, ge=100)
    enabled: bool = True
    driver_options: dict[str, Any] = Field(default_factory=dict)
    tags: dict[str, str] = Field(default_factory=dict)
    config_version: int = Field(ge=1)
    deleted_at: UtcDatetime | None = None

    @model_validator(mode="after")
    def validate_publication_policy(self) -> Point:
        """Validate telemetry publication and default-deny write policy."""
        if (
            self.publish_mode is PublishMode.CHANGE_OR_HEARTBEAT
            and self.heartbeat_interval_ms is None
        ):
            raise ValueError("heartbeat_interval_ms is required for CHANGE_OR_HEARTBEAT")
        if self.access is AccessMode.READ_ONLY and self.write_policy is not None:
            raise ValueError("READ_ONLY points cannot define write_policy")
        if self.access is not AccessMode.READ_ONLY and self.write_policy is None:
            raise ValueError("writable points require write_policy")
        return self

    @field_validator("driver_options", "tags")
    @classmethod
    def copy_mappings(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Copy mutable mappings at the model boundary."""
        return dict(value)


class PendingTelemetrySample(StrictModel):
    """Normalized sample waiting for transactional sequence allocation."""

    tenant_id: StableId
    site_id: StableId
    area_id: StableId
    line_id: StableId | None = None
    edge_node_id: StableId
    device_id: StableId
    point_id: StableId
    value: Any
    value_type: ValueType
    unit: str | None = None
    quality: QualityCode
    sample_reason: SampleReason
    source_time: UtcDatetime | None = None
    edge_time: UtcDatetime
    server_time: UtcDatetime | None = None
    config_version: int = Field(ge=1)
    fencing_token: int | None = Field(default=None, ge=0)
    raw_value: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class TelemetrySample(PendingTelemetrySample):
    """Wire-ready sample with an Edge-global monotonic sequence."""

    sequence: int = Field(ge=1)


class DeviceEvent(StrictModel):
    """A structured Edge or device state-transition event."""

    event_id: UUID = Field(default_factory=uuid4)
    event_type: str = Field(min_length=1, max_length=128)
    severity: EventSeverity
    tenant_id: StableId
    site_id: StableId
    edge_node_id: StableId
    device_id: StableId | None = None
    point_id: StableId | None = None
    occurred_at: UtcDatetime
    received_at: UtcDatetime | None = None
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(max_length=2000)
    payload: dict[str, Any] = Field(default_factory=dict)


class ControlCommand(StrictModel):
    """Immutable request to perform one controlled physical write."""

    command_id: UUID = Field(default_factory=uuid4)
    idempotency_key: str = Field(
        min_length=8,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$",
    )
    tenant_id: StableId
    site_id: StableId
    edge_node_id: StableId
    device_id: StableId
    point_id: StableId
    requested_value: Any
    expected_current_value: Any | None = None
    requested_by: str = Field(min_length=1, max_length=200)
    requested_role: CommandRole
    reason: str = Field(min_length=3, max_length=1000)
    requested_at: UtcDatetime
    expires_at: UtcDatetime
    config_version: int = Field(ge=1)
    fencing_token: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_expiry(self) -> ControlCommand:
        """A command must have a finite future execution window."""
        if self.expires_at <= self.requested_at:
            raise ValueError("expires_at must be later than requested_at")
        return self


class CommandApproval(StrictModel):
    """Authenticated approval attached to a validated command."""

    command_id: UUID
    approved_by: str = Field(min_length=1, max_length=200)
    approved_role: CommandRole
    approved_at: UtcDatetime
    comment: str | None = Field(default=None, max_length=1000)
