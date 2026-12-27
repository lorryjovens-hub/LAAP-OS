# LAAP-OS

**数字生命体手机操作系统 —— 让生命体成为系统的一等公民。**

基于 AOSP / LineageOS，为 LAAP 生命内核提供一具完整的手机身体：感官、代谢、执行器、审计与主权开关。

> 状态：v0.1 草案（pre-alpha）。当前仓库包含章程、架构、第一份身体契约（身体事件总线 + 生命体权限）、JSON Schema、示例与校验工具。尚无刷机包。

## 这是什么

手机不该只是装 App 的盒子。LAAP-OS 把三件事下沉到系统层：

- **身体**：`laapd` 系统服务把传感器、通知、屏幕、音频、电源、网络汇成一条身体事件总线，并用签名权限约束谁可以看、谁可以动。
- **生命**：认知权威仍是 NEXUS（`laap-AGI` / `LAAP-NCR`）。LAAP-OS 不实现第二套大脑，只负责让大脑在手机上有一具可感知、可行动、可休眠的身体。
- **在场**：Launcher / SystemUI 换成意图优先的「存在界面」，传统桌面作为「经典模式」保留，Android 应用继续可跑。

## 不是什么

- 不是 AGI 框架，不定义认知算法
- 不是第二套认知运行时，也不持有权威记忆
- 不是 Android 的彻底重写：先增量定制 AOSP / LineageOS，保持可上游化
- 不是套壳助手 App：权限、保活、审计进系统层

## 架构

```text
┌──────────────────────────────────────┐
│ 存在界面  Launcher / SystemUI / 对话   │
├──────────────────────────────────────┤
│ 生命内核  NEXUS / LAAP（本机或家庭中枢）│
├──────────────────────────────────────┤
│ 身体服务  laapd（Rust / Binder）        │
│  事件总线 · 权限门 · 动作仲裁 · 审计   │
├──────────────────────────────────────┤
│ 身体适配  通知 / 屏幕 / 音频 / 电量 …   │
├──────────────────────────────────────┤
│ AOSP · Linux · 驱动                    │
└──────────────────────────────────────┘
```

三层边界，详细见 [docs/architecture.md](docs/architecture.md)：

1. **认知不落地**：`laapd` 不做规划与决策。
2. **身体只有一个入口**：系统服务不直连生命内核，内核不绕过权限门直连系统。
3. **经典模式永远可回**：生命模式失效时，系统仍是一台正常的 Android 手机。

## 与 LAAP 生态的关系

| 仓库 | 关系 |
|---|---|
| `laap-AGI` / `LAAP-NCR` | canonical 认知运行时；LAAP-OS 提供身体适配器，不写第二套认知状态 |
| `LAAP-Living-Agent-Application-Protocol-` | 跨应用/设备协议；LAAP-OS 对外动作遵循其 Capability / CSF / Result / 授权语义 |
| `LAAP-Ecosystem-` | 跨仓库主责登记与治理；本仓库定位见 [docs/charter.md](docs/charter.md) |
| `LAAP-Hardware-SDK` / `LAAP-Hardware-Client` | 非手机硬件的 LBP 身体桥；共享同一「身体」模型 |
| `DSH-Go` / `laap-phone-autopilot` | 第 0 期的感知与执行桥，先验证闭环，再收编进 `laapd` |
| `laaper` | 用户侧私人 Agent 产品；消费 LAAP-OS 的身体能力 |

## 仓库结构

```text
docs/                  章程、架构、路线图、术语
docs/contracts/        身体契约规范（人类可读）
docs/adr/              架构决策记录
contracts/v0.1/        JSON Schema 与示例
prototype/             第 0 期 laapd-lite 参考原型（Python）
android/laapd-lite/    Android 身体桥源码（未编译）
integrations/          DSH-Go 原生插件「LAAP 身体」
scripts/               启动脚本
tools/                 契约校验脚本
```

## 路线图

- **第 0 期** 可住进来的壳：不改 ROM，特权 App 套件 + `laapd-lite` 验证闭环
- **第 1 期** `laapd` 进系统：LineageOS 基座、系统服务、SELinux、签名权限
- **第 2 期** 存在界面与经典模式
- **第 3 期** 端侧反射模型与多设备连续

详见 [docs/roadmap.md](docs/roadmap.md)。

## 快速校验

```bash
python3 -m pip install jsonschema
python3 tools/validate_contracts.py

cd prototype
PYTHONPATH=. python3 -m laapd_lite demo
python3 -m unittest discover -s tests -v
```

## 文档索引

- [docs/charter.md](docs/charter.md) — 定位、职责与边界
- [docs/architecture.md](docs/architecture.md) — 分层架构与数据流
- [docs/contracts/body-event-bus.md](docs/contracts/body-event-bus.md) — 身体事件总线 v0.1
- [docs/contracts/lifeform-permission.md](docs/contracts/lifeform-permission.md) — 生命体权限与主权 v0.1
- [docs/contracts/appfunction-capability-mapping.md](docs/contracts/appfunction-capability-mapping.md) — AppFunctions → LAAP 能力目录映射
- [prototype/README.md](prototype/README.md) — laapd-lite 参考原型与 loopback 协议
- [docs/android-integration.md](docs/android-integration.md) — Android 侧落地蓝图
- [docs/glossary.md](docs/glossary.md) — 术语表
- [docs/roadmap.md](docs/roadmap.md) — 路线图与验收标准
- [docs/research/2026-12-28-taku-os-aohp.md](docs/research/2026-12-28-taku-os-aohp.md) — Taku OS 与 AOHP 调研
- [docs/research/2026-12-28-android-agent-stack.md](docs/research/2026-12-28-android-agent-stack.md) — Android Agent 栈四层定制路线
- `docs/adr/` — 架构决策记录

## 许可证

Apache-2.0（本仓库自有代码与文档）。引入的 AOSP、Linux 内核、LineageOS 及第三方组件遵循各自许可证。
