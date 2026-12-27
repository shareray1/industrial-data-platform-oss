"""Telemetry topic and envelope invariant tests."""

from __future__ import annotations

import json

import pytest
from idp_domain import TelemetrySample
from idp_protocol import (
    build_telemetry_envelope,
    serialize_envelope,
    telemetry_topic,
)
from pydantic import ValidationError

from tests.conftest import make_pending


def sequenced(sequence: int, *, device_id: str = "TEST.DEVICE01") -> TelemetrySample:
    pending = make_pending(device_id=device_id)
    return TelemetrySample(**pending.model_dump(mode="python"), sequence=sequence)


def test_topic_and_compact_envelope() -> None:
    samples = [sequenced(10), sequenced(11)]
    envelope = build_telemetry_envelope(samples)
    payload = serialize_envelope(envelope)
    decoded = json.loads(payload)
    assert decoded["schema"] == "idp.telemetry.v1"
    assert decoded["sequence_first"] == 10
    assert decoded["sequence_last"] == 11
    assert decoded["samples"][0]["edge_time"].endswith("Z")
    assert telemetry_topic("tenant", "site", "edge", "device") == (
        "idp/v1/tenant/site/telemetry/edge/device"
    )


@pytest.mark.parametrize("segment", ["", "bad/value", "bad+", "bad#"])
def test_topic_rejects_unsafe_segments(segment: str) -> None:
    with pytest.raises(ValueError):
        telemetry_topic(segment, "site", "edge", "device")


def test_envelope_rejects_mixed_devices_and_non_increasing_sequences() -> None:
    with pytest.raises(ValidationError, match="exactly one device"):
        build_telemetry_envelope([sequenced(1), sequenced(2, device_id="TEST.DEVICE02")])
    with pytest.raises(ValidationError, match="strictly increasing"):
        build_telemetry_envelope([sequenced(2), sequenced(1)])
