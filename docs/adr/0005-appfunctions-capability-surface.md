# ADR-0005: AppFunctions 作为对外能力接入面

状态：Proposed · 2026-12-28

## 背景

Android 16+ 提供 AppFunctions：应用把功能暴露为可发现、可调用的工具，调用方需 `EXECUTE_APP_FUNCTIONS` 权限，通过 `AppFunctionManager` 发现与调用。这是官方的设备端工具注册表雏形，生态会围绕它建设。

## 决定

- App 暴露的能力优先走 AppFunctions，不自创第二套 App 级 RPC 协议。
- `laapd`（或其在系统侧的适配器）作为平台签名调用方持有权限，把 AppFunction 映射为 LAAP 能力条目：schema、scope、风险级别 L0–L3、数据分类、超时与幂等。
- 系统自有能力（闹钟、日历、设置等）按 AppFunctions 形态一并暴露，与 GUI 共用同一权威数据。
- AppFunctions 只承担按需调用；连续事件、同意、污点/保险库、审计仍由身体事件总线与权限门负责。
- 兼容层：基座低于 Android 16 时，用 Intent / ContentProvider 适配，不改上层契约。

## 影响

- 基座优先 Android 16+；旧基座需要适配器。
- 需要维护字段映射与一致性测试。
- AppFunctions 本身不解决持续感知、记忆与安全分级，不能替代 `laapd` 的核心职责。
