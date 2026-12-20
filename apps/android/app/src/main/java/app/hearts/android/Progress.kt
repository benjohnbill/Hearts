package app.hearts.android

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.IOException
import java.time.format.DateTimeParseException
import org.json.JSONException

@Composable
internal fun Progress(client: Client, visit: Int) {
    var current by remember(visit) { mutableStateOf<JSONObject?>(null) }
    var approval by remember(visit) { mutableStateOf<JSONObject?>(null) }
    var error by remember(visit) { mutableStateOf<String?>(null) }
    var requested by rememberSaveable { mutableStateOf(false) }
    var recordedAt by rememberSaveable { mutableStateOf<String?>(null) }
    var pending by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    Title("작업 상태")
    LaunchedEffect(visit) {
        try {
            current = client.progress()
            approval = client.approval()
        } catch (_: IOException) { error = "최신 상태 또는 승인 기록을 확인할 수 없어요." }
        catch (_: JSONException) { error = "작업 기록이 올바르지 않아요." }
        catch (_: IllegalArgumentException) { error = "작업 기록이 일치하지 않아요." }
    }
    error?.let { Text(it) }
    val state = current ?: return
    Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(state.getString("checkpoint"), style = MaterialTheme.typography.titleLarge)
        if (!state.isNull("wait_reason")) Text(state.getString("wait_reason"))
        Text("담당 ${state.getString("control_holder")} · 판본 ${state.getLong("state_revision")}")
        if (state.getString("state") in listOf("running", "pending", "waiting", "partial")) {
            if (requested) {
                val message = if (recordedAt == null)
                    "중지 요청을 보냈어요. 실제 중지 여부는 아직 확인되지 않았어요."
                else "중지 요청이 기록됐어요. 기록 시각 $recordedAt"
                Text(message, Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            }
            if (recordedAt == null) OutlinedButton(onClick = {
                if (!pending) {
                    pending = true
                    scope.launch {
                        try {
                            recordedAt = client.stop(state)
                            requested = true
                            error = null
                        } catch (_: IOException) { error = "중지 접수 여부를 확인할 수 없어요." }
                        catch (_: JSONException) { error = "중지 요청의 기록 여부를 확인할 수 없어요." }
                        catch (_: IllegalArgumentException) { error = "중지 요청의 기록 여부를 확인할 수 없어요." }
                        catch (_: DateTimeParseException) { error = "중지 요청의 기록 여부를 확인할 수 없어요." }
                        pending = false
                    }
                }
            }, enabled = !pending, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp)) {
                Text(if (requested) "작업 중지 다시 요청" else "작업 중지")
            }
        }
        approval?.let { record ->
            Title("승인 기록")
            val change = record.getJSONObject("change")
            Text("${change.getString("account_id")} · ${change.getString("target")}")
            val cost = change.getJSONObject("cost")
            Text("비용 ${cost.get("amount")} ${cost.getString("unit")}")
            Text("승인 기한 ${record.getString("expires_at")}")
        }
    }
}
