@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package com.pricefair.app.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.text.format.DateUtils
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.ContextCompat
import com.pricefair.app.data.Place
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.caverock.androidsvg.RenderOptions
import kotlinx.coroutines.delay
import com.caverock.androidsvg.SVG
import com.pricefair.app.R
import com.pricefair.app.data.CheckResult
import com.pricefair.app.data.HistoryItem
import com.pricefair.app.data.LineResult
import com.pricefair.app.ocr.AppLanguages
import com.pricefair.app.ocr.BillLanguage
import com.pricefair.app.ocr.BillLanguages

private data class Category(val value: String?, @StringRes val label: Int, @DrawableRes val icon: Int)

private val CATEGORIES = listOf(
    Category(null, R.string.cat_any, R.drawable.ic_cat_any),
    Category("vehicle", R.string.cat_vehicle, R.drawable.ic_cat_vehicle),
    Category("electronics", R.string.cat_electronics, R.drawable.ic_cat_electronics),
    Category("appliance", R.string.cat_appliance, R.drawable.ic_cat_appliance),
    Category("home", R.string.cat_home, R.drawable.ic_cat_home),
    Category("farm", R.string.cat_farm, R.drawable.ic_cat_farm),
)

private val CardShape = RoundedCornerShape(24.dp)
private val HeroShape = RoundedCornerShape(32.dp)

@Composable
fun PriceFairApp(vm: CheckViewModel = viewModel()) {
    val state by vm.state.collectAsStateWithLifecycle()
    var languageDialog by remember { mutableStateOf(false) }

    if (languageDialog) {
        AppLanguageDialog(current = state.appLanguage, onPick = { vm.setAppLanguage(it); languageDialog = false },
            onDismiss = { languageDialog = false })
    }

    if (state.screen is Screen.Onboarding) {
        OnboardingScreen(state.appLanguage, onLanguage = { languageDialog = true }, onDone = vm::finishOnboarding)
        return
    }

    val atHome = state.screen is Screen.Home
    BackHandler(enabled = !atHome) { vm.goHome() }
    Scaffold(
        containerColor = Palette.Background,
        topBar = { TopBar(showBack = !atHome, appLanguage = state.appLanguage, onBack = vm::goHome, onLanguage = { languageDialog = true }) },
    ) { padding ->
        Box(Modifier.padding(padding).fillMaxSize()) {
            when (val screen = state.screen) {
                Screen.Onboarding, Screen.Home -> HomeScreen(state, vm)
                is Screen.Review -> ReviewScreen(screen, vm)
                is Screen.Working -> WorkingScreen(screen)
                is Screen.Result -> ResultScreen(screen, vm)
                is Screen.Failed -> FailedScreen(screen, vm)
            }
        }
    }
}

@Composable
private fun TopBar(showBack: Boolean, appLanguage: String, onBack: () -> Unit, onLanguage: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().statusBarsPadding().padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (showBack) {
            IconButton(onClick = onBack, modifier = Modifier.size(40.dp).background(Palette.Card, CircleShape)) {
                Icon(painterResource(R.drawable.ic_back), null, tint = Palette.White)
            }
        } else {
            Box(Modifier.size(40.dp).background(Palette.Lime, RoundedCornerShape(12.dp)), contentAlignment = Alignment.Center) {
                Icon(painterResource(R.drawable.ic_receipt), null, Modifier.size(24.dp), tint = Palette.Background)
            }
        }
        Spacer(Modifier.width(12.dp))
        Text(stringResource(R.string.app_name), style = MaterialTheme.typography.titleLarge, maxLines = 1,
            overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        LanguagePill(appLanguage, onLanguage)
    }
}

@Composable
private fun LanguagePill(appLanguage: String, onClick: () -> Unit) {
    Row(
        Modifier.clip(CircleShape).background(Palette.Card).clickable(onClick = onClick).padding(horizontal = 12.dp, vertical = 9.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(painterResource(R.drawable.ic_language), stringResource(R.string.app_language), Modifier.size(18.dp), tint = Palette.Lime)
        Spacer(Modifier.width(6.dp))
        Text(AppLanguages.all.firstOrNull { it.first == appLanguage.substringBefore('-') }?.second ?: "English",
            style = MaterialTheme.typography.labelMedium, maxLines = 1)
    }
}

// ------------------------------------------------------------------ shared pieces

@Composable
private fun PillButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, @DrawableRes icon: Int? = null, enabled: Boolean = true) {
    Button(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier.heightIn(min = 58.dp),
        shape = CircleShape,
        colors = ButtonDefaults.buttonColors(containerColor = Palette.Lime, contentColor = Palette.Background,
            disabledContainerColor = Palette.Card, disabledContentColor = Palette.Muted),
        elevation = ButtonDefaults.buttonElevation(defaultElevation = 0.dp),
    ) {
        if (icon != null) {
            Icon(painterResource(icon), null, Modifier.size(22.dp))
            Spacer(Modifier.width(10.dp))
        }
        Text(text, style = MaterialTheme.typography.labelLarge, textAlign = TextAlign.Center)
    }
}

@Composable
private fun OutlinePill(
    text: String, onClick: () -> Unit, modifier: Modifier = Modifier, @DrawableRes icon: Int? = null,
    enabled: Boolean = true, accent: Color = Palette.Line,
) {
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier.heightIn(min = 52.dp),
        shape = CircleShape,
        border = BorderStroke(1.5.dp, accent),
        colors = ButtonDefaults.outlinedButtonColors(contentColor = Palette.White),
    ) {
        if (icon != null) {
            Icon(painterResource(icon), null, Modifier.size(20.dp))
            Spacer(Modifier.width(10.dp))
        }
        Text(text, style = MaterialTheme.typography.labelLarge.copy(fontWeight = FontWeight.SemiBold), textAlign = TextAlign.Center)
    }
}

