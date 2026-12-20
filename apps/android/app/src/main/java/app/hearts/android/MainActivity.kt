package app.hearts.android

import android.os.Bundle
import app.hearts.android.calendar.Feature
import java.util.ServiceLoader
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import java.time.OffsetDateTime
import org.json.JSONException
import java.io.IOException
import java.time.DateTimeException

class MainActivity : ComponentActivity() {
    private var visit by mutableIntStateOf(0)
    private val history by viewModels<StepHistory>()

    override fun onResume() {
        super.onResume()
        visit++
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val port = intent.getIntExtra("port", 0)
        val session = intent.getStringExtra("session")
        val proposal = intent.getStringExtra("proposal")
        val task = intent.getStringExtra("task")
        val step = intent.getStringExtra("step")
        // K01 provisions synthetic sessions. Never accept a server URL or a live credential from a link.
        val client = if (BuildConfig.DEBUG && port in 1..65535 && session != null &&
            (proposal != null || task != null && step != null))
            Client(port, session, proposal, task, step, history, filesDir.resolve("synthetic-session.json")) {
                intent.getStringExtra("now")?.let { OffsetDateTime.parse(it) } ?: OffsetDateTime.now()
            } else null
        setContent {
            val colors = if (isSystemInDarkTheme()) darkColorScheme(primary = Color(0xff80d8cb),
                onPrimary = Color(0xff003730), surfaceContainer = Color(0xff1c302e)) else
                lightColorScheme(primary = Color(0xff00695f), onPrimary = Color.White,
                    surface = Color(0xfffafcfb), surfaceContainer = Color(0xffe5f3ef))
            MaterialTheme(colorScheme = colors) {
                Surface(Modifier.fillMaxSize()) {
                    Column(Modifier.safeDrawingPadding().padding(horizontal = 20.dp)) {
                        if (client == null) Title("연결된 세션이 없어요") else {
                            Text("Hearts · 합성 예시", Modifier.padding(top = 8.dp),
                                style = MaterialTheme.typography.labelLarge, color = colors.primary)
                            if (proposal == null) Progress(client, visit) else Decisions(client, visit)
                        }
                    }
                }
            }
        }
    }
}

@Composable
internal fun Title(text: String) {
    Text(text, Modifier.padding(top = 16.dp, bottom = 8.dp).semantics { heading() },
        style = MaterialTheme.typography.headlineSmall)
}

@Composable
private fun Decisions(client: Client, visit: Int) {
    var receipt by rememberSaveable(client.proposal) { mutableStateOf<String?>(null) }
    var answered by rememberSaveable(client.proposal) { mutableLongStateOf(0L) }
    val features = remember { ServiceLoader.load(Feature::class.java, Feature::class.java.classLoader).toList() }
    var selected by rememberSaveable { mutableStateOf<String?>(null) }
    features.firstOrNull { it.javaClass.name == selected }?.let {
        BackHandler { selected = null }
        it.Content { selected = null }
        return
    }
    var taskView by rememberSaveable { mutableStateOf(false) }
    if (taskView) {
        BackHandler { taskView = false }
        TextButton(onClick = { taskView = false }) { Text("목록으로") }
        Progress(client, visit)
        return
    }
    var detail by rememberSaveable { mutableStateOf(false) }
    var refresh by remember { mutableIntStateOf(0) }
    var proposal by remember { mutableStateOf<Proposal?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    suspend fun attempt(block: suspend () -> Unit) {
        val unavailable = "최신 내용을 확인할 수 없어요. 연결과 권한을 확인해 주세요."
        error = try {
            block()
            null
        } catch (_: Unsupported) { "지원하지 않는 요청이에요. 앱을 업데이트해 주세요." }
        catch (_: IOException) { unavailable }
        catch (_: JSONException) { unavailable }
        catch (_: IllegalArgumentException) { unavailable }
        catch (_: DateTimeException) { unavailable }
    }
    val scope = rememberCoroutineScope()
    var sending by remember { mutableStateOf(false) }
    BackHandler(detail) { detail = false }
    LaunchedEffect(detail, refresh, visit) {
        error = null
        proposal = null
        attempt { proposal = client.current() }
    }
    if (detail) TextButton(onClick = { detail = false }) { Text("목록으로") }
    else Title("결정할 일")
    val item = proposal
    val awaitingUpdate = receipt != null && (item == null || item.record.getLong("proposal_revision") <= answered)
    if (awaitingUpdate || error != null) {
        if (awaitingUpdate) Text(receipt!!, Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        else Text(error!!)
        OutlinedButton(onClick = { refresh++ }) { Text("다시 확인") }
    } else if (item == null) {
        LinearProgressIndicator(Modifier.fillMaxWidth())
    } else if (!detail) {
        ListItem(headlineContent = { Text(item.title) }, supportingContent = { Text(item.reason) },
            overlineContent = { Text(item.status, color = MaterialTheme.colorScheme.primary) },
            modifier = Modifier.clickable(role = Role.Button, onClickLabel = "변경안 보기") { detail = true })
        HorizontalDivider()
    } else {
        Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Title(item.title)
            Text(item.target)
            Text(item.reason)
            Text(item.zone.id, style = MaterialTheme.typography.labelLarge)
            Text("변경 전  ${item.before}")
            Surface(color = MaterialTheme.colorScheme.surfaceContainer, shape = MaterialTheme.shapes.medium) {
                Text("변경 후  ${item.after}", Modifier.fillMaxWidth().padding(12.dp),
                    style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
            }
            Title("근거")
            item.evidence.forEach { Text(it) }
            Title("승인 조건")
            Text("${item.cost} · 수신자 ${item.recipients}")
            Text((item.limits + item.reversible).joinToString(" · "))
            if (item.missing.isNotEmpty()) Text("${item.missing.joinToString()} 권한이 필요해요. 승인만으로 일정이 바뀌지 않아요.")
            item.questions.forEach { Text(it, Modifier.semantics { liveRegion = LiveRegionMode.Polite }) }
            var input by remember(item) { mutableStateOf("") }
            val end = if (item.needsEnd) item.correctedEnd(input) else null
            if (item.needsEnd) {
                OutlinedTextField(input, { input = it }, label = { Text("종료 시각 입력") },
                    supportingText = { Text("시작 이후 시각을 입력하세요. 같은 날은 HH:mm, 다른 날은 YYYY-MM-DD HH:mm") },
                    isError = input.isNotEmpty() && end == null, singleLine = true, modifier = Modifier.fillMaxWidth())
            }
            if (item.canApprove || item.needsEnd) Button(onClick = {
                if (!sending) {
                    sending = true
                    scope.launch {
                        attempt {
                            val replacement = client.respond(item, end)
                            if (replacement != null) proposal = replacement
                            else {
                                answered = item.record.getLong("proposal_revision")
                                receipt = if (end == null) "승인 응답을 보냈어요. 실제 변경 여부는 아직 확인되지 않았어요."
                                    else "수정 요청을 보냈어요. 새 변경안을 확인한 뒤 다시 승인해 주세요."
                            }
                        }
                        sending = false
                    }
                }
            }, enabled = !sending && (item.canApprove || end != null),
                modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp)) {
                Text(if (sending) "응답 보내는 중" else if (item.needsEnd) "수정 요청" else "변경안 승인")
            }
            Spacer(Modifier.height(16.dp))
        }
    }
    if (!detail && client.task != null && client.step != null) {
        TextButton(onClick = { taskView = true }) { Text("진행 중인 일") }
    }
    if (!detail) features.forEach { feature ->
        TextButton(onClick = { selected = feature.javaClass.name }) { Text(feature.label) }
    }
}
