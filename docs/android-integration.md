# Android 侧落地蓝图

状态：Draft · 对应第 0 / 1 期

## 1. 基座选择

- 底包：AOSP,设备支持借用 LineageOS(先确认目标机型的官方支持状态)。
- 目标设备：优先选支持良好的 Pixel(GKI 内核、A/B 分区、可解锁),不要拿日常主力机做第一次刷机实验。
- 不改内核:只在内核之外加服务与 Shell;所有修改尽量集中,便于上游合并。

## 2. 第 0 期:`laapd-lite` 特权 App

不刷机,在当前手机验证契约。

- 一个 Android 应用 `cn.laap.ldlite`,前台服务常驻。
- 感知来源：NotificationListenerService、AccessibilityService、UsageStatsManager、PowerManager、BatteryManager、ConnectivityManager、SensorManager、LocationManager;媒体采集只在授权时启用。
- 执行途径：优先系统 Intent / 现有 DSH-Go 手机工具;UI 自动化仅做兜底。
- 对外接口：仅 loopback 的 WebSocket / Unix socket,消息即 `laap.body.event/v0.1` 信封。
- 明确局限：会被系统回收,权限都是应用级授权,没有签名保护,不能宣称系统级安全。它的价值是**先跑通闭环与验证契约**。

第 0 期验收演示：

```text
通知到达
  → laapd-lite 产出 sense.notification 事件
  → 内核适配器判断「值得注意」
  → 存在界面浮出卡片
  → 用户确认
  → 执行动作(set timer / 打开应用)
  → act.result 事件
  → 审计可查
```

## 3. 第 1 期:`laapd` 系统服务

### 3.1 位置

| 组件 | 分区 / 路径 |
|---|---|
| `laapd` 二进制 | `/system_ext/bin/laapd` |
| 内核适配器 | 系统应用或 native 可执行文件,独立 SELinux 域 |
| 存在界面 | `/system_ext/priv-app/LaapPresence` |
| 权限声明 | `/system_ext/etc/permissions/privapp-permissions-laap.xml` |
| init 脚本 | `/system_ext/etc/init/laapd.rc` |

### 3.2 init

```text
service laapd /system_ext/bin/laapd --binder
    class core
    user system
    group system inet
    oneshot false
    disabled false
    onrestart restart laap_presence
```

`laapd` 不是 `critical` 服务:崩溃后由 init 重启,同时存在界面回退经典模式,保证手机还能用。

### 3.3 Rust 与 Binder

- 首选:AOSP 的 Rust Binder 绑定(`libbinder_rs` / `binder` crate)实现系统服务,事件模型用 serde 序列化。
- 若目标 Android 版本的 Rust Binder 能力不足:改用一层很薄的 C++ AIDL shim,核心逻辑仍在 Rust,经 FFI 暴露。
- 内部总线先用 tokio 的任务通道;跨进程用 Binder;高频采样不跨进程,由适配器在域内聚合后再投递。

### 3.4 AIDL 草案

```aidl
package cn.laap.os.body;

// 草案,尚未参与构建
interface IBodyService {
    void subscribe(in String[] topics, int maxPrivacy,
                   in IBodyEventListener listener);
    void unsubscribe(in String subscriptionId);
    void publish(in BodyEvent event);
    ActionDecision requestAction(in ActionRequest request);
    void cancelAction(in String actionId);
    void revokeConsent(in String consentId);
    void setLifeState(in int state, in String reason);
}
```

`ActionDecision` 至少含：`decision`(allow / ask / deny)、`consent_ref`、`confirmation_token`、`reason`。

### 3.5 权限声明

```xml
<permission
    android:name="cn.laap.os.permission.LIFEFORM_BODY"
    android:protectionLevel="signature" />
<permission
    android:name="cn.laap.os.permission.LIFEFORM_ACT"
    android:protectionLevel="signature" />
```

服务声明带 `android:permission="cn.laap.os.permission.LIFEFORM_BODY"`。
`laapd` 对每次绑定做运行时签名校验,不依赖清单声明本身。

### 3.6 SELinux

- 新增域 `laapd` 与 `laap_core`;`laap_core` 只允许调用 `laapd` 的 Binder 接口与本地模型文件。
- 为 `laapd` 最小化 `binder_call`、`binder_service` 与设备节点访问;禁止 `su`、`ptrace`、任意 shell。
- `laapd` 启用 `no_new_privs` 与能力最小集。
- 每个域的上线必须带 CTS 之外的本地策略测试与拒绝日志检查。

### 3.7 保活与电池

- 不用「无限制后台」的野路子:`laapd` 在系统域,由 init 拉起。
- 引用自 Android 14+ 的前台服务类型思路,但系统服务不受应用保活限制。
- 代谢预算落在 `laapd`:采样率、合并间隔、夜间降频、充电时整理。

### 3.8 升级与签名

- 系统镜像使用 LAAP 自己的 AVB 密钥链;OTA 服务器自建,签名密钥离线保管。
- 版本策略:OTA 包内含 `laapd`、契约 schema 与迁移器;新 schema 至少兼容旧版一个周期。

## 4. 第 2 期:存在界面

- `LaapPresence` 作为默认 Home:一屏「此刻」,意图流 + 动态卡片。
- 保留 `Launcher3` 作为经典模式入口;通过 `ROLE_HOME` 切换,不卸载、不冻结。
- SystemUI 状态区改为三样:体力、注意力、连接;其余状态收进下拉。
- 应用兼容:所有 Android 应用按原样运行,Activity / 通知 / 权限模型不变。

## 5. 风险

| 风险 | 缓解 |
|---|---|
| 目标机型 LineageOS 不支持 | 先用官方支持设备;想支持当前机型需自行做 device tree |
| Rust Binder 绑定不稳定 | C++ shim + Rust 核心的降级方案 |
| 系统改造导致无法通过 CTS / 兼容性 | 保留经典模式,改动集中在新增组件;灰度验证 |
| 电池与发烫 | 代谢预算、默认关闭高采样、夜间降频 |
| 升级变砖 / 密钥丢失 | 先解锁设备并保留官方救砖路径;签名密钥分离备份 |
