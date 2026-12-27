# 调研：Taku OS 与 AOHP（2026-12-28）

## 一句话结论

- **Taku OS**：把「Agent 当手机一等用户」做成了可刷机的产品原型，工程与验收最完整。
- **AOHP**：把「Agent 当 OS 一等公民」做成了系统机制研究原型，权限、信息流与隔离最干净。
- **LAAP-OS 的取法**：吸收二者的**身体层机制**（事件流、安全桥、保险库、虚拟屏、容器），但不耦合它们的 Agent 运行时；LAAP-OS 只做身体，持续生命内核仍交给 NEXUS。

## 1. Taku OS

- 仓库：https://github.com/Taku-OS/taku-os
- 许可：Apache-2.0（Taku 自有代码；AOSP 与第三方组件从各自许可）
- 状态：Research Preview，`userdebug` + 公共 AOSP test-key；官方提示不要重新锁 Bootloader、不要装主力机
- 基座：Android 17；已验证 Pixel 9（tokay）；另有 ARM64 / x86_64 模拟器镜像
- 规模：约 1.7k stars（2026-12-28）

### 架构

```text
React Native Agent UI (Home / 对话 / 画中画)
      │
Task Service（system UID，单队列 + 生命周期 + 权限中心）
      │
Codex App Server（thread / turn / item）
      ├── 模型连接：ChatGPT 登录 或 Magpie 网关（BYOK）
      ├── Phone Tools + Android Shell（settings / cmd / content）
      └── Android 系统接口 / Binder / VirtualDisplayHost
              │
      应用运行时 + 已安装 App + 硬件
```

### 关键机制

| 组件 | 做法 |
|---|---|
| Task Service | `org.agentos.assistant` 系统 UID 后端，`/system_ext/framework/agentos-task-broker.jar`，由 init 拉起 |
| 执行器 | Codex App Server；模型网关 Magpie 只管模型与凭据，不管队列与工具 |
| 后台工作空间 | `VirtualDisplayHost` + `ImageReader`，每屏独立槽位、独立 displayId；主屏照常用 |
| 屏幕租约 | 绑定 `threadId + screenKey + generation`；用户「我来接管」前先停 Agent 并确认进程停止；「交还」不重放被打断的动作 |
| 本地安全 | 所有 `LocalServerSocket` 用 `SO_PEERCRED` 取调用方 UID，不信任请求 JSON 里的身份；SELinux 再加一层 |
| 记忆 | 独立 APK `org.agentos.memory`，独立 UID 与 SQLite，本地量化向量检索；记忆默认私有，可授权、撤回、遗忘 |
| 扩展 | SDK 本地扩展 / Codex Skill 与 MCP / God Mode 宿主插件三条路径；`taku.root` 默认 deny |
| Harness | 版本化上下文模块、内容寻址快照、planned/confirmed 两段回执；不记录隐藏系统提示词 |
| 能力开放 | 「GUI 能改的，Agent 必须也能通过标准 Android 命令改」；每项能力要配可执行命令与错误说明 |

### 值得直接借的

1. **虚拟屏 + 工作空间租约 + 用户接管**：并行后台而不抢主屏，控制权交接有明确状态机。
2. **Agent 开放访问原则**：能力与 GUI 共用同一权威数据，CLI 只是入口。
3. **契约化的证据**：模拟器、真机、完整 ROM 分开验收；失败保留原因，不把「界面显示就绪」当业务成功。
4. **独立记忆 APK**：有独立 UID、独立存储与细粒度同意，不把记忆混进系统库。
5. **发布纪律**：test-key 明示不可生产；本地 socket 以 peer UID 为唯一身份来源。

### 局限 / 不要照搬

- 运行时绑定 Codex App Server；LAAP-OS 需要模型与运行时无关的适配层。
- 大量能力走 shell / system UID / root 特权；LAAP-OS 要签名权限 + 最小权限 + 数据流控制。
- God Mode 插件在开发镜像里跑在 `su` 域且无沙箱；不能用于第三方不可信扩展。
- 记忆面向任务与个性化，不是数字生命体的连续自我与生命状态。
- 只有 Pixel 9（tokay）验证，生态与机型覆盖仍窄。

