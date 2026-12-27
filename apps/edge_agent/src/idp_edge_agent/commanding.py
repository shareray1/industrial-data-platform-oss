"""Policy validation, approval and serialized execution for device commands."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from idp_domain import (
    AccessMode,
    ApprovalPolicy,
    CommandApproval,
    CommandRole,
    CommandStatus,
    ControlCommand,
    Device,
    Point,
    QualityCode,
    ValueType,
    WritePolicy,
    utc_now,
)
from idp_driver_base import DriverWriteRequest

from idp_edge_agent.command_store import CommandRecord, CommandStore
from idp_edge_agent.supervisor import Supervisor
from idp_edge_agent.worker import WorkerError


@dataclass(frozen=True, slots=True)
class PointObservation:
    """Latest trustworthy value available to deterministic command policy."""

    value: Any
    quality: QualityCode
    observed_at: datetime


class CommandPolicyViolation(ValueError):
    """A command failed a deterministic, auditable safety rule."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class CommandPolicyValidator:
    """Validate commands without contacting a device or running AI logic."""

    def validate_request(
        self,
        command: ControlCommand,
        point: Point,
        observations: dict[str, PointObservation],
        *,
        now: datetime,
        last_verified_at: datetime | None,
    ) -> None:
        """Enforce access, value, freshness, interlock and cooldown rules."""
        if command.device_id != point.device_id or command.point_id != point.point_id:
            raise CommandPolicyViolation(
                "IDENTITY_MISMATCH", "command target does not match configured point"
            )
        if command.expires_at <= now:
            raise CommandPolicyViolation("COMMAND_EXPIRED", "command execution window expired")
        if command.requested_role is CommandRole.VIEWER:
            raise CommandPolicyViolation("ROLE_FORBIDDEN", "VIEWER cannot request device writes")
        if point.access is AccessMode.READ_ONLY or point.write_policy is None:
            raise CommandPolicyViolation("WRITE_ACCESS_DENIED", "point is not writable")

        policy = point.write_policy
        self._validate_value(command.requested_value, point, policy)
        target_observation = observations.get(point.point_id)
        if point.access is AccessMode.READ_WRITE:
            if target_observation is None:
                raise CommandPolicyViolation(
                    "MISSING_CURRENT_VALUE", "writable setpoint has no current observation"
                )
            self._validate_observation(
                target_observation,
                policy,
                now=now,
                label="target point",
            )
            if command.expected_current_value is not None and not self._values_match(
                command.expected_current_value,
                target_observation.value,
                policy.readback_tolerance,
            ):
                raise CommandPolicyViolation(
                    "EXPECTED_VALUE_MISMATCH",
                    "current value no longer matches command precondition",
                )
            if policy.maximum_change_per_command is not None:
                if not self._is_number(target_observation.value):
                    raise CommandPolicyViolation(
                        "CURRENT_VALUE_NOT_NUMERIC",
                        "maximum change policy requires a numeric current value",
                    )
                change = abs(float(command.requested_value) - float(target_observation.value))
                if change > policy.maximum_change_per_command + 1e-9:
                    raise CommandPolicyViolation(
                        "MAXIMUM_CHANGE_EXCEEDED",
                        f"requested change {change:g} exceeds "
                        f"{policy.maximum_change_per_command:g}",
                    )

        if policy.require_remote_mode:
            remote_id = policy.remote_mode_point_id
            remote = None if remote_id is None else observations.get(remote_id)
            if remote is None:
                raise CommandPolicyViolation(
                    "REMOTE_MODE_UNKNOWN", "remote/local interlock point is unavailable"
                )
            self._validate_observation(remote, policy, now=now, label="remote mode")
            if remote.value != policy.remote_mode_expected_value:
                raise CommandPolicyViolation(
                    "REMOTE_MODE_DENIED", "device is not in the required remote-control mode"
                )

        if last_verified_at is not None and policy.cooldown_seconds > 0:
            next_allowed = last_verified_at + timedelta(seconds=policy.cooldown_seconds)
            if now < next_allowed:
                raise CommandPolicyViolation(
                    "COMMAND_COOLDOWN",
                    f"another verified command is cooling down until {next_allowed.isoformat()}",
                )

    def validate_approval(
        self,
        command: ControlCommand,
        policy: WritePolicy,
        approval: CommandApproval,
        *,
        now: datetime,
    ) -> None:
        """Require the configured human role and a valid approval timestamp."""
        if approval.command_id != command.command_id:
            raise CommandPolicyViolation(
                "APPROVAL_ID_MISMATCH", "approval belongs to a different command"
            )
        if approval.approved_at > now + timedelta(seconds=5):
            raise CommandPolicyViolation(
                "APPROVAL_TIME_INVALID", "approval timestamp is in the future"
            )
        required = policy.approval_policy
        if required is ApprovalPolicy.NONE:
            return
        role_level = {
            CommandRole.VIEWER: 0,
            CommandRole.SERVICE: 0,
            CommandRole.ENGINEER: 1,
            CommandRole.ADMIN: 2,
        }
        required_level = 1 if required is ApprovalPolicy.ENGINEER else 2
        if role_level[approval.approved_role] < required_level:
            raise CommandPolicyViolation(
                "APPROVAL_ROLE_INSUFFICIENT",
                f"{required.value} approval is required",
            )

    def _validate_value(self, value: Any, point: Point, policy: WritePolicy) -> None:
        if not self._matches_type(value, point.value_type):
            raise CommandPolicyViolation(
                "WRITE_TYPE_MISMATCH",
                f"value does not match {point.value_type.value}",
            )
        if policy.allowed_values and value not in policy.allowed_values:
            raise CommandPolicyViolation(
                "VALUE_NOT_ALLOWED", "value is not in the configured allowed_values"
            )
        if self._is_number(value):
            numeric = float(value)
            if not math.isfinite(numeric):
                raise CommandPolicyViolation("VALUE_NOT_FINITE", "numeric value must be finite")
            if policy.minimum is not None and numeric < policy.minimum:
                raise CommandPolicyViolation(
                    "VALUE_BELOW_MINIMUM", f"value is below {policy.minimum:g}"
                )
            if policy.maximum is not None and numeric > policy.maximum:
                raise CommandPolicyViolation(
                    "VALUE_ABOVE_MAXIMUM", f"value is above {policy.maximum:g}"
                )
            if policy.step is not None:
                origin = policy.minimum or 0.0
                quotient = (numeric - origin) / policy.step
                if not math.isclose(quotient, round(quotient), abs_tol=1e-7):
                    raise CommandPolicyViolation(
                        "VALUE_STEP_MISMATCH",
                        f"value must align to step {policy.step:g}",
                    )

    @staticmethod
    def _validate_observation(
        observation: PointObservation,
        policy: WritePolicy,
        *,
        now: datetime,
        label: str,
    ) -> None:
        if observation.quality is not QualityCode.GOOD:
            raise CommandPolicyViolation("INTERLOCK_QUALITY_BAD", f"{label} quality is not GOOD")
        age_ms = (now - observation.observed_at).total_seconds() * 1000
        if age_ms < -5000:
            raise CommandPolicyViolation(
                "INTERLOCK_TIME_INVALID", f"{label} timestamp is in the future"
            )
        if age_ms > policy.require_fresh_data_ms:
            raise CommandPolicyViolation(
                "INTERLOCK_DATA_STALE",
                f"{label} is {age_ms:.0f} ms old; limit is {policy.require_fresh_data_ms} ms",
            )

    @staticmethod
    def _matches_type(value: Any, value_type: ValueType) -> bool:
        if value_type is ValueType.BOOLEAN:
            return isinstance(value, bool)
        if value_type in {
            ValueType.INT8,
            ValueType.UINT8,
            ValueType.INT16,
            ValueType.UINT16,
            ValueType.INT32,
            ValueType.UINT32,
            ValueType.INT64,
            ValueType.UINT64,
        }:
            return isinstance(value, int) and not isinstance(value, bool)
        if value_type in {ValueType.FLOAT32, ValueType.FLOAT64}:
            return isinstance(value, int | float) and not isinstance(value, bool)
        if value_type is ValueType.STRING:
            return isinstance(value, str)
        if value_type is ValueType.BYTES:
            return isinstance(value, bytes)
        if value_type is ValueType.DATETIME:
            return isinstance(value, datetime)
        return False

    @staticmethod
    def _is_number(value: Any) -> bool:
        return isinstance(value, int | float) and not isinstance(value, bool)

    @classmethod
    def _values_match(cls, expected: Any, actual: Any, tolerance: float) -> bool:
        if cls._is_number(expected) and cls._is_number(actual):
            return abs(float(expected) - float(actual)) <= tolerance
        return bool(expected == actual)


