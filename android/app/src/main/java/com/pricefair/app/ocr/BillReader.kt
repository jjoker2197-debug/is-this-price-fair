package com.pricefair.app.ocr

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import com.google.android.gms.common.moduleinstall.ModuleInstall
import com.google.android.gms.common.moduleinstall.ModuleInstallRequest
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.TextRecognizer
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions
import com.google.mlkit.vision.text.devanagari.DevanagariTextRecognizerOptions
import com.google.mlkit.vision.text.japanese.JapaneseTextRecognizerOptions
import com.google.mlkit.vision.text.korean.KoreanTextRecognizerOptions
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.IOException

/**
 * Reads the bill photo ON THE PHONE in the chosen language's script.
 * The photo itself is never uploaded; only the text rows go to the server.
 */
class BillReader(private val context: Context) {
    private val latin by lazy { TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS) }
    // The non-Latin ML Kit models also read Latin letters and digits, so mixed-script bills work.
    private val devanagari by lazy { TextRecognition.getClient(DevanagariTextRecognizerOptions.Builder().build()) }
    private val chinese by lazy { TextRecognition.getClient(ChineseTextRecognizerOptions.Builder().build()) }
    private val japanese by lazy { TextRecognition.getClient(JapaneseTextRecognizerOptions.Builder().build()) }
    private val korean by lazy { TextRecognition.getClient(KoreanTextRecognizerOptions.Builder().build()) }
    private val tesseract by lazy { TesseractReader(context) }

    /** True if reading this language needs a one-time download first. */
    fun needsDownload(language: BillLanguage): Boolean = when (val e = language.engine) {
        is OcrEngine.Tesseract -> !tesseract.hasPack(e.pack) || !tesseract.hasPack("eng")
        OcrEngine.MlKitChinese, OcrEngine.MlKitJapanese, OcrEngine.MlKitKorean -> true // Play services decides
        else -> false
    }

    /** The bill's rows. [started] is called when any download is over and the reading itself begins. */
    suspend fun read(uri: Uri, language: BillLanguage, started: () -> Unit = {}): List<String> {
        val boxes = when (val engine = language.engine) {
            is OcrEngine.Tesseract -> {
                tesseract.ensurePacks(engine.pack)
                started()
                val bitmap = loadBitmap(uri)
                try { tesseract.read(bitmap, engine.pack) } finally { bitmap.recycle() }
            }
            OcrEngine.MlKitLatin -> mlKit(latin, uri, installFirst = false)
            OcrEngine.MlKitDevanagari -> mlKit(devanagari, uri, installFirst = false)
            OcrEngine.MlKitChinese -> mlKit(chinese, uri, installFirst = true)
            OcrEngine.MlKitJapanese -> mlKit(japanese, uri, installFirst = true)
            OcrEngine.MlKitKorean -> mlKit(korean, uri, installFirst = true)
        }
        return RowGrouper.group(boxes)
    }

    private suspend fun mlKit(recognizer: TextRecognizer, uri: Uri, installFirst: Boolean): List<TextBox> {
        if (installFirst) {
            // Asks Google Play services to download the script model if this phone doesn't have it yet.
            val request = ModuleInstallRequest.newBuilder().addApi(recognizer).build()
            ModuleInstall.getClient(context).installModules(request).await()
        }
        val image = InputImage.fromFilePath(context, uri)  // handles photo rotation itself
        val result = recognizer.process(image).await()
        return result.textBlocks.flatMap { it.lines }.mapNotNull { line ->
            line.boundingBox?.let { b -> TextBox(line.text, b.left, b.top, b.right, b.bottom) }
        }
    }

    /** A small JPEG of the photo, to show on screen while it is being read. */
    suspend fun smallCopy(uri: Uri): ByteArray {
        val bitmap = loadBitmap(uri, 700)
        return withContext(Dispatchers.Default) {
            ByteArrayOutputStream().also { bitmap.compress(Bitmap.CompressFormat.JPEG, 72, it); bitmap.recycle() }.toByteArray()
        }
    }

    /** Loads a photo at up to twice [side] pixels, turned upright using its EXIF data. */
    private suspend fun loadBitmap(uri: Uri, side: Int = MAX_SIDE): Bitmap = withContext(Dispatchers.IO) {
        val resolver = context.contentResolver
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= side) sample *= 2
        val opts = BitmapFactory.Options().apply { inSampleSize = sample }
        val bitmap = resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
            ?: throw IOException("Could not open photo")
        val rotation = resolver.openInputStream(uri)?.use {
            when (ExifInterface(it).getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)) {
                ExifInterface.ORIENTATION_ROTATE_90 -> 90f
                ExifInterface.ORIENTATION_ROTATE_180 -> 180f
                ExifInterface.ORIENTATION_ROTATE_270 -> 270f
                else -> 0f
            }
        } ?: 0f
        if (rotation == 0f) bitmap else {
            val turned = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, Matrix().apply { postRotate(rotation) }, true)
            if (turned !== bitmap) bitmap.recycle()
            turned
        }
    }

    companion object {
        private const val MAX_SIDE = 2400
    }
}
