package app.hearts.android

import android.net.Uri
import androidx.lifecycle.ViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.time.OffsetDateTime
import java.time.LocalTime
import java.time.LocalDateTime
import java.time.format.DateTimeParseException
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.UUID

internal fun JSONArray.strings() = List(length()) { getString(it) }

internal class Unsupported : IOException()

private val envelope = arrayOf("contract_version", "required_extensions", "requester_id", "owner_id",
    "agent_id", "roles", "device_session", "grant")

// Compare the v1 terms, not the encoding or future optional presentation fields.
// The contents of before/after are the actual change, not optional metadata.
private val identity = listOf("requester_id", "owner_id", "agent_id", "roles", "device_session", "grant")
private val terms = mapOf(
    "H03" to identity + listOf("origin", "reason", "evidence", "decision", "wake_on", "expires_at",
        "opportunity_id", "task_id", "proposal_id", "proposal_revision", "change", "questions",
        "missing_permissions", "limits", "status"),
    "H07" to identity + listOf("task_id", "step_id", "operation_key", "attempt_id", "state_revision",
        "assignment_revision", "state", "checkpoint", "control_holder", "wait_reason", "next_check"),
    "grant" to listOf("consent_version", "purpose", "audience", "channel", "allowed_fields",
        "destination", "valid_from", "valid_until"),
    "change" to listOf("action", "account_id", "target", "target_revision", "before", "after",
        "time_zone", "recipients", "cost", "effects", "reversible"),
    "cost" to listOf("amount", "unit"),
    "evidence" to listOf("owner_id", "account_id", "source_ref", "source_revision", "corrects")
)

private fun sameTerms(section: String?, left: Any?, right: Any?): Boolean = when {
    left is JSONArray && right is JSONArray -> left.length() == right.length() &&
        (0 until left.length()).all { sameTerms(section, left.get(it), right.get(it)) }
    left is JSONObject && right is JSONObject -> {
        val fields = terms[section]
        if (fields != null) fields.all { sameTerms(it, left.opt(it), right.opt(it)) }
        else left.length() == right.length() && left.keys().asSequence().all {
            right.has(it) && sameTerms(null, left.get(it), right.get(it))
        }
    }
    left == null || right == null -> left === right
    else -> left == right
}

// One Activity owns a single device session, task and step. Keep the watermark across
// configuration changes without saving the record in a persistent Bundle.
internal class StepHistory : ViewModel() {
    var applied: JSONObject? = null
}

internal class Client(private val port: Int, private val session: String, val proposal: String?,
                      val task: String?, val step: String?, private val history: StepHistory,
                      binding: File, private val now: () -> OffsetDateTime) {
    // The original K01 demo uses the public ID. A provisioned debug session uses
    // a separate synthetic transport value bound to this loopback port and ID.
    private val transport by lazy {
        if (!binding.exists()) session else {
            val config = JSONObject(binding.readText())
            require(config.getInt("port") == port && config.getString("device_session") == session)
            config.getString("transport")
        }
    }
    private val card get() = "proposals/${Uri.encode(requireNotNull(proposal))}"

    private class Rejected(val code: Int) : IOException()

    private suspend fun request(path: String, body: JSONObject? = null) = withContext(Dispatchers.IO) {
        val connection = URL("http://127.0.0.1:$port/v1/$path").openConnection() as HttpURLConnection
        try {
            connection.apply {
                connectTimeout = 4000
                readTimeout = 4000
                instanceFollowRedirects = false
                useCaches = false
                setRequestProperty("X-Device-Session", transport)
            }
            if (body != null) {
                val data = body.toString().toByteArray()
                connection.setRequestProperty("Content-Type", "application/json")
                connection.requestMethod = "POST"
                connection.setFixedLengthStreamingMode(data.size)
                connection.outputStream.use { it.write(data) }
            }
            if (connection.responseCode != 200) throw Rejected(connection.responseCode)
            connection.inputStream.bufferedReader().use { it.readText() }
        } finally {
            connection.disconnect()
        }
    }

    private fun verify(record: JSONObject, kind: String) {
        if (!record.getString("contract_version").matches(Regex("1[.](0|[1-9][0-9]*)[.](0|[1-9][0-9]*)"))
            || record.getJSONArray("required_extensions").length() != 0) throw Unsupported()
        require(record.getString("handoff") == kind && record.getString("device_session") == session)
    }

    private val taskPath get() = "tasks/${Uri.encode(task)}"
    private val stepPath get() = "$taskPath/steps/${Uri.encode(step)}"

    private fun stepRecord(record: JSONObject, kind: String): JSONObject {
        verify(record, kind)
        require(record.getString("task_id") == task && record.getString("step_id") == step)
        return record
    }

    // One client belongs to exactly one session and (task, step). A history read reconciles
    // a missed revision; delayed snapshots cannot restore controls for an older attempt.
    suspend fun progress(): JSONObject {
        val current = stepRecord(JSONObject(request(stepPath)), "H07")
        val records = JSONArray(request("$stepPath/history"))
        val latest = stepRecord(records.getJSONObject(records.length() - 1), "H07")
        val revision = latest.getLong("state_revision")
        for (observed in listOfNotNull(current, history.applied)) {
            val previous = observed.getLong("state_revision")
            if (revision < previous || (revision == previous && !sameTerms("H07", latest, observed))) {
                throw IOException()
            }
        }
        history.applied = latest
        return latest
    }

    suspend fun approval(): JSONObject? {
        val raw = try {
            request("$stepPath/approval")
        } catch (e: Rejected) {
            if (e.code in listOf(404, 409)) return null
            throw e
        }
        return stepRecord(JSONObject(raw), "H06")
    }

    suspend fun stop(progress: JSONObject): String? {
        val body = JSONObject(progress, envelope).put("task_id", task)
        val receipt = JSONObject(request("$taskPath/stop", body))
        require(receipt.getString("outcome") in listOf("received", "duplicate"))
        if (!receipt.has("confirmation")) return null
        val confirmation = receipt.getJSONObject("confirmation")
        require(confirmation.getJSONObject("scope").get("task_id") == task)
        val time = confirmation.getString("recorded_at")
        require(time.matches(Regex("""\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)""")))
        OffsetDateTime.parse(time)
        return time
    }

    suspend fun current(): Proposal {
        val record = JSONObject(request(card))
        verify(record, "H03")
        require(record.getString("proposal_id") == proposal)
        return Proposal(record)
    }

    // Return a replacement instead of applying the decision to anything but the displayed terms.
    suspend fun respond(item: Proposal, end: String?): Proposal? {
        val latest = current()
        if (!sameTerms("H03", item.record, latest.record)) return latest
        require(if (end == null) latest.canApprove else latest.needsEnd)
        val responseId = UUID.randomUUID().toString()
        val body = JSONObject(item.record, envelope)
            .put("handoff", "H04")
            .put("proposal_id", proposal)
            .put("proposal_revision", item.record.getLong("proposal_revision"))
            .put("respondent_id", item.record.getString("requester_id"))
            .put("response_id", responseId)
            .put("responded_at", now().format(DateTimeFormatter.ISO_OFFSET_DATE_TIME))
            .put("response", if (end == null) "approve" else "edit")
            .put("scope", "displayed_change")
        if (end != null) body.put("correction", JSONObject().put("end", end))
        val receipt = JSONObject(request("$card/responses", body))
        require(receipt.getString("response_id") == responseId && receipt.getString("outcome") in listOf("received", "duplicate"))
        return null
    }
}

