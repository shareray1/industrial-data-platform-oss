# IDP OPC UA Gateway · Community

This is the sanitized C++20 `open62541` gateway from the IDP project. It exposes a read-only, certificate-authenticated OPC UA address space from a canonical JSON snapshot. The optional local push listener is disabled unless `--push-port` is supplied.

## Build

Requires CMake 3.24+, `open62541` 1.5.6 with secure policies, and `nlohmann_json` 3.11+. The HTTP source additionally requires libcurl.

```bash
cmake -S apps/opcua_open62541_gateway -B build/opcua-gateway \
  -DIDP_ENABLE_HTTP_SOURCE=OFF \
  -DCMAKE_PREFIX_PATH="<open62541-prefix>;<nlohmann-json-prefix>"
cmake --build build/opcua-gateway
```

For the file-source example, generate a **local test certificate and key** outside the repository. The certificate's URI SAN should match `urn:idp:community:opcua:server`. Then run:

```bash
build/opcua-gateway/idp-opcua-open62541 \
  --certificate /path/to/server.pem \
  --private-key /path/to/server-key.pem \
  --trust-certificate /path/to/client.pem \
  --snapshot-file apps/opcua_open62541_gateway/examples/canonical.json \
  --listen-address 127.0.0.1 --port 4940 --expected-points 1
```

The included JSON is synthetic and intentionally becomes stale if it is not updated. No production endpoint, site identity, credential, or certificate is included. To use HTTP snapshots, build with `IDP_ENABLE_HTTP_SOURCE=ON` and configure `--api-url` explicitly. The gateway does not write to a PLC.

Run the certificate-authenticated loopback test after building:

```bash
uv run python tests/manual/smoke_opcua_gateway.py \
  --binary build/opcua-gateway/idp-opcua-open62541
```

This public adaptation has been compiled on macOS with both file and HTTP source options. The loopback test reads the synthetic value `21.5` through an independent asyncua client with certificate identity. Field deployment and Windows build remain unverified for this public version.
