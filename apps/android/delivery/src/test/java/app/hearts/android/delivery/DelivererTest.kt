package app.hearts.android.delivery

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import java.net.InetAddress
import java.net.ServerSocket
import kotlin.concurrent.thread

private const val REF = "4a2dd8d1-311a-4b6a-9e83-98928887599b"

private class FakeGate(var verdict: Verdict, var reportStatus: Int = 200) : Gate {
    val checks = mutableListOf<String>()
    val reports = mutableListOf<String>()
    override fun check(reference: String) = verdict.also { checks += reference }
    override fun report(reference: String, event: String) = reportStatus.also { reports += event }
}

private class FakeAlerts(var allowed: Boolean = true) : Alerts {
    val visible = mutableSetOf<String>()
    var shown = 0
    override fun show(reference: String) = allowed.also { if (it) { visible += reference; shown++ } }
    override fun cancel(reference: String) { visible -= reference }
}

class WakeTest {
    @Test fun onlyAnOpaqueReferenceIsAccepted() {
        assertEquals(Wake.Refresh(REF), Wake.parse(mapOf("reference" to REF)))
        assertEquals(Wake.Withdraw(REF), Wake.parse(mapOf("withdraw" to REF)))
        assertNull(Wake.parse(mapOf("reference" to REF, "title" to "면접 시간 변경")))
        assertNull(Wake.parse(mapOf("reference" to "p42")))
        assertNull(Wake.parse(mapOf("reference" to REF.uppercase())))
        assertNull(Wake.parse(emptyMap()))
        assertNull(Wake.parse(mapOf("body" to REF)))
    }
}

class DelivererTest {
    private val permit = Verdict.Permit("p42", 1)

    @Test fun permittedWakeShowsOneNeutralAlertAndOpensAfterRecheck() {
        val gate = FakeGate(permit)
        val alerts = FakeAlerts()
        val deliverer = Deliverer(gate, alerts)
        assertEquals(Outcome.DISPLAYED, deliverer.receive(Wake.Refresh(REF)))
        assertEquals(Outcome.DISPLAYED, deliverer.receive(Wake.Refresh(REF)))
        assertEquals(setOf(REF), alerts.visible)
        assertEquals(permit, deliverer.open(REF))
        assertEquals(listOf(REF, REF, REF), gate.checks)
        assertEquals(listOf("displayed", "displayed", "opened"), gate.reports)
    }

    @Test fun rejectionDuringDelayShowsNothing() {
        for (code in listOf(404, 409)) {
            val gate = FakeGate(Verdict.Deny(code))
            val alerts = FakeAlerts()
            assertEquals(Outcome.SUPPRESSED, Deliverer(gate, alerts).receive(Wake.Refresh(REF)))
            assertEquals(0, alerts.shown)
            assertEquals(listOf("suppressed"), gate.reports)
        }
    }

    @Test fun deniedAuthorityOrNoAnswerMeansListOnly() {
        for (verdict in listOf(Verdict.Deny(403), Verdict.Deny(422), Verdict.Unavailable)) {
            val alerts = FakeAlerts()
            assertEquals(Outcome.LIST_ONLY, Deliverer(FakeGate(verdict), alerts).receive(Wake.Refresh(REF)))
            assertEquals(0, alerts.shown)
        }
    }

    @Test fun disabledNotificationsMeansListOnly() {
        val gate = FakeGate(permit)
        assertEquals(Outcome.LIST_ONLY, Deliverer(gate, FakeAlerts(allowed = false)).receive(Wake.Refresh(REF)))
        assertEquals(listOf("list_only"), gate.reports)
    }

    @Test fun refusedDisplayReportRemovesTheAlert() {
        val alerts = FakeAlerts()
        assertEquals(Outcome.SUPPRESSED, Deliverer(FakeGate(permit, reportStatus = 409), alerts).receive(Wake.Refresh(REF)))
        assertEquals(emptySet<String>(), alerts.visible)
    }

    @Test fun withdrawalAndStaleOpenRemoveTheVisibleAlert() {
        val gate = FakeGate(permit)
        val alerts = FakeAlerts()
        val deliverer = Deliverer(gate, alerts)
        deliverer.receive(Wake.Refresh(REF))
        gate.verdict = Verdict.Deny(409)
        assertNull(deliverer.open(REF))
        assertEquals(emptySet<String>(), alerts.visible)
        deliverer.receive(Wake.Refresh(REF))
        assertEquals(Outcome.WITHDRAWN, deliverer.receive(Wake.Withdraw(REF)))
        assertEquals(listOf("displayed", "suppressed", "suppressed", "withdrawn"), gate.reports)
    }
}

class HttpGateTest {
    private lateinit var server: ServerSocket
    private val seen = mutableListOf<Triple<String, String, String?>>()
    private var status = 200
    private var reply = """{"reference":"$REF","proposal_id":"p42","proposal_revision":3}"""

    /** A minimal loopback HTTP/1.1 peer: the Android unit-test classpath has no JDK HTTP server. */
    @Before fun start() {
        server = ServerSocket(0, 8, InetAddress.getByName("127.0.0.1"))
        thread(isDaemon = true) {
            while (!server.isClosed) {
                val socket = runCatching { server.accept() }.getOrNull() ?: break
                socket.use {
                    val input = it.getInputStream().bufferedReader()
                    val line = input.readLine() ?: return@use
                    val headers = generateSequence { input.readLine()?.takeIf(String::isNotEmpty) }
                        .associate { header -> header.substringBefore(':').lowercase() to header.substringAfter(':').trim() }
                    val size = headers["content-length"]?.toInt() ?: 0
                    val body = if (size > 0) CharArray(size).also { chars -> input.read(chars) }.concatToString() else null
                    val (method, path) = line.split(" ")
                    synchronized(seen) { seen += Triple("$method $path", headers["x-device-session"] ?: "", body) }
                    val data = reply.toByteArray()
                    it.getOutputStream().apply {
                        write("HTTP/1.1 $status X\r\nContent-Type: application/json\r\nContent-Length: ${data.size}\r\nConnection: close\r\n\r\n".toByteArray())
                        write(data)
                        flush()
                    }
                }
            }
        }
    }

    @After fun stop() = server.close()

    private fun gate() = HttpGate(server.localPort, "synthetic-value")

    @Test fun checkParsesOnlyAMatchingPermit() {
        assertEquals(Verdict.Permit("p42", 3), gate().check(REF))
        assertEquals(Triple("GET /v1/fcm/wakes/$REF", "synthetic-value", null), seen.single())
        reply = """{"reference":"00000000-0000-0000-0000-000000000000","proposal_id":"p42","proposal_revision":3}"""
        assertEquals(Verdict.Deny(422), gate().check(REF))
        reply = "not json"
        assertEquals(Verdict.Deny(422), gate().check(REF))
        status = 409
        assertEquals(Verdict.Deny(409), gate().check(REF))
    }

    @Test fun reportsPostOnlyTheEvent() {
        assertEquals(200, gate().report(REF, "displayed"))
        assertEquals(Triple("POST /v1/fcm/wakes/$REF/receipts", "synthetic-value", """{"event":"displayed"}"""), seen.single())
    }

    @Test fun noServerIsUnavailableNotPermit() {
        val closed = ServerSocket(0).use { it.localPort }
        assertEquals(Verdict.Unavailable, HttpGate(closed, "synthetic-value", timeout = 500).check(REF))
        assertEquals(0, HttpGate(closed, "synthetic-value", timeout = 500).report(REF, "list_only"))
    }
}
