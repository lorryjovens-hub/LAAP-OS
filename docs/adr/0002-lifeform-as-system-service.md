# ADR-0002: 生命体进系统，而不是特权 App

状态：Proposed · 2026-12-28

## 背景

如果生命体只是一个 App,它会被后台限制、被用户误关、拿不到完整感知,权限也只到应用级。若把认知逻辑也塞进系统服务,又会制造第二套大脑与双主风险。

## 决定

- `laapd` 做成系统域的原生常驻服务(Rust 优先),负责事件总线、权限门、动作仲裁、代谢预算、审计。
- 生命内核适配器运行在独立 SELinux 域 `laap_core`,只能与 `laapd` 通信;认知与记忆权威仍在 NEXUS / NCR。
- 通过平台签名的 `LIFEFORM_BODY` / `LIFEFORM_ACT` 权限 + 运行时校验保护接口。
- 第 0 期 `laapd-lite` 特权 App 复用同一契约与 `laap.body.event/v0.1`,只用于验证；它不被视为最终安全边界。

## 影响

- 必须走 ROM 路线;需要 SELinux 策略、init 脚本、签名权限与 OTA。
- 与 DSH-Go / phone-autopilot 的关系是「先借它的手验证,再把能力收编进 laapd」。
- `laapd` 崩溃时必须回退经典模式,不能把手机变成砖。

## 备选

- 纯特权 App + Shizuku:权限与保活始终是补丁,放弃。
- 把权限门放进内核:边界不清,耦合过重。
- 把 Agent/身体服务整体塞进 `system_server`（systemcontrol、frankenstein-bridge、agenriod 一类做法）:内部接口最直接,但崩溃域、升级与上游合并成本高,放弃;只在确有必要时留薄钩子。
