package com.pricefair.app.ui

import android.annotation.SuppressLint
import android.app.Application
import android.content.Context
import android.location.Location
import android.location.LocationManager
import android.net.Uri
import android.os.CancellationSignal
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.core.location.LocationManagerCompat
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
import com.pricefair.app.data.Place
import com.pricefair.app.ocr.BillLanguage
import com.pricefair.app.ocr.BillLanguages
import com.pricefair.app.ocr.BillReader
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.File
import java.io.IOException
import java.util.Currency
import java.util.Locale
import java.util.UUID
import kotlin.coroutines.resume

enum class Work { READING, DOWNLOADING, CHECKING }
enum class Problem { PHOTO, NO_TEXT, SERVER, NETWORK, OTHER }
enum class PlaceProblem { NONE, NOT_FOUND, UNAVAILABLE, LOCATION_OFF }

/** The "where are you?" picker: what was typed, what was found, and what went wrong. */
data class PlacePicker(
    val open: Boolean = false,
    val query: String = "",
    val results: List<Place> = emptyList(),
    val busy: Boolean = false,
    val locating: Boolean = false,
    val problem: PlaceProblem = PlaceProblem.NONE,
)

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
    val place: Place = Place("geo:country:IN", "India", "", "INR"),
    val placePicker: PlacePicker = PlacePicker(),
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
            val place = savedPlace() ?: devicePlace()
            UiState(
                screen = if (prefs.getBoolean("onboarded", false)) Screen.Home else Screen.Onboarding,
                place = place,
                currency = prefs.getString("currency", null) ?: place.currency,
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
                api.regions()  // wakes the free server, so it is ready by the time a bill is checked
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // Offline or server not running: checking will explain the problem.
            }
        }
    }

    fun finishOnboarding() = save { prefs.edit().putBoolean("onboarded", true).apply(); it.copy(screen = Screen.Home) }

    // ---- where the person is: any country, state, district, city, town or village

    /** The place picked before, if any. Places from the old demo list are dropped. */
    private fun savedPlace(): Place? {
        val id = prefs.getString("place_id", null) ?: return null
        return Place(id, prefs.getString("place_name", "")!!, prefs.getString("place_label", "")!!,
            prefs.getString("place_currency", "INR")!!)
    }

    /**
     * Before a place is picked: the phone's country, from its time zone, else its language settings (no location
     * needed). The time zone comes first because many phones in India are set to "English (United States)".
     */
    private fun devicePlace(): Place {
        val fromZone = runCatching { android.icu.util.TimeZone.getRegion(java.util.TimeZone.getDefault().id) }.getOrNull()
        val code = fromZone?.takeIf { it.length == 2 && it.all(Char::isLetter) }
            ?: Locale.getDefault().country.takeIf { it.length == 2 } ?: "IN"
        val country = Locale("", code)
        val currency = runCatching { Currency.getInstance(country).currencyCode }.getOrNull() ?: "INR"
        return Place("geo:country:$code", country.displayCountry.ifBlank { code }, "", currency)
    }

    private var placeSearch: Job? = null

    fun openPlacePicker() = save { it.copy(placePicker = PlacePicker(open = true)) }
    fun closePlacePicker() {
        placeSearch?.cancel()
        save { it.copy(placePicker = PlacePicker()) }
    }

    /** Searches as the person types, after a short pause so each key press is not a request. */
    fun searchPlaces(query: String) {
        placeSearch?.cancel()
        savePicker { it.copy(query = query, problem = PlaceProblem.NONE) }
        val q = query.trim()
        if (q.length < 2) {
            savePicker { it.copy(results = emptyList(), busy = false) }
            return
        }
        placeSearch = viewModelScope.launch {
            delay(400)
            savePicker { it.copy(busy = true) }
            try {
                val found = api.searchPlaces(q, currentAppLanguage())
                savePicker { it.copy(results = found, busy = false, problem = if (found.isEmpty()) PlaceProblem.NOT_FOUND else PlaceProblem.NONE) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                savePicker { it.copy(busy = false, problem = PlaceProblem.UNAVAILABLE) }
            }
        }
    }

    /** Picking a place also switches to that country's money; the person can still change it. */
    fun pickPlace(place: Place) {
        placeSearch?.cancel()
        prefs.edit().putString("place_id", place.id).putString("place_name", place.name)
            .putString("place_label", place.label).putString("place_currency", place.currency)
            .putString("currency", place.currency).apply()
        save { it.copy(place = place, currency = place.currency, placePicker = PlacePicker()) }
    }

    fun locationDenied() = savePicker { it.copy(locating = false, problem = PlaceProblem.LOCATION_OFF) }

    /** Call only after the location permission was granted. */
    fun useMyLocation() {
        savePicker { it.copy(locating = true, problem = PlaceProblem.NONE) }
        viewModelScope.launch {
            val here = roughLocation()
            if (here == null) {
                locationDenied()
                return@launch
            }
            try {
                pickPlace(api.placeNear(here.latitude, here.longitude))
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                savePicker { it.copy(locating = false, problem = PlaceProblem.UNAVAILABLE) }
            }
        }
    }

    /** A recent rough position, or a fresh one within 15 seconds; null when location is off or not allowed. */
    @SuppressLint("MissingPermission")
    private suspend fun roughLocation(): Location? {
        val manager = app.getSystemService(LocationManager::class.java) ?: return null
        val providers = listOf(LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER, LocationManager.PASSIVE_PROVIDER)
            .filter { runCatching { manager.isProviderEnabled(it) }.getOrDefault(false) }
        if (providers.isEmpty()) return null
        return try {
            val recent = providers.firstNotNullOfOrNull { manager.getLastKnownLocation(it) }
            if (recent != null && System.currentTimeMillis() - recent.time < 30 * 60_000L) return recent
            withTimeoutOrNull(15_000) {
                suspendCancellableCoroutine<Location?> { cont ->
                    val signal = CancellationSignal()
                    cont.invokeOnCancellation { signal.cancel() }
                    LocationManagerCompat.getCurrentLocation(manager, providers.first(), signal,
                        ContextCompat.getMainExecutor(app)) { location -> if (cont.isActive) cont.resume(location) }
                }
            } ?: recent
        } catch (e: SecurityException) {
            null
        }
    }

    private inline fun savePicker(change: (PlacePicker) -> PlacePicker) = _state.update { it.copy(placePicker = change(it.placePicker)) }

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
            regionId = s.place.id,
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
                // The tap is the person's yes to sharing this bill's prices.
                api.reportOutcome(screen.result.checkId, paidAsQuoted = true, deviceId = deviceId)
                save { s -> (s.screen as? Screen.Result)?.let { s.copy(screen = it.copy(outcomeSent = true)) } ?: s }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // Not important enough to interrupt the user.
            }
        }
    }
}
