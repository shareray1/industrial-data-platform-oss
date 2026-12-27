"""Deterministic command safety policy tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from idp_domain import (
    AccessMode,
    ApprovalPolicy,
    CommandApproval,
    CommandRole,
    ControlCommand,
    QualityCode,
    WritePolicy,
)
from idp_edge_agent.commanding import (
    CommandPolicyValidator,
    CommandPolicyViolation,
    PointObservation,
)

from tests.conftest import make_point

NOW = datetime(2026, 8, 1, 2, tzinfo=UTC)


def writable_point():
    return make_point(
        point_id="TEST.DEVICE01.SETPOINT",
        access=AccessMode.READ_WRITE,
        write_policy=WritePolicy(
            minimum=20,
            maximum=100,
            step=0.1,
            maximum_change_per_command=5,
            cooldown_seconds=10,
            require_fresh_data_ms=3000,
            require_remote_mode=True,
            remote_mode_point_id="TEST.DEVICE01.REMOTE",
            remote_mode_expected_value=True,
            readback_tolerance=0.05,
            approval_policy=ApprovalPolicy.ENGINEER,
        ),
    )


def command_for(*, value: float = 52.0, expected: float = 50.0) -> ControlCommand:
    return ControlCommand(
        idempotency_key="policy-command-0001",
        tenant_id="test-company",
        site_id="test-site",
        edge_node_id="test-edge",
        device_id="TEST.DEVICE01",
        point_id="TEST.DEVICE01.SETPOINT",
        requested_value=value,
        expected_current_value=expected,
        requested_by="optimizer-service",
        requested_role=CommandRole.SERVICE,
        reason="test deterministic policy",
        requested_at=NOW,
        expires_at=NOW + timedelta(minutes=1),
        config_version=2,
    )


def observations(*, quality=QualityCode.GOOD, age_ms: int = 0, remote=True):
    observed_at = NOW - timedelta(milliseconds=age_ms)
    return {
        "TEST.DEVICE01.SETPOINT": PointObservation(50.0, quality, observed_at),
        "TEST.DEVICE01.REMOTE": PointObservation(remote, QualityCode.GOOD, observed_at),
    }


@pytest.mark.parametrize(
    ("command", "current", "last_verified_at", "code"),
    [
        (command_for(value=52.05), observations(), None, "VALUE_STEP_MISMATCH"),
        (command_for(value=56), observations(), None, "MAXIMUM_CHANGE_EXCEEDED"),
        (command_for(expected=49), observations(), None, "EXPECTED_VALUE_MISMATCH"),
        (
            command_for(),
            observations(quality=QualityCode.BAD_COMMUNICATION),
            None,
            "INTERLOCK_QUALITY_BAD",
        ),
        (command_for(), observations(age_ms=4000), None, "INTERLOCK_DATA_STALE"),
        (command_for(), observations(remote=False), None, "REMOTE_MODE_DENIED"),
        (
            command_for(),
            observations(),
            NOW - timedelta(seconds=5),
            "COMMAND_COOLDOWN",
        ),
    ],
)
def test_policy_rejects_unsafe_write_conditions(command, current, last_verified_at, code) -> None:
    validator = CommandPolicyValidator()
    with pytest.raises(CommandPolicyViolation) as captured:
        validator.validate_request(
            command,
            writable_point(),
            current,
            now=NOW,
            last_verified_at=last_verified_at,
        )
    assert captured.value.code == code


def test_approval_requires_engineer_or_admin() -> None:
    validator = CommandPolicyValidator()
    command = command_for()
    point = writable_point()
    assert point.write_policy is not None
    service_approval = CommandApproval(
        command_id=command.command_id,
        approved_by="ai-service",
        approved_role=CommandRole.SERVICE,
        approved_at=NOW,
    )
    with pytest.raises(CommandPolicyViolation) as captured:
        validator.validate_approval(
            command,
            point.write_policy,
            service_approval,
            now=NOW,
        )
    assert captured.value.code == "APPROVAL_ROLE_INSUFFICIENT"

    engineer_approval = service_approval.model_copy(
        update={"approved_by": "engineer-1", "approved_role": CommandRole.ENGINEER}
    )
    validator.validate_approval(
        command,
        point.write_policy,
        engineer_approval,
        now=NOW,
    )