@Composable
private fun AppCard(
    modifier: Modifier = Modifier,
    color: Color = Palette.CardSunken,
    border: Color? = null,
    padding: Dp = 18.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = CardShape,
        color = color,
        border = BorderStroke(1.dp, border ?: Palette.Card),
    ) {
        Column(Modifier.padding(padding), verticalArrangement = Arrangement.spacedBy(8.dp), content = content)
    }
}

/**
 * An unDraw illustration (free licence, undraw.co) recoloured to the app palette, kept as SVG in assets so
 * it stays sharp on every screen. Decorative: the words next to it say the same thing, so screen readers skip it.
 */
@Composable
private fun Illustration(name: String, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val svg = remember(name) {
        runCatching {
            context.assets.open("illustrations/$name.svg").use { SVG.getFromInputStream(it) }.apply {
                // Size comes from the box it is drawn in, not the file: the viewBox then scales to fit.
                setDocumentWidth("100%")
                setDocumentHeight("100%")
            }
        }.getOrNull()
    }
    Box(modifier.drawWithCache {
        val w = size.width.toInt()
        val h = size.height.toInt()
        // Fit the drawing into this box, keeping its shape (the viewBox is scaled, centred).
        val picture = if (svg != null && w > 0 && h > 0) svg.renderToPicture(w, h, RenderOptions().viewPort(0f, 0f, w.toFloat(), h.toFloat())) else null
        onDrawBehind { picture?.let { p -> drawIntoCanvas { it.nativeCanvas.drawPicture(p) } } }
    })
}

/** An illustration on a soft lime glow, the way the hero screens show them. */
@Composable
private fun Stage(name: String, height: Dp) {
    Box(
        Modifier.fillMaxWidth().height(height).background(
            Brush.radialGradient(listOf(Palette.Lime.copy(alpha = 0.13f), Color.Transparent)),
        ),
        contentAlignment = Alignment.Center,
    ) { Illustration(name, Modifier.fillMaxWidth(0.86f).height(height * 0.86f)) }
}

@Composable
private fun SectionTitle(@StringRes id: Int, color: Color = Palette.White, @DrawableRes icon: Int? = null) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        if (icon != null) {
            Icon(painterResource(icon), null, Modifier.size(20.dp), tint = color)
            Spacer(Modifier.width(8.dp))
        }
        Text(stringResource(id), style = MaterialTheme.typography.titleMedium, color = color)
    }
}

@Composable
private fun VerdictPill(verdict: String) {
    Row(
        Modifier.background(verdictColor(verdict), CircleShape).padding(start = 4.dp, end = 12.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Image(painterResource(verdictBadge(verdict)), null, Modifier.size(22.dp).border(2.dp, Palette.Background, CircleShape))
        Spacer(Modifier.width(6.dp))
        Text(stringResource(verdictLabel(verdict)), color = Palette.Background, fontWeight = FontWeight.Bold,
            style = MaterialTheme.typography.labelMedium, maxLines = 1)
    }
}

@Composable
private fun IconBubble(@DrawableRes icon: Int, tint: Color = Palette.Lime, size: Dp = 40.dp) {
    Box(Modifier.size(size).background(tint.copy(alpha = 0.14f), CircleShape), contentAlignment = Alignment.Center) {
        Icon(painterResource(icon), null, Modifier.size(size * 0.5f), tint = tint)
    }
}

// ------------------------------------------------------------------ welcome

private data class OnboardingPage(val art: String, @StringRes val title: Int, @StringRes val body: Int)

private val ONBOARDING = listOf(
    OnboardingPage("ill_onboarding_snap", R.string.onb1_title, R.string.onb1_body),
    OnboardingPage("ill_onboarding_explain", R.string.onb2_title, R.string.onb2_body),
    OnboardingPage("ill_onboarding_fair", R.string.onb3_title, R.string.onb3_body),
)

@Composable
private fun OnboardingScreen(appLanguage: String, onLanguage: () -> Unit, onDone: () -> Unit) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    val p = ONBOARDING[page]
    val last = page == ONBOARDING.lastIndex
    BackHandler(enabled = page > 0) { page-- }

    Column(
        Modifier.fillMaxSize().background(Palette.Background).statusBarsPadding().navigationBarsPadding().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            // The language switch is the first thing on screen, so nobody is stuck in English.
            LanguagePill(appLanguage, onLanguage)
            Spacer(Modifier.weight(1f))
            if (!last) TextButton(onClick = onDone) { Text(stringResource(R.string.onb_skip), color = Palette.Muted) }
        }
        Spacer(Modifier.weight(1f))
        Stage(p.art, 300.dp)
        Spacer(Modifier.height(28.dp))
        Text(stringResource(p.title), style = MaterialTheme.typography.headlineLarge, textAlign = TextAlign.Center)
        Spacer(Modifier.height(12.dp))
        Text(stringResource(p.body), style = MaterialTheme.typography.bodyLarge, color = Palette.Soft, textAlign = TextAlign.Center)
        Spacer(Modifier.weight(1f))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ONBOARDING.indices.forEach { i ->
                Box(Modifier.height(8.dp).width(if (i == page) 28.dp else 8.dp).background(if (i == page) Palette.Lime else Palette.Line, CircleShape))
            }
        }
        Spacer(Modifier.height(24.dp))
        PillButton(stringResource(if (last) R.string.onb_start else R.string.onb_next),
            onClick = { if (last) onDone() else page++ }, modifier = Modifier.fillMaxWidth())
    }
}

