# 身体事件总线契约 v0.1

状态：Draft · 契约 ID：`laap.body.event/v0.1` · 机器可读 Schema：[contracts/v0.1/body-event.schema.json](../../contracts/v0.1/body-event.schema.json)

## 1. 目标

把手机里发生的事,变成生命内核能理解、可授权、可审计的事件。总线是设备内的实时管道,不是长期记忆。

非目标:
- 不定义认知语义(注意力、情绪、意图由内核决定)
- 不做跨设备传输;出网走 LAAP Protocol
- 不保存 `secret` 事件的持久副本

## 2. 传输

v0.1 定义信封与语义,传输可替换:

| 阶段 | 传输 | 说明 |
|---|---|---|
| 第 0 期 | 本机 loopback WebSocket / Unix socket | `laapd-lite` 特权 App 提供 |
| 第 1 期 | Binder(AIDL)+ 内部队列 | `laapd` 系统服务提供 |

同一信封在两种传输下逐字段一致。Binder 侧的类型定义见 [docs/android-integration.md](../android-integration.md)。

## 3. 信封字段

| 字段 | 必填 | 类型 | 说明 |
|---|---|---|---|
| `schema` | 是 | 常量 | 固定 `laap.body.event/v0.1` |
| `event_id` | 是 | ULID | 26 位 Crockford base32,全局唯一,幂等键 |
| `seq` | 是 | 整数 | 同一 `(device_id, source)` 内单调递增,用于排序与丢包检测 |
| `ts_unix_ms` | 是 | 整数 | 墙上时间,毫秒 |
| `monotonic_ns` | 是 | 整数 | 开机以来纳秒,不受改时间影响 |
| `device_id` | 是 | 字符串 | 本机标识;第 0 期固定 `local` |
| `source` | 是 | 点分 ID | 例如 `android.notification`、`laapd.power` |
| `topic` | 是 | 枚举 | 见第 4 节 |
| `kind` | 是 | slug | 该主题下的事件种类,例如 `posted`、`battery_sampled` |
| `privacy` | 是 | 枚举 | `public` / `personal` / `sensitive` / `secret` |
| `importance` | 是 | 枚举 | `ambient` / `attention` / `interrupt` |
| `retention` | 是 | 枚举 | `ephemeral` / `short` / `session` / `durable` |
| `redaction` | 否 | 对象 | `state`: `none` / `metadata_only` / `withheld`,可带 `reason` |
| `consent_ref` | 否 | 字符串 | 本次事件依据的同意凭证 |
| `adapter` | 否 | 字符串 | 产出事件的适配器名,例如 `laapd-lite` |
| `trace_id` | 否 | 字符串或 null | 关联一次动作/任务的链路 |
| `payload` | 是 | 对象 | 事件内容,由 `topic` + `kind` 约定 |
| `ext` | 否 | 对象 | 扩展位;未知扩展字段消费者必须忽略 |

契约规则:`privacy = secret` 时 `retention` 必须是 `ephemeral`。

## 4. 主题与内容约定(v0.1)

| topic | 典型 kind | 默认隐私 | 默认重要度 | payload 约定 |
|---|---|---|---|---|
| `body.power` | `battery_sampled` | personal | ambient | `level_percent`, `charging`, 可选 `temperature_c` |
| `body.network` | `connectivity_changed` | personal | ambient | `transport`, `metered`, `online` |
| `body.thermal` | `thermal_changed` | personal | attention | `status` |
| `sense.screen` | `interactive_changed` / `foreground_changed` | personal | ambient | `interactive`;或 `package`(需同意) |
| `sense.notification` | `posted` / `removed` | sensitive | attention | `package`、`category`、`priority`、`ongoing`、`text_available`;正文默认不入事件 |
| `sense.location` | `location_sampled` | sensitive | ambient | `accuracy_m`, `lat`, `lng`(仅在授权与需要时) |
| `sense.audio` | `speech_started` / `transcript` | sensitive | attention | 默认只上元数据;原始音频不持久化 |
| `sense.motion` | `activity_changed` | personal | ambient | `activity` |
| `sense.time` | `time_changed` | public | ambient | `timezone` |
| `act.result` | `action_completed` | personal | attention | `action_id`、`capability`、`risk`、`status`、`consent_ref`、`error_code` |
| `life.state` | `state_changed` | public | attention | `state`: `active` / `reflex` / `suspended` / `disconnected`,`reason` |
| `system.boot` | `boot_completed` | public | attention | `boot_count` |

`act.result.status` 取值: `accepted` / `running` / `succeeded` / `failed` / `cancelled` / `denied` / `needs_user_action`,与 LAAP Protocol Result Frame 保持一致。

通知正文、位置坐标、语音转写等敏感内容,只有在对应感官同意生效、且事件被显式标注时才允许进入 `payload`。

## 5. 交付语义

- **采样类事件**(运动、电量、位置):`at-most-once`,可按主题合并(只保留最新),有最小间隔。
- **状态变化事件**(屏幕、网络、通知):`at-least-once`,消费者按 `event_id` 去重。
- **动作结果事件**:`at-least-once`,必须带 `action_id`,不允许丢失后静默重试。
- 每个订阅者声明:主题列表、可接受的最大隐私级别、是否接收 `secret`。总线在投递前过滤。
- `seq` 缺口由消费者发现;缺口意味着丢弃,不意味着重放。

## 6. 背压与预算

- 每个主题一个有界环形缓冲:默认 `ambient` 16 条、`attention` 64 条、`interrupt` 16 条。
- 满时丢弃最旧的非 `interrupt` 事件并计数;`interrupt` 由源端按注意力预算限流,不进入无限队列。
- 采样类默认速率上限:运动 1 Hz、电量 0.05 Hz、位置按授权档位。
- 当电源或散热预算不足,总线主动降低采样并发出 `life.state`。

## 7. 保留与出网

| 隐私级别 | 设备内默认保留 | 出网 |
|---|---|---|
| `public` | 可持久 | 可以 |
| `personal` | `short` / `session` | 仅已配对中枢,需用户开启 |
| `sensitive` | 默认不落盘,仅在同意下短期缓存 | 默认禁止,需逐项明确授权 |
| `secret` | 仅 `ephemeral`,不落盘 | 永不出网 |

`durable` 保留写入的是设备侧感官日志,不是权威记忆;同步到 NEXUS / NCR 的规则由生命内核与用户策略决定。

## 8. 校验与兼容

- 本版本附带 JSON Schema 与 4 个示例,以及 `tools/validate_contracts.py`(含 4 个反例)。
- 信封字段变更属于破坏性变更,须升 `schema` 版本;`payload` 的新增字段必须是可选的。
- 消费者对未知 `ext` 与未知 `payload` 字段容忍。

## 9. 示例

见 `contracts/v0.1/examples/`:

- `notification_posted.json` — 只含元数据、正文未授权
- `battery_sampled.json` — 电量与充电状态
- `screen_interactive.json` — 屏幕交互状态变化
- `action_result.json` — 一次本地设置动作的结果
