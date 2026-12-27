"""Durable SQLite command ledger with idempotency and safe crash recovery."""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from idp_domain import (
    CommandApproval,
    CommandRole,
    CommandStatus,
    ControlCommand,
    format_utc,
    utc_now,
)
from sqlalchemy import (
    Column,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    and_,
    select,
    update,
)
from sqlalchemy.engine import Engine

command_metadata = MetaData()

command_table = Table(
    "device_command",
    command_metadata,
    Column("command_id", String(36), primary_key=True),
    Column("idempotency_key", String(128), nullable=False, unique=True),
    Column("request_json", Text, nullable=False),
    Column("request_checksum", String(64), nullable=False),
    Column("device_id", String(128), nullable=False),
    Column("point_id", String(128), nullable=False),
    Column("status", String(32), nullable=False),
    Column("requested_at", String(32), nullable=False),
    Column("expires_at", String(32), nullable=False),
    Column("approved_by", String(200)),
    Column("approved_role", String(32)),
    Column("approved_at", String(32)),
    Column("approval_comment", Text),
    Column("result_code", String(128)),
    Column("result_message", Text),
    Column("before_value_json", Text),
    Column("written_value_json", Text),
    Column("readback_value_json", Text),
    Column("created_at", String(32), nullable=False),
    Column("updated_at", String(32), nullable=False),
)

command_event_table = Table(
    "device_command_event",
    command_metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "command_id",
        String(36),
        ForeignKey("device_command.command_id"),
        nullable=False,
    ),
    Column("from_status", String(32)),
    Column("to_status", String(32), nullable=False),
    Column("actor", String(200), nullable=False),
    Column("reason", Text, nullable=False),
    Column("occurred_at", String(32), nullable=False),
)

ALLOWED_TRANSITIONS: dict[CommandStatus, set[CommandStatus]] = {
    CommandStatus.REQUESTED: {
        CommandStatus.VALIDATED,
        CommandStatus.REJECTED,
        CommandStatus.EXPIRED,
        CommandStatus.CANCELLED,
    },
    CommandStatus.VALIDATED: {
        CommandStatus.APPROVED,
        CommandStatus.REJECTED,
        CommandStatus.EXPIRED,
        CommandStatus.CANCELLED,
    },
    CommandStatus.APPROVED: {
        CommandStatus.DISPATCHED,
        CommandStatus.EXPIRED,
        CommandStatus.CANCELLED,
    },
    CommandStatus.DISPATCHED: {
        CommandStatus.WRITTEN,
        CommandStatus.FAILED,
        CommandStatus.VERIFY_FAILED,
        CommandStatus.EXECUTION_UNKNOWN,
    },
    CommandStatus.WRITTEN: {
        CommandStatus.VERIFIED,
        CommandStatus.VERIFY_FAILED,
        CommandStatus.FAILED,
    },
}


@dataclass(frozen=True, slots=True)
class CommandRecord:
    """Current durable representation of one command."""

    command: ControlCommand
    status: CommandStatus
    approval: CommandApproval | None
    result_code: str | None
    result_message: str | None
    before_value: Any | None
    written_value: Any | None
    readback_value: Any | None
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class CommandEventRecord:
    """One immutable command state transition."""

    event_id: int
    command_id: UUID
    from_status: CommandStatus | None
    to_status: CommandStatus
    actor: str
    reason: str
    occurred_at: datetime


class CommandConflict(ValueError):
    """An idempotency key or command transition was reused inconsistently."""


class CommandNotFound(KeyError):
    """A command identifier does not exist in the durable ledger."""


