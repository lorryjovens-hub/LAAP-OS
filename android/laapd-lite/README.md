# LAAP 身体桥（Android，第 0 期原型）

最小 Android 应用：把通知元数据、电量、亮灭屏送到 `laapd-lite`，并轮询执行 L1 动作。**当前仓库里只有源码，尚未编译**（开发环境没有 JDK / Android SDK）。

## 做什么

- `LaapNotificationListener`：监听通知，只上报元数据（包名、类别、优先级、是否常驻、是否有正文）；**不读标题和正文**
- `LaapBridgeService`：前台服务，连接 `laapd-lite`（默认 `127.0.0.1:47820`，共享令牌鉴权）
- `LaapExecutors`：执行 `system.set_timer` / `system.open_app` / `system.set_volume`，回传 `executor_result`
- `MainActivity`：填主机、端口、令牌，启动/停止桥，跳转通知使用权设置

## 构建

需要：JDK 17、Android SDK 35（`platforms;android-35`、`build-tools;35.0.0`）、Gradle 8.9+。

```bash
# Android Studio 直接打开 android/laapd-lite，或：
cd android/laapd-lite
gradle :app:assembleDebug
# 产物：app/build/outputs/apk/debug/app-debug.apk
```

## 使用

1. 在 Ubuntu / proot 侧启动守护进程：
   ```bash
   scripts/run-laapd-lite.sh   # 同时监听 unix:/tmp/laapd-lite.sock 与 tcp:127.0.0.1:47820
   cat ~/.config/laapd-lite/token
   ```
2. 安装并打开 APK，填 `127.0.0.1`、`47820`、令牌，点「启动桥」。
3. 点「打开通知使用权设置」，允许「LAAP 桥」。
4. 在 DSH-Go 的「LAAP 身体」面板点「授予通知」，然后「模拟通知」或「试一下L1」。

## 权限与已知限制

- `QUERY_ALL_PACKAGES` 仅用于原型里按包名打开应用；上架应用商店会被审查，正式版改系统权限。
- 通知监听只上报元数据；内容授权（`notifications.content`）尚未在 Android 端实现。
- 前台服务类型为 `dataSync`、targetSdk 34；长时间保活受系统策略影响。
- 令牌经明文回环传输；Prototype 不是系统服务，没有签名权限、SELinux 域或 `SO_PEERCRED`（见 ADR-0002）。
- 执行器无 UI 拦截：`ACTION_SET_TIMER` 会跳过系统界面直接建计时器；如果设备不允许会回传 `failed`。
- 没有无障碍、虚拟屏、录屏；`system.send_message` 等 L2 动作不在本桥范围内。
