import crypto from 'node:crypto'
import fs from 'node:fs'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'

export const name = 'local-laapd-bridge'

const SOCKET = process.env.LAAPD_LITE_SOCKET || '/tmp/laapd-lite.sock'
const TOKEN_FILE = path.join(os.homedir(), '.config', 'laapd-lite', 'token')
const CROCKFORD = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'
const STATE_LABELS = { active: '活跃', reflex: '反射', disconnected: '断连', suspended: '暂停' }

function readToken() {
  if (process.env.LAAPD_LITE_TOKEN) return process.env.LAAPD_LITE_TOKEN
  try {
    return fs.readFileSync(TOKEN_FILE, 'utf8').trim()
  } catch {
    return ''
  }
}

function rpc(message, timeoutMs = 3000) {
  return new Promise((resolve, reject) => {
    const socket = net.connect(SOCKET)
    let buffer = ''
    const timer = setTimeout(() => {
      socket.destroy()
      reject(new Error('timeout'))
    }, timeoutMs)
    socket.setEncoding('utf8')
    socket.on('connect', () => {
      socket.write(JSON.stringify({ ...message, auth: readToken() }) + '\n')
    })
    socket.on('data', (chunk) => {
      buffer += chunk
      const newline = buffer.indexOf('\n')
      if (newline < 0) return
      clearTimeout(timer)
      const line = buffer.slice(0, newline)
      socket.end()
      try {
        resolve(JSON.parse(line))
      } catch (error) {
        reject(error)
      }
    })
    socket.on('error', (error) => {
      clearTimeout(timer)
      reject(error)
    })
  })
}

function ulid() {
  const ts = Date.now()
  let head = ''
  for (let i = 9; i >= 0; i--) head += CROCKFORD[Math.floor(ts / 32 ** i) % 32]
  const bytes = crypto.randomBytes(16)
  let tail = ''
  for (const byte of bytes) tail += CROCKFORD[byte % 32]
  return head + tail
}

function demoNotification() {
  const now = Date.now()
  return {
    schema: 'laap.body.event/v0.1',
    event_id: ulid(),
    seq: now % 2147483647,
    ts_unix_ms: now,
    monotonic_ns: Number(process.hrtime.bigint() % 1000000000000000n),
    device_id: 'local',
    source: 'android.notification',
    topic: 'sense.notification',
    kind: 'posted',
    privacy: 'sensitive',
    importance: 'attention',
    retention: 'short',
    redaction: { state: 'metadata_only', reason: 'content consent not granted' },
    adapter: 'dsh-go-plugin',
    payload: {
      package: 'com.example.chat',
      category: 'msg',
      priority: 0,
      ongoing: false,
      text_available: false,
    },
  }
}

function offlinePanelData() {
  return {
    state: '离线',
    caption: '守护进程未启动',
    buffered: '—',
    pending: '—',
    audit: '—',
    executor: '—',
    entries: [],
    hint: '启动 laapd-lite 后这里自动刷新；点状态条可重新读取。',
  }
}

function onlinePanelData(status, entries) {
  const state = String(status?.state ?? 'unknown')
  const label = STATE_LABELS[state] ?? state
  return {
    state: label,
    caption: state === 'suspended' ? '感知与动作已停止' : '身体在线',
    buffered: String(status?.bus?.buffered ?? 0),
    pending: String(status?.pending_confirmations ?? 0),
    audit: String(status?.audit_entries ?? 0),
    executor: status?.executors ? `已连 ${status.executors}` : '模拟执行',
    entries: entries.slice(0, 8).map((entry) => ({
      title: String(entry.kind ?? 'event'),
      subtitle: [entry.capability, entry.scope, entry.topic, entry.status, entry.decision, entry.reason]
        .filter(Boolean)
        .join(' · ')
        .slice(0, 60),
      icon: 'list',
      tone: entry.decision === 'deny' || entry.status === 'failed' ? 'warn' : 'muted',
    })),
    hint: '审计只记录动作与结果摘要，不写通知正文。',
  }
}

function pendingAction(label, task) {
  return {
    pending: { label, timeoutMs: 8000 },
    result: async () => {
      try {
        return await task()
      } catch {
        return { toast: 'laapd-lite 未启动' }
      }
    },
  }
}

