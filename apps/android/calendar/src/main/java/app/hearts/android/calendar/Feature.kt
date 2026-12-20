package app.hearts.android.calendar

import androidx.compose.runtime.Composable

/** Register a no-argument implementation in the module's
 * src/main/resources/META-INF/services/app.hearts.android.calendar.Feature. */
interface Feature {
    val label: String
    @Composable fun Content(onBack: () -> Unit)
}