// ------------------------------------------------------------------ home

@Composable
private fun HomeScreen(state: UiState, vm: CheckViewModel) {
    var pendingPhoto by rememberSaveable { mutableStateOf<Uri?>(null) }
    var typed by rememberSaveable { mutableStateOf("") }
    var typing by rememberSaveable { mutableStateOf(false) }
    var billLanguageDialog by remember { mutableStateOf(false) }
    var currencyDialog by remember { mutableStateOf(false) }

    val takePicture = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { saved ->
        val uri = pendingPhoto
        pendingPhoto = null
        if (uri != null) {
            if (saved) vm.readPhoto(uri, deleteAfter = true) else vm.deletePhoto(uri)
        }
    }
    val pickImage = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) vm.readPhoto(uri, deleteAfter = false)
    }

    if (billLanguageDialog) {
        BillLanguageDialog(state.billLanguage, onPick = { vm.setBillLanguage(it); billLanguageDialog = false },
            onDismiss = { billLanguageDialog = false })
    }
    if (currencyDialog) {
        CurrencyDialog(state.currency, onDone = { vm.setCurrency(it); currencyDialog = false }, onDismiss = { currencyDialog = false })
    }
    if (state.placePicker.open) PlaceDialog(state, vm)

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp).padding(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp),
    ) {
        // Hero: what the app does and the two ways to start.
        Surface(shape = HeroShape, color = Palette.CardSunken, border = BorderStroke(1.dp, Palette.Card)) {
            Column(
                Modifier.background(Brush.verticalGradient(listOf(Palette.Lime.copy(alpha = 0.10f), Color.Transparent)))
                    .padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Illustration("ill_home_hero", Modifier.fillMaxWidth().height(170.dp))
                Text(stringResource(R.string.home_title), style = MaterialTheme.typography.headlineMedium)
                Text(stringResource(R.string.home_intro), style = MaterialTheme.typography.bodyLarge, color = Palette.Soft)
                PillButton(stringResource(R.string.take_photo), icon = R.drawable.ic_camera, modifier = Modifier.fillMaxWidth(), onClick = {
                    val uri = vm.newPhotoUri()
                    pendingPhoto = uri
                    takePicture.launch(uri)
                })
                OutlinePill(stringResource(R.string.choose_photo), icon = R.drawable.ic_gallery, modifier = Modifier.fillMaxWidth(),
                    onClick = { pickImage.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) })
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(painterResource(R.drawable.ic_shield), null, Modifier.size(18.dp), tint = Palette.Lime)
                    Spacer(Modifier.width(8.dp))
                    Text(stringResource(R.string.photo_private), style = MaterialTheme.typography.bodySmall, color = Palette.Soft)
                }
            }
        }

        // Past checks, kept only on this phone.
        if (state.history.isNotEmpty()) {
            SectionTitle(R.string.recent_checks, icon = R.drawable.ic_history)
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                state.history.take(5).forEach { item -> HistoryRow(item) { vm.openHistory(item) } }
            }
        }

        // What the bill is for: big, tappable tiles.
        SectionTitle(R.string.bill_for)
        LazyRow(horizontalArrangement = Arrangement.spacedBy(10.dp), contentPadding = PaddingValues(end = 8.dp)) {
            items(CATEGORIES) { c -> CategoryTile(c, selected = state.category == c.value) { vm.setCategory(c.value) } }
        }

        // Where, which language, which money.
        AppCard(padding = 6.dp) {
            SettingRow(R.drawable.ic_location, stringResource(R.string.where_are_you), state.place.name) { vm.openPlacePicker() }
            HorizontalDivider(color = Palette.Card, modifier = Modifier.padding(horizontal = 12.dp))
            SettingRow(R.drawable.ic_language, stringResource(R.string.bill_language), state.billLanguage.nativeName) { billLanguageDialog = true }
            HorizontalDivider(color = Palette.Card, modifier = Modifier.padding(horizontal = 12.dp))
            SettingRow(R.drawable.ic_receipt, stringResource(R.string.currency_label), state.currency) { currencyDialog = true }
            HorizontalDivider(color = Palette.Card, modifier = Modifier.padding(horizontal = 12.dp))
            Row(Modifier.fillMaxWidth().padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                IconBubble(R.drawable.ic_shield)
                Spacer(Modifier.width(12.dp))
                Text(stringResource(R.string.share_prices), Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.width(12.dp))
                Switch(checked = state.contribute, onCheckedChange = vm::setContribute,
                    colors = SwitchDefaults.colors(checkedTrackColor = Palette.Lime, checkedThumbColor = Palette.Background,
                        uncheckedTrackColor = Palette.Card, uncheckedBorderColor = Palette.Line, uncheckedThumbColor = Palette.Muted))
            }
        }

        // Typing instead of a photo.
        AppCard(Modifier.animateContentSize()) {
            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).clickable { typing = !typing },
                verticalAlignment = Alignment.CenterVertically) {
                IconBubble(R.drawable.ic_edit)
                Spacer(Modifier.width(12.dp))
                Text(stringResource(R.string.type_lines), style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                Icon(painterResource(if (typing) R.drawable.ic_close else R.drawable.ic_edit), null, Modifier.size(20.dp), tint = Palette.Muted)
            }
            AnimatedVisibility(typing) {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp), modifier = Modifier.padding(top = 6.dp)) {
                    OutlinedTextField(
                        value = typed,
                        onValueChange = { typed = it },
                        placeholder = { Text(stringResource(R.string.type_hint), color = Palette.Muted) },
                        minLines = 4,
                        shape = RoundedCornerShape(16.dp),
                        colors = fieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    PillButton(stringResource(R.string.check_lines), onClick = { vm.checkTypedText(typed) }, enabled = typed.isNotBlank(),
                        modifier = Modifier.fillMaxWidth())
                }
            }
        }

        // How it works, in three steps.
        AppCard {
            ONBOARDING.forEachIndexed { i, step ->
                Row(verticalAlignment = Alignment.Top, modifier = Modifier.padding(vertical = 4.dp)) {
                    Box(Modifier.size(30.dp).background(Palette.Lime, CircleShape), contentAlignment = Alignment.Center) {
                        Text("${i + 1}", color = Palette.Background, fontWeight = FontWeight.ExtraBold)
                    }
                    Spacer(Modifier.width(14.dp))
                    Column {
                        Text(stringResource(step.title), style = MaterialTheme.typography.titleSmall)
                        Text(stringResource(step.body), style = MutedText)
                    }
                }
            }
        }
    }
}