internal class Proposal(val record: JSONObject) {
    private val change = record.getJSONObject("change")
    val title = change.getJSONArray("effects").strings().joinToString()
    val target = "${change.getString("account_id")} · ${change.getString("target")}"
    val status = record.getString("status")
    val reason = record.getString("reason")
    val zone = ZoneId.of(change.getString("time_zone"))
    private fun range(side: String): String {
        val times = change.getJSONObject(side)
        fun local(key: String) = OffsetDateTime.parse(times.getString(key)).atZoneSameInstant(zone)
        val start = local("start")
        val date = DateTimeFormatter.ofPattern("uuuu.MM.dd")
        val from = "${start.format(date)} ${start.toLocalTime()}"
        if (times.isNull("end")) return "$from · 종료 미정"
        val end = local("end")
        val day = if (start.toLocalDate() == end.toLocalDate()) "" else "${end.format(date)} "
        return "$from–$day${end.toLocalTime()}"
    }
    val before = range("before")
    val after = range("after")
    val evidence = record.getJSONArray("evidence").let { rows ->
        List(rows.length()) { rows.getJSONObject(it).run { "${getString("source_ref")} · 판본 ${get("source_revision")}" } }
    }
    val cost = change.getJSONObject("cost").run { "비용 ${get("amount")} ${getString("unit")}" }
    val recipients = change.getJSONArray("recipients").strings().joinToString().ifEmpty { "없음" }
    val reversible = if (change.getBoolean("reversible")) "되돌리기 가능" else "되돌릴 수 없음"
    val limits = record.getJSONArray("limits").strings()
    val missing = record.getJSONArray("missing_permissions").strings().map {
        if (it == "calendar.write") "일정 쓰기" else it
    }
    val questions = record.optJSONArray("questions")?.strings().orEmpty()
    val needsEnd = change.getJSONObject("after").isNull("end")
    val canApprove = missing.isEmpty() && questions.isEmpty() && !needsEnd
        && record.getString("decision") == "notify_now" && change.getString("action") == "calendar.change"

    fun correctedEnd(input: String): String? {
        if (input.length != 5 && input.length != 16) return null
        val start = OffsetDateTime.parse(change.getJSONObject("after").getString("start")).atZoneSameInstant(zone)
        val local = try {
            if (input.length == 5) start.toLocalDate().atTime(LocalTime.parse(input))
            else LocalDateTime.parse(input.replace(' ', 'T'))
        } catch (_: DateTimeParseException) { return null }
        val offset = zone.rules.getValidOffsets(local).singleOrNull() ?: return null
        return local.atOffset(offset).takeIf { it.isAfter(start.toOffsetDateTime()) }
            ?.format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)
    }
}
