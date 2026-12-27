# Industrial Data Platform

[中文](README.md) · [English](README.en.md)

### From machine signals to operational decisions

**Industrial Data Platform (IDP)** is a full-stack industrial data system for manufacturing operations. It connects PLCs, instruments, and external data sources to support equipment monitoring, process visualization, alarms, historical trends, and controlled field interaction. Edge acquisition, real-time services, history processing, central APIs, and the SmartOps web application have distinct responsibilities.

## Platform architecture

```mermaid
flowchart LR
    A[PLCs / instruments / external sources] --> B[Edge acquisition and quality]
    A --> C[Isolated device interaction]
    B --> D[Real-time OPC UA service]
    D --> E[Central API / SmartOps web]
    D --> F[History pipeline]
    F --> G[Time-series storage and aggregation]
    G --> E
    C --> A
```

| Layer | Role in the full project | Main technologies |
| --- | --- | --- |
| Edge and field | Protocol acquisition, point normalization, quality, device interaction | Python, Modbus TCP, OPC UA, MQTT |
| Real-time service | Source-aware, freshness-aware device state | C++, open62541, OPC UA |
| Data and back end | APIs, durable messaging, history ingestion, aggregation | Python, FastAPI, NATS JetStream, Bento, PostgreSQL / TimescaleDB, SQL |
| Front end | Equipment, utilities, barrel weights, trends, and health dashboards | HTML, CSS, JavaScript, ECharts |
| Operations | Windows/macOS deployment and monitoring | PowerShell, Python, configuration |

Real-time values must come from an active acquisition source. Historical storage failures must not block the real-time display. Device interaction has its own operational boundary. Source, quality, and freshness are visible so cached values cannot silently appear as live data.

## What this public repository contains

This Community repository releases the Edge core, a SmartOps web preview, a C++ OPC UA gateway, and selected protocol interfaces. The architecture above describes the **full project**; the table below describes the **code actually available here**.

| Released here | Status |
| --- | --- |
| Device workers, scheduling, normalization, quality, transactional outbox | Runnable with automated tests |
| Controlled command policy, ledger, and readback | Mock demonstration; field writes are not enabled |
| [SmartOps web front end](web/smartops/) | Sanitized read-only pages adapted from the existing UI; explicitly labeled local sample data; production API not published |
| [C++ OPC UA gateway](apps/opcua_open62541_gateway/) | Read-only open62541 gateway; local macOS build and synthetic-snapshot startup verified; field interoperability pending |
| Read-only PT100 Modbus batch workflow | Adapted from local operational code; simulated protocol tests pass; separate field acceptance remains |
| OPC UA, generic Modbus TCP, MQTT read-only adapters | Prototypes; field-validated implementations have not yet been migrated |

The central API, production data pipeline, field configuration, and device-control deployment remain private. The public web and gateway components have separate run instructions, but **this repository is not yet a complete field-ready production distribution**. Public tests do not establish field acceptance.

## Quick start

Install Python 3.12 and [uv](https://docs.astral.sh/uv/):

```bash
uv sync --all-packages --locked
uv run pytest
uv run idp-edge --config config/examples/edge-mock.yaml --cycles 3 --data-dir .idp/runtime
```

The example uses Mock devices and does not connect to a field PLC. Device writes are disabled by default. See [`config/examples/`](config/examples/) for configuration examples.

## Languages and release scope

The full project uses **Python, C++, JavaScript, HTML/CSS, SQL, and PowerShell**. This repository now includes the Python Edge, C++ gateway, and JavaScript/HTML/CSS front end. SQL, PowerShell, and production integration scripts are being reviewed separately for publication.

## License

This version is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE). Commercial use requires a separate license. This is a source-available Community release, not OSI-defined open-source software. Unpublished components are outside this repository's license. Earlier public versions were released under Apache License 2.0; rebuilding the repository history does not revoke rights already granted for those versions.
