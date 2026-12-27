# 路线图

状态：Draft · 2026-12-28

## 定制深度（四层）

| 层 | 做什么 | 代表参考 |
|---|---|---|
| 应用层 | 不刷 ROM：特权 App + 无障碍/Shizuku/虚拟屏 | Eta、SAR、`laapd-lite` |
| 系统服务层 | 常驻服务 + Binder 能力接口 | systemcontrol、frankenstein-bridge、`laapd` |
| ROM 层 | 自编镜像、平台签名组件、默认 Home | Taku OS、agenriod、OctoSense |
| 内核层 | 仅实验：Root 管理/隐藏补丁 | KernelSU/APatch（不进产品，见 ADR-0006） |

四层是定制深度，不是必须一条路走到底；LAAP-OS 走应用层 → 系统服务层 → ROM 层，内核层只作实验。

## 第 0 期 · 可住进来的壳（不刷机）

**目标**：在当前手机上跑通「感知 → 判断 → 确认 → 行动 → 结果 → 审计」闭环,冻结第一版契约。

- `laapd-lite` 特权 App:通知监听、无障碍、亮灭屏、电量/网络/运动;loopback 事件总线。
- 可选加速:在已 Root 备用机装 Eta 或刷 SAR Root 模块,验证「常驻 + 虚拟屏静默执行 + 系统入口唤起」;只作行为参考,不把 Root 当产品依赖。
- 内核适配器:接入现有 LAAP/DSH-Go 链路,先用规则 + 小模型做注意力判断。
- 存在界面最小版:悬浮卡片 + 确认面板 + 停止开关。
- 动作:优先复用 DSH-Go 手机工具与 `laap-phone-autopilot`,失败再补 UI 自动化。

**进展（2026-12-28）**：`prototype/laapd_lite/` 参考原型已实现，19 项测试通过：事件校验、感官同意、有界 TTL 总线、L0–L3 权限门、确认令牌、幂等、审计链、主权状态、Unix/TCP 双监听与外部执行器派发。DSH-Go 原生插件「LAAP 身体」（状态条 / 暂停恢复胶囊 / 面板）已安装并完成联调。Android 桥源码（通知元数据、电量、亮灭屏、L1 执行器）已写好但尚未编译；真实通知正文、无障碍、虚拟屏与 NEXUS 接入未做。

**验收**

1. 4 个示例事件通过 `tools/validate_contracts.py`。
2. 通知到达后 5 秒内出现判断结果;确认后动作 3 秒内完成并产生 `act.result`。
3. 关闭感官同意后,对应事件不再出现。
4. 一键暂停后 1 秒内停止主动动作。
5. 审计页能还原上述每一次动作。

## 第 1 期 · laapd 进系统

**目标**：在可解锁真机上跑定制 LineageOS,`laapd` 成为系统服务。

- 选定设备并打通编译、刷机、回滚。
- Rust `laapd`:Binder 接口、事件总线、权限门、动作仲裁、审计。
- AppFunctions 适配:持有 `EXECUTE_APP_FUNCTIONS`,把 App 能力映射进能力目录(ADR-0005)。
- 签名权限 + SELinux 域 `laapd` / `laap_core`;权限门 fail-closed。
- 启动、崩溃重启、经典模式回退。
- 自建 OTA 与签名;版本迁移工具。

**验收**

1. 冷启动后 `laapd` 自动就绪,灭屏 30 分钟仍在线。
2. 未持 `LIFEFORM_BODY` 签名的测试 App 绑定失败。
3. 伪造/重放事件被 `event_id` 与 `seq` 检测并拒绝。
4. 撤销授权后源端在 1 秒内停止产出。
5. 连续 7 天作为日常机使用:无砖、可回经典模式、待机电量可接受。

## 第 2 期 · 存在界面

- `LaapPresence` 默认 Home:此刻、意图流、动态卡片。
- SystemUI:体力 / 注意力 / 连接三态。
- 经典模式一键切换;跨模式数据一致。

**验收**：一组日常任务(查日程、回消息、设提醒、打开应用)在生命模式下无需桌面;任意 App 可从经典模式正常启动;两模式切换不丢状态。

## 第 3 期 · 端侧反射与多设备连续

- 端侧 ASR、唤醒词、意图路由、注意力打分;家庭中枢承接规划与大模型。
- 与 `LAAP-Hardware-SDK` / `LAAP-Hardware-Client` 共享身体模型;手机与电脑/家居互为身体。
- 接入 `LAAP-Living-Agent-Application-Protocol-` 互操作验收。

## 依赖与风险

- 认知运行时:NEXUS(`laap-AGI` / `LAAP-NCR`)
- 跨设备协议:LAAP Protocol 仓库
- 硬件身体桥:`LAAP-Hardware-SDK`
- 生态登记:`LAAP-Ecosystem-`(本仓库职责需补登)
- 主要风险:设备支持、Rust Binder 成熟度、电池与合规、签名密钥管理
