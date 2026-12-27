"""Engineering-value normalization, quality and publication policy."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from idp_domain import (
    Device,
    PendingTelemetrySample,
    Point,
    PublishMode,
    QualityCode,
    SampleReason,
    ValueType,
    utc_now,
)
from idp_driver_base import DriverIssue, RawDriverSample


@dataclass(slots=True)
class PointRuntimeState:
    """Last observed and published state for a point."""

    point_id: str
    last_value: Any = None
    last_quality: QualityCode | None = None
    last_source_time: datetime | None = None
    last_edge_time: datetime | None = None
    last_success_monotonic: float | None = None
    last_published_at: datetime | None = None
    last_sequence: int | None = None


@dataclass(slots=True)
class NormalizationDecision:
    """Normalized state plus an optional sample selected for publication."""

    state: PointRuntimeState
    sample: PendingTelemetrySample | None


ISSUE_QUALITY = {
    "BAD_COMMUNICATION": QualityCode.BAD_COMMUNICATION,
    "BAD_TIMEOUT": QualityCode.BAD_TIMEOUT,
    "BAD_CONFIGURATION": QualityCode.BAD_CONFIGURATION,
    "BAD_ADDRESS": QualityCode.BAD_ADDRESS,
    "BAD_DATA_TYPE": QualityCode.BAD_DATA_TYPE,
    "BAD_DEVICE": QualityCode.BAD_DEVICE,
    "BAD_DRIVER": QualityCode.BAD_DRIVER,
    "BAD_NOT_CONNECTED": QualityCode.BAD_NOT_CONNECTED,
    "BAD_DISABLED": QualityCode.BAD_DISABLED,
    "BAD_RESOURCE": QualityCode.BAD_RESOURCE,
}


class Normalizer:
    """Apply type, scale, quality, deadband and heartbeat semantics."""

    def __init__(
        self,
        *,
        tenant_id: str,
        site_id: str,
        edge_node_id: str,
        config_version: int,
        states: dict[str, PointRuntimeState] | None = None,
    ) -> None:
        self.tenant_id = tenant_id
        self.site_id = site_id
        self.edge_node_id = edge_node_id
        self.config_version = config_version
        self.states = states or {}

    def normalize(
        self,
        *,
        device: Device,
        point: Point,
        raw: RawDriverSample,
        monotonic_now: float,
        edge_time: datetime | None = None,
    ) -> NormalizationDecision:
        """Normalize one successful or quality-bearing driver sample."""
        observed_at = edge_time or utc_now()
        state = self.states.setdefault(point.point_id, PointRuntimeState(point.point_id))
        quality = raw.quality
        try:
            value = self._engineering_value(point, raw.raw_value)
        except (TypeError, ValueError, OverflowError):
            value = state.last_value
            quality = QualityCode.BAD_DATA_TYPE

        reason = self._publication_reason(
            point=point,
            state=state,
            value=value,
            quality=quality,
            observed_at=observed_at,
        )
        state.last_value = value
        state.last_quality = quality
        state.last_edge_time = observed_at
        if quality is QualityCode.GOOD:
            state.last_source_time = raw.source_time
            state.last_success_monotonic = monotonic_now

        sample = None
        if reason is not None:
            sample = self._pending_sample(
                device=device,
                point=point,
                state=state,
                reason=reason,
                edge_time=observed_at,
                raw_value=raw.raw_value,
                attributes=raw.attributes,
            )
        return NormalizationDecision(state=state, sample=sample)

    def normalize_issue(
        self,
        *,
        device: Device,
        point: Point,
        issue: DriverIssue,
        monotonic_now: float,
        edge_time: datetime | None = None,
    ) -> NormalizationDecision:
        """Convert a point-scoped driver issue into a quality transition."""
        observed_at = edge_time or utc_now()
        state = self.states.setdefault(point.point_id, PointRuntimeState(point.point_id))
        quality = ISSUE_QUALITY.get(issue.code, QualityCode.BAD_DRIVER)
        reason = self._publication_reason(
            point=point,
            state=state,
            value=state.last_value,
            quality=quality,
            observed_at=observed_at,
        )
        state.last_quality = quality
        state.last_edge_time = observed_at
        sample = None
        if reason is not None:
            sample = self._pending_sample(
                device=device,
                point=point,
                state=state,
                reason=reason,
                edge_time=observed_at,
                raw_value=None,
                attributes={
                    "driver_issue_code": issue.code,
                    "retryable": issue.retryable,
                },
            )
        del monotonic_now
        return NormalizationDecision(state=state, sample=sample)

    def stale_transition(
        self,
        *,
        device: Device,
        point: Point,
        monotonic_now: float,
        edge_time: datetime | None = None,
    ) -> NormalizationDecision | None:
        """Emit one STALE quality transition after the freshness deadline."""
        state = self.states.get(point.point_id)
        if (
            state is None
            or state.last_success_monotonic is None
            or state.last_quality is QualityCode.STALE
            or monotonic_now - state.last_success_monotonic <= point.stale_after_ms / 1000
        ):
            return None
        observed_at = edge_time or utc_now()
        state.last_quality = QualityCode.STALE
        state.last_edge_time = observed_at
        sample = self._pending_sample(
            device=device,
            point=point,
            state=state,
            reason=SampleReason.QUALITY_CHANGE,
            edge_time=observed_at,
            raw_value=None,
            attributes={"stale_after_ms": point.stale_after_ms},
        )
        return NormalizationDecision(state=state, sample=sample)

    def mark_published(self, point_id: str, *, published_at: datetime, sequence: int) -> None:
        """Record successful Outbox submission for policy continuity."""
        state = self.states[point_id]
        state.last_published_at = published_at
        state.last_sequence = sequence

    def _publication_reason(
        self,
        *,
        point: Point,
        state: PointRuntimeState,
        value: Any,
        quality: QualityCode,
        observed_at: datetime,
    ) -> SampleReason | None:
        if state.last_quality is None:
            return SampleReason.INITIAL
        if state.last_quality is not quality:
            if quality is QualityCode.GOOD and state.last_quality is not QualityCode.GOOD:
                return SampleReason.RECOVERY
            return SampleReason.QUALITY_CHANGE
        if point.publish_mode is PublishMode.ALL:
            return SampleReason.POLL
        if self._changed(point, state.last_value, value):
            return SampleReason.VALUE_CHANGE
        if (
            point.publish_mode is PublishMode.CHANGE_OR_HEARTBEAT
            and point.heartbeat_interval_ms is not None
            and (
                state.last_published_at is None
                or (observed_at - state.last_published_at).total_seconds() * 1000
                >= point.heartbeat_interval_ms
            )
        ):
            return SampleReason.HEARTBEAT
        return None

    @staticmethod
    def _changed(point: Point, previous: Any, current: Any) -> bool:
        if previous is None and current is not None:
            return True
        numeric_types = {
            ValueType.INT8,
            ValueType.UINT8,
            ValueType.INT16,
            ValueType.UINT16,
            ValueType.INT32,
            ValueType.UINT32,
            ValueType.INT64,
            ValueType.UINT64,
            ValueType.FLOAT32,
            ValueType.FLOAT64,
        }
        if point.value_type in numeric_types and previous is not None and current is not None:
            deadband = point.deadband or 0
            return math.fabs(float(current) - float(previous)) > deadband
        return bool(current != previous)

    @staticmethod
    def _engineering_value(point: Point, raw_value: Any) -> Any:
        if point.value_type is ValueType.BOOLEAN:
            if isinstance(raw_value, bool):
                return raw_value
            if raw_value in (0, 1):
                return bool(raw_value)
            raise ValueError("invalid BOOLEAN")
        if point.value_type is ValueType.STRING:
            if not isinstance(raw_value, str):
                raise TypeError("invalid STRING")
            return raw_value
        if point.value_type is ValueType.BYTES:
            if not isinstance(raw_value, bytes):
                raise TypeError("invalid BYTES")
            return raw_value
        if point.value_type is ValueType.DATETIME:
            if not isinstance(raw_value, datetime):
                raise TypeError("invalid DATETIME")
            return raw_value

        numeric = float(raw_value) * point.scale + point.offset
        integer_types = {
            ValueType.INT8,
            ValueType.UINT8,
            ValueType.INT16,
            ValueType.UINT16,
            ValueType.INT32,
            ValueType.UINT32,
            ValueType.INT64,
            ValueType.UINT64,
        }
        return int(numeric) if point.value_type in integer_types else numeric

    def _pending_sample(
        self,
        *,
        device: Device,
        point: Point,
        state: PointRuntimeState,
        reason: SampleReason,
        edge_time: datetime,
        raw_value: Any,
        attributes: dict[str, Any],
    ) -> PendingTelemetrySample:
        raw_text = None if raw_value is None else repr(raw_value)[:256]
        return PendingTelemetrySample(
            tenant_id=self.tenant_id,
            site_id=self.site_id,
            area_id=device.area_id,
            line_id=device.line_id,
            edge_node_id=self.edge_node_id,
            device_id=device.device_id,
            point_id=point.point_id,
            value=state.last_value,
            value_type=point.value_type,
            unit=point.unit,
            quality=state.last_quality or QualityCode.BAD_DRIVER,
            sample_reason=reason,
            source_time=state.last_source_time,
            edge_time=edge_time,
            config_version=self.config_version,
            raw_value=raw_text,
            attributes=dict(attributes),
        )
