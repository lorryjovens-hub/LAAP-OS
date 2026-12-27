# AppFunctions → LAAP 能力目录字段映射

状态：Draft v0.1 · 2026-12-28 · 对应 ADR-0005

Android 16+ 的 AppFunctions 让应用把功能暴露为可发现、可调用的工具（调用方需 `EXECUTE_APP_FUNCTIONS`，通过 `AppFunctionManager` 发现与调用）。本表定义如何把这些工具映射进 `laapd` 的能力目录，与 LAAP Protocol 的 Capability Manifest 对齐。

## 1. 映射表

| AppFunctions / Android 侧 | LAAP Capability Manifest | 规则 |
|---|---|---|
| AppFunction 标识 + 包名 | `capability_id` | 规范化为 `android.app.<pkg段>.<function>`；小写点分，符合 `^[a-z0-9][a-z0-9._-]{2,127}$`；保存原始 AppFunction ID、包名、签名摘要的映射 |
| App / 函数版本 | `version` | SemVer；缺失记 `1.0.0`；包升级或签名变化即重新发现 |
| 包名 + 签名证书摘要 | `provider` | `android:<package>@<signer-sha256 前16位>`；签名变化视为新 provider |
| 参数 JSON Schema / 描述 | `input_schema` | 原样冻结；每次调用用户传入的值按敏感度再分类 |
| 返回值 Schema / 类型 | `output_schema` | 原样冻结 |
| 函数所需 Android 权限 + LAAP 同意 scope | `required_scopes` | 列出执行所需的 LAAP scope 与逐函数 Android 权限；调用方持有的 `EXECUTE_APP_FUNCTIONS` 在权限门校验，不写入 manifest |
| 输入输出数据敏感度 | `data_classification` | `public` / `internal` / `confidential` / `restricted`（见第 2 节） |
| 函数语义的风险推断 | `risk_level` | `low` / `medium` / `high` / `critical`，对应 L0–L3（见第 3 节） |
| 执行通道 | `runtime` | `android.appfn`；低于 Android 16 的兼容层用 `android.intent` |
| 设备/应用当前可用性 | `availability` | `online` / `degraded` / `offline` / `maintenance`；锁屏不可用或功能被关闭记 `degraded` |
| 函数超时 | `timeout_ms` | 默认 30000；上限 3600000 |
| 是否幂等 | `idempotency_support` | 默认 `false`；只有提供方明确声明且确有幂等语义才设 `true`；重试用同一 `action_id` |
| Android / AppFunctions / LAAP-OS 版本 | `compatibility` | 例如 `["android>=16", "appfn:1", "laap-os>=0.1"]` |
| 函数说明 | `description` | 提供方原文 + 自动附加的风险与同意提示（不替换原文） |
| 发现时间 / 审核状态（扩展字段） | 本地目录元数据 | 不进 manifest；目录文件记录 `discovered_at`、`review_state`（unreviewed / approved / rejected） |

## 2. 数据分类规则

| 上游特征 | LAAP `data_classification` |
|---|---|
| 公开信息（时间、应用信息） | `public` |
| 非个人设备状态（电量、音量、提醒） | `internal` |
| 个人数据（日程、联系人、消息、位置） | `confidential` |
| 支付、健康、凭据、密码、金融账户 | `restricted` |

无法判断时取更高一级。

## 3. 风险分级规则（以语义为准，不以 App 自述为准）

| 语义特征（函数名/描述/参数） | `risk_level` | 身体权限门 |
|---|---|---|
| 只读：`get` / `list` / `query` / `read` / `search` / `status` | `low` | L0 只读，受同意约束 |
| 本地可逆：`set_timer` / `set_alarm` / `set_volume` / `open` / `navigate` | `medium` | L1 自动，受预算限流 |
| 对外或需可见确认：`send` / `share` / `call` / `post` / `publish` / `install` | `high` | L2 逐次确认或对指定对象常驻授权 |
| 不可逆 / 资金 / 安全：`pay` / `transfer` / `delete` / `reset` / `password` / `account` / `permission` | `critical` | L3 永远逐次确认，不可常驻 |
| 语义模糊或未审核（review_state=unreviewed） | `critical` | 默认拒绝，人工审核后才可降级 |

关键词只做初筛；最终必须人工审核或落到维护的 allowlist。未在能力目录登记的工具一律 fail-closed。

## 4. 调用流程

```text
启动/安装/升级
  → 发现 AppFunctions（AppFunctionManager）
  → 规范化 + 签名校验 + 风险/分类推断
  → 写入本地能力目录（带 discovered_at 与 review_state）
  → 未审核：critical + deny

Agent 请求
  → 查能力目录（未知 → deny unknown_capability）
  → 校验 required_scopes 与同意
  → 风险门 L0–L3（ask 时出确认令牌）
  → 调用 AppFunction（带 action_id 作幂等键）
  → 结果映射 Result Frame + 产出 act.result 事件
  → 审计（动作、风险、同意引用、结果摘要）
```

## 5. 示例

`com.example.clock` 的 `set_timer`：

```json
{
  "capability_id": "android.app.clock.set_timer",
  "version": "1.0.0",
  "provider": "android:com.example.clock@<signer16>",
  "input_schema": {
    "type": "object",
    "properties": {
      "duration_seconds": {"type": "integer", "minimum": 1},
      "label": {"type": "string"}
    },
    "required": ["duration_seconds"]
  },
  "output_schema": {"type": "object"},
  "required_scopes": ["system.set_timer"],
  "data_classification": "internal",
  "risk_level": "medium",
  "runtime": "android.appfn",
  "availability": "online",
  "timeout_ms": 30000,
  "idempotency_support": false,
  "compatibility": ["android>=16", "appfn:1", "laap-os>=0.1"],
  "description": "Set a timer [风险: L1 可逆低风险; 需同意: system.set_timer]"
}
```

## 6. 非目标

- AppFunctions 不替代身体事件总线：没有连续事件、感官同意、污点/保险库、审计与预算
- 不用于系统内部的跨进程通信（那是 `laapd` 内部接口）
- 不把 `EXECUTE_APP_FUNCTIONS` 当作万能权限：能力目录 + 权限门仍然生效

参考：https://developer.android.com/ai/appfunctions
