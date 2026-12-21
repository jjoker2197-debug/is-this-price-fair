package com.pricefair.app.data

import org.json.JSONArray
import org.json.JSONObject

data class Region(val id: String, val name: String, val parentId: String?)

/** A country, state, district, city, town or village anywhere. [id] carries its whole chain (see the server's places.py). */
data class Place(val id: String, val name: String, val label: String, val currency: String)

fun parsePlace(o: JSONObject) = Place(o.getString("id"), o.getString("name"), o.optString("label"), o.optString("currency", "USD"))

fun parsePlaces(json: String): List<Place> = JSONArray(json).let { a -> (0 until a.length()).map { parsePlace(a.getJSONObject(it)) } }

/** One tap answers an unclear line: the bill is checked again as this kind of item. */
data class ClarifyOption(val label: String, val category: String)

data class FairRange(val low: Long, val typical: Long, val high: Long)

/** A page a real price was taken from. */
data class PriceSource(val name: String, val url: String)

data class LineResult(
    val lineNo: Int,
    val description: String,
    val plainName: String,
    val itemCode: String?,
    val qty: Double,
    val unitPriceMinor: Long,
    val lineTotalMinor: Long,
    val fair: FairRange?,
    val confidenceLabel: String,
    val verdict: String,
    val whatItIs: String,
    val whyNeeded: String,
    val optional: String,
    val clarify: String?,
    /** Why there is no verdict: no_match, no_data or ambiguous; null when there is one. */
    val reason: String? = null,
    val clarifyOptions: List<ClarifyOption> = emptyList(),
    /** What the fair range rests on: real, estimate, demo or local; null without a range. */
    val basisKind: String? = null,
    val sources: List<PriceSource> = emptyList(),
)

data class Flag(val type: String, val message: String)

data class CheckResult(
    val checkId: String,
    val currency: String,
    val verdict: String,
    val summary: String,
    val totalMinor: Long,
    val overpayMinor: Long,
    val lines: List<LineResult>,
    val flags: List<Flag>,
    val questions: List<String>,
    val negotiationMessage: String?,
    val disclaimer: String,
    /** False when the bill's items were recognised but this place has no prices yet. */
    val pricesHere: Boolean = true,
    /** The kinds of fair ranges on this bill (real, estimate, demo, local), for the notes above the lines. */
    val basisKinds: List<String> = emptyList(),
    /** Lines clear enough to add to this place's prices when the person says they paid. */
    val shareableLines: Int = 0,
)

data class CheckInput(
    val regionId: String,
    val currency: String,
    val rows: List<String>,
    val category: String?,
    val decimalSep: String,
    val contribute: Boolean,
    val deviceId: String?,
    /** The app's screen language: the server writes summaries, questions and messages in it. */
    val language: String = "en",
    /** Answers to "which one is it?": line number -> kind of item. Each applies to its own line only. */
    val lineCategories: Map<Int, String> = emptyMap(),
)

// org.json on Android returns the text "null" for JSON nulls; these helpers return real nulls.
private fun JSONObject.str(name: String): String? = if (isNull(name)) null else optString(name)
private fun JSONArray.strings(): List<String> = (0 until length()).map { getString(it) }

fun CheckInput.toJson(): JSONObject = JSONObject().apply {
    put("region_id", regionId)
    put("currency", currency)
    put("rows", JSONArray(rows))
    if (category != null) put("category", category)
    put("decimal_sep", decimalSep)
    put("contribute", contribute)
    if (contribute && deviceId != null) put("device_id", deviceId)
    put("language", language)
    if (lineCategories.isNotEmpty()) put("line_categories", JSONObject(lineCategories.mapKeys { it.key.toString() }))
}

fun parseRegions(json: String): List<Region> {
    val arr = JSONArray(json)
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        Region(o.getString("id"), o.getString("name"), o.str("parent_id"))
    }
}

fun parseCheckResult(json: String): CheckResult {
    val o = JSONObject(json)
    val lines = o.getJSONArray("lines")
    val flags = o.getJSONArray("flags")
    return CheckResult(
        checkId = o.getString("check_id"),
        currency = o.getString("currency"),
        verdict = o.getString("verdict"),
        summary = o.getString("summary"),
        totalMinor = o.optLong("total_minor", 0),
        overpayMinor = o.optLong("overpay_estimate_minor", 0),
        lines = (0 until lines.length()).map { i ->
            val l = lines.getJSONObject(i)
            val fair = l.optJSONObject("fair")
            val exp = l.optJSONObject("explanation")
            LineResult(
                lineNo = l.getInt("line_no"),
                description = l.optString("description"),
                plainName = l.optString("plain_name"),
                itemCode = l.str("item_code"),
                qty = l.optDouble("qty", 1.0),
                unitPriceMinor = l.optLong("unit_price_minor", 0),
                lineTotalMinor = l.optLong("line_total_minor", 0),
                fair = fair?.let { FairRange(it.getLong("low"), it.getLong("typical"), it.getLong("high")) },
                confidenceLabel = l.optString("confidence_label", "low"),
                verdict = l.optString("verdict", "unknown"),
                whatItIs = exp?.str("what_it_is") ?: "",
                whyNeeded = exp?.str("why_needed") ?: "",
                optional = exp?.str("optional") ?: "",
                clarify = l.str("clarify"),
                reason = l.str("reason"),
                clarifyOptions = l.optJSONArray("clarify_options")?.let { a ->
                    (0 until a.length()).map { j -> a.getJSONObject(j).let { ClarifyOption(it.getString("label"), it.getString("category")) } }
                } ?: emptyList(),
                basisKind = l.optJSONObject("basis")?.str("kind"),
                sources = l.optJSONObject("basis")?.optJSONArray("sources")?.let { a ->
                    (0 until a.length()).map { j -> a.getJSONObject(j) }
                        .filter { it.optString("url").startsWith("https://") }
                        .map { PriceSource(it.optString("source"), it.getString("url")) }
                } ?: emptyList(),
            )
        },
        flags = (0 until flags.length()).map { i ->
            val f = flags.getJSONObject(i)
            Flag(f.getString("type"), f.getString("message"))
        },
        questions = o.optJSONArray("questions")?.strings() ?: emptyList(),
        negotiationMessage = o.str("negotiation_message"),
        disclaimer = o.optString("disclaimer"),
        pricesHere = o.optBoolean("prices_here", true),
        basisKinds = o.optJSONArray("basis_kinds")?.strings() ?: emptyList(),
        shareableLines = o.optInt("shareable_lines", 0),
    )
}