## 2. AOHP

- 仓库：https://github.com/aohp-os/aohp
- 论文：arXiv:2606.23449（2026-06-22）
- 机构：清华、北大、港大
- 许可：Apache-2.0
- 状态：早期研究原型；验证环境为 Cuttlefish 虚拟机
- 基座：AOSP，Android 16 QPR2；完整同步与编译需数百 GB 磁盘

### 核心理念

Agent 是**操作系统的一等公民（first-class OS actor）**：用户定义应用（UDA）按需生成、由 Agent 在后台组合系统 API / CLI / GUI 服务；系统为 Agent 提供高效接口与安全信息流追踪，同时保留 Android 应用与硬件生态。

### 系统实现（来自 `aohp-os` 各 fork）

`platform_frameworks_base`：

- `core/java/com/android/internal/aohp/` 10 个 AIDL：
  `IAohpAdManager`、`IAohpAgentView`、`IAohpContainer`、`IAohpEventStream`、
  `IAohpFileBridge`、`IAohpSecurityBridge`、`IAohpSensitivityRegistry`、
  `IAohpTaintTracker`、`IAohpVault`、`IAohpVirtualDisplay`
- `services/core/java/com/android/server/aohp/` 16 个系统服务：

| 服务 | 职责 |
|---|---|
| `AohpEventStreamService` | 通知/Toast 事件缓冲：默认 200 条、TTL 10 分钟、截图 ≤2MB、独立 HandlerThread |
| `AohpVirtualDisplayService` | 虚拟屏创建、ImageReader 抓帧、InputManager 输入 |
| `AohpSecurityBridgeService` | 中央策略桥：UI 树过滤、点击/输入策略、同意状态、保险库令牌解析、技能输入输出策略、文件读写/分享策略、事件脱敏 |
| `AohpTaintTrackerService` | 污点 ID 与保险库令牌/来源的映射 |
| `AohpVaultService` | 以不透明令牌索引的敏感值保险库（当前内存实现，注释称后续可换 SQLite） |
| `AohpSensitivityRegistryService` | 敏感数据/字段登记 |
| `AohpUiTreeSanitizer` | 发给模型的 UI 树脱敏 |
| `AohpFileBridgeService` + `AohpFilePathSecurity` | 文件桥与路径策略 |
| `AohpContainerService` + `system/core/aohp-containerd` | Linux 容器：Binder → Unix socket → C++ 守护进程、cgroup 管理、会话隔离 |
| `AohpAgentViewService` / `AohpAdService` | 用户定义应用视图与广告服务 |

SELinux：`aohp_agent_app.te`、`aohp_container_daemon.te`、`aohp_security.te`。
技能与 CLI：`aohp` CLI 覆盖 `display / app / act / ui / shot / sys / sms / event / sensor / sandbox`；`udagen` 管线生成个性化 HTML 应用；评测用 OpenClaw 作为 Agent 运行时。

### 论文基准（30 个真实手机任务）

| 指标 | 原生 Android | AOHP |
|---|---|---|
| 完成率 | 54.44% | **75.56%（+21.12 分）** |
| 完全解决 | 13/30 | 20/30 |
| 共同解决的 11 题：Token | 7.10M | **3.44M（−51.55%）** |
| 工具调用 | 233 | 129（−44.64%） |
| 时长 | 33.94 min | 18.93 min（−44.21%） |

安全行为：敏感展示用保险库令牌、敏感传输/支付需同意、不支持访问 fail-closed、敏感事件脱敏并保留污点标记——五项均通过。

### 值得直接借的

