package com.pricefair.app.ui

import android.app.Application
import android.content.Context
import android.net.Uri
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.content.FileProvider
import androidx.core.os.LocaleListCompat
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.pricefair.app.BuildConfig
import com.pricefair.app.data.ApiException
import com.pricefair.app.data.CheckInput
import com.pricefair.app.data.CheckResult
import com.pricefair.app.data.History
import com.pricefair.app.data.HistoryItem
import com.pricefair.app.data.parseCheckResult
import com.pricefair.app.data.PriceFairApi
import com.pricefair.app.data.Region
import com.pricefair.app.ocr.BillLanguage
import com.pricefair.app.ocr.BillLanguages
import com.pricefair.app.ocr.BillReader
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.File
import java.io.IOException
import java.util.UUID

enum class Work { READING, DOWNLOADING, CHECKING }
enum class Problem { PHOTO, NO_TEXT, SERVER, NETWORK, OTHER }

sealed interface Screen {
    data object Onboarding : Screen
    data object Home : Screen
    /** What was read from the photo, for the person to fix before checking. */
    data class Review(val rows: List<String>) : Screen
    data class Working(val work: Work, val languageName: String = "") : Screen
    data class Result(
        val result: CheckResult, val rows: List<String>, val outcomeSent: Boolean = false,
        val answers: Map<Int, String> = emptyMap(),
    ) : Screen
    data class Failed(val problem: Problem, val detail: String?, val rows: List<String>) : Screen
}

data class UiState(
    val screen: Screen = Screen.Home,
    val regions: List<Region> = listOf(Region("demo-city", "Demo City", null)),
    val regionId: String = "demo-city",
    val currency: String = "INR",
    val category: String? = null,
    val billLanguage: BillLanguage = BillLanguages.all.first(),
    val appLanguage: String = "en",
    val contribute: Boolean = false,
    val history: List<HistoryItem> = emptyList(),
)

/** Currencies whose bills usually write 1.234,56 (dot for thousands, comma for decimals). */
private val COMMA_DECIMAL = setOf("EUR", "BRL", "IDR", "VND", "TRY", "ARS", "COP", "CLP", "DKK", "NOK", "SEK")

/** The language the app's screens are in. English unless the person picked another one. */
fun currentAppLanguage(): String =
    AppCompatDelegate.getApplicationLocales()[0]?.toLanguageTag()?.takeIf { it.isNotBlank() } ?: "en"

class CheckViewModel(private val app: Application) : AndroidViewModel(app) {
    // Last known server address first (it may have moved since this app was built), then the built-in one.
    private val api = PriceFairApi(
        app.getSharedPreferences("pricefair", Context.MODE_PRIVATE).getString("api_base_url", null) ?: BuildConfig.API_BASE_URL
    )
    private val reader = BillReader(app)
    private val prefs = app.getSharedPreferences("pricefair", Context.MODE_PRIVATE)
    private val history = History(File(app.filesDir, "history.json"))

    private val _state = MutableStateFlow(
        currentAppLanguage().let { appLang ->
            UiState(
                screen = if (prefs.getBoolean("onboarded", false)) Screen.Home else Screen.Onboarding,
                regionId = prefs.getString("region_id", "demo-city")!!,
                currency = prefs.getString("currency", "INR")!!,
                // Until the person picks a bill language, assume bills are in the app's language.
                billLanguage = BillLanguages.byCode(prefs.getString("bill_language", null))
                    ?: BillLanguages.byCode(appLang) ?: BillLanguages.all.first(),
                appLanguage = appLang,
                contribute = prefs.getBoolean("contribute", false),
                history = history.load(),
            )
        }
    )
    val state: StateFlow<UiState> = _state.asStateFlow()

    /** A random id made on this phone, used only to stop one phone flooding the price data. */
    private val deviceId: String by lazy {
        prefs.getString("device_id", null) ?: UUID.randomUUID().toString().also {
            prefs.edit().putString("device_id", it).apply()
        }
    }

