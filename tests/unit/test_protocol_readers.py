from types import SimpleNamespace

import pytest
from idp_driver_protocols import (
    ModbusTcpReader,
    MqttReader,
    OpcUaReader,
    Pt100Reader,
    read_pt100_temperatures,
)

from tests.conftest import make_device, make_point


@pytest.mark.parametrize(
    ("reader", "address", "parsed"),
    [
        (ModbusTcpReader, "input:0", ("input", 0)),
        (ModbusTcpReader, "holding:12", ("holding", 12)),
        (OpcUaReader, "ns=2;s=Demo.Temperature", "ns=2;s=Demo.Temperature"),
        (MqttReader, "demo/temperature", "demo/temperature"),
    ],
)
def test_addresses(reader, address, parsed):
    assert reader.parse_address(address) == parsed
    assert reader.manifest().supports_write is False


@pytest.mark.parametrize(
    ("reader", "address"),
    [(ModbusTcpReader, "input:65536"), (OpcUaReader, "invalid"), (MqttReader, "demo/#")],
)
def test_invalid_addresses(reader, address):
    with pytest.raises(ValueError):
        reader.parse_address(address)


def test_field_pt100_snapshot_reads_one_bank_and_closes(monkeypatch):
    from pymodbus import client as modbus_client

    calls = []

    class FakeClient:
        def __init__(self, host, *, port, timeout):
            calls.append(("open", host, port, timeout))

        def connect(self):
            return True

        def read_input_registers(self, address, *, count, device_id):
            calls.append(("read", address, count, device_id))
            return SimpleNamespace(isError=lambda: False, registers=[172, 181, 193, 205])

        def close(self):
            calls.append(("close",))

    monkeypatch.setattr(modbus_client, "ModbusTcpClient", FakeClient)
    snapshot = read_pt100_temperatures(host="localhost", port=502, slave_id=7)
    assert snapshot["temperatures"] == [17.2, 18.1, 19.3, 20.5]
    assert calls == [("open", "localhost", 502, 5.0), ("read", 0, 4, 7), ("close",)]


@pytest.mark.asyncio
async def test_pt100_worker_driver_uses_field_snapshot_and_point_mapping(monkeypatch):
    from idp_driver_protocols import readers

    calls = []

    def fake_snapshot(**options):
        calls.append(options)
        return {"register_start": 10, "temperatures": [17.2, 18.1]}

    monkeypatch.setattr(readers, "read_pt100_temperatures", fake_snapshot)
    device = make_device().model_copy(
        update={
            "driver_type": "modbus_pt100",
            "connection": {"host": "localhost", "register_start": 10, "channel_count": 2},
        }
    )
    points = [make_point(point_id=f"TEST.DEVICE01.T{i}", address=f"input:{i}") for i in (10, 11)]
    reader = Pt100Reader(device, points)
    await reader.connect()
    result = await reader.read_batch(points)
    await reader.disconnect()
    assert [sample.raw_value for sample in result.samples] == [17.2, 18.1]
    assert result.issues == []
    assert len(calls) == 2
    assert reader.health().connected is False


@pytest.mark.asyncio
async def test_pt100_read_failure_returns_bad_communication_without_old_values(monkeypatch):
    from idp_driver_protocols import readers

    calls = 0

    def fake_snapshot(**_options):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"register_start": 0, "temperatures": [17.2]}
        raise ConnectionError("offline")

    monkeypatch.setattr(readers, "read_pt100_temperatures", fake_snapshot)
    device = make_device().model_copy(
        update={
            "driver_type": "modbus_pt100",
            "connection": {"host": "localhost", "channel_count": 1},
        }
    )
    point = make_point(address="input:0")
    reader = Pt100Reader(device, [point])
    await reader.connect()
    result = await reader.read_batch([point])
    assert result.samples == []
    assert [issue.code for issue in result.issues] == ["BAD_COMMUNICATION"]
    assert reader.health().connected is False
