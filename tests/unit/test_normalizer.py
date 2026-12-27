"""Normalizer, quality, stale and publication-policy tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from idp_domain import PublishMode, QualityCode, SampleReason, ValueType
from idp_driver_base import DriverIssue, IssueScope, RawDriverSample
from idp_edge_agent.normalizer import Normalizer

from tests.conftest import make_device, make_point


def build_normalizer() -> Normalizer:
    return Normalizer(
        tenant_id="test-company",
        site_id="test-site",
        edge_node_id="test-edge",
        config_version=1,
    )


def raw(value: object, *, quality: QualityCode = QualityCode.GOOD) -> RawDriverSample:
    return RawDriverSample(
        point_id="TEST.DEVICE01.POINT01",
        raw_value=value,
        quality=quality,
        source_time=datetime(2026, 7, 30, tzinfo=UTC),
    )


def test_all_mode_publishes_every_poll_and_applies_engineering_scale() -> None:
    normalizer = build_normalizer()
    device = make_device()
    point = make_point(
        publish_mode=PublishMode.ALL,
        scale=2,
        offset=1,
        heartbeat_interval_ms=None,
    )
    first = normalizer.normalize(
        device=device,
        point=point,
        raw=raw(3),
        monotonic_now=10,
    )
    second = normalizer.normalize(
        device=device,
        point=point,
        raw=raw(3),
        monotonic_now=11,
    )
    assert first.sample is not None
    assert first.sample.value == 7
    assert first.sample.sample_reason is SampleReason.INITIAL
    assert second.sample is not None
    assert second.sample.sample_reason is SampleReason.POLL


def test_change_deadband_and_heartbeat() -> None:
    normalizer = build_normalizer()
    device = make_device()
    point = make_point(deadband=1.0, heartbeat_interval_ms=1000)
    start = datetime(2026, 7, 30, tzinfo=UTC)

    first = normalizer.normalize(
        device=device,
        point=point,
        raw=raw(10),
        monotonic_now=10,
        edge_time=start,
    )
    assert first.sample is not None
    normalizer.mark_published(point.point_id, published_at=start, sequence=1)

    suppressed = normalizer.normalize(
        device=device,
        point=point,
        raw=raw(10.5),
        monotonic_now=10.5,
        edge_time=start + timedelta(milliseconds=500),
    )
    assert suppressed.sample is None

    changed = normalizer.normalize(
        device=device,
        point=point,
        raw=raw(12),
        monotonic_now=10.6,
        edge_time=start + timedelta(milliseconds=600),
    )
    assert changed.sample is not None
    assert changed.sample.sample_reason is SampleReason.VALUE_CHANGE

    normalizer.mark_published(
        point.point_id,
        published_at=start + timedelta(milliseconds=600),
        sequence=2,
    )
    heartbeat = normalizer.normalize(
        device=device,
        point=point,
        raw=raw(12),
        monotonic_now=12,
        edge_time=start + timedelta(seconds=2),
    )
    assert heartbeat.sample is not None
    assert heartbeat.sample.sample_reason is SampleReason.HEARTBEAT


def test_quality_change_is_never_suppressed_and_recovery_is_explicit() -> None:
    normalizer = build_normalizer()
    device = make_device()
    point = make_point(publish_mode=PublishMode.CHANGE, heartbeat_interval_ms=None)
    start = datetime(2026, 7, 30, tzinfo=UTC)
    initial = normalizer.normalize(
        device=device,
        point=point,
        raw=raw(5),
        monotonic_now=1,
        edge_time=start,
    )
    assert initial.sample is not None
    normalizer.mark_published(point.point_id, published_at=start, sequence=1)

    issue = DriverIssue(
        code="BAD_COMMUNICATION",
        message="offline",
        scope=IssueScope.POINT,
        device_id=device.device_id,
        point_id=point.point_id,
        retryable=True,
    )
    failed = normalizer.normalize_issue(
        device=device,
        point=point,
        issue=issue,
        monotonic_now=2,
        edge_time=start + timedelta(seconds=1),
    )
    assert failed.sample is not None
    assert failed.sample.quality is QualityCode.BAD_COMMUNICATION
    assert failed.sample.sample_reason is SampleReason.QUALITY_CHANGE

    repeated = normalizer.normalize_issue(
        device=device,
        point=point,
        issue=issue,
        monotonic_now=3,
        edge_time=start + timedelta(seconds=2),
    )
    assert repeated.sample is None

    recovered = normalizer.normalize(
        device=device,
        point=point,
        raw=raw(5),
        monotonic_now=4,
        edge_time=start + timedelta(seconds=3),
    )
    assert recovered.sample is not None
    assert recovered.sample.sample_reason is SampleReason.RECOVERY
    assert recovered.sample.source_time == initial.sample.source_time


def test_stale_emits_once_and_keeps_source_time() -> None:
    normalizer = build_normalizer()
    device = make_device()
    point = make_point(stale_after_ms=300)
    initial = normalizer.normalize(
        device=device,
        point=point,
        raw=raw(1),
        monotonic_now=10,
    )
    assert initial.sample is not None
    stale = normalizer.stale_transition(
        device=device,
        point=point,
        monotonic_now=10.4,
    )
    assert stale is not None
    assert stale.sample is not None
    assert stale.sample.quality is QualityCode.STALE
    assert stale.sample.source_time == initial.sample.source_time
    assert (
        normalizer.stale_transition(
            device=device,
            point=point,
            monotonic_now=11,
        )
        is None
    )


def test_type_conversion_failure_becomes_bad_data_type() -> None:
    normalizer = build_normalizer()
    device = make_device()
    boolean_point = make_point(value_type=ValueType.BOOLEAN)
    decision = normalizer.normalize(
        device=device,
        point=boolean_point,
        raw=raw("not-a-boolean"),
        monotonic_now=1,
    )
    assert decision.sample is not None
    assert decision.sample.quality is QualityCode.BAD_DATA_TYPE
