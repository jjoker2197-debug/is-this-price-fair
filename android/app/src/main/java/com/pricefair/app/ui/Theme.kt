package com.pricefair.app.ui

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pricefair.app.R
import java.text.NumberFormat
import java.util.Locale
import kotlin.math.abs

/** The app palette, taken from the reference design. Same values as design/graphics. */
object Palette {
    val Background = Color(0xFF08080E)
    val Lime = Color(0xFFB6FF00)
    val Orange = Color(0xFFFFBE5D)
    val Coral = Color(0xFFFD5D5D)
    val Card = Color(0xFF2A2A2E)
    val CardSunken = Color(0xFF1C1C22)
    val Line = Color(0xFF3A3A42)
    val Muted = Color(0xFF8A8A93)
    val High = Color(0xFFFF8A5B)
    val Sky = Color(0xFF7FD4FF)
    val White = Color(0xFFFFFFFF)
    val Soft = Color(0xFFC9C9D1)
    val Raised = Color(0xFF16161D)
}

private val Colors = darkColorScheme(
    primary = Palette.Lime,
    onPrimary = Palette.Background,
    primaryContainer = Palette.Lime,
    onPrimaryContainer = Palette.Background,
    secondary = Palette.Orange,
    onSecondary = Palette.Background,
    tertiary = Palette.Coral,
    onTertiary = Palette.Background,
    error = Palette.Coral,
    onError = Palette.Background,
    background = Palette.Background,
    onBackground = Palette.White,
    surface = Palette.Background,
    onSurface = Palette.White,
    surfaceVariant = Palette.Card,
    onSurfaceVariant = Color(0xFFC9C9D1),
    surfaceContainerLowest = Palette.Background,
    surfaceContainerLow = Palette.CardSunken,
    surfaceContainer = Palette.CardSunken,
    surfaceContainerHigh = Palette.Card,
    surfaceContainerHighest = Palette.Card,
    outline = Palette.Line,
    outlineVariant = Palette.Line,
    secondaryContainer = Palette.Lime,
    onSecondaryContainer = Palette.Background,
)

/** Plus Jakarta Sans (SIL Open Font License). Scripts it lacks, like Devanagari, fall back to the phone's fonts. */
@OptIn(ExperimentalTextApi::class)
private val Jakarta = FontFamily(
    listOf(400, 500, 600, 700, 800).map { w ->
        Font(R.font.plus_jakarta_sans, FontWeight(w), variationSettings = FontVariation.Settings(FontVariation.weight(w)))
    }
)

private val Type = Typography().let { t ->
    fun TextStyle.j() = copy(fontFamily = Jakarta)
    t.copy(
        displaySmall = t.displaySmall.j().copy(fontWeight = FontWeight.ExtraBold, letterSpacing = (-1).sp),
        headlineLarge = t.headlineLarge.j().copy(fontWeight = FontWeight.ExtraBold, letterSpacing = (-0.8).sp),
        headlineMedium = t.headlineMedium.j().copy(fontWeight = FontWeight.ExtraBold, letterSpacing = (-0.6).sp),
        headlineSmall = t.headlineSmall.j().copy(fontWeight = FontWeight.Bold, letterSpacing = (-0.3).sp),
        titleLarge = t.titleLarge.j().copy(fontWeight = FontWeight.Bold, letterSpacing = (-0.2).sp),
        titleMedium = t.titleMedium.j().copy(fontWeight = FontWeight.SemiBold),
        titleSmall = t.titleSmall.j().copy(fontWeight = FontWeight.SemiBold),
        labelLarge = t.labelLarge.j().copy(fontWeight = FontWeight.Bold, fontSize = 16.sp),
        labelMedium = t.labelMedium.j().copy(fontWeight = FontWeight.SemiBold),
        labelSmall = t.labelSmall.j().copy(fontWeight = FontWeight.SemiBold),
        bodyLarge = t.bodyLarge.j().copy(lineHeight = 24.sp),
        bodyMedium = t.bodyMedium.j().copy(lineHeight = 21.sp),
        bodySmall = t.bodySmall.j(),
    )
}

private val AppShapes = Shapes(
    small = RoundedCornerShape(14.dp),
    medium = RoundedCornerShape(20.dp),
    large = RoundedCornerShape(24.dp),
    extraLarge = RoundedCornerShape(28.dp),
)

@Composable
fun PriceFairTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = Colors, typography = Type, shapes = AppShapes) {
        // Text with no colour of its own is white on every screen, including the welcome pages.
        CompositionLocalProvider(LocalContentColor provides Palette.White, content = content)
    }
}

val MutedText: TextStyle
    @Composable get() = MaterialTheme.typography.bodyMedium.copy(color = Palette.Muted)

/** Verdict colours: always shown with a badge shape and words, never colour alone. */
fun verdictColor(verdict: String): Color = when (verdict) {
    "fair" -> Palette.Lime
    "slightly_high" -> Palette.Orange
    "high" -> Palette.High
    "very_high" -> Palette.Coral
    "too_cheap" -> Palette.Sky
    "pick" -> Palette.Orange
    else -> Palette.Muted
}

@StringRes
fun verdictLabel(verdict: String): Int = when (verdict) {
    "fair" -> R.string.verdict_fair
    "slightly_high" -> R.string.verdict_slightly_high
    "high" -> R.string.verdict_high
    "very_high" -> R.string.verdict_very_high
    "too_cheap" -> R.string.verdict_too_cheap
    "pick" -> R.string.verdict_pick
    else -> R.string.verdict_unknown
}

@DrawableRes
fun verdictBadge(verdict: String): Int = when (verdict) {
    "fair" -> R.drawable.ic_verdict_fair
    "slightly_high" -> R.drawable.ic_verdict_slightly_high
    "high" -> R.drawable.ic_verdict_high
    "very_high" -> R.drawable.ic_verdict_very_high
    "too_cheap" -> R.drawable.ic_verdict_too_cheap
    else -> R.drawable.ic_verdict_unknown
}

@StringRes
fun confidenceLabel(label: String): Int = when (label) {
    "high" -> R.string.conf_high
    "medium" -> R.string.conf_medium
    else -> R.string.conf_low
}

/** Money in whole units for amounts of 100 or more, the way people say prices. */
fun money(minor: Long, currency: String): String {
    val major = minor / 100.0
    val nf = NumberFormat.getNumberInstance(Locale.getDefault()).apply {
        minimumFractionDigits = 0
        maximumFractionDigits = if (abs(major) >= 100 || major % 1.0 == 0.0) 0 else 2
    }
    return "$currency ${nf.format(major)}"
}
