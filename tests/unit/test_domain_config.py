"""Domain and configuration contract tests."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from idp_config import EdgeRuntimeConfig, load_config, validate_secret_reference
from idp_config.schema import write_schema
from idp_domain import AccessMode, EdgeNode, EdgeNodeStatus, Point, PublishMode, ValueType
from pydantic import ValidationError

from tests.conftest import make_point


def test_example_config_builds_canonical_models(example_config: EdgeRuntimeConfig) -> None:
    assert example_config.schema_version == "1.1.0"
    assert len(example_config.domain_devices()) == 2
    assert len(example_config.domain_points()) == 3
    assert all(point.access.value == "READ_ONLY" for point in example_config.domain_points())


def test_unknown_fields_and_production_console_are_rejected(
    example_config: EdgeRuntimeConfig,
) -> None:
    data = example_config.model_dump(mode="python")
    data["unexpected"] = True
    with pytest.raises(ValidationError):
        EdgeRuntimeConfig.model_validate(data)

    data.pop("unexpected")
    data["environment"] = "production"
    with pytest.raises(ValidationError, match="Console Publisher"):
        EdgeRuntimeConfig.model_validate(data)


def test_duplicate_point_ids_are_rejected(example_config: EdgeRuntimeConfig) -> None:
    data = example_config.model_dump(mode="python")
    data["devices"][1]["points"][0]["point_id"] = data["devices"][0]["points"][0]["point_id"]
    with pytest.raises(ValidationError, match="globally unique"):
        EdgeRuntimeConfig.model_validate(data)


def test_secret_reference_boundary() -> None:
    assert validate_secret_reference("secret://env/IDP_PASSWORD") == ("secret://env/IDP_PASSWORD")
    assert validate_secret_reference("secret://file/mqtt_password") == (
        "secret://file/mqtt_password"
    )
    with pytest.raises(ValueError):
        validate_secret_reference("plain-password")
    with pytest.raises(ValueError):
        validate_secret_reference("secret://file/")


def test_utc_and_point_policy_validation() -> None:
    with pytest.raises(ValidationError, match="UTC offset"):
        EdgeNode(
            tenant_id="tenant",
            edge_node_id="edge",
            name="Edge",
            site_id="site",
            hostname="edge.local",
            status=EdgeNodeStatus.ONLINE,
            software_version="0.1.0",
            config_version=1,
            created_at=datetime(2026, 7, 30),
            updated_at=datetime(2026, 7, 30),
        )

    data = make_point().model_dump(mode="python")
    data["heartbeat_interval_ms"] = None
    with pytest.raises(ValidationError, match="heartbeat_interval_ms"):
        Point.model_validate(data)


def test_json_schema_is_exported_from_pydantic(tmp_path) -> None:
    destination = tmp_path / "edge.schema.json"
    write_schema(destination)
    schema = json.loads(destination.read_text(encoding="utf-8"))
    assert schema["title"] == "EdgeRuntimeConfig"
    assert schema["additionalProperties"] is False
    assert "devices" in schema["properties"]
    assert "CHANGE_OR_HEARTBEAT" in json.dumps(schema)
    assert "READ_WRITE" in json.dumps(schema)
    assert "write_policy" in json.dumps(schema)

    checked_in = Path(__file__).parents[2] / "config/schemas/edge-config-v1.schema.json"
    assert destination.read_bytes() == checked_in.read_bytes()


def test_all_value_types_and_publish_modes_are_declared() -> None:
    assert ValueType.BYTES.value == "BYTES"
    assert len(ValueType) == 14
    assert {mode.value for mode in PublishMode} == {
        "ALL",
        "CHANGE",
        "CHANGE_OR_HEARTBEAT",
    }
    assert {mode.value for mode in AccessMode} == {
        "READ_ONLY",
        "READ_WRITE",
        "COMMAND",
    }


def test_writable_points_are_default_deny_and_control_example_is_valid() -> None:
    data = make_point().model_dump(mode="python")
    data["access"] = "READ_WRITE"
    with pytest.raises(ValidationError, match="write_policy"):
        Point.model_validate(data)

    data = make_point().model_dump(mode="python")
    data["write_policy"] = {"minimum": 0, "maximum": 100}
    with pytest.raises(ValidationError, match="READ_ONLY"):
        Point.model_validate(data)

    control_path = Path(__file__).parents[2] / "config/examples/edge-mock-control.yaml"
    control = load_config(control_path)
    assert control.commands.enabled
    assert [point.access for point in control.domain_points()] == [
        AccessMode.READ_WRITE,
        AccessMode.READ_ONLY,
        AccessMode.COMMAND,
    ]
