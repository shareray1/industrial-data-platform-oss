"""MQTT telemetry v1 envelope and topic rules."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from idp_domain import TelemetrySample, UtcDatetime, utc_now
from pydantic import BaseModel, ConfigDict, Field, model_validator

TELEMETRY_SCHEMA = "idp.telemetry.v1"


def _validate_topic_segment(value: str, name: str) -> str:
    if not value or any(character in value for character in ("/", "+", "#", "\x00")):
        raise ValueError(f"{name} is not a safe MQTT topic segment")
    return value


def telemetry_topic(
    tenant_id: str,
    site_id: str,
    edge_node_id: str,
    device_id: str,
) -> str:
    """Build the canonical telemetry topic for one Edge device."""
    segments = {
        "tenant_id": tenant_id,
        "site_id": site_id,
        "edge_node_id": edge_node_id,
        "device_id": device_id,
    }
    validated = {name: _validate_topic_segment(value, name) for name, value in segments.items()}
    return (
        f"idp/v1/{validated['tenant_id']}/{validated['site_id']}/telemetry/"
        f"{validated['edge_node_id']}/{validated['device_id']}"
    )


class TelemetryEnvelope(BaseModel):
    """Validated MQTT payload containing one device's telemetry samples."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_name: Literal["idp.telemetry.v1"] = Field(
        default="idp.telemetry.v1",
        alias="schema",
    )
    message_id: UUID = Field(default_factory=uuid4)
    tenant_id: str
    site_id: str
    edge_node_id: str
    config_version: int = Field(ge=1)
    created_at: UtcDatetime
    sequence_first: int = Field(ge=1)
    sequence_last: int = Field(ge=1)
    samples: list[TelemetrySample] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_batch(self) -> TelemetryEnvelope:
        """Enforce identity and sequence invariants across the batch."""
        sequences = [sample.sequence for sample in self.samples]
        if sequences != sorted(sequences) or len(sequences) != len(set(sequences)):
            raise ValueError("sample sequences must be strictly increasing")
        if self.sequence_first != sequences[0] or self.sequence_last != sequences[-1]:
            raise ValueError("sequence range does not match samples")
        for sample in self.samples:
            if (
                sample.tenant_id != self.tenant_id
                or sample.site_id != self.site_id
                or sample.edge_node_id != self.edge_node_id
                or sample.config_version != self.config_version
            ):
                raise ValueError("sample identity does not match envelope")
        device_ids = {sample.device_id for sample in self.samples}
        if len(device_ids) != 1:
            raise ValueError("a telemetry envelope must contain exactly one device")
        return self


def build_telemetry_envelope(
    samples: list[TelemetrySample],
    *,
    message_id: UUID | None = None,
    created_at: datetime | None = None,
) -> TelemetryEnvelope:
    """Build and validate a telemetry envelope from sequenced samples."""
    if not samples:
        raise ValueError("cannot build an empty telemetry envelope")
    first = samples[0]
    return TelemetryEnvelope(
        message_id=message_id or uuid4(),
        tenant_id=first.tenant_id,
        site_id=first.site_id,
        edge_node_id=first.edge_node_id,
        config_version=first.config_version,
        created_at=created_at or utc_now(),
        sequence_first=first.sequence,
        sequence_last=samples[-1].sequence,
        samples=samples,
    )


def serialize_envelope(envelope: TelemetryEnvelope) -> bytes:
    """Serialize an envelope as compact UTF-8 JSON."""
    payload = envelope.model_dump(mode="json", by_alias=True)
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
