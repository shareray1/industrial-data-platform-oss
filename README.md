# Industrial Data Platform

[中文](README.md) · [English](README.en.md)

### 从设备信号到生产决策的工业数据平台

**Industrial Data Platform（IDP）** 是面向制造现场的全栈工业数据系统。它把 PLC、仪表和外部数据源接入统一的数据链路，支撑设备监控、过程可视化、告警、历史趋势与现场交互。系统横跨边缘采集、实时服务、数据处理、中央 API 和 SmartOps Web 前端；各层按职责拆分，让实时展示、历史存储和设备控制分别运行。

*A full-stack industrial data platform spanning edge acquisition, OPC UA services, time-series pipelines, APIs, and operational dashboards.*

## 平台全貌

```mermaid
flowchart LR
    A[PLC / 仪表 / 外部数据源] --> B[边缘采集与质量处理]
    A --> C[独立设备交互]
    B --> D[OPC UA 实时服务]
    D --> E[中央 API / SmartOps 前端]
    D --> F[历史数据链路]
    F --> G[时序存储与聚合]
    G --> E
    C --> A
```

| 层次 | 完整项目中的职责 | 主要技术 |
| --- | --- | --- |
| 现场与边缘 | 多协议采集、点位标准化、质量判断、设备交互隔离 | Python、Modbus TCP、OPC UA、MQTT |
| 实时数据服务 | 为前端提供可核对来源和新鲜度的设备状态 | C++、open62541、OPC UA |
| 数据与后端 | API、持久队列、历史写入、时序聚合 | Python、FastAPI、NATS JetStream、Bento、PostgreSQL / TimescaleDB、SQL |
| 应用前端 | 设备监控、供水与冷冻数据、料仓重量、趋势与系统健康 | HTML、CSS、JavaScript、ECharts |
| 部署运维 | Windows / macOS 部署、健康检查与运行维护 | PowerShell、Python、配置文件 |

**架构原则：**实时值必须来自活动采集源；历史入库故障不能阻塞实时展示；设备交互有独立运行边界。平台呈现数据来源、质量和新鲜度，避免以缓存旧值冒充实时数据。

## 当前公开代码版本

本仓库是 IDP 的 **Community 公开代码发行版**，包含 Edge 核心、SmartOps 前端预览、C++ OPC UA 网关和部分协议接口。上面的平台全貌描述完整项目；下表说明此仓库中实际可获取的代码。

| 已在本仓库发布 | 当前状态 |
| --- | --- |
| 设备 Worker、调度、标准化、质量处理、事务 Outbox | 可运行，含自动化测试 |
| 受控命令策略、命令账本、写后回读 | Mock 演示，现场写入未开放 |
| [SmartOps Web 前端](web/smartops/) | 从现有前端迁入的脱敏只读页面；支持明确标记的本地示例数据，生产 API 未公开 |
| [C++ OPC UA 网关](apps/opcua_open62541_gateway/) | open62541 只读网关；macOS 本地构建与合成快照启动已验证，现场互通待验收 |
| PT100 Modbus 只读批量采集流程 | 从本地运行代码迁入；公开版完成模拟协议测试，尚待现场验收 |
| OPC UA、通用 Modbus TCP、MQTT 只读适配接口 | 原型实现，尚未复用现场验证版本 |

中央 API、生产数据链路、现场配置及设备控制部署仍在未公开项目中。公开版前端和网关各有独立运行说明，但**尚未组成可直接接入现场的完整生产发行版**。公开版测试结果不能替代现场验证。

## 快速体验

准备 Python 3.12 和 [uv](https://docs.astral.sh/uv/)：

```bash
uv sync --all-packages --locked
uv run pytest
uv run idp-edge --config config/examples/edge-mock.yaml --cycles 3 --data-dir .idp/runtime
```

该示例使用模拟设备，不连接现场 PLC；设备写入默认关闭。协议地址与配置格式见 [`config/examples/`](config/examples/)。

## 技术栈与发布边界

完整项目使用 **Python、C++、JavaScript、HTML/CSS、SQL 和 PowerShell**。本仓库现已包含 Python Edge、C++ 网关和 JavaScript/HTML/CSS 前端；SQL、PowerShell 及生产级集成脚本仍待逐项整理发布。开放组件以仓库文件和测试结果为准。

## 许可

本仓库当前版本采用 [PolyForm Noncommercial License 1.0.0](LICENSE)，允许按许可证进行非商用使用；商用须另行取得授权。本版本属于源码可见的 Community 发行版，不属于 OSI 定义的开源软件。未公开组件不受本仓库许可证覆盖。此前公开版本曾以 Apache License 2.0 发布；重建仓库历史不能撤销那些版本已经授予的许可。
