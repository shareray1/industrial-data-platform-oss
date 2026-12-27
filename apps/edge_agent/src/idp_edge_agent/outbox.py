"""SQLite WAL state store and transactional telemetry Outbox."""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from idp_domain import (
    PendingTelemetrySample,
    QualityCode,
    TelemetrySample,
    format_utc,
    utc_now,
)
from idp_protocol import build_telemetry_envelope, serialize_envelope, telemetry_topic
from sqlalchemy import (
    Boolean,
    Column,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    and_,
    create_engine,
    delete,
    event,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from idp_edge_agent.normalizer import PointRuntimeState

metadata = MetaData()

outbox_table = Table(
    "outbox",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("message_id", String(36), nullable=False, unique=True),
    Column("message_type", String(32), nullable=False),
    Column("topic", Text, nullable=False),
    Column("payload", LargeBinary, nullable=False),
    Column("payload_size", Integer, nullable=False),
    Column("qos", Integer, nullable=False),
    Column("retain", Boolean, nullable=False),
    Column("status", String(16), nullable=False),
    Column("created_at", String(32), nullable=False),
    Column("next_retry_at", String(32)),
    Column("retry_count", Integer, nullable=False, default=0),
    Column("last_error", String(256)),
    Column("sent_at", String(32)),
)

point_state_table = Table(
    "point_state",
    metadata,
    Column("point_id", String(128), primary_key=True),
    Column("last_value", Text),
    Column("last_quality", String(32)),
    Column("last_source_time", String(32)),
    Column("last_edge_time", String(32)),
    Column("last_success_monotonic_reference", String(64)),
    Column("last_published_at", String(32)),
    Column("last_sequence", Integer),
    Column("updated_at", String(32), nullable=False),
)

device_state_table = Table(
    "device_state",
    metadata,
    Column("device_id", String(128), primary_key=True),
    Column("connection_status", String(32), nullable=False),
    Column("last_connected_at", String(32)),
    Column("last_disconnected_at", String(32)),
    Column("retry_count", Integer, nullable=False, default=0),
    Column("last_error_code", String(128)),
    Column("updated_at", String(32), nullable=False),
)

config_snapshot_table = Table(
    "config_snapshot",
    metadata,
    Column("config_version", Integer, primary_key=True),
    Column("schema_version", String(32), nullable=False),
    Column("config_json", Text, nullable=False),
    Column("checksum", String(64), nullable=False),
    Column("applied_at", String(32), nullable=False),
    Column("status", String(32), nullable=False),
    Column("error", Text),
)

node_state_table = Table(
    "node_state",
    metadata,
    Column("edge_node_id", String(128), primary_key=True),
    Column("sequence_counter", Integer, nullable=False),
    Column("software_version", String(64), nullable=False),
    Column("last_clean_shutdown", Boolean, nullable=False),
    Column("active_config_version", Integer),
    Column("updated_at", String(32), nullable=False),
)


@dataclass(frozen=True, slots=True)
class OutboxMessage:
    """Claimed Outbox row ready for a publisher."""

    id: int
    message_id: str
    message_type: str
    topic: str
    payload: bytes
    payload_size: int
    qos: int
    retain: bool
    retry_count: int


@dataclass(frozen=True, slots=True)
class CommittedBatch:
    """Telemetry batch durably committed with assigned sequences."""

    message: OutboxMessage
    samples: list[TelemetrySample]


class PayloadTooLarge(ValueError):
    """A single assembled envelope exceeded the configured byte limit."""


class ConfigSnapshotConflict(ValueError):
    """An immutable config_version was reused with different content."""


class EdgeStore:
    """Own the local SQLite schema and its reliability-critical transactions."""

    def __init__(
        self,
        database_path: Path,
        *,
        edge_node_id: str,
        software_version: str,
        config_version: int,
        busy_timeout_ms: int = 5000,
        max_payload_bytes: int = 256 * 1024,
    ) -> None:
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self.edge_node_id = edge_node_id
        self.max_payload_bytes = max_payload_bytes
        self.engine = create_engine(f"sqlite:///{database_path}", future=True)

        @event.listens_for(self.engine, "connect")
        def set_sqlite_pragmas(dbapi_connection: Any, connection_record: Any) -> None:
            del connection_record
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
            cursor.close()

        metadata.create_all(self.engine)
        now = format_utc(utc_now())
        with self.engine.begin() as connection:
            existing = connection.execute(
                select(node_state_table.c.edge_node_id).where(
                    node_state_table.c.edge_node_id == edge_node_id
                )
            ).first()
            if existing is None:
                connection.execute(
                    node_state_table.insert().values(
                        edge_node_id=edge_node_id,
                        sequence_counter=0,
                        software_version=software_version,
                        last_clean_shutdown=False,
                        active_config_version=config_version,
                        updated_at=now,
                    )
                )
            else:
                connection.execute(
                    update(node_state_table)
                    .where(node_state_table.c.edge_node_id == edge_node_id)
                    .values(
                        software_version=software_version,
                        last_clean_shutdown=False,
                        active_config_version=config_version,
                        updated_at=now,
                    )
                )
            connection.execute(
                update(outbox_table)
                .where(outbox_table.c.status == "SENDING")
                .values(status="PENDING", next_retry_at=None)
            )

    def commit_telemetry_batch(
        self,
        samples: list[PendingTelemetrySample],
    ) -> CommittedBatch:
        """Allocate sequences and insert one Outbox message atomically."""
        if not samples:
            raise ValueError("cannot commit an empty telemetry batch")
        device_ids = {sample.device_id for sample in samples}
        if len(device_ids) != 1:
            raise ValueError("Outbox telemetry batches must contain one device")
        connection = self.engine.connect()
        try:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            current = connection.execute(
                select(node_state_table.c.sequence_counter).where(
                    node_state_table.c.edge_node_id == self.edge_node_id
                )
            ).scalar_one()
            sequenced = [
                TelemetrySample(
                    **sample.model_dump(mode="python"),
                    sequence=current + index,
                )
                for index, sample in enumerate(samples, start=1)
            ]
            envelope = build_telemetry_envelope(sequenced)
            payload = serialize_envelope(envelope)
            if len(payload) > self.max_payload_bytes:
                raise PayloadTooLarge(
                    f"telemetry payload is {len(payload)} bytes; limit is {self.max_payload_bytes}"
                )
            created_at = format_utc(envelope.created_at)
            topic = telemetry_topic(
                envelope.tenant_id,
                envelope.site_id,
                envelope.edge_node_id,
                sequenced[0].device_id,
            )
            connection.execute(
                update(node_state_table)
                .where(node_state_table.c.edge_node_id == self.edge_node_id)
                .values(
                    sequence_counter=sequenced[-1].sequence,
                    updated_at=created_at,
                )
            )
            result = connection.execute(
                outbox_table.insert().values(
                    message_id=str(envelope.message_id),
                    message_type="TELEMETRY",
                    topic=topic,
                    payload=payload,
                    payload_size=len(payload),
                    qos=1,
                    retain=False,
                    status="PENDING",
                    created_at=created_at,
                    next_retry_at=None,
                    retry_count=0,
                )
            )
            primary_key = result.inserted_primary_key
            if not primary_key or primary_key[0] is None:
                raise RuntimeError("SQLite did not return an Outbox primary key")
            outbox_id = int(primary_key[0])
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()
        message = OutboxMessage(
            id=outbox_id,
            message_id=str(envelope.message_id),
            message_type="TELEMETRY",
            topic=topic,
            payload=payload,
            payload_size=len(payload),
            qos=1,
            retain=False,
            retry_count=0,
        )
        return CommittedBatch(message=message, samples=sequenced)

    def claim_next(self, *, now: datetime | None = None) -> OutboxMessage | None:
        """Atomically claim the oldest publishable message in FIFO order."""
        current_time = format_utc(now or utc_now())
        connection = self.engine.connect()
        try:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            row = connection.execute(
                select(outbox_table)
                .where(
                    and_(
                        outbox_table.c.status.in_(("PENDING", "FAILED")),
                        or_(
                            outbox_table.c.next_retry_at.is_(None),
                            outbox_table.c.next_retry_at <= current_time,
                        ),
                    )
                )
                .order_by(outbox_table.c.created_at, outbox_table.c.id)
                .limit(1)
            ).first()
            if row is None:
                connection.commit()
                return None
            mapping = row._mapping
            connection.execute(
                update(outbox_table)
                .where(
                    and_(
                        outbox_table.c.id == mapping["id"],
                        outbox_table.c.status.in_(("PENDING", "FAILED")),
                    )
                )
                .values(status="SENDING")
            )
            connection.commit()
            return self._message_from_mapping(mapping)
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def mark_sent(self, outbox_id: int, *, sent_at: datetime | None = None) -> None:
        """Record a publisher acknowledgement."""
        with self.engine.begin() as connection:
            connection.execute(
                update(outbox_table)
                .where(
                    and_(
                        outbox_table.c.id == outbox_id,
                        outbox_table.c.status == "SENDING",
                    )
                )
                .values(
                    status="SENT",
                    sent_at=format_utc(sent_at or utc_now()),
                    last_error=None,
                )
            )

    def mark_failed(
        self,
        outbox_id: int,
        *,
        error_code: str,
        retry_at: datetime,
    ) -> None:
        """Return a claimed message to retry without deleting it."""
        with self.engine.begin() as connection:
            connection.execute(
                update(outbox_table)
                .where(
                    and_(
                        outbox_table.c.id == outbox_id,
                        outbox_table.c.status == "SENDING",
                    )
                )
                .values(
                    status="FAILED",
                    retry_count=outbox_table.c.retry_count + 1,
                    next_retry_at=format_utc(retry_at),
                    last_error=error_code[:256],
                )
            )

    def cleanup_sent(
        self,
        *,
        retention_seconds: int,
        limit: int,
        now: datetime | None = None,
    ) -> int:
        """Delete a small batch of expired SENT rows only."""
        cutoff = format_utc((now or utc_now()) - timedelta(seconds=retention_seconds))
        with self.engine.begin() as connection:
            ids = [
                row[0]
                for row in connection.execute(
                    select(outbox_table.c.id)
                    .where(
                        and_(
                            outbox_table.c.status == "SENT",
                            outbox_table.c.sent_at < cutoff,
                        )
                    )
                    .order_by(outbox_table.c.id)
                    .limit(limit)
                )
            ]
            if not ids:
                return 0
            result = connection.execute(delete(outbox_table).where(outbox_table.c.id.in_(ids)))
            return int(result.rowcount or 0)

    def save_point_state(self, state: PointRuntimeState) -> None:
        """Upsert point state without reusing persisted monotonic values."""
        now_wall = time.time()
        now_monotonic = time.monotonic()
        success_wall_reference = None
        if state.last_success_monotonic is not None:
            success_wall_reference = str(
                now_wall - max(0.0, now_monotonic - state.last_success_monotonic)
            )
        values = {
            "point_id": state.point_id,
            "last_value": self._encode_value(state.last_value),
            "last_quality": (None if state.last_quality is None else state.last_quality.value),
            "last_source_time": self._encode_time(state.last_source_time),
            "last_edge_time": self._encode_time(state.last_edge_time),
            "last_success_monotonic_reference": success_wall_reference,
            "last_published_at": self._encode_time(state.last_published_at),
            "last_sequence": state.last_sequence,
            "updated_at": format_utc(utc_now()),
        }
        statement = sqlite_insert(point_state_table).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[point_state_table.c.point_id],
            set_={key: value for key, value in values.items() if key != "point_id"},
        )
        with self.engine.begin() as connection:
            connection.execute(statement)

    def load_point_states(self) -> dict[str, PointRuntimeState]:
        """Restore state and rebuild a process-local monotonic reference."""
        now_wall = time.time()
        now_monotonic = time.monotonic()
        states: dict[str, PointRuntimeState] = {}
        with self.engine.connect() as connection:
            rows = connection.execute(select(point_state_table)).all()
        for row in rows:
            mapping = row._mapping
            wall_reference = mapping["last_success_monotonic_reference"]
            success_monotonic = None
            if wall_reference is not None:
                age = max(0.0, now_wall - float(wall_reference))
                success_monotonic = now_monotonic - age
            quality = mapping["last_quality"]
            states[str(mapping["point_id"])] = PointRuntimeState(
                point_id=str(mapping["point_id"]),
                last_value=self._decode_value(mapping["last_value"]),
                last_quality=None if quality is None else QualityCode(str(quality)),
                last_source_time=self._decode_time(mapping["last_source_time"]),
                last_edge_time=self._decode_time(mapping["last_edge_time"]),
                last_success_monotonic=success_monotonic,
                last_published_at=self._decode_time(mapping["last_published_at"]),
                last_sequence=mapping["last_sequence"],
            )
        return states

    def save_config_snapshot(
        self,
        *,
        config_version: int,
        schema_version: str,
        config_json: str,
        checksum: str,
    ) -> None:
        """Persist an immutable last-known-good configuration snapshot."""
        with self.engine.begin() as connection:
            existing = connection.execute(
                select(
                    config_snapshot_table.c.checksum,
                    config_snapshot_table.c.config_json,
                ).where(config_snapshot_table.c.config_version == config_version)
            ).first()
            if existing is not None:
                if existing.checksum != checksum or existing.config_json != config_json:
                    raise ConfigSnapshotConflict(
                        f"config_version {config_version} already has different content"
                    )
                return
            connection.execute(
                config_snapshot_table.insert().values(
                    config_version=config_version,
                    schema_version=schema_version,
                    config_json=config_json,
                    checksum=checksum,
                    applied_at=format_utc(utc_now()),
                    status="APPLIED",
                    error=None,
                )
            )

    def sequence_counter(self) -> int:
        """Return the durable Edge-global sequence counter."""
        with self.engine.connect() as connection:
            return int(
                connection.execute(
                    select(node_state_table.c.sequence_counter).where(
                        node_state_table.c.edge_node_id == self.edge_node_id
                    )
                ).scalar_one()
            )

    def status_counts(self) -> dict[str, int]:
        """Return Outbox counts grouped by state."""
        counts = {status: 0 for status in ("PENDING", "SENDING", "SENT", "FAILED", "DEAD")}
        with self.engine.connect() as connection:
            rows = connection.exec_driver_sql(
                "SELECT status, COUNT(*) FROM outbox GROUP BY status"
            ).all()
        for status, count in rows:
            counts[str(status)] = int(count)
        return counts

    def mark_clean_shutdown(self) -> None:
        """Persist a clean Agent shutdown marker."""
        with self.engine.begin() as connection:
            connection.execute(
                update(node_state_table)
                .where(node_state_table.c.edge_node_id == self.edge_node_id)
                .values(last_clean_shutdown=True, updated_at=format_utc(utc_now()))
            )

    def close(self) -> None:
        """Release pooled SQLite connections."""
        self.engine.dispose()

    @staticmethod
    def _message_from_mapping(mapping: Any) -> OutboxMessage:
        return OutboxMessage(
            id=int(mapping["id"]),
            message_id=str(mapping["message_id"]),
            message_type=str(mapping["message_type"]),
            topic=str(mapping["topic"]),
            payload=bytes(mapping["payload"]),
            payload_size=int(mapping["payload_size"]),
            qos=int(mapping["qos"]),
            retain=bool(mapping["retain"]),
            retry_count=int(mapping["retry_count"]),
        )

    @staticmethod
    def _encode_time(value: datetime | None) -> str | None:
        return None if value is None else format_utc(value)

    @staticmethod
    def _decode_time(value: str | None) -> datetime | None:
        if value is None:
            return None
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)

    @staticmethod
    def _encode_value(value: Any) -> str:
        def default(item: Any) -> Any:
            if isinstance(item, bytes):
                return {"__bytes__": base64.b64encode(item).decode("ascii")}
            if isinstance(item, datetime):
                return {"__datetime__": format_utc(item)}
            raise TypeError(f"unsupported state value: {type(item).__name__}")

        return json.dumps(value, ensure_ascii=False, default=default)

    @staticmethod
    def _decode_value(value: str | None) -> Any:
        if value is None:
            return None

        def object_hook(item: dict[str, Any]) -> Any:
            if set(item) == {"__bytes__"}:
                return base64.b64decode(item["__bytes__"])
            if set(item) == {"__datetime__"}:
                return datetime.fromisoformat(
                    str(item["__datetime__"]).replace("Z", "+00:00")
                ).astimezone(UTC)
            return item

        return json.loads(value, object_hook=object_hook)
