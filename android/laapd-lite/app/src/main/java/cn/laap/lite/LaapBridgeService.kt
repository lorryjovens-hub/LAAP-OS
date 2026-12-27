package cn.laap.lite

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.IBinder
import java.security.SecureRandom
import java.util.concurrent.ConcurrentLinkedQueue
import org.json.JSONArray
import org.json.JSONObject

class LaapBridgeService : Service() {
    private var worker: Thread? = null
    @Volatile private var running = false
    private val events = ConcurrentLinkedQueue<JSONObject>()
    private lateinit var socket: LaapSocket
    private var executorId: String? = null
    private var seq = 0
    private val random = SecureRandom()

    private val screenReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            val interactive = intent?.action == Intent.ACTION_SCREEN_ON
            enqueue(
                source = "android.power",
                topic = "sense.screen",
                kind = "interactive_changed",
                privacy = "personal",
                importance = "ambient",
                retention = "short",
                payload = JSONObject()
                    .put("interactive", interactive)
                    .put("locked", !interactive),
            )
        }
    }

    override fun onCreate() {
        super.onCreate()
        instance = this
        createChannel()
        val prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
        socket = LaapSocket(
            prefs.getString("host", "127.0.0.1") ?: "127.0.0.1",
            prefs.getInt("port", 47820),
            prefs.getString("token", "") ?: "",
        )
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!running) {
            running = true
            startForeground(NOTIFICATION_ID, buildNotification())
            registerReceiver(
                screenReceiver,
                IntentFilter().apply {
                    addAction(Intent.ACTION_SCREEN_ON)
                    addAction(Intent.ACTION_SCREEN_OFF)
                },
            )
            worker = Thread({ loop() }, "laap-bridge").also { it.start() }
        }
        return START_STICKY
    }

    private fun loop() {
        while (running) {
            try {
                registerExecutor()
                emitBattery()
                while (running) {
                    flushEvents()
                    pollAction()
                    Thread.sleep(500)
                }
            } catch (error: Exception) {
                status = "连接中断：${error.message ?: "未知"}"
                socket.close()
                executorId = null
                if (running) {
                    try {
                        Thread.sleep(1500)
                    } catch (_: InterruptedException) {
                    }
                }
            }
        }
    }

    private fun registerExecutor() {
        val response = socket.call(
            JSONObject()
                .put("op", "register_executor")
                .put("capabilities", JSONArray(LaapExecutors.capabilities)),
        )
        if (!response.optBoolean("ok")) {
            throw IllegalStateException(response.optString("error", "注册失败"))
        }
        executorId = response.getString("executor_id")
        status = "已连接（$executorId）"
    }

    private fun flushEvents() {
        while (true) {
            val event = events.poll() ?: break
            val response = socket.call(JSONObject().put("op", "ingest").put("event", event))
            if (response.optBoolean("ok") && !response.optBoolean("accepted")) {
                status = "事件被拒：${response.optString("reason", "")}"
            }
        }
    }

    private fun pollAction() {
        val id = executorId ?: return
        val response = socket.call(
            JSONObject().put("op", "executor_next").put("executor_id", id),
        )
        val action = response.optJSONObject("action") ?: return
        val capability = action.optString("capability")
        val args = action.optJSONObject("args") ?: JSONObject()
        val outcome = LaapExecutors.execute(this, capability, args)
        val done = JSONObject()
            .put("op", "executor_result")
            .put("executor_id", id)
            .put("action_id", action.getString("action_id"))
            .put("status", outcome.first)
            .put("evidence", outcome.second)
        socket.call(done)
        status = "已执行 $capability：${outcome.first}"
    }

    private fun emitBattery() {
        val battery = registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = battery?.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) ?: 0
        val scale = (battery?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100).coerceAtLeast(1)
        val rawStatus = battery?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
        val charging = rawStatus == BatteryManager.BATTERY_STATUS_CHARGING ||
            rawStatus == BatteryManager.BATTERY_STATUS_FULL
        val payload = JSONObject()
            .put("level_percent", level * 100 / scale)
            .put("charging", charging)
        enqueue(
            source = "android.battery",
            topic = "body.power",
            kind = "battery_sampled",
            privacy = "personal",
            importance = "ambient",
            retention = "short",
            payload = payload,
        )
    }

    private fun addNotification(payload: JSONObject) {
        enqueue(
            source = "android.notification",
            topic = "sense.notification",
            kind = "posted",
            privacy = "sensitive",
            importance = "attention",
            retention = "short",
            payload = payload,
            metadataOnly = true,
        )
    }

    private fun enqueue(
        source: String,
        topic: String,
        kind: String,
        privacy: String,
        importance: String,
        retention: String,
        payload: JSONObject,
        metadataOnly: Boolean = false,
    ) {
        val now = System.currentTimeMillis()
        val event = JSONObject()
            .put("schema", "laap.body.event/v0.1")
            .put("event_id", newUlid(now))
            .put("seq", ++seq)
            .put("ts_unix_ms", now)
            .put("monotonic_ns", Math.floorMod(System.nanoTime(), 1_000_000_000_000_000L))
            .put("device_id", "local")
            .put("source", source)
            .put("topic", topic)
            .put("kind", kind)
            .put("privacy", privacy)
            .put("importance", importance)
            .put("retention", retention)
            .put("adapter", "android-bridge")
            .put("payload", payload)
        if (metadataOnly) {
            event.put(
                "redaction",
                JSONObject()
                    .put("state", "metadata_only")
                    .put("reason", "content consent not granted"),
            )
        }
        events.add(event)
    }

    private fun newUlid(now: Long): String {
        val head = StringBuilder()
        for (i in 9 downTo 0) {
            var divisor = 1L
            repeat(i) { divisor *= 32 }
            head.append(ALPHABET[((now / divisor) % 32).toInt()])
        }
        val tail = StringBuilder()
        repeat(16) { tail.append(ALPHABET[random.nextInt(32)]) }
        return head.toString() + tail.toString()
    }

    private fun createChannel() {
        val channel = NotificationChannel(CHANNEL_ID, "LAAP 身体桥", NotificationManager.IMPORTANCE_LOW)
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }

    private fun buildNotification(): Notification =
        Notification.Builder(this, CHANNEL_ID)
            .setContentTitle("LAAP 身体桥")
            .setContentText("通知 / 电量 / 亮灭屏 → laapd-lite")
            .setSmallIcon(android.R.drawable.stat_notify_sync)
            .setOngoing(true)
            .build()

    override fun onDestroy() {
        running = false
        worker?.interrupt()
        try {
            unregisterReceiver(screenReceiver)
        } catch (_: Exception) {
        }
        socket.close()
        instance = null
        super.onDestroy()
    }

    companion object {
        const val PREFS = "laap_bridge"
        private const val CHANNEL_ID = "laap_bridge"
        private const val NOTIFICATION_ID = 1
        private const val ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

        @Volatile
        var status: String = "未启动"

        @Volatile
        private var instance: LaapBridgeService? = null

        fun enqueueNotification(payload: JSONObject) {
            instance?.addNotification(payload)
        }
    }
}