export function apply(ctx) {
  ctx.inject(['dshGo'], (ctx) => {
    ctx.dshGo.strip('laap-strip', (scope, emit, caps) => {
      let alive = true
      const tick = async () => {
        try {
          const status = await rpc({ op: 'status' })
          if (!alive) return
          const state = String(status.state ?? 'unknown')
          const label = STATE_LABELS[state] ?? state
          emit({
            text: `LAAP ${label} · 审计${status.audit_valid ? '好' : '异常'}`.slice(0, 24),
            icon: 'agent',
            tone: status.audit_valid ? (state === 'suspended' ? 'warn' : 'good') : 'bad',
          })
        } catch {
          if (alive) emit({ text: 'LAAP 离线', icon: 'agent', tone: 'muted' })
        }
      }
      tick()
      const timer = setInterval(tick, 5000)
      return () => {
        alive = false
        clearInterval(timer)
      }
    })

    ctx.dshGo.on('laap-pause', () =>
      pendingAction('正在暂停', async () => {
        const status = await rpc({ op: 'status' })
        if (status.state === 'suspended') return { toast: '生命已暂停' }
        await rpc({ op: 'set_state', state: 'suspended', reason: 'dsh-go capsule' })
        return { toast: '生命已暂停' }
      }),
    )

    ctx.dshGo.on('laap-resume', () =>
      pendingAction('正在恢复', async () => {
        const status = await rpc({ op: 'status' })
        if (status.state === 'active') return { toast: '生命已活跃' }
        await rpc({ op: 'set_state', state: 'active', reason: 'dsh-go capsule' })
        return { toast: '生命已恢复' }
      }),
    )

    ctx.dshGo.panel('laap-panel', {
      view: () => ({
        type: 'stack',
        children: [
          { type: 'metric', label: '状态', value: { $: 'data.state' }, caption: { $: 'data.caption' } },
          {
            type: 'keyValue',
            items: [
              ['事件缓冲', { $: 'data.buffered' }],
              ['待确认', { $: 'data.pending' }],
              ['审计条数', { $: 'data.audit' }],
              ['执行器', { $: 'data.executor' }],
            ],
          },
          { type: 'list', items: { $: 'data.entries' } },
          {
            type: 'actions',
            items: [
              { label: '授予通知', action: 'grant_meta', icon: 'check' },
              { label: '模拟通知', action: 'demo_notify', icon: 'bell' },
              { label: '试一下L1', action: 'demo_action', icon: 'alarm' },
              { label: '校验审计', action: 'verify', icon: 'info' },
            ],
          },
          { type: 'text', text: { $: 'data.hint' }, tone: 'muted' },
        ],
      }),
      data: (scope, emit, caps) => {
        let alive = true
        const tick = async () => {
          try {
            const status = await rpc({ op: 'status' })
            const audit = await rpc({ op: 'audit_tail', limit: 8 })
            if (alive) emit(onlinePanelData(status, audit.entries ?? []))
          } catch {
            if (alive) emit(offlinePanelData())
          }
        }
        tick()
        const timer = setInterval(tick, 4000)
        return () => {
          alive = false
          clearInterval(timer)
        }
      },
      actions: {
        grant_meta: () =>
          pendingAction('正在授权', async () => {
            const result = await rpc({
              op: 'grant_consent',
              scope: 'notifications.meta',
              mode: 'session',
            })
            return result.ok
              ? { toast: '已授予通知同意', refresh: 'laap-panel' }
              : { toast: '授权失败' }
          }),
        demo_notify: () =>
          pendingAction('正在模拟', async () => {
            const result = await rpc({ op: 'ingest', event: demoNotification() })
            if (result.accepted) return { toast: '已注入通知事件', refresh: 'laap-panel' }
            const reason = String(result.reason ?? '')
            return {
              toast: reason.includes('consent_missing') ? '先点「授予通知」' : '模拟通知被拒',
            }
          }),
        demo_action: () =>
          pendingAction('正在试执行', async () => {
            const result = await rpc({
              op: 'action',
              request: {
                capability: 'system.set_timer',
                args: { duration_seconds: 60, label: 'laapd 测试' },
                actor: 'dsh-go-plugin',
              },
            })
            if (result.decision !== 'allow') {
              return { toast: `动作未通过：${result.decision ?? result.reason ?? '未知'}` }
            }
            if (result.status === 'dispatched') {
              return { toast: '已派发给设备执行器', refresh: 'laap-panel' }
            }
            return { toast: `动作完成：${result.status ?? '成功'}`, refresh: 'laap-panel' }
          }),
        verify: () =>
          pendingAction('正在校验', async () => {
            const result = await rpc({ op: 'audit_verify' })
            return { toast: result.valid ? '审计链完整' : '审计链异常', refresh: 'laap-panel' }
          }),
      },
    })
  })
}
