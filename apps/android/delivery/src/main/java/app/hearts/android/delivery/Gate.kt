package app.hearts.android.delivery

import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

sealed interface Verdict {
    /** Display is permitted now. The Proposal itself is fetched again when opened. */
    data class Permit(val proposalId: String, val revision: Long) : Verdict
    /** 403 session or authority, 404 unknown here, 409 withdrawn or replaced, 422 malformed. */
    data class Deny(val code: Int) : Verdict
    /** No answer. Never a reason to display. */
    data object Unavailable : Verdict
}

interface Gate {
    fun check(reference: String): Verdict
    /** Returns the HTTP status, or 0 when the API could not be reached. */
    fun report(reference: String, event: String): Int
}

/** contracts/ext/D02 over loopback with the provisioned session value. */
class HttpGate(private val port: Int, private val credential: String, private val timeout: Int = 4000) : Gate {
    private fun call(path: String, body: JSONObject? = null): Pair<Int, String?> {
        val connection = try {
            URL("http://127.0.0.1:$port/v1/fcm/$path").openConnection() as HttpURLConnection
        } catch (_: IOException) {
            return 0 to null
        }
        return try {
            connection.connectTimeout = timeout
            connection.readTimeout = timeout
            connection.instanceFollowRedirects = false
            connection.useCaches = false
            connection.setRequestProperty("X-Device-Session", credential)
            if (body != null) {
                val data = body.toString().toByteArray()
                connection.requestMethod = "POST"
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.setFixedLengthStreamingMode(data.size)
                connection.outputStream.use { it.write(data) }
            }
            val code = connection.responseCode
            code to if (code == 200) connection.inputStream.bufferedReader().use { it.readText() } else null
        } catch (_: IOException) {
            0 to null
        } finally {
            connection.disconnect()
        }
    }

    override fun check(reference: String): Verdict {
        val (code, text) = call("wakes/$reference")
        if (code == 0) return Verdict.Unavailable
        if (code != 200 || text == null) return Verdict.Deny(code)
        return try {
            val result = JSONObject(text)
            if (result.getString("reference") != reference) Verdict.Deny(422)
            else Verdict.Permit(result.getString("proposal_id"), result.getLong("proposal_revision"))
        } catch (_: JSONException) {
            Verdict.Deny(422)
        }
    }

    override fun report(reference: String, event: String) =
        call("wakes/$reference/receipts", JSONObject().put("event", event)).first

    fun register(address: String) = call("registrations", JSONObject().put("registration", address)).first
}
