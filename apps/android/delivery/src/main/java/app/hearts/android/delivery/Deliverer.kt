package app.hearts.android.delivery

/** The visible surface. Every alert uses the same neutral text. */
interface Alerts {
    /** Returns false when the user or the system does not allow alerts: the list only. */
    fun show(reference: String): Boolean
    fun cancel(reference: String)
}

enum class Outcome(val event: String) {
    DISPLAYED("displayed"), SUPPRESSED("suppressed"), LIST_ONLY("list_only"), WITHDRAWN("withdrawn")
}

/** Check before any banner, sound or vibration, and again on open. */
class Deliverer(private val gate: Gate, private val alerts: Alerts) {
    fun receive(wake: Wake): Outcome {
        val reference = wake.reference
        if (wake is Wake.Withdraw) {
            alerts.cancel(reference)
            gate.report(reference, Outcome.WITHDRAWN.event)
            return Outcome.WITHDRAWN
        }
        val outcome = when (val verdict = gate.check(reference)) {
            is Verdict.Permit -> if (alerts.show(reference)) Outcome.DISPLAYED else Outcome.LIST_ONLY
            is Verdict.Deny -> if (verdict.code == 404 || verdict.code == 409) Outcome.SUPPRESSED else Outcome.LIST_ONLY
            Verdict.Unavailable -> Outcome.LIST_ONLY
        }
        if (outcome != Outcome.DISPLAYED) alerts.cancel(reference)
        // A display the server refuses to record was withdrawn in between. Remove it.
        if (gate.report(reference, outcome.event) != 200 && outcome == Outcome.DISPLAYED) {
            alerts.cancel(reference)
            return Outcome.SUPPRESSED
        }
        return outcome
    }

    /** Returns the Proposal to open, or null to remove the alert and open the list. */
    fun open(reference: String): Verdict.Permit? {
        val verdict = gate.check(reference)
        if (verdict is Verdict.Permit && gate.report(reference, "opened") == 200) return verdict
        alerts.cancel(reference)
        if (verdict !is Verdict.Permit) gate.report(reference, Outcome.SUPPRESSED.event)
        return null
    }
}