@Composable
private fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = Palette.Lime, unfocusedBorderColor = Palette.Line, cursorColor = Palette.Lime,
    focusedContainerColor = Palette.Background, unfocusedContainerColor = Palette.Background,
)

@Composable
private fun CategoryTile(c: Category, selected: Boolean, onClick: () -> Unit) {
    val bg = if (selected) Palette.Lime else Palette.CardSunken
    val fg = if (selected) Palette.Background else Palette.White
    Column(
        Modifier.width(104.dp).clip(RoundedCornerShape(22.dp)).background(bg)
            .border(1.dp, if (selected) Palette.Lime else Palette.Card, RoundedCornerShape(22.dp))
            .clickable(onClick = onClick).padding(vertical = 14.dp, horizontal = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(Modifier.size(46.dp).background(if (selected) Palette.Background.copy(alpha = 0.12f) else Palette.Card, CircleShape),
            contentAlignment = Alignment.Center) {
            Icon(painterResource(c.icon), null, Modifier.size(24.dp), tint = if (selected) Palette.Background else Palette.Lime)
        }
        Spacer(Modifier.height(8.dp))
        Text(stringResource(c.label), color = fg, style = MaterialTheme.typography.labelMedium, textAlign = TextAlign.Center,
            maxLines = 2, minLines = 2)
    }
}

@Composable
private fun SettingRow(@DrawableRes icon: Int, label: String, value: String, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).clickable(onClick = onClick).padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconBubble(icon)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(label, style = MaterialTheme.typography.bodySmall, color = Palette.Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(value, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Icon(painterResource(R.drawable.ic_edit), null, Modifier.size(18.dp), tint = Palette.Muted)
    }
}

@Composable
private fun CurrencyDialog(current: String, onDone: (String) -> Unit, onDismiss: () -> Unit) {
    var code by remember { mutableStateOf(current) }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Palette.CardSunken,
        shape = RoundedCornerShape(28.dp),
        icon = { Icon(painterResource(R.drawable.ic_receipt), null, tint = Palette.Lime) },
        title = { Text(stringResource(R.string.currency_label), style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center) },
        text = {
            OutlinedTextField(value = code, onValueChange = { code = it.uppercase().filter { c -> c in 'A'..'Z' }.take(3) },
                singleLine = true, shape = CircleShape, colors = fieldColors(), modifier = Modifier.fillMaxWidth(),
                textStyle = MaterialTheme.typography.titleLarge.copy(textAlign = TextAlign.Center))
        },
        confirmButton = {
            IconButton(onClick = { onDone(code) }, enabled = code.length == 3,
                modifier = Modifier.background(if (code.length == 3) Palette.Lime else Palette.Card, CircleShape)) {
                Icon(painterResource(R.drawable.ic_check), null, tint = Palette.Background)
            }
        },
        dismissButton = { IconButton(onClick = onDismiss) { Icon(painterResource(R.drawable.ic_close), null, tint = Palette.Muted) } },
    )
}

// ------------------------------------------------------------------ where are you?

@Composable
private fun PlaceDialog(state: UiState, vm: CheckViewModel) {
    val context = LocalContext.current
    val askLocation = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) vm.useMyLocation() else vm.locationDenied()
    }
    Dialog(onDismissRequest = vm::closePlacePicker, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        PlacePickerSheet(
            picker = state.placePicker, current = state.place,
            onQuery = vm::searchPlaces, onPick = vm::pickPlace, onClose = vm::closePlacePicker,
            onLocate = {
                val allowed = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) ==
                    PackageManager.PERMISSION_GRANTED
                if (allowed) vm.useMyLocation() else askLocation.launch(Manifest.permission.ACCESS_COARSE_LOCATION)
            },
        )
    }
}

