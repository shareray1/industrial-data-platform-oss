# 配置Schema

本目录将保存IDP配置的机器可读Schema。V1实现时以Pydantic v2模型为运行时权威，并导出JSON Schema用于编辑器、控制面和CI校验。

## 规则

- 每个已发布Schema必须具有明确的`schema_version`；
- 兼容性变化使用SemVer表达；
- 已发布Schema不可原地修改；
- Pydantic模型和导出的JSON Schema必须由自动测试验证一致；
- 未知字段默认拒绝，避免拼写错误被静默忽略；
- Secret字段只接受`secret://`引用；
- 生产配置不得使用示例默认凭证；
- Schema校验成功不代表设备地址有效，驱动仍必须执行语义校验。

## 兼容性

- Patch：文档或不改变校验结果的修正；
- Minor：向后兼容的新可选字段或枚举能力；
- Major：删除字段、改变默认行为、收紧既有合法输入或改变消息语义。

发生Major变化时必须提供迁移说明、回滚方式和对应ADR。

## 当前版本

`edge-config-v1.schema.json`由`EdgeRuntimeConfig`自动导出，禁止手工修改生成文件：

- 当前`schema_version`：`1.1.0`；
- 1.1新增`commands`、三种AccessMode和`write_policy`；
- 1.0只读配置需要将`schema_version`改为1.1.0，其他既有字段保持兼容。

```bash
uv run python -m idp_config.schema config/schemas/edge-config-v1.schema.json
```

CI必须重新生成并与Git内容比较，防止Pydantic模型和JSON Schema漂移。

## 计划中的Schema

- Platform与Edge节点配置；
- MQTT客户端与TLS配置；
- OPC UA Server配置；
- Device与Point配置；
- Modbus、Siemens S7及OPC UA Client驱动配置；
- 真实协议写入地址、回读、联锁和审批策略；
- 发布策略、Outbox与容量阈值配置。
