"""Read-only PT100 Modbus TCP snapshot adapted from the field SmartOps reader.

The read/connect/close and register scaling flow comes from
smartops-runtime/smartops/modbus_pt100.py. Device mapping stays private.
"""

from __future__ import annotations

from inspect import signature
from typing import Any


def read_pt100_temperatures(
    *,
    host: str,
    port: int,
    slave_id: int,
    register_start: int = 0,
    channel_count: int = 4,
    scale: float = 0.1,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Read one contiguous bank of input registers and return raw and scaled values."""
    if not 1 <= channel_count <= 125:
        raise ValueError("channel_count must be between 1 and 125")
    if not 0 <= register_start <= 65535 - channel_count + 1:
        raise ValueError("register range is outside Modbus address space")

    from pymodbus.client import ModbusTcpClient

    client = ModbusTcpClient(host, port=port, timeout=timeout)
    try:
        if not client.connect():
            raise ConnectionError("PT100 Modbus connection failed")
        parameters = signature(client.read_input_registers).parameters
        identity_arg = next(
            (name for name in ("device_id", "slave", "unit") if name in parameters), None
        )
        if identity_arg is None:
            raise TypeError("Unsupported pymodbus read_input_registers signature")
        response = client.read_input_registers(
            address=register_start,
            count=channel_count,
            **{identity_arg: slave_id},
        )
        if response.isError():
            raise OSError("PT100 Modbus read failed")
        raw_values = list(response.registers)
        if len(raw_values) != channel_count:
            raise OSError("PT100 Modbus response length mismatch")
        return {
            "register_start": register_start,
            "channel_count": channel_count,
            "scale": scale,
            "raw_values": raw_values,
            "temperatures": [value * scale for value in raw_values],
        }
    finally:
        client.close()
