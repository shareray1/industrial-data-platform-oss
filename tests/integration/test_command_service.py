"""End-to-end controlled command policy, Worker write and readback tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from idp_domain import (
    AccessMode,
    ApprovalPolicy,
    CommandApproval,
    CommandRole,
    CommandStatus,
    ControlCommand,
    QualityCode,
    WritePolicy,
)
from idp_edge_agent.command_store import CommandStore
from idp_edge_agent.commanding import CommandService, PointObservation
from idp_edge_agent.outbox import EdgeStore
from idp_edge_agent.supervisor import Supervisor, SupervisorSettings

from tests.conftest import make_device, make_point

NOW = datetime(2026, 8, 1, 2, tzinfo=UTC)


def build_service(tmp_path, *, write_mode: str = "success"):
    device = make_device()
    setpoint = make_point(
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
            readback_required=True,
            readback_tolerance=0.05,
            approval_policy=ApprovalPolicy.ENGINEER,
        ),
        driver_options={
            "mode": "constant",
            "value": 50,
            "write_mode": write_mode,
            "readback_offset": 1,
        },
    )
    remote = make_point(
        point_id="TEST.DEVICE01.REMOTE",
        value_type="BOOLEAN",
        driver_options={"mode": "constant", "value": True},
    )
    points = [setpoint, remote]
    supervisor = Supervisor(
        [device],
        points,
        SupervisorSettings(
            startup_timeout_seconds=5,
            heartbeat_interval_seconds=0.05,
            heartbeat_timeout_seconds=1,
            restart_limit=1,
            restart_window_seconds=30,
            restart_backoff_seconds=0,
        ),
    )
    edge = EdgeStore(
        tmp_path / "edge.db",
        edge_node_id="test-edge",
        software_version="0.2.0",
        config_version=2,
    )
    service = CommandService(
        store=CommandStore(edge.engine),
        supervisor=supervisor,
        devices=[device],
        points=points,
        tenant_id="test-company",
        site_id="test-site",
        edge_node_id="test-edge",
        config_version=2,
        enabled=True,
        allow_live_writes=False,
        default_timeout_ms=1000,
    )
    observations = {
        setpoint.point_id: PointObservation(50.0, QualityCode.GOOD, NOW),
        remote.point_id: PointObservation(True, QualityCode.GOOD, NOW),
    }
    return edge, supervisor, service, setpoint, observations


def command_for(point_id: str, *, key: str, value: float = 52.0) -> ControlCommand:
    return ControlCommand(
        idempotency_key=key,
        tenant_id="test-company",
        site_id="test-site",
        edge_node_id="test-edge",
        device_id="TEST.DEVICE01",
        point_id=point_id,
        requested_value=value,
        expected_current_value=50.0,
        requested_by="optimizer-service",
        requested_role=CommandRole.SERVICE,
        reason="optimize cooling system energy",
        requested_at=NOW,
        expires_at=NOW + timedelta(minutes=1),
        config_version=2,
        fencing_token=7,
    )


def approval_for(command: ControlCommand) -> CommandApproval:
    return CommandApproval(
        command_id=command.command_id,
        approved_by="engineer-1",
        approved_role=CommandRole.ENGINEER,
        approved_at=NOW + timedelta(seconds=1),
        comment="现场允许测试",
    )


async def test_valid_command_is_approved_written_and_verified(tmp_path) -> None:
    edge, supervisor, service, point, observations = build_service(tmp_path)
    command = command_for(point.point_id, key="controlled-command-0001")
    assert service.submit(command, observations, now=NOW).status is CommandStatus.VALIDATED
    assert service.approve(approval_for(command), now=NOW + timedelta(seconds=1)).status is (
        CommandStatus.APPROVED
    )
    supervisor.start()
    try:
        result = await service.execute_next(now=NOW + timedelta(seconds=2))
    finally:
        supervisor.stop()
    assert result is not None
    assert result.status is CommandStatus.VERIFIED
    assert result.before_value == 50
    assert result.readback_value == 52
    edge.close()


async def test_policy_rejects_out_of_range_and_remote_mode(tmp_path) -> None:
    edge, _supervisor, service, point, observations = build_service(tmp_path)
    too_high = command_for(point.point_id, key="controlled-command-0002", value=101)
    rejected = service.submit(too_high, observations, now=NOW)
    assert rejected.status is CommandStatus.REJECTED
    assert rejected.result_code == "VALUE_ABOVE_MAXIMUM"

    observations["TEST.DEVICE01.REMOTE"] = PointObservation(False, QualityCode.GOOD, NOW)
    local_mode = command_for(point.point_id, key="controlled-command-0003", value=52)
    rejected = service.submit(local_mode, observations, now=NOW)
    assert rejected.status is CommandStatus.REJECTED
    assert rejected.result_code == "REMOTE_MODE_DENIED"
    edge.close()


async def test_readback_mismatch_is_terminal_and_not_retried(tmp_path) -> None:
    edge, supervisor, service, point, observations = build_service(
        tmp_path, write_mode="verify_mismatch"
    )
    command = command_for(point.point_id, key="controlled-command-0004")
    service.submit(command, observations, now=NOW)
    service.approve(approval_for(command), now=NOW + timedelta(seconds=1))
    supervisor.start()
    try:
        result = await service.execute_next(now=NOW + timedelta(seconds=2))
        assert await service.execute_next(now=NOW + timedelta(seconds=3)) is None
    finally:
        supervisor.stop()
    assert result is not None
    assert result.status is CommandStatus.VERIFY_FAILED
    assert result.result_code == "READBACK_MISMATCH"
    edge.close()