    init {
        viewModelScope.launch {
            api.lookUpServer(BuildConfig.CONFIG_URL)?.let { url ->
                api.baseUrl = url
                prefs.edit().putString("api_base_url", url).apply()
            }
            try {
                // Also wakes the free server, so it is ready by the time a bill is checked.
                val regions = api.regions()
                if (regions.isNotEmpty()) _state.update { it.copy(regions = regions) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // Offline or server not running: keep the default list; checking will explain the problem.
            }
        }
    }

    fun finishOnboarding() = save { prefs.edit().putBoolean("onboarded", true).apply(); it.copy(screen = Screen.Home) }
    fun setRegion(id: String) = save { prefs.edit().putString("region_id", id).apply(); it.copy(regionId = id) }
    fun setCurrency(code: String) {
        val clean = code.uppercase().filter { it in 'A'..'Z' }.take(3)
        save { prefs.edit().putString("currency", clean).apply(); it.copy(currency = clean) }
    }
    fun setCategory(category: String?) = save { it.copy(category = category) }
    fun setBillLanguage(language: BillLanguage) =
        save { prefs.edit().putString("bill_language", language.code).apply(); it.copy(billLanguage = language) }
    fun setContribute(on: Boolean) = save { prefs.edit().putBoolean("contribute", on).apply(); it.copy(contribute = on) }
    fun goHome() = save { it.copy(screen = Screen.Home) }

    /** Switches the app's screens to another language. Android redraws the screen in it straight away. */
    fun setAppLanguage(code: String) {
        save { it.copy(appLanguage = code) }
        AppCompatDelegate.setApplicationLocales(LocaleListCompat.forLanguageTags(code))
    }

    /** Opens a past check from this phone's history, without asking the server again. */
    fun openHistory(item: HistoryItem) {
        val result = runCatching { parseCheckResult(item.resultJson) }.getOrNull() ?: return
        save { it.copy(screen = Screen.Result(result, item.rows, outcomeSent = true)) }
    }

    /** For screenshot tests: fill the history list. */
    internal fun showHistoryForPreview(items: List<HistoryItem>) = save { it.copy(history = items) }

    /** For screenshot tests: show a given screen. */
    internal fun showForPreview(screen: Screen) = save { it.copy(screen = screen) }

    private inline fun save(change: (UiState) -> UiState) = _state.update(change)

    /** A private file in the app's cache for the camera app to write into. */
    fun newPhotoUri(): Uri {
        val dir = File(app.cacheDir, "bills").apply { mkdirs() }
        val file = File(dir, "bill_${System.currentTimeMillis()}.jpg")
        return FileProvider.getUriForFile(app, "${app.packageName}.fileprovider", file)
    }

    fun deletePhoto(uri: Uri) {
        try {
            app.contentResolver.delete(uri, null, null)
        } catch (e: Exception) {
            // Already gone; nothing to do.
        }
    }

    fun readPhoto(uri: Uri, deleteAfter: Boolean) {
        val language = _state.value.billLanguage
        val work = if (reader.needsDownload(language)) Work.DOWNLOADING else Work.READING
        save { it.copy(screen = Screen.Working(work, language.nativeName)) }
        viewModelScope.launch {
            val rows = try {
                reader.read(uri, language)
            } catch (e: CancellationException) {
                throw e
            } catch (e: IOException) {
                fail(if (work == Work.DOWNLOADING) Problem.NETWORK else Problem.PHOTO, null, emptyList())
                return@launch
            } catch (e: Exception) {
                fail(Problem.PHOTO, null, emptyList())
                return@launch
            } finally {
                if (deleteAfter) deletePhoto(uri)  // the photo is never kept
            }
            // Show what was read first: the person can fix a misread price or name before checking.
            if (rows.isEmpty()) fail(Problem.NO_TEXT, null, emptyList()) else save { it.copy(screen = Screen.Review(rows)) }
        }
    }

    fun checkTypedText(text: String) {
        val rows = text.lines().map { it.trim() }.filter { it.isNotEmpty() }
        if (rows.isEmpty()) return
        viewModelScope.launch { check(rows) }
    }

    /** The person said which kind of item one unclear line is: check again with that answer for that line only. */
    fun answerClarify(lineNo: Int, category: String) {
        val screen = _state.value.screen as? Screen.Result ?: return
        viewModelScope.launch { check(screen.rows, screen.answers + (lineNo to category)) }
    }

    private suspend fun check(rows: List<String>, answers: Map<Int, String> = emptyMap()) {
        val s = _state.value
        save { it.copy(screen = Screen.Working(Work.CHECKING)) }
        val input = CheckInput(
            regionId = s.regionId,
            currency = s.currency,
            rows = rows,
            category = s.category,
            decimalSep = if (s.currency in COMMA_DECIMAL) "," else ".",
            contribute = s.contribute,
            deviceId = if (s.contribute) deviceId else null,
            language = currentAppLanguage(),
            lineCategories = answers,
        )
        try {
            val json = api.checkRaw(input)
            val result = parseCheckResult(json)
            val saved = runCatching { history.add(rows, json) }.getOrNull()
            save { it.copy(screen = Screen.Result(result, rows, answers = answers), history = saved ?: it.history) }
        } catch (e: CancellationException) {
            throw e
        } catch (e: ApiException) {
            fail(Problem.SERVER, e.message, rows)
        } catch (e: IOException) {
            fail(Problem.NETWORK, null, rows)
        } catch (e: Exception) {
            fail(Problem.OTHER, e.message, rows)
        }
    }

    private fun fail(problem: Problem, detail: String?, rows: List<String>) =
        save { it.copy(screen = Screen.Failed(problem, detail, rows)) }

    fun retry(rows: List<String>) {
        viewModelScope.launch { check(rows) }
    }

    fun reportPaidAsQuoted() {
        val screen = _state.value.screen as? Screen.Result ?: return
        viewModelScope.launch {
            try {
                api.reportOutcome(screen.result.checkId, paidAsQuoted = true)
                save { s -> (s.screen as? Screen.Result)?.let { s.copy(screen = it.copy(outcomeSent = true)) } ?: s }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // Not important enough to interrupt the user.
            }
        }
    }
}
