"""Durable command idempotency, transitions and crash recovery tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from idp_domain import CommandApproval, CommandRole, CommandStatus, ControlCommand
from idp_edge_agent.command_store import CommandConflict, CommandStore
from idp_edge_agent.outbox import EdgeStore


def make_ledger(tmp_path) -> tuple[EdgeStore, CommandStore]:
    edge = EdgeStore(
        tmp_path / "edge.db",
        edge_node_id="test-edge",
        software_version="0.2.0",
        config_version=2,
    )
    return edge, CommandStore(edge.engine)


def make_command(*, key: str = "command-key-0001", value: float = 52.0) -> ControlCommand:
    now = datetime(2026, 8, 1, 2, tzinfo=UTC)
    return ControlCommand(
        idempotency_key=key,
        tenant_id="test-company",
        site_id="test-site",
        edge_node_id="test-edge",
        device_id="TEST.DEVICE01",
        point_id="TEST.DEVICE01.SETPOINT",
        requested_value=value,
        expected_current_value=50.0,
        requested_by="test-service",
        requested_role=CommandRole.SERVICE,
        reason="test controlled setpoint",
        requested_at=now,
        expires_at=now + timedelta(minutes=1),
        config_version=2,
        fencing_token=1,
    )


def test_command_idempotency_and_audit_transitions(tmp_path) -> None:
    edge, ledger = make_ledger(tmp_path)
    command = make_command()
    first = ledger.submit(command)
    duplicate = ledger.submit(command)
    assert first.command.command_id == duplicate.command.command_id
    assert first.status is CommandStatus.REQUESTED

    changed = command.model_copy(update={"command_id": uuid4(), "requested_value": 55.0})
    with pytest.raises(CommandConflict, match="different content"):
        ledger.submit(changed)

    validated = ledger.transition(
        command.command_id,
        CommandStatus.VALIDATED,
        actor="policy",
        reason="passed",
    )
    approval = CommandApproval(
        command_id=command.command_id,
        approved_by="engineer-1",
        approved_role=CommandRole.ENGINEER,
        approved_at=datetime(2026, 8, 1, 2, 0, 1, tzinfo=UTC),
    )
    approved = ledger.transition(
        command.command_id,
        CommandStatus.APPROVED,
        actor=approval.approved_by,
        reason="approved",
        approval=approval,
    )
    assert validated.status is CommandStatus.VALIDATED
    assert approved.approval == approval
    assert [event.to_status for event in ledger.events(command.command_id)] == [
        CommandStatus.REQUESTED,
        CommandStatus.VALIDATED,
        CommandStatus.APPROVED,
    ]
    edge.close()


def test_dispatched_command_becomes_unknown_after_restart(tmp_path) -> None:
    edge, ledger = make_ledger(tmp_path)
    command = make_command()
    ledger.submit(command)
    ledger.transition(command.command_id, CommandStatus.VALIDATED, actor="policy", reason="ok")
    ledger.transition(command.command_id, CommandStatus.APPROVED, actor="engineer", reason="ok")
    claimed = ledger.claim_next(now=command.requested_at + timedelta(seconds=2))
    assert claimed is not None
    assert claimed.status is CommandStatus.DISPATCHED

    reopened = CommandStore(edge.engine)
    recovered = reopened.get(command.command_id)
    assert recovered.status is CommandStatus.EXECUTION_UNKNOWN
    assert recovered.result_code == "EDGE_RESTART_DURING_WRITE"
    assert reopened.claim_next(now=command.requested_at + timedelta(seconds=3)) is None
    edge.close()


def test_expired_approved_command_is_never_claimed(tmp_path) -> None:
    edge, ledger = make_ledger(tmp_path)
    command = make_command()
    ledger.submit(command)
    ledger.transition(command.command_id, CommandStatus.VALIDATED, actor="policy", reason="ok")
    ledger.transition(command.command_id, CommandStatus.APPROVED, actor="engineer", reason="ok")
    assert ledger.claim_next(now=command.expires_at) is None
    assert ledger.get(command.command_id).status is CommandStatus.EXPIRED
    edge.close()


def test_cancelled_command_never_reaches_dispatch(tmp_path) -> None:
    edge, ledger = make_ledger(tmp_path)
    command = make_command(key="command-key-cancelled")
    ledger.submit(command)
    ledger.transition(command.command_id, CommandStatus.VALIDATED, actor="policy", reason="ok")
    ledger.transition(
        command.command_id,
        CommandStatus.CANCELLED,
        actor="engineer",
        reason="maintenance window closed",
    )
    assert ledger.claim_next(now=command.requested_at + timedelta(seconds=2)) is None
    assert ledger.get(command.command_id).status is CommandStatus.CANCELLED
    edge.close()
