package cn.laap.lite

import android.content.Context
import android.content.Intent
import android.media.AudioManager
import android.provider.AlarmClock
import org.json.JSONObject

object LaapExecutors {
    val capabilities = listOf("system.set_timer", "system.open_app", "system.set_volume")

    fun execute(context: Context, capability: String, args: JSONObject): Pair<String, String> {
        return try {
            when (capability) {
                "system.set_timer" -> setTimer(context, args)
                "system.open_app" -> openApp(context, args)
                "system.set_volume" -> setVolume(context, args)
                else -> "failed" to "unsupported capability"
            }
        } catch (error: Exception) {
            "failed" to (error.message ?: "executor error")
        }
    }

    private fun setTimer(context: Context, args: JSONObject): Pair<String, String> {
        val seconds = args.optInt("duration_seconds", args.optInt("seconds", 0))
        if (seconds <= 0) return "failed" to "missing duration_seconds"
        val intent = Intent(AlarmClock.ACTION_SET_TIMER)
            .putExtra(AlarmClock.EXTRA_LENGTH, seconds)
            .putExtra(AlarmClock.EXTRA_MESSAGE, args.optString("label", "LAAP timer"))
            .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(intent)
        return "succeeded" to "timer set for ${seconds}s"
    }

    private fun openApp(context: Context, args: JSONObject): Pair<String, String> {
        val pkg = args.optString("package", "")
        if (pkg.isEmpty()) return "failed" to "missing package"
        val intent = context.packageManager.getLaunchIntentForPackage(pkg)
            ?: return "failed" to "app not installed"
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(intent)
        return "succeeded" to "opened $pkg"
    }

    private fun setVolume(context: Context, args: JSONObject): Pair<String, String> {
        val audio = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val max = audio.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        val level = args.optInt("level", -1)
        if (level < 0) return "failed" to "missing level"
        val clamped = level.coerceIn(0, max)
        audio.setStreamVolume(AudioManager.STREAM_MUSIC, clamped, 0)
        return "succeeded" to "volume set to $clamped"
    }
}
