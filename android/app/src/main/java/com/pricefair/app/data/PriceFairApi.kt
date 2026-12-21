package com.pricefair.app.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.util.Locale

class ApiException(val code: Int, message: String) : Exception(message)

/** Talks to the backend. Uses only Android's built-in HTTP and JSON, so no extra libraries. */
class PriceFairApi(@Volatile var baseUrl: String) {

    suspend fun regions(): List<Region> = withContext(Dispatchers.IO) {
        parseRegions(request("GET", "/v1/regions"))
    }

    /** Countries, states, districts, cities, towns and villages anywhere in the world. */
    suspend fun searchPlaces(query: String, language: String): List<Place> = withContext(Dispatchers.IO) {
        val q = URLEncoder.encode(query, "UTF-8")
        val lang = URLEncoder.encode(language, "UTF-8")
        parsePlaces(request("GET", "/v1/places?q=$q&lang=$lang"))
    }

    /** The town or village around a point. The point is rounded to about 1 km before it is sent. */
    suspend fun placeNear(latitude: Double, longitude: Double): Place = withContext(Dispatchers.IO) {
        parsePlace(JSONObject(request("GET", String.format(Locale.US, "/v1/places/near?lat=%.2f&lon=%.2f", latitude, longitude))))
    }

    /** The server's answer as JSON text, so it can also be kept in the phone's history. */
    suspend fun checkRaw(input: CheckInput): String = withContext(Dispatchers.IO) {
        request("POST", "/v1/check", input.toJson()).also { parseCheckResult(it) }  // fails early if malformed
    }

    /** "I paid this": with share, this bill's prices are added for its place (no photo, no name, no location). */
    suspend fun reportOutcome(checkId: String, paidAsQuoted: Boolean, deviceId: String? = null) = withContext(Dispatchers.IO) {
        val body = JSONObject().put("paid_as_quoted", paidAsQuoted)
        if (deviceId != null) body.put("share", true).put("device_id", deviceId)
        request("POST", "/v1/checks/$checkId/outcome", body)
        Unit
    }

    /**
     * Reads the server address from a small file on the app's website, so the server can move without a new app.
     * Returns null when there is no such file or it can't be read.
     */
    suspend fun lookUpServer(configUrl: String): String? = withContext(Dispatchers.IO) {
        if (configUrl.isBlank()) return@withContext null
        try {
            val conn = URL(configUrl).openConnection() as HttpURLConnection
            conn.connectTimeout = 8_000
            conn.readTimeout = 8_000
            try {
                if (conn.responseCode != 200) null
                else JSONObject(conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() })
                    .optString("api").takeIf { it.startsWith("https://") }
            } finally {
                conn.disconnect()
            }
        } catch (e: Exception) {
            null
        }
    }

    private fun request(method: String, path: String, body: JSONObject? = null): String {
        val conn = URL(baseUrl.trimEnd('/') + path).openConnection() as HttpURLConnection
        conn.requestMethod = method
        // The free server sleeps when unused and can take up to a minute to answer the first request.
        conn.connectTimeout = 30_000
        conn.readTimeout = 90_000
        conn.setRequestProperty("Accept", "application/json")
        try {
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            if (code !in 200..299) throw ApiException(code, errorDetail(text) ?: "Server error $code")
            return text
        } finally {
            conn.disconnect()
        }
    }

    private fun errorDetail(text: String): String? = try {
        JSONObject(text).opt("detail")?.toString()
    } catch (e: Exception) {
        null
    }
}
