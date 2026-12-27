# DSH-Go 原生插件：LAAP 身体

`local-laapd-bridge` 把 `laapd-lite` 的状态与操作放进 DSH-Go 手机原生界面：

- 输入框上方状态条：`LAAP 活跃 · 审计好` / `LAAP 暂停 · 审计好` / `LAAP 离线`
- 两个胶囊：「生命暂停」「恢复生命」
- 面板「LAAP 身体」：状态、事件缓冲、待确认、审计条数、执行器数量、最近 8 条审计；四个按钮：授予通知 / 模拟通知 / 试一下L1 / 校验审计

## 装

```bash
cp -r integrations/dsh-go-plugin/local-laapd-bridge ~/.dsh/dsh-go/plugins/
node ~/.dsh/skills/dsh-go-plugin/kit/bin/check.mjs ~/.dsh/dsh-go/plugins/local-laapd-bridge --load --lang zh
dsh plugin --profile web add ~/.dsh/dsh-go/plugins/local-laapd-bridge
```

安装后立即生效；改了 `lib/` 需要在 App 的「引擎」页重启引擎。

## 连接

插件通过 Unix socket 连接 `laapd-lite`：

- socket 路径：`process.env.LAAPD_LITE_SOCKET` 或默认 `/tmp/laapd-lite.sock`
- 令牌：`process.env.LAAPD_LITE_TOKEN`，否则读 `~/.config/laapd-lite/token`

在 Ubuntu 侧先启动守护进程（见 `scripts/run-laapd-lite.sh`），状态条会自动变绿；没启动时显示「LAAP 离线」，点按胶囊会提示「laapd-lite 未启动」。

## 边界

- 插件只做状态展示与操作入口，不做感知；真实感知由 Android 桥负责
- 「模拟通知」只发通知元数据事件（不含正文），需要先在面板授予 `notifications.meta`
- 「试一下L1」提交 `system.set_timer`（`duration_seconds: 60`）；若 Android 桥在线则派发给设备执行，否则模拟成功
- 不同时启动守护进程时，面板仍可打开但显示离线