/** Search any country, state, district, city, town or village, or use the phone's rough location. */
@Composable
internal fun PlacePickerSheet(
    picker: PlacePicker, current: Place,
    onQuery: (String) -> Unit, onPick: (Place) -> Unit, onClose: () -> Unit, onLocate: () -> Unit,
) {
    Surface(Modifier.fillMaxWidth().fillMaxHeight(0.9f).padding(12.dp), shape = RoundedCornerShape(28.dp), color = Palette.CardSunken) {
        Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconBubble(R.drawable.ic_location)
                Spacer(Modifier.width(12.dp))
                Text(stringResource(R.string.where_are_you), style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
                IconButton(onClick = onClose) { Icon(painterResource(R.drawable.ic_close), null, tint = Palette.Muted) }
            }
            OutlinedTextField(
                value = picker.query, onValueChange = onQuery, singleLine = true, shape = CircleShape, colors = fieldColors(),
                placeholder = { Text(stringResource(R.string.place_search_hint), color = Palette.Muted) },
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinePill(stringResource(if (picker.locating) R.string.finding_location else R.string.use_my_location),
                icon = R.drawable.ic_location, modifier = Modifier.fillMaxWidth(), onClick = { if (!picker.locating) onLocate() })
            if (picker.busy || picker.locating) {
                LinearProgressIndicator(Modifier.fillMaxWidth().clip(CircleShape), color = Palette.Lime, trackColor = Palette.Card)
            }
            val problem = when (picker.problem) {
                PlaceProblem.NOT_FOUND -> R.string.place_none
                PlaceProblem.UNAVAILABLE -> R.string.place_unavailable
                PlaceProblem.LOCATION_OFF -> R.string.location_denied
                PlaceProblem.NONE -> null
            }
            if (problem != null) Text(stringResource(problem), color = Palette.Orange, style = MaterialTheme.typography.bodyMedium)
            val shown = if (picker.query.trim().length < 2) listOf(current) else picker.results
            LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(shown, key = { it.id }) { place -> PlaceRow(place, selected = place.id == current.id) { onPick(place) } }
            }
            Text(stringResource(R.string.places_credit), style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
        }
    }
}

@Composable
private fun PlaceRow(place: Place, selected: Boolean, onClick: () -> Unit) {
    val fg = if (selected) Palette.Background else Palette.White
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(if (selected) Palette.Lime else Palette.Card)
            .clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(place.name, color = fg, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyLarge)
            if (place.label.isNotBlank()) {
                Text(place.label, color = if (selected) Palette.Background.copy(alpha = 0.75f) else Palette.Muted,
                    style = MaterialTheme.typography.bodySmall)
            }
        }
        if (selected) Icon(painterResource(R.drawable.ic_check), null, Modifier.size(22.dp), tint = Palette.Background)
    }
}

// ------------------------------------------------------------------ language pickers

@Composable
private fun AppLanguageDialog(current: String, onPick: (String) -> Unit, onDismiss: () -> Unit) {
    val base = current.substringBefore('-')
    LanguageListDialog(
        title = stringResource(R.string.app_language),
        items = AppLanguages.all,
        selected = { it.first == base },
        label = { it.second },
        onPick = { onPick(it.first) },
        onDismiss = onDismiss,
        searchable = false,
    )
}

@Composable
private fun BillLanguageDialog(current: BillLanguage, onPick: (BillLanguage) -> Unit, onDismiss: () -> Unit) {
    LanguageListDialog(
        title = stringResource(R.string.bill_language),
        items = BillLanguages.all,
        selected = { it.code == current.code },
        label = { it.nativeName },
        onPick = onPick,
        onDismiss = onDismiss,
        searchable = true,
        matches = { lang, q -> lang.nativeName.contains(q, ignoreCase = true) || lang.code.equals(q, ignoreCase = true) },
    )
}

@Composable
private fun <T> LanguageListDialog(
    title: String,
    items: List<T>,
    selected: (T) -> Boolean,
    label: (T) -> String,
    onPick: (T) -> Unit,
    onDismiss: () -> Unit,
    searchable: Boolean,
    matches: (T, String) -> Boolean = { _, _ -> true },
) {
    var query by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Palette.CardSunken,
        shape = RoundedCornerShape(28.dp),
        icon = { Icon(painterResource(R.drawable.ic_language), null, tint = Palette.Lime) },
        title = { Text(title, fontWeight = FontWeight.Bold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (searchable) {
                    OutlinedTextField(value = query, onValueChange = { query = it }, singleLine = true,
                        shape = CircleShape, colors = fieldColors(), modifier = Modifier.fillMaxWidth())
                }
                val shown = if (query.isBlank()) items else items.filter { matches(it, query.trim()) }
                LazyColumn(Modifier.heightIn(max = 420.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(shown) { item ->
                        val on = selected(item)
                        Row(
                            Modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(if (on) Palette.Lime else Palette.Card)
                                .clickable { onPick(item) }.padding(horizontal = 16.dp, vertical = 14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(label(item), Modifier.weight(1f), color = if (on) Palette.Background else Palette.White,
                                fontWeight = FontWeight.SemiBold)
                            if (on) Icon(painterResource(R.drawable.ic_check), null, Modifier.size(22.dp), tint = Palette.Background)
                        }
                    }
                }
            }
        },
        confirmButton = {},
        dismissButton = { IconButton(onClick = onDismiss) { Icon(painterResource(R.drawable.ic_close), null, tint = Palette.Muted) } },
    )
}

// ------------------------------------------------------------------ working and problems

@Composable
private fun CenteredState(art: String, message: String, content: @Composable ColumnScope.() -> Unit = {}) {
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Stage(art, 260.dp)
        Spacer(Modifier.height(20.dp))
        Text(message, style = if (message.length > 80) MaterialTheme.typography.titleMedium else MaterialTheme.typography.titleLarge,
            textAlign = TextAlign.Center)
        Spacer(Modifier.height(24.dp))
        content()
    }
}

