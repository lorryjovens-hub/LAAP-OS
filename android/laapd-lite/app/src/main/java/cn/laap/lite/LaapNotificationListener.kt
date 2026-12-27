package cn.laap.lite

import android.app.Notification
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import org.json.JSONObject

class LaapNotificationListener : NotificationListenerService() {
    override fun onNotificationPosted(sbn: StatusBarNotification) {
        if (sbn.packageName == packageName) return
        val notification = sbn.notification
        if ((notification.flags and Notification.FLAG_GROUP_SUMMARY) != 0) return
        val hasText = !notification.extras
            .getCharSequence(Notification.EXTRA_TEXT)
            .isNullOrBlank()
        val payload = JSONObject()
            .put("package", sbn.packageName)
            .put("category", notification.category ?: "")
            .put("priority", notification.priority)
            .put("ongoing", sbn.isOngoing)
            .put("text_available", hasText)
        LaapBridgeService.enqueueNotification(payload)
    }
}
