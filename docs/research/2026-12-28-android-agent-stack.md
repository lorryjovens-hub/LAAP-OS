# 调研：Android Agent 栈四层定制路线

日期：2026-12-28 · 状态：已核实仓库元数据与 README

## 结论

四层路线成立，和 LAAP-OS 的阶段划分能一一对应。三点修正：

1. **AppFunctions 是能力总线的「对外标准」，不是系统感知总线**。它解决 App 暴露工具与发现调用，不提供连续事件、记忆、安全分级；我们做适配器，不自创 App 级协议，但身体事件与权限门仍然是自己的。
2. **Root / KernelSU / SUSFS 只是第 0 期实验床，不是长期地基**。自有 ROM 里 `laapd` 是平台签名系统组件，合法身份不需要隐藏；不把绕过风控/完整性检测当目标（见 ADR-0006）。
3. **只承诺自己领地内的自动化**：系统设置、跨应用数据编排、文件与进程管理、脚本。支付、转账与银行类 App 逐次确认、默认不碰；不保证「一句话」自动化。

## 1. AppFunctions（Android 16+）

- 平台 API + Jetpack 库；App 像设备端 MCP Server 一样暴露函数作为工具。
- 调用方需要 `EXECUTE_APP_FUNCTIONS` 权限，用 `AppFunctionManager` 发现与调用；调用方可为 Agent、应用、AI 助理。
- 平台/系统服务充当工具注册与索引面。

**我们的用法**：`laapd` 作为平台签名调用方持有权限，把发现到的 AppFunction 映射进能力目录（输入输出 schema、必需 scope、风险级别 L0–L3、数据分类），执行仍过权限门。系统自有的设置、闹钟、日历等也按同一形态暴露，返回同一份权威状态。

**边界**：AppFunctions 是按需调用，不是事件流；没有污点/保险库、中断预算、同意与审计。这些仍由身体事件总线与权限模型承担。

## 2. 四层项目地图（已核实）

| 层 | 项目 | 事实 | 许可 / 成熟度 | 用法 |
|---|---|---|---|---|
| 应用层 | [Eta](https://github.com/Mangi-11/Eta) | Android 14+，Kotlin；基础免 Root，Root/LSPosed 解锁后台虚拟屏、深层上下文、电源键入口；直连系统服务、AppFunctions、系统应用；GUI Agent | GPL-3.0，约 3.9k stars，活跃 | 行为参考与第 0 期体验；**不抄代码进 Apache 仓库** |
| 应用层 | [SAR](https://github.com/jiacheo/android-system-agent-runtime) | Android 14–17；系统托管私有 Linux 工作区（独立用户、存储卷、网络命名空间、Chromium 图形会话）；App 划掉/熄屏/重启仍存活；系统同意提示；Root 模块或内置 ROM | Apache-2.0，开发构建，**仅模拟器验证**；SELinux 宽松、test-key；真机 root 模块尚未有人验证 | 持久工作区与同意 UI 的设计参考；未硬化前不上日常机 |
| 系统服务层 | [systemcontrol](https://github.com/wz-11-make/systemcontrol) | Android 16 三层骨架：Agent.apk → AgentService（编进 services.jar）→ agentd（native，可接 llama.cpp）；AIDL 为唯一契约 | 无许可证，0 stars | 骨架与 AIDL 分层参考；**无许可不可复用代码** |
| 系统服务层 | [frankenstein-bridge](https://github.com/Prem8791/frankenstein-bridge) | Bliss ROM 的 system_server 常驻 Binder 服务；能力注册、配额、审计环、native 守护进程；rom-code 有 16 方法 | 无许可证，0 stars；自称 policy-free | 审计/配额形态参考；**不要 policy-free，不能复用代码** |
| ROM 层 | [agenriod / AgentOS](https://github.com/HanZijie/agenriod) | init 拉起 sideagentd，system_server 的 AgentManagerService 做控制面；ACP；App 通过 Agent Bus/AIDL 用 Agent，Plugin 按能力租约拉起 | MIT；Cuttlefish android-15 验证过构建与握手 | 系统服务拆分与 Session/Plugin 租约参考 |
| ROM 层 | [OctoSense](https://github.com/OctoSense-org/OctoSense) | Agent shell；OnePlus 6 LineageOS ROM 计划：vendor/octosense，平台签名特权 App，第二阶段系统 Agent 服务 | Apache-2.0，早期（4 stars） | 平台签名特权 App 打包方式参考 |
| ROM 层 | [Taku OS](https://github.com/Taku-OS/taku-os) | Android 17，Pixel 9 已验证；系统 UID TaskBroker + Codex + 虚拟屏 + 独立记忆 APK | Apache-2.0，约 1.7k stars，Research Preview | 产品与验收标杆（见另一篇调研） |
| 内核层 | KernelSU / APatch / SUSFS | 本次未核查其仓库细节；按既有认知为 Root 管理与隐藏补丁 | — | 只用于第 0 期实验机，不进产品镜像 |

## 3. LAAP-OS 的取舍

- **第 0 期（不刷 ROM）**：先用现有 DSH-Go 链路做 `laapd-lite` 闭环；拿到已 Root 备用机后，再装 Eta 或刷 SAR Root 模块体验 7 天，记录三件事：虚拟屏静默执行、常驻存活、权限提示。本机当前是免 Root 的 proot Ubuntu，做不了 Root 路线。
- **第 1 期（系统服务）**：坚持独立 `laapd`，不把全部逻辑塞进 `system_server`。理由：崩溃域、升级与上游合并、权限门集中。`system_server` 只在确有必要时留薄钩子。参考 systemcontrol / frankenstein-bridge 的 AIDL 分层、配额与审计环，但不复用无许可代码。
- **第 2 期（ROM）**：以 LineageOS/AOSP 为基座、平台签名组件；接入 AppFunctions 作为 App 能力面。注意 AppFunctions 需 Android 16+ 基座。
- **第 3 期（内核/反射）**：内核层可选做低功耗事件（如 eBPF 感知），目的不是隐藏。
- **许可卫生**：GPL-3.0（Eta）只读行为不抄代码；无许可证项目（systemcontrol、frankenstein-bridge）不可复用；Apache-2.0 / MIT 参考或复用需保留声明与 NOTICE。

## 4. 本项目明确不做的

- 不以绕过支付/银行风控、完整性检测或他人安全策略为目标。
- 不做「隐藏式 Root 地基」；不在产品镜像集成 KernelSU/SUSFS。
- 不承诺「一句话」完成微信/支付宝内部核心交易。
- 不把「界面显示就绪」当成业务成功。

## 5. 本周可执行

1. 当前手机：写 `laapd-lite` 最小闭环（通知 → 事件 → 判断 → 确认 → 动作 → 审计）。
2. 读 AppFunctions 文档，写一份 AppFunction → LAAP 能力目录的字段映射表。
3. 若有已 Root 备用机：装 Eta 或 SAR Root 模块，记录体验与风险。
4. 把 LAAP-OS 登记进 `LAAP-Ecosystem-`（待确认）。

## 参考

- AppFunctions 概览：https://developer.android.com/ai/appfunctions
- Eta：https://github.com/Mangi-11/Eta
- SAR：https://github.com/jiacheo/android-system-agent-runtime
- systemcontrol：https://github.com/wz-11-make/systemcontrol
- frankenstein-bridge：https://github.com/Prem8791/frankenstein-bridge
- agenriod：https://github.com/HanZijie/agenriod
- OctoSense：https://github.com/OctoSense-org/OctoSense
- Taku OS：https://github.com/Taku-OS/taku-os
