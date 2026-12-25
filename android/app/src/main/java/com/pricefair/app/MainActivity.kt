package com.pricefair.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.util.Base64
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.webkit.GeolocationPermissions
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.addCallback
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.core.net.toUri
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.pricefair.app.ocr.BillLanguages
import com.pricefair.app.ocr.BillReader
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException

/**
 * Shows the app's screens, which are the same files as the website (web/, copied into the APK when it is built),
 * and does what a web page cannot do as well: it takes the photo with the phone's camera app and reads it with
 * the phone's own text reader. The photo never leaves the phone.
 *
 * The page and this class talk through one channel, open only to the app's own page (web/app.js, "PriceFairNative"):
 *   page -> phone  {do: "ready"} | {do: "photo", from: "camera" | "gallery", lang} | {do: "share", text}
 *   phone -> page  {type: "photo", state: "downloading" | "reading" | "rows" | "error" | "cancelled", ...}
 */
class MainActivity : ComponentActivity() {
    private lateinit var web: WebView
    private val reader by lazy { BillReader(this) }
    private var page: JavaScriptReplyProxy? = null
    private val waiting = mutableListOf<String>()  // messages for the page while it is still loading
    private var photo: Uri? = null
    private var language = "en"
    private var reading: Job? = null
    private var askedForPlace: Pair<String, GeolocationPermissions.Callback>? = null
    private var pageWantsFile: ValueCallback<Array<Uri>>? = null