class CommandService:
    """Coordinate durable request validation, approval and Worker execution."""

    def __init__(
        self,
        *,
        store: CommandStore,
        supervisor: Supervisor,
        devices: list[Device],
        points: list[Point],
        tenant_id: str,
        site_id: str,
        edge_node_id: str,
        config_version: int,
        enabled: bool,
        allow_live_writes: bool,
        default_timeout_ms: int,
    ) -> None:
        self.store = store
        self.supervisor = supervisor
        self.devices = {device.device_id: device for device in devices}
        self.points = {point.point_id: point for point in points}
        self.tenant_id = tenant_id
        self.site_id = site_id
        self.edge_node_id = edge_node_id
        self.config_version = config_version
        self.enabled = enabled
        self.allow_live_writes = allow_live_writes
        self.default_timeout_ms = default_timeout_ms
        self.validator = CommandPolicyValidator()

    def submit(
        self,
        command: ControlCommand,
        observations: dict[str, PointObservation],
        *,
        now: datetime | None = None,
    ) -> CommandRecord:
        """Persist first, then deterministically validate or reject the request."""
        record = self.store.submit(command)
        if record.status is not CommandStatus.REQUESTED:
            return record
        current_time = now or utc_now()
        try:
            self._validate_identity(command)
            if not self.enabled:
                raise CommandPolicyViolation(
                    "COMMAND_PLANE_DISABLED", "Edge command plane is disabled"
                )
            point = self.points.get(command.point_id)
            if point is None:
                raise CommandPolicyViolation(
                    "UNKNOWN_POINT", "command point is not configured on this Edge"
                )
            self.validator.validate_request(
                command,
                point,
                observations,
                now=current_time,
                last_verified_at=self.store.latest_verified_at(point.point_id),
            )
        except CommandPolicyViolation as error:
            return self.store.transition(
                command.command_id,
                CommandStatus.REJECTED,
                actor="edge-command-policy",
                reason=error.message,
                result_code=error.code,
                result_message=error.message,
                occurred_at=current_time,
            )
        record = self.store.transition(
            command.command_id,
            CommandStatus.VALIDATED,
            actor="edge-command-policy",
            reason="deterministic command policy passed",
            occurred_at=current_time,
        )
        policy = point.write_policy
        if policy is not None and policy.approval_policy is ApprovalPolicy.NONE:
            return self.store.transition(
                command.command_id,
                CommandStatus.APPROVED,
                actor="edge-command-policy",
                reason="point policy does not require human approval",
                occurred_at=current_time,
            )
        return record

    def approve(
        self,
        approval: CommandApproval,
        *,
        now: datetime | None = None,
    ) -> CommandRecord:
        """Attach a role-checked approval to a validated command."""
        current_time = now or utc_now()
        record = self.store.get(approval.command_id)
        if record.status is not CommandStatus.VALIDATED:
            raise CommandPolicyViolation(
                "COMMAND_NOT_VALIDATED", "only VALIDATED commands can be approved"
            )
        point = self.points[record.command.point_id]
        policy = point.write_policy
        if policy is None:
            raise CommandPolicyViolation("WRITE_ACCESS_DENIED", "point is not writable")
        if record.command.expires_at <= current_time:
            return self.store.transition(
                record.command.command_id,
                CommandStatus.EXPIRED,
                actor="edge-command-policy",
                reason="command expired before approval",
                occurred_at=current_time,
            )
        self.validator.validate_approval(
            record.command,
            policy,
            approval,
            now=current_time,
        )
        return self.store.transition(
            record.command.command_id,
            CommandStatus.APPROVED,
            actor=approval.approved_by,
            reason=approval.comment or "command approved",
            approval=approval,
            occurred_at=current_time,
        )

    def cancel(
        self,
        command_id: str,
        *,
        actor: str,
        reason: str,
        now: datetime | None = None,
    ) -> CommandRecord:
        """Cancel a command only before it is claimed for physical execution."""
        return self.store.transition(
            command_id,
            CommandStatus.CANCELLED,
            actor=actor,
            reason=reason,
            occurred_at=now or utc_now(),
        )

    async def execute_next(self, *, now: datetime | None = None) -> CommandRecord | None:
        """Execute one durable command without automatic physical-write retries."""
        record = self.store.claim_next(now=now)
        if record is None:
            return None
        command = record.command
        point = self.points[command.point_id]
        device = self.devices[command.device_id]
        if device.driver_type != "mock" and not self.allow_live_writes:
            return self.store.transition(
                command.command_id,
                CommandStatus.FAILED,
                actor="edge-command-executor",
                reason="live device writes are disabled by Edge configuration",
                result_code="LIVE_WRITE_DISABLED",
                result_message="live device writes are disabled by Edge configuration",
            )
        policy = point.write_policy
        if policy is None:
            raise RuntimeError("validated command lost its write policy")
        driver_request = DriverWriteRequest(
            command_id=command.command_id,
            point_id=command.point_id,
            requested_value=command.requested_value,
            expected_current_value=command.expected_current_value,
            command_kind=policy.command_kind,
            pulse_duration_ms=policy.pulse_duration_ms,
            readback_required=policy.readback_required,
            readback_tolerance=policy.readback_tolerance,
        )
        try:
            batch = await self.supervisor.write_device(
                command.device_id,
                [driver_request],
                self.default_timeout_ms,
            )
        except WorkerError as error:
            return self.store.transition(
                command.command_id,
                CommandStatus.EXECUTION_UNKNOWN,
                actor="edge-command-executor",
                reason="Worker failed after command dispatch",
                result_code=type(error).__name__,
                result_message="physical device state requires inspection",
            )
        if len(batch.results) != 1:
            return self.store.transition(
                command.command_id,
                CommandStatus.EXECUTION_UNKNOWN,
                actor="edge-command-executor",
                reason="driver returned an invalid result count",
                result_code="INVALID_DRIVER_RESULT",
                result_message="physical device state requires inspection",
            )
        result = batch.results[0]
        if result.code in {"EXECUTION_UNKNOWN", "WRITE_TIMEOUT"}:
            return self.store.transition(
                command.command_id,
                CommandStatus.EXECUTION_UNKNOWN,
                actor="edge-command-executor",
                reason=result.message,
                result_code=result.code,
                result_message=result.message,
                before_value=result.before_value,
                written_value=result.written_value,
                readback_value=result.readback_value,
            )
        if not result.success:
            status = (
                CommandStatus.VERIFY_FAILED
                if result.code == "READBACK_MISMATCH"
                else CommandStatus.FAILED
            )
            return self.store.transition(
                command.command_id,
                status,
                actor="edge-command-executor",
                reason=result.message,
                result_code=result.code,
                result_message=result.message,
                before_value=result.before_value,
                written_value=result.written_value,
                readback_value=result.readback_value,
            )
        written = self.store.transition(
            command.command_id,
            CommandStatus.WRITTEN,
            actor="edge-command-executor",
            reason="driver reported physical write completion",
            result_code=result.code,
            result_message=result.message,
            before_value=result.before_value,
            written_value=result.written_value,
            readback_value=result.readback_value,
        )
        if not result.verified:
            return self.store.transition(
                command.command_id,
                CommandStatus.VERIFY_FAILED,
                actor="edge-command-executor",
                reason="write completed without required readback verification",
                result_code="READBACK_NOT_VERIFIED",
                result_message="write completed without required readback verification",
            )
        return self.store.transition(
            written.command.command_id,
            CommandStatus.VERIFIED,
            actor="edge-command-executor",
            reason="device readback matched the requested value",
        )

    def _validate_identity(self, command: ControlCommand) -> None:
        if (
            command.tenant_id != self.tenant_id
            or command.site_id != self.site_id
            or command.edge_node_id != self.edge_node_id
            or command.config_version != self.config_version
        ):
            raise CommandPolicyViolation(
                "EDGE_IDENTITY_MISMATCH",
                "command identity or config_version does not match this Edge",
            )
        device = self.devices.get(command.device_id)
        if device is None:
            raise CommandPolicyViolation(
                "UNKNOWN_DEVICE", "command device is not configured on this Edge"
            )
