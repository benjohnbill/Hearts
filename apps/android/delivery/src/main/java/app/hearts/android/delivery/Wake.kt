package app.hearts.android.delivery

import java.util.UUID

/** The whole FCM data payload: one opaque reference and nothing that could be displayed. */
sealed interface Wake {
    val reference: String

    data class Refresh(override val reference: String) : Wake
    data class Withdraw(override val reference: String) : Wake

    companion object {
        fun parse(data: Map<String, String>): Wake? {
            // Any other key means the sender added content. Never act on such a message.
            val entry = data.entries.singleOrNull() ?: return null
            if (!opaque(entry.value)) return null
            return when (entry.key) {
                "reference" -> Refresh(entry.value)
                "withdraw" -> Withdraw(entry.value)
                else -> null
            }
        }

        fun opaque(value: String?): Boolean =
            value != null && runCatching { UUID.fromString(value).toString() == value }.getOrDefault(false)
    }
}
