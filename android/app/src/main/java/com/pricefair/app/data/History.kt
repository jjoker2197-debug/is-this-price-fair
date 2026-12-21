package com.pricefair.app.data

import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/** One past check, kept only on this phone: the lines read from the bill and the server's answer. */
data class HistoryItem(
    val time: Long,
    val rows: List<String>,
    val resultJson: String,
    val verdict: String,
    val totalMinor: Long,
    val currency: String,
    val title: String,
)

/** The last checks, in a private file in the app's storage. No photos, nothing sent anywhere. */
class History(private val file: File, private val keep: Int = 15) {

    fun load(): List<HistoryItem> = try {
        val arr = JSONArray(file.readText(Charsets.UTF_8))
        (0 until arr.length()).mapNotNull { i -> runCatching { fromJson(arr.getJSONObject(i)) }.getOrNull() }
    } catch (e: Exception) {
        emptyList()  // no file yet, or unreadable: start fresh
    }

    fun add(rows: List<String>, resultJson: String, now: Long = System.currentTimeMillis()): List<HistoryItem> {
        val result = parseCheckResult(resultJson)
        val item = HistoryItem(
            time = now, rows = rows, resultJson = resultJson, verdict = result.verdict,
            totalMinor = result.totalMinor, currency = result.currency,
            title = result.lines.take(2).joinToString(", ") { it.plainName.ifBlank { it.description } },
        )
        val all = (listOf(item) + load()).take(keep)
        save(all)
        return all
    }

    private fun save(items: List<HistoryItem>) {
        val arr = JSONArray()
        items.forEach { arr.put(toJson(it)) }
        file.parentFile?.mkdirs()
        file.writeText(arr.toString(), Charsets.UTF_8)
    }

    private fun toJson(h: HistoryItem) = JSONObject().apply {
        put("time", h.time); put("rows", JSONArray(h.rows)); put("result", h.resultJson); put("verdict", h.verdict)
        put("total", h.totalMinor); put("currency", h.currency); put("title", h.title)
    }

    private fun fromJson(o: JSONObject): HistoryItem {
        val rows = o.getJSONArray("rows")
        return HistoryItem(
            time = o.getLong("time"), rows = (0 until rows.length()).map { rows.getString(it) },
            resultJson = o.getString("result"), verdict = o.optString("verdict", "unknown"),
            totalMinor = o.optLong("total", 0), currency = o.optString("currency"), title = o.optString("title"),
        )
    }
}
