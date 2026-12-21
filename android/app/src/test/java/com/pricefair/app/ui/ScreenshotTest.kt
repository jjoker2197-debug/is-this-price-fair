package com.pricefair.app.ui

import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import com.pricefair.app.data.CheckResult
import com.pricefair.app.data.ClarifyOption
import com.pricefair.app.data.FairRange
import com.pricefair.app.data.Flag
import com.pricefair.app.data.LineResult
import com.pricefair.app.data.Place
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** Draws the main screens to PNG files in build/screens so the design can be checked without a phone. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34])
class ScreenshotTest {
    @get:Rule val compose = createComposeRule()

    private fun shoot(name: String, screen: Screen) {
        val vm = CheckViewModel(ApplicationProvider.getApplicationContext())
        vm.showForPreview(screen)
        compose.setContent { PriceFairTheme { PriceFairApp(vm) } }
        compose.waitForIdle()
        compose.onRoot().captureRoboImage("build/screens/$name.png")
    }

    @Test @Config(qualifiers = "w400dp-h860dp-xhdpi")
    fun onboarding() = shoot("1_onboarding", Screen.Onboarding)

    @Test @Config(qualifiers = "w400dp-h1900dp-xhdpi")
    fun home() = shoot("2_home", Screen.Home)

    @Test @Config(qualifiers = "w400dp-h860dp-xhdpi")
    fun checking() = shoot("3_checking", Screen.Working(Work.CHECKING))

    @Test @Config(qualifiers = "w400dp-h2400dp-xhdpi")
    fun result() = shoot("4_result", Screen.Result(SAMPLE, emptyList()))

    @Test @Config(qualifiers = "w400dp-h1100dp-xhdpi")
    fun review() = shoot("6_review", Screen.Review(listOf("Brk pad frnt 4200", "Wheel alignment 650", "Labour 1800")))

    @Test @Config(qualifiers = "w400dp-h1300dp-xhdpi")
    fun homeWithHistory() {
        val vm = CheckViewModel(ApplicationProvider.getApplicationContext())
        vm.showForPreview(Screen.Home)
        vm.showHistoryForPreview(listOf(
            com.pricefair.app.data.HistoryItem(System.currentTimeMillis() - 3_600_000, listOf("Brake pads 4200"), "{}", "high", 760000, "INR", "Car brake pads front, Wheel alignment"),
            com.pricefair.app.data.HistoryItem(System.currentTimeMillis() - 86_400_000 * 2, listOf("AC service 650"), "{}", "fair", 65000, "INR", "AC service and cleaning"),
        ))
        compose.setContent { PriceFairTheme { PriceFairApp(vm) } }
        compose.waitForIdle()
        compose.onRoot().captureRoboImage("build/screens/7_home_history.png")
    }

    @Test @Config(qualifiers = "w400dp-h860dp-xhdpi")
    fun offline() = shoot("5_offline", Screen.Failed(Problem.NETWORK, null, listOf("Front brake pads 2400")))

    @Test @Config(qualifiers = "w400dp-h860dp-xhdpi")
    fun placePicker() {
        val here = Place("geo:village:IN|Punjab|Sangrur Tahsil|Andheri", "Andheri", "Sangrur Tahsil, Punjab, India", "INR")
        val found = listOf(
            here,
            Place("geo:suburb:IN|Maharashtra|Mumbai Suburban|Mumbai|Andheri", "Andheri", "Mumbai, Mumbai Suburban, Maharashtra, India", "INR"),
            Place("geo:village:IN|Punjab|Kharar Tahsil|Andheri", "Andheri", "Kharar Tahsil, Punjab, India", "INR"),
        )
        compose.setContent {
            PriceFairTheme {
                PlacePickerSheet(PlacePicker(open = true, query = "Andheri", results = found), here, {}, {}, {}, {})
            }
        }
        compose.onRoot().captureRoboImage("build/screens/8_place_picker.png")
    }

    private companion object {
        fun line(no: Int, name: String, bill: String, paid: Long, fair: FairRange?, verdict: String,
                 options: List<ClarifyOption> = emptyList(), basis: String? = null,
                 sources: List<com.pricefair.app.data.PriceSource> = emptyList()) = LineResult(
            lineNo = no, description = bill, plainName = name, itemCode = null, qty = 1.0, unitPriceMinor = paid * 100,
            lineTotalMinor = paid * 100, fair = fair, confidenceLabel = "medium", verdict = verdict,
            whatItIs = "Demo explanation of the part.", whyNeeded = "", optional = "", clarify = null,
            reason = if (options.isEmpty()) null else "ambiguous", clarifyOptions = options,
            basisKind = basis, sources = sources,
        )

        val SAMPLE = CheckResult(
            checkId = "demo", currency = "INR", verdict = "high",
            summary = "2 of 4 lines look higher than usual for your area.", totalMinor = 760000, overpayMinor = 115000,
            lines = listOf(
                line(1, "Car periodic service labour", "Service labour", 1800, FairRange(150000, 180000, 210000), "fair",
                    basis = "real", sources = listOf(com.pricefair.app.data.PriceSource("Spinny", "https://example.com"),
                        com.pricefair.app.data.PriceSource("Autocar India", "https://example.com"))),
                line(2, "Car brake pads front", "Brk pad frnt", 4200, FairRange(219000, 245000, 273400), "very_high", basis = "demo"),
                line(3, "Wheel alignment", "Alignment", 650, FairRange(61500, 69000, 76800), "fair"),
                line(4, "Screen replacement", "Screen repl", 950, null, "unknown",
                    listOf(ClarifyOption("Screen replacement", "electronics.phone"), ClarifyOption("Laptop screen replacement", "electronics.laptop"))),
            ),
            flags = listOf(Flag("part_high", "Brake pads cost much more than usual here.")),
            questions = listOf("Can I see the old brake pads?", "Is this the price for original parts?"),
            negotiationMessage = "Hello, I checked the usual prices nearby. Could you look at the brake pad price again?",
            disclaimer = "Demo prices: examples only, not real market data.",
            basisKinds = listOf("demo", "real"), shareableLines = 3,
        )
    }
}
