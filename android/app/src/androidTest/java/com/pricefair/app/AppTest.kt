package com.pricefair.app

import android.net.Uri
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.pricefair.app.ocr.BillLanguages
import com.pricefair.app.ocr.BillReader
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Runs on a phone or emulator: the page opens inside the app, talks to it, and a real photo of a bill is read. */
@RunWith(AndroidJUnit4::class)
class AppTest {
    private val inst = InstrumentationRegistry.getInstrumentation()

    @Test
    fun readsABillPhoto() = runBlocking {
        val file = File(inst.targetContext.cacheDir, "test-bill.jpg")
        inst.context.assets.open("bill.jpg").use { input -> file.outputStream().use { input.copyTo(it) } }
        val reader = BillReader(inst.targetContext)
        val rows = reader.read(Uri.fromFile(file), BillLanguages.all.first())
        assertTrue(rows.toString(), rows.any { it.contains("Masala Dosa") && it.endsWith("180.00") })
        assertTrue(rows.toString(), rows.any { it.contains("Grand Total") && it.contains(" 798.0") })
        assertTrue(reader.smallCopy(Uri.fromFile(file)).size in 5_000..300_000)
    }

    @Test
    fun screensOpenAndReachThePhone() {
        ActivityScenario.launch(MainActivity::class.java).use { scenario ->
            waitFor(scenario, "document.querySelectorAll('#next').length", "1")
            assertEquals("true", ask(scenario, "typeof window.PriceFairNative.postMessage === 'function'"))
            ask(scenario, "document.querySelector('#skip').click()")
            waitFor(scenario, "document.querySelectorAll('.kindTile').length", "26")
            Thread.sleep(3000)
            picture("2-home")
            ask(scenario, "document.querySelector('[data-k=food]').click()")
            // The video plays inside the app, or the app has noticed that this (virtual) phone is too slow for it.
            waitFor(scenario, "Lite.on || !!document.querySelector('#scene video.on')", "true")
            Thread.sleep(3000)
            picture("3-food")
            ask(scenario, "document.querySelector('.kinds').scrollIntoView()")
            Thread.sleep(2500)
            picture("4-kinds")
            ask(scenario, "go({name:'review',rows:['Brake shoe 950'],typed:true})")
            waitFor(scenario, "document.querySelectorAll('.rowEdit').length", "1")
            assertEquals("true", ask(scenario, "window.pfBack()"))   // the Back button goes to the first screen
            assertEquals("false", ask(scenario, "window.pfBack()"))  // and from there leaves the app
        }
    }

    /** Keeps a screenshot where tools/phone-ci.sh collects it. */
    private fun picture(name: String) {
        val folder = File(inst.targetContext.getExternalFilesDir(null), "screens").apply { mkdirs() }
        File(folder, "$name.png").outputStream().use {
            inst.uiAutomation.takeScreenshot().compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it)
        }
    }

    private fun waitFor(scenario: ActivityScenario<MainActivity>, js: String, wanted: String) {
        var got = ""
        repeat(60) {
            got = ask(scenario, js)
            if (got == wanted) return
            Thread.sleep(500)
        }
        assertEquals(js, wanted, got)
    }

    private fun ask(scenario: ActivityScenario<MainActivity>, js: String): String {
        val done = CountDownLatch(1)
        var answer = ""
        scenario.onActivity { activity ->
            webIn(activity.window.decorView)!!.evaluateJavascript(js) { answer = it; done.countDown() }
        }
        done.await(10, TimeUnit.SECONDS)
        return answer
    }

    private fun webIn(view: View): WebView? = when (view) {
        is WebView -> view
        is ViewGroup -> (0 until view.childCount).firstNotNullOfOrNull { webIn(view.getChildAt(it)) }
        else -> null
    }
}