@Composable
private fun HistoryRow(item: HistoryItem, onClick: () -> Unit) {
    val color = verdictColor(item.verdict)
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(20.dp)).background(Palette.CardSunken)
            .border(1.dp, Palette.Card, RoundedCornerShape(20.dp)).clickable(onClick = onClick).padding(14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Image(painterResource(verdictBadge(item.verdict)), null, Modifier.size(34.dp))
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(item.title.ifBlank { item.rows.firstOrNull().orEmpty() }, style = MaterialTheme.typography.titleSmall,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(DateUtils.getRelativeTimeSpanString(item.time).toString() + " · " + stringResource(verdictLabel(item.verdict)),
                style = MaterialTheme.typography.bodySmall, color = color, maxLines = 1)
        }
        Spacer(Modifier.width(8.dp))
        Text(money(item.totalMinor, item.currency), style = MaterialTheme.typography.titleSmall)
    }
}

/** What the phone read from the photo, as editable lines: fix a misread name or price, then check. */
@Composable
private fun ReviewScreen(screen: Screen.Review, vm: CheckViewModel) {
    var text by rememberSaveable(screen) { mutableStateOf(screen.rows.joinToString("\n")) }
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp).padding(bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Illustration("ill_reading", Modifier.fillMaxWidth().height(150.dp))
        Text(stringResource(R.string.review_title), style = MaterialTheme.typography.titleLarge)
        OutlinedTextField(
            value = text,
            onValueChange = { text = it },
            minLines = 6,
            shape = RoundedCornerShape(18.dp),
            colors = fieldColors(),
            textStyle = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.fillMaxWidth(),
        )
        PillButton(stringResource(R.string.check_lines), icon = R.drawable.ic_check, enabled = text.isNotBlank(),
            onClick = { vm.checkTypedText(text) }, modifier = Modifier.fillMaxWidth())
        OutlinePill(stringResource(R.string.start_over), onClick = vm::goHome, modifier = Modifier.fillMaxWidth())
    }
}

@Composable
private fun WorkingScreen(screen: Screen.Working) {
    val (art, message) = when (screen.work) {
        Work.READING -> "ill_reading" to stringResource(R.string.reading)
        Work.DOWNLOADING -> "ill_downloading" to stringResource(R.string.downloading_pack, screen.languageName)
        Work.CHECKING -> "ill_checking" to stringResource(R.string.checking)
    }
    var slow by remember(screen) { mutableStateOf(false) }
    LaunchedEffect(screen) { delay(8_000); slow = true }
    CenteredState(art, message) {
        if (slow && screen.work == Work.CHECKING) {
            Text(stringResource(R.string.waking), style = MutedText, textAlign = TextAlign.Center)
            Spacer(Modifier.height(16.dp))
        }
        LinearProgressIndicator(Modifier.fillMaxWidth(0.6f).height(6.dp).clip(CircleShape), color = Palette.Lime, trackColor = Palette.Card)
    }
}

