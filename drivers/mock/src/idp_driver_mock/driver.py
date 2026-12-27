"""Mock driver used for unit, integration, fault and endurance testing."""

from __future__ import annotations

import asyncio
import math
import random
import time
from datetime import UTC, datetime
from typing import Any

from idp_domain import AccessMode, CommandKind, Device, Point, QualityCode, ValueType
from idp_driver_base import (
    DeviceDriver,
    DriverHealth,
    DriverIssue,
    DriverManifest,
    DriverWriteRequest,
    FatalDriverError,
    IssueScope,
    RawDriverSample,
    ReadBatchResult,
    ValidationResult,
    WriteBatchResult,
    WriteItemResult,
)

SUPPORTED_MODES = {
    "constant",
    "counter",
    "random",
    "sine",
    "boolean_toggle",
    "timeout",
    "communication_error",
    "bad_address",
    "partial_failure",
    "stale",
    "crash",
}
SUPPORTED_WRITE_MODES = {"success", "reject", "timeout", "verify_mismatch"}


class MockDriver(DeviceDriver):
    """Generate deterministic values and explicit failure modes."""

    def __init__(self, device: Device, points: list[Point]) -> None:
        super().__init__(device, points)
        self._connected = False
        self._last_error_code: str | None = None
        self._read_counts: dict[str, int] = {point.point_id: 0 for point in points}
        self._points_by_id = {point.point_id: point for point in points}
        self._values: dict[str, Any] = {
            point.point_id: point.driver_options.get("value", self._default_value(point.value_type))
            for point in points
        }
        self._randoms = {
            point.point_id: random.Random(int(point.driver_options.get("seed", 0)))
            for point in points
        }

    @classmethod
    def manifest(cls) -> DriverManifest:
        """Return Mock capabilities."""
        return DriverManifest(
            driver_id="mock",
            driver_version="0.2.0",
            capabilities={
                "batch_read",
                "controlled_write",
                "fault_injection",
                "readback_verification",
                "source_timestamp",
            },
            supported_value_types=set(ValueType),
            supports_batch_read=True,
            supports_subscription=False,
            supports_source_timestamp=True,
            supports_write=True,
            max_batch_points=5000,
            minimum_poll_interval_ms=100,
        )

    @classmethod
    def validate_config(cls, device: Device, points: list[Point]) -> ValidationResult:
        """Validate Mock addresses and point modes."""
        issues: list[DriverIssue] = []
        if device.driver_type != "mock":
            issues.append(
                DriverIssue(
                    code="BAD_CONFIGURATION",
                    message="MockDriver requires driver_type=mock",
                    scope=IssueScope.DEVICE,
                    device_id=device.device_id,
                    retryable=False,
                )
            )
        for point in points:
            mode = str(point.driver_options.get("mode", "constant"))
            if not point.address.startswith("mock://"):
                issues.append(
                    DriverIssue(
                        code="BAD_ADDRESS",
                        message="Mock point address must start with mock://",
                        scope=IssueScope.POINT,
                        device_id=device.device_id,
                        point_id=point.point_id,
                        retryable=False,
                    )
                )
            if mode not in SUPPORTED_MODES:
                issues.append(
                    DriverIssue(
                        code="BAD_CONFIGURATION",
                        message=f"Unsupported Mock mode: {mode}",
                        scope=IssueScope.POINT,
                        device_id=device.device_id,
                        point_id=point.point_id,
                        retryable=False,
                    )
                )
            write_mode = str(point.driver_options.get("write_mode", "success"))
            if write_mode not in SUPPORTED_WRITE_MODES:
                issues.append(
                    DriverIssue(
                        code="BAD_CONFIGURATION",
                        message=f"Unsupported Mock write mode: {write_mode}",
                        scope=IssueScope.POINT,
                        device_id=device.device_id,
                        point_id=point.point_id,
                        retryable=False,
                    )
                )
        return ValidationResult(valid=not issues, issues=issues)

    async def connect(self) -> None:
        """Mark the in-process Mock connection as active."""
        validation = self.validate_config(self.device, self.points)
        if not validation.valid:
            self._last_error_code = validation.issues[0].code
            raise ValueError(validation.issues[0].message)
        self._connected = True
        self._last_error_code = None

    async def read_batch(self, points: list[Point]) -> ReadBatchResult:
        """Read every requested point while isolating point-level failures."""
        started = time.monotonic()
        if not self._connected:
            not_connected_issues = [
                self._issue(
                    point,
                    code="BAD_NOT_CONNECTED",
                    message="Mock device is not connected",
                    retryable=True,
                )
                for point in points
            ]
            return ReadBatchResult(
                samples=[],
                issues=not_connected_issues,
                duration_ms=0,
            )

        samples: list[RawDriverSample] = []
        issues: list[DriverIssue] = []
        for point in points:
            options = point.driver_options
            mode = str(options.get("mode", "constant"))
            delay_ms = int(options.get("delay_ms", 0))
            if delay_ms:
                await asyncio.sleep(delay_ms / 1000)

            if mode == "crash":
                raise FatalDriverError(f"fault injection requested by point {point.point_id}")
            if mode == "stale":
                continue
            if mode == "timeout":
                issues.append(
                    self._issue(
                        point,
                        code="BAD_TIMEOUT",
                        message="Mock timeout fault",
                        retryable=True,
                    )
                )
                continue
            if mode == "communication_error":
                issues.append(
                    self._issue(
                        point,
                        code="BAD_COMMUNICATION",
                        message="Mock communication fault",
                        retryable=True,
                    )
                )
                continue
            if mode == "bad_address":
                issues.append(
                    self._issue(
                        point,
                        code="BAD_ADDRESS",
                        message="Mock bad address fault",
                        retryable=False,
                    )
                )
                continue
            if mode == "partial_failure":
                issues.append(
                    self._issue(
                        point,
                        code="BAD_DATA_TYPE",
                        message="Mock point-level partial failure",
                        retryable=False,
                    )
                )
                continue

            self._read_counts[point.point_id] += 1
            samples.append(
                RawDriverSample(
                    point_id=point.point_id,
                    raw_value=self._generate_value(point, mode),
                    quality=QualityCode.GOOD,
                    source_time=datetime.now(UTC),
                    attributes={"mock_mode": mode},
                )
            )

        duration_ms = (time.monotonic() - started) * 1000
        self._last_error_code = issues[0].code if issues else None
        return ReadBatchResult(samples=samples, issues=issues, duration_ms=duration_ms)

    async def write_batch(self, requests: list[DriverWriteRequest]) -> WriteBatchResult:
        """Apply deterministic writes and expose protocol/readback failure modes."""
        started = time.monotonic()
        results: list[WriteItemResult] = []
        issues: list[DriverIssue] = []
        for request in requests:
            point = self._points_by_id.get(request.point_id)
            if point is None:
                results.append(
                    self._write_result(
                        request,
                        success=False,
                        verified=False,
                        code="UNKNOWN_POINT",
                        message="point is not configured on this device",
                    )
                )
                continue
            if not self._connected:
                results.append(
                    self._write_result(
                        request,
                        success=False,
                        verified=False,
                        code="BAD_NOT_CONNECTED",
                        message="Mock device is not connected",
                    )
                )
                continue
            if point.access is AccessMode.READ_ONLY:
                results.append(
                    self._write_result(
                        request,
                        success=False,
                        verified=False,
                        code="WRITE_ACCESS_DENIED",
                        message="point is READ_ONLY",
                    )
                )
                continue

            before_value = self._values[point.point_id]
            if request.expected_current_value is not None and not self._values_match(
                request.expected_current_value,
                before_value,
                request.readback_tolerance,
            ):
                results.append(
                    self._write_result(
                        request,
                        success=False,
                        verified=False,
                        code="EXPECTED_VALUE_MISMATCH",
                        message="device value changed before physical write",
                        before_value=before_value,
                    )
                )
                continue
            write_mode = str(point.driver_options.get("write_mode", "success"))
            delay_ms = int(point.driver_options.get("write_delay_ms", 0))
            if delay_ms:
                await asyncio.sleep(delay_ms / 1000)
            if write_mode == "timeout":
                results.append(
                    self._write_result(
                        request,
                        success=False,
                        verified=False,
                        code="WRITE_TIMEOUT",
                        message="Mock write timeout",
                        before_value=before_value,
                    )
                )
                continue
            if write_mode == "reject":
                results.append(
                    self._write_result(
                        request,
                        success=False,
                        verified=False,
                        code="DEVICE_REJECTED",
                        message="Mock device rejected the write",
                        before_value=before_value,
                    )
                )
                continue

            self._values[point.point_id] = request.requested_value
            readback_value = request.requested_value
            if write_mode == "verify_mismatch":
                readback_value = self._mismatch_value(point, request.requested_value)
                self._values[point.point_id] = readback_value
            verified = not request.readback_required or self._values_match(
                request.requested_value,
                readback_value,
                request.readback_tolerance,
            )
            if request.command_kind is CommandKind.PULSE:
                await asyncio.sleep((request.pulse_duration_ms or 50) / 1000)
                self._values[point.point_id] = self._default_value(point.value_type)
            results.append(
                self._write_result(
                    request,
                    success=verified,
                    verified=verified,
                    code="WRITE_VERIFIED" if verified else "READBACK_MISMATCH",
                    message=(
                        "Mock write and readback succeeded"
                        if verified
                        else "Mock readback did not match the requested value"
                    ),
                    before_value=before_value,
                    written_value=request.requested_value,
                    readback_value=readback_value,
                )
            )
        duration_ms = (time.monotonic() - started) * 1000
        self._last_error_code = next((item.code for item in results if not item.success), None)
        return WriteBatchResult(results=results, issues=issues, duration_ms=duration_ms)

    def health(self) -> DriverHealth:
        """Report the Mock connection state."""
        return DriverHealth(
            connected=self._connected,
            status="CONNECTED" if self._connected else "DISCONNECTED",
            last_error_code=self._last_error_code,
        )

    async def disconnect(self) -> None:
        """Mark the Mock connection as closed."""
        self._connected = False

    def _issue(
        self,
        point: Point,
        *,
        code: str,
        message: str,
        retryable: bool,
    ) -> DriverIssue:
        return DriverIssue(
            code=code,
            message=message,
            scope=IssueScope.POINT,
            device_id=self.device.device_id,
            point_id=point.point_id,
            retryable=retryable,
        )

    def _generate_value(self, point: Point, mode: str) -> Any:
        options = point.driver_options
        count = self._read_counts[point.point_id]
        if mode == "constant":
            return self._values[point.point_id]
        if mode == "counter":
            return self._numeric_or_string(
                point.value_type,
                float(options.get("value", 0)) + count * float(options.get("step", 1)),
            )
        if mode == "random":
            value = self._randoms[point.point_id].uniform(
                float(options.get("minimum", 0)),
                float(options.get("maximum", 100)),
            )
            return self._numeric_or_string(point.value_type, value)
        if mode == "sine":
            period = max(1, int(options.get("period_reads", 20)))
            value = float(options.get("center", 0)) + float(options.get("amplitude", 1)) * math.sin(
                2 * math.pi * count / period
            )
            return self._numeric_or_string(point.value_type, value)
        if mode == "boolean_toggle":
            return bool(count % 2)
        raise ValueError(f"unsupported value mode: {mode}")

    def _write_result(
        self,
        request: DriverWriteRequest,
        *,
        success: bool,
        verified: bool,
        code: str,
        message: str,
        before_value: Any | None = None,
        written_value: Any | None = None,
        readback_value: Any | None = None,
    ) -> WriteItemResult:
        return WriteItemResult(
            command_id=request.command_id,
            point_id=request.point_id,
            success=success,
            verified=verified,
            code=code,
            message=message,
            before_value=before_value,
            written_value=written_value,
            readback_value=readback_value,
            attributes={
                "mock_write_mode": self._points_by_id[request.point_id].driver_options.get(
                    "write_mode", "success"
                )
            }
            if request.point_id in self._points_by_id
            else {},
        )

    @staticmethod
    def _values_match(expected: Any, actual: Any, tolerance: float) -> bool:
        if isinstance(expected, bool) or isinstance(actual, bool):
            return expected is actual
        if isinstance(expected, int | float) and isinstance(actual, int | float):
            return abs(float(expected) - float(actual)) <= tolerance
        return bool(expected == actual)

    @staticmethod
    def _mismatch_value(point: Point, requested: Any) -> Any:
        if point.value_type is ValueType.BOOLEAN:
            return not bool(requested)
        if point.value_type in {
            ValueType.INT8,
            ValueType.UINT8,
            ValueType.INT16,
            ValueType.UINT16,
            ValueType.INT32,
            ValueType.UINT32,
            ValueType.INT64,
            ValueType.UINT64,
        }:
            return int(requested) + 1
        if point.value_type in {ValueType.FLOAT32, ValueType.FLOAT64}:
            return float(requested) + float(point.driver_options.get("readback_offset", 1.0))
        return f"{requested}-mismatch"

    @staticmethod
    def _numeric_or_string(value_type: ValueType, value: float) -> Any:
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
            return int(value)
        if value_type is ValueType.STRING:
            return str(value)
        return float(value)

    @staticmethod
    def _default_value(value_type: ValueType) -> Any:
        if value_type is ValueType.BOOLEAN:
            return False
        if value_type is ValueType.STRING:
            return ""
        if value_type is ValueType.BYTES:
            return b""
        if value_type is ValueType.DATETIME:
            return datetime.now(UTC)
        return 0
