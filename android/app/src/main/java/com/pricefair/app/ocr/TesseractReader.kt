package com.pricefair.app.ocr

import android.content.Context
import android.graphics.Bitmap
import com.googlecode.tesseract.android.TessBaseAPI
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/**
 * Reads scripts ML Kit does not cover, with Tesseract (open source, Apache 2.0) on the phone.
 * Each language pack (2-10 MB) is downloaded once from the official tessdata_fast repository and kept
 * in the app's private storage. The bill photo itself never leaves the phone.
 *
 * Library: Tesseract4Android (https://github.com/adaptech-cz/Tesseract4Android). If its API changes,
 * only this file needs updating.
 */
class TesseractReader(private val context: Context) {
    private val dataDir = File(context.filesDir, "tesseract")
    private val tessdata = File(dataDir, "tessdata")

    fun hasPack(pack: String) = File(tessdata, "$pack.traineddata").let { it.exists() && it.length() > 0 }

    /** Downloads the pack (and English, for digits and brand names) if missing. Throws IOException offline. */
    suspend fun ensurePacks(pack: String) = withContext(Dispatchers.IO) {
        tessdata.mkdirs()
        for (p in listOf(pack, "eng")) {
            if (!hasPack(p)) download(p)
        }
    }

    private fun download(pack: String) {
        val target = File(tessdata, "$pack.traineddata")
        val partial = File(tessdata, "$pack.traineddata.part")
        val conn = URL("$PACK_BASE_URL$pack.traineddata").openConnection() as HttpURLConnection
        conn.connectTimeout = 15_000
        conn.readTimeout = 60_000
        try {
            if (conn.responseCode != 200) throw IOException("Language pack download failed (${conn.responseCode})")
            conn.inputStream.use { input -> partial.outputStream().use { input.copyTo(it) } }
            if (!partial.renameTo(target)) throw IOException("Could not save language pack")
        } finally {
            conn.disconnect()
            partial.delete()
        }
    }

    /** Text lines with their positions, for RowGrouper. */
    suspend fun read(bitmap: Bitmap, pack: String): List<TextBox> = withContext(Dispatchers.Default) {
        val api = TessBaseAPI()
        try {
            if (!api.init(dataDir.absolutePath, "$pack+eng")) throw IOException("Tesseract could not start")
            api.pageSegMode = TessBaseAPI.PageSegMode.PSM_AUTO
            api.setImage(bitmap)
            api.getUTF8Text() // runs recognition
            val boxes = mutableListOf<TextBox>()
            val level = TessBaseAPI.PageIteratorLevel.RIL_TEXTLINE
            val it = api.resultIterator ?: return@withContext emptyList<TextBox>()
            try {
                it.begin()
                do {
                    val text = it.getUTF8Text(level)?.trim().orEmpty()
                    val r = it.getBoundingRect(level)
                    if (text.isNotEmpty()) boxes.add(TextBox(text, r.left, r.top, r.right, r.bottom))
                } while (it.next(level))
            } finally {
                it.delete()
            }
            boxes
        } finally {
            api.recycle()
        }
    }

    companion object {
        const val PACK_BASE_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/"
    }
}