1. **安全桥 + 污点追踪 + 保险库**：敏感值不以明文进入模型上下文，用令牌引用并记录污点。
2. **UI 树 / 事件 / 文件三套脱敏点名**：最小可见信息给模型。
3. **按技能声明的输入输出策略**：能力有策略，不是只有全局开关。
4. **虚拟屏与容器**：后台并行 + 不可信工具隔离。
5. **有界事件流**（条数、TTL、单条大小上限）与独立工作线程。

### 局限 / 不要照搬

- 研究原型、仅 Cuttlefish 验证，不是生产系统。
- 16 个服务直接堆在 `system_server`，耦合重、崩溃域大；LAAP-OS 应把可独立的部分放进 `laapd` 并保持单向依赖。
- 保险库目前内存态、持久化未完成；我们不能当作已解决。
- 没有「生命体内核」概念：状态由任务驱动，不是持续存在的生命体。
- 广告服务与 UDA 生成不在 LAAP-OS 范围内。

## 3. 对比

| 维度 | Taku OS | AOHP | LAAP-OS 取法 |
|---|---|---|---|
| 定位 | Agent 友好的 Android 产品原型 | OS 级 Agent harness 研究原型 | 数字生命体的手机身体层 |
| Agent 运行时 | Codex App Server + 模型网关 | OpenClaw（评测用） | 与运行时无关，接 NEXUS/NCR |
| 落地层级 | 系统 UID 服务 + shell + 虚拟屏 | `system_server` 服务 + 容器 + SELinux | `laapd` 系统服务 + 签名权限 + SELinux |
| 安全模型 | peer UID + 权限中心 + 部分 root 特权 | 安全桥 + 污点 + 保险库 + 文件/UI 策略 | 签名权限 + 同意 + L0–L3 分级 + 污点/保险库 |
| 记忆 | 独立 APK、本地向量库、同意管理 | 跨应用系统记忆（论文） | 设备侧只做感官缓冲与缓存，权威在 NEXUS |
| 并发 | 多后台屏 + 租约 + 接管 | 虚拟屏 + 容器 | 工作空间租约 + 接管 + 容器隔离 |
| 成熟度 | 可刷 Pixel 9，文档/验收最细 | 论文与机制最完整 | 刚起步，先契约后实现 |

## 4. 对 LAAP-OS 的具体修订建议

1. **身体事件总线 v0.2 增补**：TTL、截图/UI 树引用、事件脱敏器；单条大小上限；保留 AOHP 的「有界事件流」经验值（200 条 / 10 分钟）。
2. **权限模型 v0.2 增补**：敏感值保险库 + 污点追踪；按技能的输入/输出策略；同意活动页；fail-closed 的统一错误码。
3. **工作空间契约**：`thread_id + screen_key + generation` 租约；接管前必须确认 Agent 进程已停止；交还不自动重放。
4. **工具沙箱**：Agent 生成的脚本、插件、后装工具一律进容器或独立 SELinux 域；禁止在 `su` 域跑不可信插件。
5. **能力开放原则写入验收**：GUI 能改的，身体接口必须有对应命令、参数与错误；数据不伪造。
6. **上下文回执**：内核适配器向 `laapd` 注入上下文时写内容寻址快照与 planned/confirmed 回执。
7. **评测基线**：把 AOHP 的 30 题类型作为第 2 期验收参考，至少复现「完成率、工具调用、token、时长、安全五项」。
8. **发布红线**：test-key 只用于开发镜像；生产签名与 AVB 密钥离线保管；文档明示不要重锁 Bootloader。

## 5. 参考

- Taku OS 仓库：https://github.com/Taku-OS/taku-os
- Taku OS 架构：https://github.com/Taku-OS/taku-os/blob/main/ARCHITECTURE.md
- Taku OS 理念：https://github.com/Taku-OS/taku-os/blob/main/PHILOSOPHY.md
- Taku 本地 socket 安全：https://github.com/Taku-OS/taku-os/blob/main/docs/local-socket-security.md
- AOHP 仓库：https://github.com/aohp-os/aohp
- AOHP 框架 fork：https://github.com/aohp-os/platform_frameworks_base
- AOHP 论文：https://arxiv.org/abs/2606.23449
