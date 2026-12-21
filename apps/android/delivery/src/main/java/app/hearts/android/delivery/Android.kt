package app.hearts.android.delivery

import android.Manifest
import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ContentProvider
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import org.json.JSONObject
import kotlin.concurrent.thread

/** The debug app's provisioned synthetic session, the same file N02's Client uses. */
internal class Binding(val port: Int, val session: String, val gate: HttpGate) {
    companion object {
        fun load(context: Context): Binding? {
            // Never accept a server address or a live credential from a message or link.
            if (context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE == 0) return null
            val file = context.filesDir.resolve("synthetic-session.json")
            if (!file.exists()) return null
            return runCatching {
                val config = JSONObject(file.readText())
                val port = config.getInt("port").also { require(it in 1..65535) }
                Binding(port, config.getString("device_session"), HttpGate(port, config.getString("transport")))
            }.getOrNull()
        }
    }
}

internal class AndroidAlerts(private val context: Context) : Alerts {
    private val manager = context.getSystemService(NotificationManager::class.java)

    override fun show(reference: String): Boolean {
        if (!manager.areNotificationsEnabled()) return false
        if (Build.VERSION.SDK_INT >= 33 && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
            != PackageManager.PERMISSION_GRANTED) return false
        manager.createNotificationChannel(NotificationChannel(CHANNEL, "결정할 일", NotificationManager.IMPORTANCE_DEFAULT))
        val open = PendingIntent.getActivity(context, reference.hashCode(),
            Intent(context, OpenActivity::class.java).putExtra(OpenActivity.REFERENCE, reference),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        fun neutral() = Notification.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("Hearts")
            .setContentText("확인할 일이 있어요.")
        // The lock screen shows the same neutral text. Details appear only after the recheck on open.
        manager.notify(reference, ID, neutral().setContentIntent(open).setAutoCancel(true)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setPublicVersion(neutral().build()).build())
        return true
    }

    override fun cancel(reference: String) = manager.cancel(reference, ID)

    private companion object {
        const val CHANNEL = "hearts-decisions"
        const val ID = 1
    }
}

class HeartsMessagingService : FirebaseMessagingService() {
    override fun onMessageReceived(message: RemoteMessage) {
        val wake = Wake.parse(message.data) ?: return
        val alerts = AndroidAlerts(this)
        // Without a route that can check first, never alert: the list only.
        val binding = Binding.load(this) ?: return alerts.cancel(wake.reference)
        Deliverer(binding.gate, alerts).receive(wake)
    }

    override fun onNewToken(registration: String) {
        Binding.load(this)?.gate?.register(registration)
    }
}

/** Notification tap target. Rechecks before the app shows anything about the Proposal. */
class OpenActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val reference = intent.getStringExtra(REFERENCE)?.takeIf { Wake.opaque(it) } ?: return finish()
        val binding = Binding.load(this)
        val alerts = AndroidAlerts(this)
        thread {
            val permit = binding?.let { Deliverer(it.gate, alerts).open(reference) }
            if (binding == null) alerts.cancel(reference)
            val launch = packageManager.getLaunchIntentForPackage(packageName)?.apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                if (binding != null) {
                    putExtra("port", binding.port)
                    putExtra("session", binding.session)
                    permit?.let { putExtra("proposal", it.proposalId) }
                }
            }
            runOnUiThread {
                launch?.let(::startActivity)
                finish()
            }
        }
    }

    companion object {
        const val REFERENCE = "app.hearts.android.delivery.REFERENCE"
    }
}

/** Starts FCM registration only when Firebase is configured and a checked route exists. */
class Registration : ContentProvider() {
    override fun onCreate(): Boolean {
        val context = context ?: return false
        if (FirebaseApp.getApps(context).isNotEmpty() && Binding.load(context) != null) {
            FirebaseMessaging.getInstance().isAutoInitEnabled = true
        }
        return true
    }

    override fun query(uri: Uri, projection: Array<out String>?, selection: String?,
                       selectionArgs: Array<out String>?, sortOrder: String?) = null
    override fun getType(uri: Uri): String? = null
    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?) = 0
    override fun update(uri: Uri, values: ContentValues?, selection: String?, selectionArgs: Array<out String>?) = 0
}
