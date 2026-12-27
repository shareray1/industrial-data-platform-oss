# 协议地址示例

以下地址均为虚构示例。连接信息放在设备的 connection 字段，地址放在点位的 address 字段。

| driver_type | connection | address |
| --- | --- | --- |
| opcua | `{"endpoint":"opc.tcp://127.0.0.1:4840/demo"}` | `ns=2;s=Demo.Temperature` |
| modbus_tcp | `{"host":"127.0.0.1","port":5020,"device_id":1}` | `input:0` |
| mqtt | `{"host":"127.0.0.1","port":1883}` | `demo/temperature` |

OPC UA 需要对应节点和可信证书配置。Modbus 地址从零开始。MQTT 消息使用 JSON 数字或布尔值。
生产环境应配置认证、TLS 和网络访问控制。适配器拒绝设备写入。
