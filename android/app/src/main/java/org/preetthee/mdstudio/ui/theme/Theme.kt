package org.preetthee.mdstudio.ui.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.MaterialExpressiveTheme
import androidx.compose.material3.MotionScheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * Extra semantic colors carried over from Preetthee's "Charcoal & Amber"
 * palette (config.py DARK_PALETTE / LIGHT_PALETTE) that Material 3 has no
 * direct slot for: match/mismatch accents and the mismatch row tint.
 */
@Immutable
data class MdExtendedColors(
    val green: Color,
    val yellow: Color,
    val red: Color,
    val warnBg: Color,
    val warnBorder: Color,
    val rowCard: Color,
    val sidebar: Color,
)

val LocalMdColors = staticCompositionLocalOf {
    MdExtendedColors(
        green = Color(0xFF43D17C),
        yellow = Color(0xFFF5C542),
        red = Color(0xFFEF6A5F),
        warnBg = Color(0xFF3A3014),
        warnBorder = Color(0xFF6B561F),
        rowCard = Color(0xFF212228),
        sidebar = Color(0xFF101114),
    )
}

private val DarkColors = darkColorScheme(
    primary = Color(0xFFF0A500),
    onPrimary = Color(0xFF161719),
    primaryContainer = Color(0xFF4A3500),
    onPrimaryContainer = Color(0xFFFFDF9E),
    secondary = Color(0xFFD8C39A),
    onSecondary = Color(0xFF2C2110),
    secondaryContainer = Color(0xFF3A3014),
    onSecondaryContainer = Color(0xFFFFE2A6),
    tertiary = Color(0xFF43D17C),
    onTertiary = Color(0xFF07210F),
    tertiaryContainer = Color(0xFF17452A),
    onTertiaryContainer = Color(0xFFB6F2CD),
    background = Color(0xFF17181C),
    onBackground = Color(0xFFE8E8EA),
    surface = Color(0xFF17181C),
    onSurface = Color(0xFFE8E8EA),
    surfaceVariant = Color(0xFF212228),
    onSurfaceVariant = Color(0xFF9497A0),
    surfaceContainerLowest = Color(0xFF101114),
    surfaceContainerLow = Color(0xFF212228),
    surfaceContainer = Color(0xFF212228),
    surfaceContainerHigh = Color(0xFF272931),
    surfaceContainerHighest = Color(0xFF2F313A),
    outline = Color(0xFF3C3E49),
    outlineVariant = Color(0xFF32343D),
    error = Color(0xFFEF6A5F),
    onError = Color(0xFF2B0A07),
    errorContainer = Color(0xFF5C1F1A),
    onErrorContainer = Color(0xFFFFDAD5),
    scrim = Color(0xFF000000),
    inverseSurface = Color(0xFFE8E8EA),
    inverseOnSurface = Color(0xFF17181C),
    inversePrimary = Color(0xFF7A5200),
)

private val LightColors = lightColorScheme(
    primary = Color(0xFFB45309),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFFBE3B5),
    onPrimaryContainer = Color(0xFF3A2500),
    secondary = Color(0xFF6D5A3A),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFEFE3CE),
    onSecondaryContainer = Color(0xFF2A1E0B),
    tertiary = Color(0xFF15803D),
    onTertiary = Color(0xFFFFFFFF),
    tertiaryContainer = Color(0xFFCDEFD7),
    onTertiaryContainer = Color(0xFF073018),
    background = Color(0xFFF7F5F1),
    onBackground = Color(0xFF26211C),
    surface = Color(0xFFF7F5F1),
    onSurface = Color(0xFF26211C),
    surfaceVariant = Color(0xFFFFFFFF),
    onSurfaceVariant = Color(0xFF6D6459),
    surfaceContainerLowest = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFFFFFFF),
    surfaceContainer = Color(0xFFFFFFFF),
    surfaceContainerHigh = Color(0xFFF0ECE4),
    surfaceContainerHighest = Color(0xFFE9E5DE),
    outline = Color(0xFFBCB4A8),
    outlineVariant = Color(0xFFD8D2C9),
    error = Color(0xFFB91C1C),
    onError = Color(0xFFFFFFFF),
    errorContainer = Color(0xFFFEE2E2),
    onErrorContainer = Color(0xFF450A0A),
    scrim = Color(0xFF000000),
    inverseSurface = Color(0xFF26211C),
    inverseOnSurface = Color(0xFFF7F5F1),
    inversePrimary = Color(0xFFF0A500),
)

private val DarkExtended = MdExtendedColors(
    green = Color(0xFF43D17C),
    yellow = Color(0xFFF5C542),
    red = Color(0xFFEF6A5F),
    warnBg = Color(0xFF3A3014),
    warnBorder = Color(0xFF6B561F),
    rowCard = Color(0xFF212228),
    sidebar = Color(0xFF101114),
)

private val LightExtended = MdExtendedColors(
    green = Color(0xFF15803D),
    yellow = Color(0xFFA16207),
    red = Color(0xFFB91C1C),
    warnBg = Color(0xFFFDF3D0),
    warnBorder = Color(0xFFE2C56B),
    rowCard = Color(0xFFFFFFFF),
    sidebar = Color(0xFFE9E5DE),
)

private val MdShapes = Shapes(
    extraSmall = RoundedCornerShape(8.dp),
    small = RoundedCornerShape(12.dp),
    medium = RoundedCornerShape(18.dp),
    large = RoundedCornerShape(24.dp),
    extraLarge = RoundedCornerShape(32.dp),
)

private val BaseTypography = Typography()

private val MdTypography = BaseTypography.copy(
    displaySmall = BaseTypography.displaySmall.copy(fontWeight = FontWeight.ExtraBold, letterSpacing = (-0.5).sp),
    headlineLarge = BaseTypography.headlineLarge.copy(fontWeight = FontWeight.ExtraBold),
    headlineMedium = BaseTypography.headlineMedium.copy(fontWeight = FontWeight.Bold),
    headlineSmall = BaseTypography.headlineSmall.copy(fontWeight = FontWeight.Bold),
    titleLarge = BaseTypography.titleLarge.copy(fontWeight = FontWeight.Bold),
    titleMedium = BaseTypography.titleMedium.copy(fontWeight = FontWeight.SemiBold),
    labelLarge = BaseTypography.labelLarge.copy(fontWeight = FontWeight.SemiBold),
)

@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun MdStudioTheme(
    darkTheme: Boolean,
    content: @Composable () -> Unit,
) {
    val scheme = if (darkTheme) DarkColors else LightColors
    val extended = if (darkTheme) DarkExtended else LightExtended
    CompositionLocalProvider(LocalMdColors provides extended) {
        MaterialExpressiveTheme(
            colorScheme = scheme,
            motionScheme = MotionScheme.expressive(),
            shapes = MdShapes,
            typography = MdTypography,
            content = content,
        )
    }
}