@Composable
private fun FailedScreen(screen: Screen.Failed, vm: CheckViewModel) {
    val detail = screen.detail.orEmpty()
    val (art, message) = when (screen.problem) {
        Problem.PHOTO -> "ill_error_photo" to stringResource(R.string.err_photo)
        Problem.NO_TEXT -> "ill_no_text" to stringResource(R.string.err_no_text)
        Problem.SERVER -> "ill_server_error" to stringResource(R.string.err_server, detail)
        Problem.NETWORK -> "ill_offline" to stringResource(R.string.err_network)
        Problem.OTHER -> "ill_server_error" to stringResource(R.string.err_other, detail)
    }
    CenteredState(art, message) {
        if (screen.rows.isNotEmpty()) {
            PillButton(stringResource(R.string.try_again), onClick = { vm.retry(screen.rows) }, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
        }
        OutlinePill(stringResource(R.string.start_over), onClick = vm::goHome, modifier = Modifier.fillMaxWidth())
        if (screen.rows.isNotEmpty()) {
            Spacer(Modifier.height(20.dp))
            AppCard {
                Text(stringResource(R.string.what_we_read), fontWeight = FontWeight.SemiBold)
                screen.rows.forEach { Text(it, style = MutedText) }
            }
        }
    }
}

// ------------------------------------------------------------------ result

private val VERDICT_ORDER = listOf("very_high", "high", "slightly_high", "fair", "too_cheap", "pick", "unknown")

@Composable
private fun ResultScreen(screen: Screen.Result, vm: CheckViewModel) {
    val result = screen.result
    val context = LocalContext.current
    val sendTitle = stringResource(R.string.share_message)
    LazyColumn(
        Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 18.dp, end = 18.dp, top = 4.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item { VerdictCard(result) }

        if (!result.pricesHere) {
            item {
                AppCard(border = Palette.Orange.copy(alpha = 0.6f)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Illustration("ill_no_data", Modifier.size(72.dp))
                        Spacer(Modifier.width(12.dp))
                        Column {
                            Text(stringResource(R.string.be_first), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold)
                            Text(stringResource(R.string.no_prices_place), style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            }
        }
        // Say plainly when a range is made up for testing, or only an estimate for this country.
        listOf("demo" to R.string.note_demo, "estimate" to R.string.note_estimate).forEach { (kind, text) ->
            if (kind in result.basisKinds) {
                item(key = "note_$kind") {
                    AppCard(border = Palette.Orange.copy(alpha = 0.6f)) {
                        Text(stringResource(text), style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
        }

        if (result.flags.isNotEmpty()) {
            item {
                AppCard(border = Palette.Coral.copy(alpha = 0.6f)) {
                    SectionTitle(R.string.things_to_check, Palette.Coral, R.drawable.ic_help)
                    result.flags.forEach { Text("•  ${it.message}", style = MaterialTheme.typography.bodyMedium) }
                }
            }
        }

        item { Text(stringResource(R.string.line_by_line), style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(top = 6.dp)) }
        items(result.lines, key = { it.lineNo }) { LineCard(it, result.currency, onAnswer = vm::answerClarify) }

        if (result.questions.isNotEmpty()) {
            item {
                AppCard {
                    SectionTitle(R.string.questions_to_ask, Palette.Lime, R.drawable.ic_help)
                    result.questions.forEach { Text("•  $it", style = MaterialTheme.typography.bodyMedium) }
                }
            }
        }

        result.negotiationMessage?.let { message ->
            item {
                AppCard(border = Palette.Lime.copy(alpha = 0.35f)) {
                    SectionTitle(R.string.message_title, Palette.Lime, R.drawable.ic_share)
                    Text(message, style = MaterialTheme.typography.bodyLarge,
                        modifier = Modifier.fillMaxWidth().background(Palette.Background, RoundedCornerShape(16.dp)).padding(14.dp))
                    Spacer(Modifier.height(4.dp))
                    PillButton(sendTitle, icon = R.drawable.ic_share, modifier = Modifier.fillMaxWidth(), onClick = {
                        val send = Intent(Intent.ACTION_SEND).apply {
                            type = "text/plain"
                            putExtra(Intent.EXTRA_TEXT, message)
                        }
                        context.startActivity(Intent.createChooser(send, sendTitle))
                    })
                }
            }
        }

        item {
            if (screen.outcomeSent) {
                AppCard {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Illustration("ill_thanks", Modifier.size(64.dp))
                        Spacer(Modifier.width(12.dp))
                        Text(stringResource(R.string.thanks_outcome))
                    }
                }
            } else if (result.shareableLines > 0) {
                // One tap is the yes: this bill's prices are added for this place (no photo, no name).
                PillButton(stringResource(R.string.paid_share), icon = R.drawable.ic_shield, onClick = vm::reportPaidAsQuoted,
                    modifier = Modifier.fillMaxWidth())
            }
        }
        item { PillButton(stringResource(R.string.check_another), icon = R.drawable.ic_camera, onClick = vm::goHome, modifier = Modifier.fillMaxWidth()) }
        item { Text(result.disclaimer, style = MaterialTheme.typography.bodySmall, color = Palette.Muted) }
    }
}

@Composable
private fun VerdictCard(result: CheckResult) {
    val color = verdictColor(result.verdict)
    Surface(shape = HeroShape, color = Palette.CardSunken, border = BorderStroke(1.5.dp, color.copy(alpha = 0.7f))) {
        Column(
            Modifier.background(Brush.verticalGradient(listOf(color.copy(alpha = 0.16f), Color.Transparent))).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Image(painterResource(verdictBadge(result.verdict)), null, Modifier.size(56.dp))
                Spacer(Modifier.width(14.dp))
                Text(stringResource(verdictLabel(result.verdict)), style = MaterialTheme.typography.headlineMedium, color = color)
            }
            if (result.verdict == "unknown") {
                Illustration("ill_no_data", Modifier.fillMaxWidth().height(150.dp))
            }
            if (result.overpayMinor > 0) {
                Text(stringResource(R.string.overpay_big, money(result.overpayMinor, result.currency)),
                    style = MaterialTheme.typography.headlineSmall, color = Palette.Coral)
            }
            Text(result.summary, style = MaterialTheme.typography.titleMedium)
            Text(stringResource(R.string.bill_total, money(result.totalMinor, result.currency)), style = MutedText)
            // How the lines came out, at a glance.
            val counts = result.lines.groupingBy { it.shownVerdict }.eachCount()
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                VERDICT_ORDER.filter { (counts[it] ?: 0) > 0 }.forEach { v ->
                    Row(Modifier.background(Palette.Background, CircleShape).padding(horizontal = 12.dp, vertical = 7.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.size(10.dp).background(verdictColor(v), CircleShape))
                        Spacer(Modifier.width(8.dp))
                        Text("${counts[v]} · ${stringResource(verdictLabel(v))}", style = MaterialTheme.typography.labelMedium)
                    }
                }
            }
        }
    }
}

/** What a fair range rests on: real posted prices (with their pages), an estimate, demo prices or shared bills. */
@Composable
private fun BasisTag(line: LineResult) {
    val (text, color) = when (line.basisKind) {
        "real" -> R.string.basis_real to Palette.Lime
        "estimate" -> R.string.basis_estimate to Palette.Orange
        "demo" -> R.string.basis_demo to Palette.Coral
        "local" -> R.string.basis_local to Palette.Lime
        else -> return
    }
    Text(stringResource(text), style = MaterialTheme.typography.labelSmall, color = color, fontWeight = FontWeight.SemiBold,
        modifier = Modifier.border(1.dp, color, RoundedCornerShape(50)).padding(horizontal = 10.dp, vertical = 4.dp))
    if (line.sources.isNotEmpty()) {
        val context = LocalContext.current
        FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(stringResource(R.string.sources) + ":", style = MutedText)
            line.sources.forEach { src ->
                Text(src.name, style = MutedText, color = Palette.Soft, textDecoration = TextDecoration.Underline,
                    modifier = Modifier.clickable {
                        runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(src.url))) }
                    })
            }
        }
    }
}

@Composable
private fun LineCard(line: LineResult, currency: String, onAnswer: (Int, String) -> Unit) {
    var open by rememberSaveable(line.lineNo) { mutableStateOf(false) }
    val color = verdictColor(line.verdict)
    AppCard(Modifier.clip(CardShape).clickable { open = !open }.animateContentSize()) {
        Row(verticalAlignment = Alignment.Top) {
            Column(Modifier.weight(1f)) {
                Text(line.plainName, style = MaterialTheme.typography.titleMedium)
                if (!line.plainName.equals(line.description, ignoreCase = true)) {
                    Text(stringResource(R.string.on_the_bill, line.description), style = MutedText)
                }
            }
            Spacer(Modifier.width(8.dp))
            VerdictPill(line.shownVerdict)
        }
        val charged = money(line.lineTotalMinor, currency)
        Text(
            if (line.qty != 1.0) stringResource(R.string.charged_qty, charged, formatQty(line.qty), money(line.unitPriceMinor, currency))
            else stringResource(R.string.charged, charged),
            style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold,
        )
        val fair = line.fair
        if (fair != null) {
            RangeBar(fair.low, fair.high, line.unitPriceMinor, color)
            Row(Modifier.fillMaxWidth()) {
                Text(money(fair.low, currency), style = MaterialTheme.typography.labelSmall, color = Palette.Muted)
                Spacer(Modifier.weight(1f))
                Text(money(fair.high, currency), style = MaterialTheme.typography.labelSmall, color = Palette.Muted)
            }
            Text(
                stringResource(R.string.usual_price, money(fair.low, currency), money(fair.high, currency),
                    stringResource(confidenceLabel(line.confidenceLabel))),
                style = MutedText,
            )
            BasisTag(line)
        } else if (line.clarifyOptions.isEmpty()) {
            Text(stringResource(R.string.no_data_yet), style = MutedText)
        }
        if (line.clarifyOptions.isNotEmpty()) {
            // The line could be two different things with different usual prices: one tap settles it.
            Column(
                Modifier.fillMaxWidth().background(Palette.Orange.copy(alpha = 0.10f), RoundedCornerShape(18.dp))
                    .border(1.dp, Palette.Orange.copy(alpha = 0.45f), RoundedCornerShape(18.dp)).padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(painterResource(R.drawable.ic_help), null, Modifier.size(20.dp), tint = Palette.Orange)
                    Spacer(Modifier.width(8.dp))
                    Text(stringResource(R.string.clarify_pick), style = MaterialTheme.typography.titleSmall, color = Palette.Orange)
                }
                line.clarifyOptions.forEach { option ->
                    OutlinePill(option.label, onClick = { onAnswer(line.lineNo, option.category) }, accent = Palette.Orange.copy(alpha = 0.7f),
                        modifier = Modifier.fillMaxWidth())
                }
            }
        } else {
            line.clarify?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Palette.Orange) }
        }
        if (open) {
            HorizontalDivider(color = Palette.Card)
            if (line.whatItIs.isNotBlank()) Text(stringResource(R.string.what_it_is, line.whatItIs))
            if (line.whyNeeded.isNotBlank()) Text(stringResource(R.string.why, line.whyNeeded))
            when (line.optional) {
                "yes" -> Text(stringResource(R.string.optional_yes), color = Palette.Orange)
                "sometimes" -> Text(stringResource(R.string.optional_sometimes), color = Palette.Orange)
            }
        } else if (line.whatItIs.isNotBlank() || line.whyNeeded.isNotBlank()) {
            Text(stringResource(R.string.tap_details), style = MaterialTheme.typography.bodySmall, color = Palette.Lime)
        }
    }
}

