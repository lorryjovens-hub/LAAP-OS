package cn.laap.lite

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.InputType
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

class MainActivity : Activity() {
    private lateinit var hostField: EditText
    private lateinit var portField: EditText
    private lateinit var tokenField: EditText
    private lateinit var statusView: TextView
    private val handler = Handler(Looper.getMainLooper())
    private val refresh = object : Runnable {
        override fun run() {
            statusView.text = LaapBridgeService.status
            handler.postDelayed(this, 500)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = getSharedPreferences(LaapBridgeService.PREFS, MODE_PRIVATE)

        hostField = EditText(this).apply {
            hint = "主机（默认 127.0.0.1）"
            setText(prefs.getString("host", "127.0.0.1"))
        }
        portField = EditText(this).apply {
            hint = "端口"
            inputType = InputType.TYPE_CLASS_NUMBER
            setText(prefs.getInt("port", 47820).toString())
        }
        tokenField = EditText(this).apply {
            hint = "令牌（~/.config/laapd-lite/token）"
            setText(prefs.getString("token", ""))
        }
        statusView = TextView(this).apply { text = LaapBridgeService.status }

        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(48, 64, 48, 48)
        }
        column.addView(TextView(this).apply {
            text = "LAAP 身体桥"
            textSize = 22f
        })
        column.addView(hostField)
        column.addView(portField)
        column.addView(tokenField)
        column.addView(Button(this).apply {
            text = "启动桥"
            setOnClickListener { startBridge() }
        })
        column.addView(Button(this).apply {
            text = "停止桥"
            setOnClickListener {
                stopService(Intent(this@MainActivity, LaapBridgeService::class.java))
            }
        })
        column.addView(Button(this).apply {
            text = "打开通知使用权设置"
            setOnClickListener {
                startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
            }
        })
        column.addView(statusView)
        setContentView(ScrollView(this).apply { addView(column) })

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
    }

    private fun startBridge() {
        getSharedPreferences(LaapBridgeService.PREFS, MODE_PRIVATE).edit()
            .putString("host", hostField.text.toString().trim().ifEmpty { "127.0.0.1" })
            .putInt("port", portField.text.toString().toIntOrNull() ?: 47820)
            .putString("token", tokenField.text.toString().trim())
            .apply()
        startForegroundService(Intent(this, LaapBridgeService::class.java))
    }

    override fun onResume() {
        super.onResume()
        handler.post(refresh)
    }

    override fun onPause() {
        super.onPause()
        handler.removeCallbacks(refresh)
    }
}
