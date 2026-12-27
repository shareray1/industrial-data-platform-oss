"""Mock Driver value and fault-mode tests."""

from __future__ import annotations

import pytest
from idp_domain import AccessMode, CommandKind, ValueType, WritePolicy
from idp_driver_base import DriverWriteRequest, FatalDriverError, UnsupportedOperation
from idp_driver_mock import MockDriver

from tests.conftest import make_device, make_point


@pytest.mark.asyncio
async def test_mock_value_modes_are_deterministic() -> None:
    device = make_device()
    points = [
        make_point(
            point_id="TEST.DEVICE01.CONSTANT",
            mode="constant",
            value=12.5,
        ),
        make_point(
            point_id="TEST.DEVICE01.COUNTER",
            mode="counter",
            value=10,
            driver_options={"mode": "counter", "value": 10, "step": 2},
        ),
        make_point(
            point_id="TEST.DEVICE01.TOGGLE",
            value_type=ValueType.BOOLEAN,
            mode="boolean_toggle",
            value=False,
        ),
        make_point(
            point_id="TEST.DEVICE01.RANDOM",
            mode="random",
            driver_options={
                "mode": "random",
                "seed": 7,
                "minimum": 1,
                "maximum": 2,
            },
        ),
        make_point(
            point_id="TEST.DEVICE01.SINE",
            mode="sine",
            driver_options={
                "mode": "sine",
                "center": 5,
                "amplitude": 1,
                "period_reads": 4,
            },
        ),
    ]
    driver = MockDriver(device, points)
    assert driver.validate_config(device, points).valid
    await driver.connect()
    first = await driver.read_batch(points)
    second = await driver.read_batch(points)
    assert first.samples[0].raw_value == 12.5
    assert first.samples[1].raw_value == 12
    assert second.samples[1].raw_value == 14
    assert first.samples[2].raw_value is True
    assert second.samples[2].raw_value is False
    assert first.samples[3].raw_value == pytest.approx(1.3238327648)
    assert first.samples[4].raw_value == pytest.approx(6)
    assert driver.health().connected
    await driver.disconnect()
    assert not driver.health().connected


@pytest.mark.asyncio
async def test_mock_partial_failure_keeps_good_points() -> None:
    device = make_device()
    good = make_point(point_id="TEST.DEVICE01.GOOD")
    modes = ["timeout", "communication_error", "bad_address", "partial_failure", "stale"]
    faults = [
        make_point(point_id=f"TEST.DEVICE01.FAULT{index}", mode=mode)
        for index, mode in enumerate(modes)
    ]
    driver = MockDriver(device, [good, *faults])
    await driver.connect()
    result = await driver.read_batch([good, *faults])
    assert [sample.point_id for sample in result.samples] == [good.point_id]
    assert {issue.code for issue in result.issues} == {
        "BAD_TIMEOUT",
        "BAD_COMMUNICATION",
        "BAD_ADDRESS",
        "BAD_DATA_TYPE",
    }


@pytest.mark.asyncio
async def test_mock_read_only_and_fatal_crash() -> None:
    device = make_device()
    crash = make_point(point_id="TEST.DEVICE01.CRASH", mode="crash")
    driver = MockDriver(device, [crash])
    await driver.connect()
    with pytest.raises(FatalDriverError):
        await driver.read_batch([crash])
    write = await driver.write_batch(
        [
            DriverWriteRequest(
                command_id="00000000-0000-0000-0000-000000000001",
                point_id=crash.point_id,
                requested_value=1,
            )
        ]
    )
    assert write.results[0].code == "WRITE_ACCESS_DENIED"
    subscription = driver.subscribe([])
    with pytest.raises(UnsupportedOperation):
        await anext(subscription)


def test_mock_configuration_validation() -> None:
    device = make_device()
    wrong_address = make_point(address="not-mock")
    bad_mode = make_point(
        point_id="TEST.DEVICE01.BADMODE",
        driver_options={"mode": "unknown"},
    )
    validation = MockDriver.validate_config(device, [wrong_address, bad_mode])
    assert not validation.valid
    assert {issue.code for issue in validation.issues} == {
        "BAD_ADDRESS",
        "BAD_CONFIGURATION",
    }


@pytest.mark.asyncio
async def test_mock_controlled_write_and_readback_modes() -> None:
    device = make_device()
    policy = WritePolicy(minimum=20, maximum=100, readback_tolerance=0.05)
    success = make_point(
        point_id="TEST.DEVICE01.SETPOINT",
        access=AccessMode.READ_WRITE,
        write_policy=policy,
        driver_options={"mode": "constant", "value": 50, "write_mode": "success"},
    )
    mismatch = make_point(
        point_id="TEST.DEVICE01.MISMATCH",
        access=AccessMode.READ_WRITE,
        write_policy=policy,
        driver_options={
            "mode": "constant",
            "value": 50,
            "write_mode": "verify_mismatch",
            "readback_offset": 1,
        },
    )
    driver = MockDriver(device, [success, mismatch])
    await driver.connect()
    result = await driver.write_batch(
        [
            DriverWriteRequest(
                command_id="00000000-0000-0000-0000-000000000002",
                point_id=success.point_id,
                requested_value=52.5,
                expected_current_value=50,
                command_kind=CommandKind.SET_VALUE,
                readback_tolerance=0.05,
            ),
            DriverWriteRequest(
                command_id="00000000-0000-0000-0000-000000000003",
                point_id=mismatch.point_id,
                requested_value=52.5,
                expected_current_value=50,
                command_kind=CommandKind.SET_VALUE,
                readback_tolerance=0.05,
            ),
        ]
    )
    assert result.results[0].success
    assert result.results[0].readback_value == 52.5
    assert not result.results[1].success
    assert result.results[1].code == "READBACK_MISMATCH"
    readback = await driver.read_batch([success])
    assert readback.samples[0].raw_value == 52.5
    stale_precondition = await driver.write_batch(
        [
            DriverWriteRequest(
                command_id="00000000-0000-0000-0000-000000000005",
                point_id=success.point_id,
                requested_value=54.0,
                expected_current_value=50.0,
                readback_tolerance=0.05,
            )
        ]
    )
    assert stale_precondition.results[0].code == "EXPECTED_VALUE_MISMATCH"
    assert (await driver.read_batch([success])).samples[0].raw_value == 52.5
    assert MockDriver.manifest().supports_write