    private val camera = registerForActivityResult(ActivityResultContracts.TakePicture()) { taken ->
        val uri = photo
        if (taken && uri != null) read(uri, deleteAfter = true) else tell("cancelled")
    }
    private val gallery = registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) read(uri, deleteAfter = false) else tell("cancelled")
    }
    private val placePermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        askedForPlace?.let { (origin, answer) -> answer.invoke(origin, granted, false) }
        askedForPlace = null
    }
    private val filePicker = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        pageWantsFile?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result.resultCode, result.data))
        pageWantsFile = null
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT))
        // Android may close the app while the camera is open on phones with little memory: the photo is remembered.
        photo = savedInstanceState?.getString(PHOTO)?.toUri()
        language = savedInstanceState?.getString(LANGUAGE) ?: "en"

        web = WebView(this).apply { setBackgroundColor(Color.rgb(8, 8, 14)) }
        val frame = FrameLayout(this).apply { addView(web, MATCH_PARENT, MATCH_PARENT) }
        setContentView(frame)
        setUpPage()
        ViewCompat.setOnApplyWindowInsetsListener(frame) { view, insets ->
            bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            view.setPadding(bars.left, 0, bars.right, insets.getInsets(WindowInsetsCompat.Type.ime()).bottom)
            tellBars()
            WindowInsetsCompat.CONSUMED
        }
        onBackPressedDispatcher.addCallback(this) {
            web.evaluateJavascript("!!(window.pfBack && window.pfBack())") { used -> if (used != "true") finish() }
        }
        web.loadUrl(HOME)
    }

    private var bars = androidx.core.graphics.Insets.NONE

    /** Tells the page how much room the status bar and the navigation bar need. */
    private fun tellBars() {
        val d = resources.displayMetrics.density
        web.evaluateJavascript(
            "document.documentElement.style.setProperty('--safe-t','${bars.top / d}px');" +
                "document.documentElement.style.setProperty('--safe-b','${bars.bottom / d}px')", null)
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setUpPage() {
        val files = WebViewAssetLoader.Builder().addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this)).build()
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false  // the silent background videos
            allowFileAccess = false
            allowContentAccess = false
        }
        web.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                files.shouldInterceptRequest(request.url)

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (request.url.host == ORIGIN_HOST) return false
                open(request.url)  // every other link opens in the phone's browser, never in here
                return true
            }

            override fun onPageFinished(view: WebView, url: String) = tellBars()
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onGeolocationPermissionsShowPrompt(origin: String, callback: GeolocationPermissions.Callback) {
                val permission = Manifest.permission.ACCESS_COARSE_LOCATION
                if (ContextCompat.checkSelfPermission(this@MainActivity, permission) == PackageManager.PERMISSION_GRANTED) {
                    callback.invoke(origin, true, false)
                } else {
                    askedForPlace = origin to callback
                    placePermission.launch(permission)
                }
            }

            // Only used when the phone's WebView is too old for the channel below.
            override fun onShowFileChooser(view: WebView, result: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                pageWantsFile?.onReceiveValue(null)
                pageWantsFile = result
                return try {
                    filePicker.launch(params.createIntent()); true
                } catch (e: ActivityNotFoundException) {
                    pageWantsFile = null; false
                }
            }
        }
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "PriceFairNative", setOf("https://$ORIGIN_HOST")) { _, message, _, fromPage, reply ->
                if (fromPage) message.data?.let { onPageMessage(it, reply) }
            }
        }
    }

    private fun onPageMessage(text: String, reply: JavaScriptReplyProxy) {
        val message = try { JSONObject(text) } catch (e: org.json.JSONException) { return }
        page = reply
        when (message.optString("do")) {
            "ready" -> { waiting.forEach(::send); waiting.clear() }
            "photo" -> {
                language = message.optString("lang", "en")
                if (message.optString("from") == "camera") takePhoto() else pickPhoto()
            }
            "share" -> startActivity(Intent.createChooser(
                Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, message.optString("text")), null))
        }
    }

    private fun takePhoto() {
        try {
            val folder = File(cacheDir, "bills").apply { mkdirs() }
            folder.listFiles()?.forEach { it.delete() }  // nothing from an earlier bill stays behind
            val uri = FileProvider.getUriForFile(this, "$packageName.fileprovider", File(folder, "bill.jpg"))
            photo = uri
            camera.launch(uri)
        } catch (e: ActivityNotFoundException) {
            pickPhoto()  // no camera app on this device
        }
    }

    private fun pickPhoto() = try {
        gallery.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
    } catch (e: ActivityNotFoundException) {
        tell("error") { put("problem", "photo") }
    }

    private fun read(uri: Uri, deleteAfter: Boolean) {
        reading?.cancel()
        reading = lifecycleScope.launch {
            val lang = BillLanguages.byCode(language) ?: BillLanguages.all.first()
            try {
                val small = Base64.encodeToString(reader.smallCopy(uri), Base64.NO_WRAP)
                tell(if (reader.needsDownload(lang)) "downloading" else "reading") { put("thumb", "data:image/jpeg;base64,$small") }
                val rows = reader.read(uri, lang) { tell("reading") }
                tell("rows") { put("rows", JSONArray(rows)) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // A language pack that could not be fetched is an internet problem; anything else is about the photo.
                val offline = e is IOException && reader.needsDownload(lang)
                tell("error") { put("problem", if (offline) "network" else "photo") }
            } finally {
                if (deleteAfter) contentResolver.delete(uri, null, null)
            }
        }
    }

    private fun tell(state: String, more: JSONObject.() -> Unit = {}) =
        send(JSONObject().put("type", "photo").put("state", state).apply(more).toString())

    private fun send(message: String) {
        val to = page
        if (to == null) waiting.add(message) else to.postMessage(message)
    }

    private fun open(uri: Uri) {
        if (uri.scheme != "https") return
        try { startActivity(Intent(Intent.ACTION_VIEW, uri)) } catch (e: ActivityNotFoundException) { /* no browser */ }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        photo?.let { outState.putString(PHOTO, it.toString()) }
        outState.putString(LANGUAGE, language)
    }

    override fun onPause() { super.onPause(); web.onPause() }   // stops the background video, saving battery
    override fun onResume() { super.onResume(); web.onResume() }

    override fun onDestroy() {
        (web.parent as? FrameLayout)?.removeView(web)
        web.destroy()
        super.onDestroy()
    }

    companion object {
        private const val ORIGIN_HOST = WebViewAssetLoader.DEFAULT_DOMAIN
        const val HOME = "https://$ORIGIN_HOST/assets/web/index.html"
        private const val PHOTO = "photo"
        private const val LANGUAGE = "language"
    }
}
