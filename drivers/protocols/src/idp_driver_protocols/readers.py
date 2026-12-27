"""Read-only adapters using upstream protocol clients."""

import asyncio
import json
import time
from typing import Any

from idp_domain import Device, Point, ValueType
from idp_driver_base import (
    DeviceDriver,
    DriverHealth,
    DriverIssue,
    DriverManifest,
    IssueScope,
    RawDriverSample,
    ReadBatchResult,
    ValidationResult,
)

from .pt100 import read_pt100_temperatures


class ReadOnlyReader(DeviceDriver):
    protocol = ""

    @classmethod
    def manifest(cls) -> DriverManifest:
        return DriverManifest(
            driver_id=cls.protocol,
            driver_version="0.1.0",
            supported_value_types=set(ValueType),
            supports_batch_read=True,
            supports_subscription=False,
            supports_source_timestamp=False,
            supports_write=False,
            max_batch_points=1000,
            minimum_poll_interval_ms=100,
        )

    @classmethod
    def validate_config(cls, device: Device, points: list[Point]) -> ValidationResult:
        issues = []
        for point in points:
            try:
                cls.parse_address(point.address)
            except (ValueError, TypeError):
                issues.append(
                    DriverIssue(
                        code="BAD_ADDRESS",
                        message="Invalid protocol address",
                        scope=IssueScope.POINT,
                        device_id=device.device_id,
                        point_id=point.point_id,
                        retryable=False,
                    )
                )
        return ValidationResult(valid=not issues, issues=issues)

    @staticmethod
    def parse_address(address: str) -> Any:
        raise NotImplementedError

    def health(self) -> DriverHealth:
        return DriverHealth(
            connected=getattr(self, "_connected", False),
            status="connected" if getattr(self, "_connected", False) else "disconnected",
        )

    async def read_batch(self, points: list[Point]) -> ReadBatchResult:
        start = time.monotonic()
        samples, issues = [], []
        for point in points:
            try:
                value = await self.read_point(point)
                samples.append(RawDriverSample(point_id=point.point_id, raw_value=value))
            except Exception:
                issues.append(
                    DriverIssue(
                        code="READ_FAILED",
                        message="Protocol read failed",
                        scope=IssueScope.POINT,
                        device_id=self.device.device_id,
                        point_id=point.point_id,
                        retryable=True,
                    )
                )
        return ReadBatchResult(
            samples=samples, issues=issues, duration_ms=(time.monotonic() - start) * 1000
        )

    async def read_point(self, point: Point) -> Any:
        raise NotImplementedError


class OpcUaReader(ReadOnlyReader):
    protocol = "opcua"

    @staticmethod
    def parse_address(address: str) -> str:
        if not address.startswith(("ns=", "nsu=", "i=", "s=")):
            raise ValueError("Expected OPC UA NodeId")
        return address

    async def connect(self) -> None:
        from asyncua import Client

        self.client = Client(self.device.connection["endpoint"], timeout=5)
        security = self.device.connection.get("security_string")
        if security:
            await self.client.set_security_string(security)
        await self.client.connect()
        self._connected = True

    async def read_point(self, point: Point) -> Any:
        return await self.client.get_node(self.parse_address(point.address)).read_value()

    async def disconnect(self) -> None:
        if getattr(self, "_connected", False):
            await self.client.disconnect()
        self._connected = False


class ModbusTcpReader(ReadOnlyReader):
    protocol = "modbus_tcp"

    @staticmethod
    def parse_address(address: str) -> tuple[str, int]:
        kind, number = address.split(":")
        reg = int(number)
        if kind not in {"input", "holding"} or not 0 <= reg <= 65535:
            raise ValueError("Expected input:0 or holding:0")
        return kind, reg

    async def connect(self) -> None:
        from pymodbus.client import AsyncModbusTcpClient

        c = self.device.connection
        self.client = AsyncModbusTcpClient(c["host"], port=int(c.get("port", 502)), timeout=5)
        self._connected = await self.client.connect()
        if not self._connected:
            raise ConnectionError("Modbus connection failed")

    async def read_point(self, point: Point) -> int:
        kind, address = self.parse_address(point.address)
        method = (
            self.client.read_input_registers
            if kind == "input"
            else self.client.read_holding_registers
        )
        response = await method(
            address, count=1, device_id=int(self.device.connection.get("device_id", 1))
        )
        if response.isError():
            raise OSError("Modbus exception")
        return int(response.registers[0])

    async def disconnect(self) -> None:
        if getattr(self, "client", None):
            self.client.close()
        self._connected = False


