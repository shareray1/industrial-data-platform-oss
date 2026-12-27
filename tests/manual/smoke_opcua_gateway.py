"""Loopback certificate-authenticated smoke test for the Community gateway.

Run with ``uv run python tests/manual/smoke_opcua_gateway.py --binary PATH``.
Requires the native gateway, OpenSSL, and asyncua. No production endpoint is used.
"""

from __future__ import annotations

import argparse
import asyncio
import socket
import subprocess
import tempfile
from pathlib import Path

from asyncua import Client


def _certificate(folder: Path, role: str) -> None:
    uri = f"urn:idp:community:opcua:{role}"
    hostname = socket.gethostname()
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", f"/CN=IDP {role}",
            "-addext", f"subjectAltName=URI:{uri},DNS:localhost,DNS:{hostname},IP:127.0.0.1",
            "-keyout", str(folder / f"{role}-key.pem"),
            "-out", str(folder / f"{role}.pem"),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


async def smoke(binary: Path) -> None:
    fixture = Path(__file__).parents[2] / "apps/opcua_open62541_gateway/examples/canonical.json"
    with tempfile.TemporaryDirectory(prefix="idp-opcua-smoke-") as name:
        folder = Path(name)
        _certificate(folder, "server")
        _certificate(folder, "client")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        command = [
            str(binary.resolve()),
            "--certificate", str(folder / "server.pem"),
            "--private-key", str(folder / "server-key.pem"),
            "--trust-certificate", str(folder / "client.pem"),
            "--snapshot-file", str(fixture.resolve()),
            "--listen-address", "127.0.0.1",
            "--port", str(port),
            "--expected-points", "1",
        ]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            await asyncio.sleep(0.7)
            if process.poll() is not None:
                raise RuntimeError("gateway exited before client connection")
            client = Client(f"opc.tcp://127.0.0.1:{port}", timeout=3)
            client.application_uri = "urn:idp:community:opcua:client"
            await client.set_security_string(
                f"Basic256Sha256,SignAndEncrypt,{folder}/client.pem,"
                f"{folder}/client-key.pem,{folder}/server.pem"
            )
            await client.load_client_certificate(folder / "client.pem")
            await client.load_private_key(folder / "client-key.pem")
            await client.connect()
            try:
                namespace = await client.get_namespace_index("urn:idp:community:telemetry")
                node = client.get_node(
                    f"ns={namespace};s=IDP.Point.demo.device-01.temperature.Value"
                )
                value = await node.read_value()
                if value != 21.5:
                    raise AssertionError(f"unexpected synthetic value: {value!r}")
            finally:
                await client.disconnect()
            print("PASS: secure loopback OPC UA read returned synthetic value 21.5")
        finally:
            process.terminate()
            try:
                process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, required=True)
    arguments = parser.parse_args()
    asyncio.run(smoke(arguments.binary))
