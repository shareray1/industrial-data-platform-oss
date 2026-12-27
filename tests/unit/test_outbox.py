"""SQLite sequence, Outbox and point-state reliability tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from idp_domain import QualityCode
from idp_edge_agent.normalizer import PointRuntimeState
from idp_edge_agent.outbox import (
    ConfigSnapshotConflict,
    EdgeStore,
    PayloadTooLarge,
)
from sqlalchemy.exc import DatabaseError

from tests.conftest import make_pending


def make_store(tmp_path, *, max_payload_bytes: int = 262_144) -> EdgeStore:
    return EdgeStore(
        tmp_path / "edge.db",
        edge_node_id="test-edge",
        software_version="0.1.0",
        config_version=1,
        max_payload_bytes=max_payload_bytes,
    )


def test_sqlite_pragmas_and_global_sequence_survive_restart(tmp_path) -> None:
    store = make_store(tmp_path)
    with store.engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar_one() == "wal"
        assert connection.exec_driver_sql("PRAGMA synchronous").scalar_one() == 1
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
    first = store.commit_telemetry_batch([make_pending(point_id="P1")])
    second = store.commit_telemetry_batch(
        [make_pending(point_id="P2"), make_pending(point_id="P3")]
    )
    assert [sample.sequence for sample in first.samples] == [1]
    assert [sample.sequence for sample in second.samples] == [2, 3]
    assert store.sequence_counter() == 3
    store.close()

    reopened = make_store(tmp_path)
    third = reopened.commit_telemetry_batch([make_pending(point_id="P4")])
    assert third.samples[0].sequence == 4
    reopened.close()


def test_sequence_and_outbox_insert_roll_back_together(tmp_path) -> None:
    store = make_store(tmp_path)
    with store.engine.begin() as connection:
        connection.exec_driver_sql(
            """
            CREATE TRIGGER reject_outbox
            BEFORE INSERT ON outbox
            BEGIN
              SELECT RAISE(FAIL, 'blocked');
            END
            """
        )
    with pytest.raises(DatabaseError):
        store.commit_telemetry_batch([make_pending()])
    assert store.sequence_counter() == 0
    assert store.status_counts()["PENDING"] == 0
    with store.engine.begin() as connection:
        connection.exec_driver_sql("DROP TRIGGER reject_outbox")
    assert store.commit_telemetry_batch([make_pending()]).samples[0].sequence == 1


def test_claim_failure_retry_sent_and_cleanup(tmp_path) -> None:
    store = make_store(tmp_path)
    committed = store.commit_telemetry_batch([make_pending()])
    claimed = store.claim_next()
    assert claimed is not None
    assert claimed.id == committed.message.id
    retry_at = datetime(2026, 7, 30, 1, tzinfo=UTC)
    store.mark_failed(claimed.id, error_code="TEST_FAILURE", retry_at=retry_at)
    assert store.claim_next(now=retry_at - timedelta(seconds=1)) is None
    retried = store.claim_next(now=retry_at)
    assert retried is not None
    assert retried.retry_count == 1
    old_sent_at = datetime(2026, 7, 30, 2, tzinfo=UTC)
    store.mark_sent(retried.id, sent_at=old_sent_at)
    assert store.status_counts()["SENT"] == 1
    deleted = store.cleanup_sent(
        retention_seconds=3600,
        limit=10,
        now=old_sent_at + timedelta(hours=2),
    )
    assert deleted == 1
    assert store.status_counts()["SENT"] == 0


def test_sending_rows_are_recovered_after_restart(tmp_path) -> None:
    store = make_store(tmp_path)
    store.commit_telemetry_batch([make_pending()])
    first_claim = store.claim_next()
    assert first_claim is not None
    store.close()

    reopened = make_store(tmp_path)
    recovered = reopened.claim_next()
    assert recovered is not None
    assert recovered.message_id == first_claim.message_id


def test_point_state_round_trip_rebuilds_monotonic_reference(tmp_path) -> None:
    store = make_store(tmp_path)
    observed = datetime(2026, 7, 30, tzinfo=UTC)
    state = PointRuntimeState(
        point_id="P1",
        last_value=b"\x01\x02",
        last_quality=QualityCode.GOOD,
        last_source_time=observed,
        last_edge_time=observed,
        last_success_monotonic=100.0,
        last_published_at=observed,
        last_sequence=9,
    )
    store.save_point_state(state)
    restored = store.load_point_states()["P1"]
    assert restored.last_value == b"\x01\x02"
    assert restored.last_quality is QualityCode.GOOD
    assert restored.last_source_time == observed
    assert restored.last_sequence == 9
    assert restored.last_success_monotonic is not None


def test_payload_limit_rolls_back_sequence(tmp_path) -> None:
    store = make_store(tmp_path, max_payload_bytes=128)
    with pytest.raises(PayloadTooLarge):
        store.commit_telemetry_batch([make_pending(value="x" * 1000)])
    assert store.sequence_counter() == 0


def test_config_snapshot_is_immutable(tmp_path) -> None:
    store = make_store(tmp_path)
    store.save_config_snapshot(
        config_version=1,
        schema_version="1.0.0",
        config_json='{"version":1}',
        checksum="a" * 64,
    )
    store.save_config_snapshot(
        config_version=1,
        schema_version="1.0.0",
        config_json='{"version":1}',
        checksum="a" * 64,
    )
    with pytest.raises(ConfigSnapshotConflict):
        store.save_config_snapshot(
            config_version=1,
            schema_version="1.0.0",
            config_json='{"version":1,"changed":true}',
            checksum="b" * 64,
        )