class Pt100Reader(ReadOnlyReader):
    """One snapshot per read using the field PT100 input-register workflow."""

    protocol = "modbus_pt100"

    @staticmethod
    def parse_address(address: str) -> tuple[str, int]:
        kind, register = ModbusTcpReader.parse_address(address)
        if kind != "input":
            raise ValueError("PT100 points must use input registers")
        return kind, register

    def _read_options(self) -> dict[str, Any]:
        c = self.device.connection
        return {
            "host": str(c["host"]),
            "port": int(c.get("port", 502)),
            "slave_id": int(c.get("slave_id", 1)),
            "register_start": int(c.get("register_start", 0)),
            "channel_count": int(c.get("channel_count", 4)),
            "scale": float(c.get("scale", 0.1)),
            "timeout": float(c.get("timeout", 5)),
        }

    async def connect(self) -> None:
        # Worker readiness must prove a real device read, not just a socket open.
        await asyncio.to_thread(read_pt100_temperatures, **self._read_options())
        self._connected = True

    async def read_batch(self, points: list[Point]) -> ReadBatchResult:
        start = time.monotonic()
        try:
            snapshot = await asyncio.to_thread(read_pt100_temperatures, **self._read_options())
        except (ConnectionError, OSError, TimeoutError):
            self._connected = False
            return ReadBatchResult(
                samples=[],
                issues=[
                    DriverIssue(
                        code="BAD_COMMUNICATION",
                        message="PT100 snapshot read failed",
                        scope=IssueScope.POINT,
                        device_id=self.device.device_id,
                        point_id=point.point_id,
                        retryable=True,
                    )
                    for point in points
                ],
                duration_ms=(time.monotonic() - start) * 1000,
            )
        self._connected = True
        first = snapshot["register_start"]
        values = snapshot["temperatures"]
        samples: list[RawDriverSample] = []
        issues: list[DriverIssue] = []
        for point in points:
            try:
                _, address = self.parse_address(point.address)
                index = address - first
                if index < 0 or index >= len(values):
                    raise ValueError("Point outside configured PT100 channel bank")
                samples.append(RawDriverSample(point_id=point.point_id, raw_value=values[index]))
            except (ValueError, TypeError):
                issues.append(
                    DriverIssue(
                        code="BAD_ADDRESS",
                        message="Invalid PT100 input register",
                        scope=IssueScope.POINT,
                        device_id=self.device.device_id,
                        point_id=point.point_id,
                        retryable=False,
                    )
                )
        return ReadBatchResult(
            samples=samples, issues=issues, duration_ms=(time.monotonic() - start) * 1000
        )

    async def disconnect(self) -> None:
        self._connected = False


class MqttReader(ReadOnlyReader):
    protocol = "mqtt"

    @staticmethod
    def parse_address(address: str) -> str:
        if not address or "#" in address or "+" in address:
            raise ValueError("Expected an exact MQTT topic")
        return address

    async def connect(self) -> None:
        import paho.mqtt.client as mqtt

        self.values: dict[str, tuple[Any, float]] = {}
        self.ready = asyncio.Event()
        loop = asyncio.get_running_loop()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

        def connected(client: Any, userdata: Any, flags: Any, reason: Any, properties: Any) -> None:
            if not reason.is_failure:
                for point in self.points:
                    client.subscribe(self.parse_address(point.address))
                loop.call_soon_threadsafe(self.ready.set)

        def message(client: Any, userdata: Any, msg: Any) -> None:
            try:
                value = json.loads(msg.payload)
            except (ValueError, UnicodeDecodeError):
                return
            loop.call_soon_threadsafe(self.values.__setitem__, msg.topic, (value, time.monotonic()))

        self.client.on_connect = connected
        self.client.on_message = message
        c = self.device.connection
        if c.get("tls"):
            self.client.tls_set(ca_certs=c.get("ca_file"))
        await asyncio.to_thread(self.client.connect, c["host"], int(c.get("port", 1883)), 30)
        self.client.loop_start()
        try:
            await asyncio.wait_for(self.ready.wait(), 5)
        except TimeoutError:
            await self.disconnect()
            raise
        self._connected = True

    async def read_point(self, point: Point) -> Any:
        value, received = self.values[self.parse_address(point.address)]
        if (time.monotonic() - received) * 1000 > point.stale_after_ms:
            raise TimeoutError("MQTT sample is stale")
        return value

    async def disconnect(self) -> None:
        if getattr(self, "client", None):
            self.client.disconnect()
            self.client.loop_stop()
        self._connected = False