class CommandStore:
    """Persist commands separately from telemetry and never retry ambiguous writes."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        command_metadata.create_all(engine)
        self._recover_dispatched_commands()

    def submit(self, command: ControlCommand) -> CommandRecord:
        """Insert one immutable request or return its exact idempotent duplicate."""
        request_json = command.model_dump_json()
        checksum = hashlib.sha256(request_json.encode("utf-8")).hexdigest()
        command_id = str(command.command_id)
        now = format_utc(utc_now())
        connection = self.engine.connect()
        try:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            existing = connection.execute(
                select(command_table).where(
                    command_table.c.idempotency_key == command.idempotency_key
                )
            ).first()
            if existing is not None:
                mapping = existing._mapping
                if mapping["request_checksum"] != checksum:
                    raise CommandConflict(
                        f"idempotency key {command.idempotency_key} has different content"
                    )
                connection.commit()
                return self._record_from_mapping(mapping)
            if (
                connection.execute(
                    select(command_table.c.command_id).where(
                        command_table.c.command_id == command_id
                    )
                ).first()
                is not None
            ):
                raise CommandConflict(f"command_id {command_id} already exists")
            connection.execute(
                command_table.insert().values(
                    command_id=command_id,
                    idempotency_key=command.idempotency_key,
                    request_json=request_json,
                    request_checksum=checksum,
                    device_id=command.device_id,
                    point_id=command.point_id,
                    status=CommandStatus.REQUESTED.value,
                    requested_at=format_utc(command.requested_at),
                    expires_at=format_utc(command.expires_at),
                    created_at=now,
                    updated_at=now,
                )
            )
            self._insert_event(
                connection,
                command_id=command_id,
                from_status=None,
                to_status=CommandStatus.REQUESTED,
                actor=command.requested_by,
                reason=command.reason,
                occurred_at=now,
            )
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()
        return self.get(command.command_id)

    def get(self, command_id: UUID | str) -> CommandRecord:
        """Load one command and all current outcome fields."""
        with self.engine.connect() as connection:
            row = connection.execute(
                select(command_table).where(command_table.c.command_id == str(command_id))
            ).first()
        if row is None:
            raise CommandNotFound(str(command_id))
        return self._record_from_mapping(row._mapping)

    def transition(
        self,
        command_id: UUID | str,
        to_status: CommandStatus,
        *,
        actor: str,
        reason: str,
        approval: CommandApproval | None = None,
        result_code: str | None = None,
        result_message: str | None = None,
        before_value: Any | None = None,
        written_value: Any | None = None,
        readback_value: Any | None = None,
        occurred_at: datetime | None = None,
    ) -> CommandRecord:
        """Atomically enforce and audit one state transition."""
        when = format_utc(occurred_at or utc_now())
        identifier = str(command_id)
        connection = self.engine.connect()
        try:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            row = connection.execute(
                select(command_table).where(command_table.c.command_id == identifier)
            ).first()
            if row is None:
                raise CommandNotFound(identifier)
            current = CommandStatus(str(row._mapping["status"]))
            if to_status not in ALLOWED_TRANSITIONS.get(current, set()):
                raise CommandConflict(
                    f"invalid command transition {current.value} -> {to_status.value}"
                )
            values: dict[str, Any] = {
                "status": to_status.value,
                "updated_at": when,
            }
            if approval is not None:
                values.update(
                    approved_by=approval.approved_by,
                    approved_role=approval.approved_role.value,
                    approved_at=format_utc(approval.approved_at),
                    approval_comment=approval.comment,
                )
            if result_code is not None:
                values["result_code"] = result_code[:128]
            if result_message is not None:
                values["result_message"] = result_message[:2000]
            for key, value in (
                ("before_value_json", before_value),
                ("written_value_json", written_value),
                ("readback_value_json", readback_value),
            ):
                if value is not None:
                    values[key] = self._encode_value(value)
            connection.execute(
                update(command_table)
                .where(
                    and_(
                        command_table.c.command_id == identifier,
                        command_table.c.status == current.value,
                    )
                )
                .values(**values)
            )
            self._insert_event(
                connection,
                command_id=identifier,
                from_status=current,
                to_status=to_status,
                actor=actor,
                reason=reason,
                occurred_at=when,
            )
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()
        return self.get(identifier)

    def claim_next(self, *, now: datetime | None = None) -> CommandRecord | None:
        """Claim the oldest approved, unexpired command exactly once."""
        when_dt = now or utc_now()
        when = format_utc(when_dt)
        connection = self.engine.connect()
        try:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            expired = connection.execute(
                select(command_table.c.command_id).where(
                    and_(
                        command_table.c.status.in_(
                            (CommandStatus.VALIDATED.value, CommandStatus.APPROVED.value)
                        ),
                        command_table.c.expires_at <= when,
                    )
                )
            ).all()
            for row in expired:
                identifier = str(row.command_id)
                current_row = connection.execute(
                    select(command_table.c.status).where(command_table.c.command_id == identifier)
                ).one()
                current = CommandStatus(str(current_row.status))
                connection.execute(
                    update(command_table)
                    .where(command_table.c.command_id == identifier)
                    .values(status=CommandStatus.EXPIRED.value, updated_at=when)
                )
                self._insert_event(
                    connection,
                    command_id=identifier,
                    from_status=current,
                    to_status=CommandStatus.EXPIRED,
                    actor="edge-command-store",
                    reason="command execution window expired",
                    occurred_at=when,
                )
            next_row = connection.execute(
                select(command_table)
                .where(
                    and_(
                        command_table.c.status == CommandStatus.APPROVED.value,
                        command_table.c.expires_at > when,
                    )
                )
                .order_by(command_table.c.requested_at, command_table.c.command_id)
                .limit(1)
            ).first()
            if next_row is None:
                connection.commit()
                return None
            identifier = str(next_row._mapping["command_id"])
            connection.execute(
                update(command_table)
                .where(
                    and_(
                        command_table.c.command_id == identifier,
                        command_table.c.status == CommandStatus.APPROVED.value,
                    )
                )
                .values(status=CommandStatus.DISPATCHED.value, updated_at=when)
            )
            self._insert_event(
                connection,
                command_id=identifier,
                from_status=CommandStatus.APPROVED,
                to_status=CommandStatus.DISPATCHED,
                actor="edge-command-executor",
                reason="claimed for serialized device execution",
                occurred_at=when,
            )
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()
        return self.get(identifier)

    def events(self, command_id: UUID | str) -> list[CommandEventRecord]:
        """Return the immutable audit trail in execution order."""
        with self.engine.connect() as connection:
            rows = connection.execute(
                select(command_event_table)
                .where(command_event_table.c.command_id == str(command_id))
                .order_by(command_event_table.c.id)
            ).all()
        return [
            CommandEventRecord(
                event_id=int(row._mapping["id"]),
                command_id=UUID(str(row._mapping["command_id"])),
                from_status=(
                    None
                    if row._mapping["from_status"] is None
                    else CommandStatus(str(row._mapping["from_status"]))
                ),
                to_status=CommandStatus(str(row._mapping["to_status"])),
                actor=str(row._mapping["actor"]),
                reason=str(row._mapping["reason"]),
                occurred_at=self._decode_time(str(row._mapping["occurred_at"])),
            )
            for row in rows
        ]

    def latest_verified_at(self, point_id: str) -> datetime | None:
        """Return the last verified command time used by cooldown policy."""
        with self.engine.connect() as connection:
            value = connection.execute(
                select(command_table.c.updated_at)
                .where(
                    and_(
                        command_table.c.point_id == point_id,
                        command_table.c.status == CommandStatus.VERIFIED.value,
                    )
                )
                .order_by(command_table.c.updated_at.desc())
                .limit(1)
            ).scalar_one_or_none()
        return None if value is None else self._decode_time(str(value))

    def _recover_dispatched_commands(self) -> None:
        """Mark crash-interrupted writes unknown instead of executing them twice."""
        now = format_utc(utc_now())
        with self.engine.begin() as connection:
            rows = connection.execute(
                select(command_table.c.command_id).where(
                    command_table.c.status == CommandStatus.DISPATCHED.value
                )
            ).all()
            for row in rows:
                identifier = str(row.command_id)
                connection.execute(
                    update(command_table)
                    .where(command_table.c.command_id == identifier)
                    .values(
                        status=CommandStatus.EXECUTION_UNKNOWN.value,
                        result_code="EDGE_RESTART_DURING_WRITE",
                        result_message=(
                            "Edge restarted after dispatch; "
                            "physical device state requires inspection"
                        ),
                        updated_at=now,
                    )
                )
                self._insert_event(
                    connection,
                    command_id=identifier,
                    from_status=CommandStatus.DISPATCHED,
                    to_status=CommandStatus.EXECUTION_UNKNOWN,
                    actor="edge-command-store",
                    reason="recovered after Edge restart without retrying physical write",
                    occurred_at=now,
                )

    @staticmethod
    def _insert_event(
        connection: Any,
        *,
        command_id: str,
        from_status: CommandStatus | None,
        to_status: CommandStatus,
        actor: str,
        reason: str,
        occurred_at: str,
    ) -> None:
        connection.execute(
            command_event_table.insert().values(
                command_id=command_id,
                from_status=None if from_status is None else from_status.value,
                to_status=to_status.value,
                actor=actor[:200],
                reason=reason[:2000],
                occurred_at=occurred_at,
            )
        )

    def _record_from_mapping(self, mapping: Any) -> CommandRecord:
        approved_by = mapping["approved_by"]
        approval = None
        command = ControlCommand.model_validate_json(str(mapping["request_json"]))
        if approved_by is not None:
            approval = CommandApproval(
                command_id=command.command_id,
                approved_by=str(approved_by),
                approved_role=CommandRole(str(mapping["approved_role"])),
                approved_at=self._decode_time(str(mapping["approved_at"])),
                comment=mapping["approval_comment"],
            )
        return CommandRecord(
            command=command,
            status=CommandStatus(str(mapping["status"])),
            approval=approval,
            result_code=mapping["result_code"],
            result_message=mapping["result_message"],
            before_value=self._decode_value(mapping["before_value_json"]),
            written_value=self._decode_value(mapping["written_value_json"]),
            readback_value=self._decode_value(mapping["readback_value_json"]),
            updated_at=self._decode_time(str(mapping["updated_at"])),
        )

    @staticmethod
    def _encode_value(value: Any) -> str:
        def default(item: Any) -> Any:
            if isinstance(item, bytes):
                return {"__bytes__": base64.b64encode(item).decode("ascii")}
            if isinstance(item, datetime):
                return {"__datetime__": format_utc(item)}
            raise TypeError(f"unsupported command value: {type(item).__name__}")

        return json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
            default=default,
        )

    @staticmethod
    def _decode_value(value: str | None) -> Any:
        if value is None:
            return None

        def object_hook(item: dict[str, Any]) -> Any:
            if set(item) == {"__bytes__"}:
                return base64.b64decode(item["__bytes__"])
            if set(item) == {"__datetime__"}:
                return CommandStore._decode_time(str(item["__datetime__"]))
            return item

        return json.loads(value, object_hook=object_hook)

    @staticmethod
    def _decode_time(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
