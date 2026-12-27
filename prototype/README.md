# laapd-lite（第 0 期参考原型）

一个可跑的 Python 参考原型，用来验证 `laapd` 的契约、状态机与安全边界。**它不是产品路径**：产品里的 `laapd` 是 Rust 编写的系统服务（ADR-0002）。

## 它能做什么

- 事件校验：对照 `contracts/v0.1/body-event.schema.json` 校验每个身体事件
- 感官同意：默认只开 `body.power` / `body.thermal`；通知、内容、位置、麦克风等需显式授权，支持 `once` / `session` / `standing` 与过期
- 事件总线：按主题、隐私级别、`allow_secret` 过滤；按重要性有界（ambient 16 / attention 64 / interrupt 16）；按 `retention` 设 TTL；`secret` 永不落缓冲
- 动作权限门：能力目录决定风险级别，L0/L1 自动、L2 自动询问、L3 永远逐次确认；未知能力默认拒绝
- 主权状态：`active` / `reflex` / `disconnected` / `suspended`；暂停后停止感知与动作并作废待确认令牌
- 确认流程：一次性确认令牌、120 秒过期、拒绝留痕
- 幂等：同一 `action_id` 重复提交只执行一次
- 审计：追加写 JSONL、本地哈希链、可校验篡改；不写事件正文
- 外部执行器：Android 桥注册能力后，允许的动作进入派发队列，设备执行完回传结果；没有桥时退回模拟执行
- 双监听：同一个进程同时监听 Unix socket（DSH-Go 插件）与 TCP 回环（Android 桥）

## 它还没做什么

- Android 侧只有源码，尚未编译（见 [android/laapd-lite](../android/laapd-lite/README.md)）
- 没有真实的通知内容读取、无障碍、虚拟屏、录屏
- AppFunctions 适配器（映射表见 [docs/contracts/appfunction-capability-mapping.md](../docs/contracts/appfunction-capability-mapping.md)）
- 污点追踪 / 保险库、UI 树脱敏（权限模型 v0.2 范围）
- 真正的调用方身份认证：现在用共享令牌，不是 `SO_PEERCRED` / 平台签名
- 与 NEXUS 的连接：演示里的「注意力规则」只是内核适配器的占位

## 跑起来

```bash
cd prototype
PYTHONPATH=. python3 -m laapd_lite demo
python3 -m unittest discover -s tests -v
```

起双监听服务（推荐用脚本，会自动生成令牌到 `~/.config/laapd-lite/token`）：

```bash
scripts/run-laapd-lite.sh
# 或手动：
PYTHONPATH=. python3 -m laapd_lite serve \
  --socket /tmp/laapd-lite.sock --tcp 127.0.0.1:47820
```

模拟 Android 桥（发一条电量事件并轮询执行器）：

```bash
PYTHONPATH=. python3 -m laapd_lite bridge-sim --port 47820 --once
```

## loopback 协议（每行一个 JSON）

请求带 `op`；启用令牌时每条都要带 `"auth"`。

| op | 说明 |
|---|---|
| `subscribe` | `topics`、`max_privacy`、`allow_secret`；之后推送 `{"type":"event","event":...}` |
| `unsubscribe` | 按 `subscription` 退订 |
| `ingest` | 写入一条身体事件 |
| `action` | 提交动作请求（`action_id`、`capability`、`args`） |
| `confirm` | 用 `token` 与 `approved` 确认或拒绝 |
| `grant_consent` / `revoke_consent` | 授予 / 撤销感官同意（原型调试用） |
| `set_state` | 切换生命状态 |
| `register_executor` | 设备桥注册可执行能力，返回 `executor_id` |
| `executor_next` | 设备桥领取一个待执行动作（无则 `null`） |
| `executor_result` | 设备桥回传执行结果（`succeeded` / `failed` / `cancelled`） |
| `status` / `audit_tail` / `audit_verify` | 状态与审计 |
| `ping` | 健康检查 |

## 目录

```text
laapd_lite/
  protocol.py       事件 Schema 校验
  events.py         事件构造
  risk.py           主题 → 同意 scope、能力 → L0–L3
  consent.py        同意存储（可持久化）
  bus.py            有界 TTL 事件总线
  audit.py          哈希链审计
  daemon.py         LaapdLite：总线 + 权限门 + 动作 + 状态 + 执行器派发
  socket_server.py  Unix / TCP JSON-lines 服务
  bridge_sim.py     模拟 Android 桥
  demo.py           闭环演示
  cli.py / __main__.py
tests/test_laapd_lite.py
```

## 下一步

1. 在带 Android SDK 的环境编译 [android/laapd-lite](../android/laapd-lite/README.md)，真机接入通知、电量与 L1 执行器
2. 用 `SO_PEERCRED` / 平台签名替代共享令牌
3. 把原型逻辑按契约移植到 Rust `laapd`