/** The usual range as a lime band on a track, with a dot for what this bill charged per unit. */
@Composable
private fun RangeBar(low: Long, high: Long, paid: Long, dotColor: Color) {
    val max = maxOf(high * 1.6, paid * 1.1, 1.0)
    val start = (low / max).toFloat().coerceIn(0f, 1f)
    val end = (high / max).toFloat().coerceIn(start, 1f)
    val dot = (paid / max).toFloat().coerceIn(0f, 1f)
    Box(Modifier.fillMaxWidth().height(22.dp).padding(top = 4.dp), contentAlignment = Alignment.CenterStart) {
        Box(Modifier.fillMaxWidth().height(10.dp).background(Palette.Background, CircleShape))
        Row(Modifier.fillMaxWidth()) {
            if (start > 0f) Spacer(Modifier.weight(start))
            Box(Modifier.weight((end - start).coerceAtLeast(0.01f)).height(10.dp)
                .background(Brush.horizontalGradient(listOf(Palette.Lime.copy(alpha = 0.45f), Palette.Lime.copy(alpha = 0.8f))), CircleShape))
            if (end < 1f) Spacer(Modifier.weight(1f - end))
        }
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            if (dot > 0f) Spacer(Modifier.weight(dot))
            Box(Modifier.size(20.dp).background(Palette.White, CircleShape).padding(4.dp).background(dotColor, CircleShape))
            if (dot < 1f) Spacer(Modifier.weight(1f - dot))
        }
    }
}

private fun formatQty(q: Double): String = if (q % 1.0 == 0.0) q.toLong().toString() else q.toString()

/** A line waiting for the person's answer ("bike or car?") shows "Which one?", not "not enough data". */
private val LineResult.shownVerdict: String get() = if (verdict == "unknown" && reason == "ambiguous") "pick" else verdict
