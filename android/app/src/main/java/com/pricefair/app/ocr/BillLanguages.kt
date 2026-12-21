package com.pricefair.app.ocr

/** Which on-phone reader handles a script. All are free and run offline once installed. */
sealed interface OcrEngine {
    data object MlKitLatin : OcrEngine
    data object MlKitDevanagari : OcrEngine
    data object MlKitChinese : OcrEngine
    data object MlKitJapanese : OcrEngine
    data object MlKitKorean : OcrEngine

    /** Tesseract with a downloaded language pack (a few MB, fetched once on first use). */
    data class Tesseract(val pack: String) : OcrEngine
}

data class BillLanguage(val code: String, val nativeName: String, val engine: OcrEngine)

/**
 * Languages a bill can be read in. Google ML Kit covers Latin, Devanagari, Chinese, Japanese and
 * Korean scripts on the phone; Tesseract covers the rest (Bengali, Tamil, Arabic, Thai, Cyrillic and
 * more). To add a language, add a line here with its Tesseract pack name from
 * https://github.com/tesseract-ocr/tessdata_fast
 */
object BillLanguages {
    private val latin = OcrEngine.MlKitLatin
    private fun tess(pack: String) = OcrEngine.Tesseract(pack)

    val all: List<BillLanguage> = listOf(
        // Latin script (ML Kit, built into the app)
        BillLanguage("en", "English", latin),
        BillLanguage("es", "Español", latin),
        BillLanguage("pt", "Português", latin),
        BillLanguage("fr", "Français", latin),
        BillLanguage("de", "Deutsch", latin),
        BillLanguage("it", "Italiano", latin),
        BillLanguage("nl", "Nederlands", latin),
        BillLanguage("pl", "Polski", latin),
        BillLanguage("ro", "Română", latin),
        BillLanguage("tr", "Türkçe", latin),
        BillLanguage("id", "Bahasa Indonesia", latin),
        BillLanguage("ms", "Bahasa Melayu", latin),
        BillLanguage("fil", "Filipino", latin),
        BillLanguage("vi", "Tiếng Việt", latin),
        BillLanguage("sw", "Kiswahili", latin),
        BillLanguage("ha", "Hausa", latin),
        BillLanguage("yo", "Yorùbá", latin),
        BillLanguage("ig", "Igbo", latin),
        BillLanguage("zu", "isiZulu", latin),
        BillLanguage("so", "Soomaali", latin),
        BillLanguage("uz", "Oʻzbek", latin),
        // Devanagari (ML Kit, built into the app)
        BillLanguage("hi", "हिन्दी", OcrEngine.MlKitDevanagari),
        BillLanguage("mr", "मराठी", OcrEngine.MlKitDevanagari),
        BillLanguage("ne", "नेपाली", OcrEngine.MlKitDevanagari),
        // East Asia (ML Kit through Google Play services, downloaded on first use)
        BillLanguage("zh", "中文", OcrEngine.MlKitChinese),
        BillLanguage("ja", "日本語", OcrEngine.MlKitJapanese),
        BillLanguage("ko", "한국어", OcrEngine.MlKitKorean),
        // Other scripts (Tesseract language packs)
        BillLanguage("bn", "বাংলা", tess("ben")),
        BillLanguage("as", "অসমীয়া", tess("asm")),
        BillLanguage("ta", "தமிழ்", tess("tam")),
        BillLanguage("te", "తెలుగు", tess("tel")),
        BillLanguage("kn", "ಕನ್ನಡ", tess("kan")),
        BillLanguage("ml", "മലയാളം", tess("mal")),
        BillLanguage("gu", "ગુજરાતી", tess("guj")),
        BillLanguage("pa", "ਪੰਜਾਬੀ", tess("pan")),
        BillLanguage("or", "ଓଡ଼ିଆ", tess("ori")),
        BillLanguage("si", "සිංහල", tess("sin")),
        BillLanguage("ur", "اردو", tess("urd")),
        BillLanguage("ar", "العربية", tess("ara")),
        BillLanguage("fa", "فارسی", tess("fas")),
        BillLanguage("ps", "پښتو", tess("pus")),
        BillLanguage("he", "עברית", tess("heb")),
        BillLanguage("am", "አማርኛ", tess("amh")),
        BillLanguage("th", "ไทย", tess("tha")),
        BillLanguage("lo", "ລາວ", tess("lao")),
        BillLanguage("km", "ខ្មែរ", tess("khm")),
        BillLanguage("my", "မြန်မာ", tess("mya")),
        BillLanguage("ru", "Русский", tess("rus")),
        BillLanguage("uk", "Українська", tess("ukr")),
        BillLanguage("bg", "Български", tess("bul")),
        BillLanguage("sr", "Српски", tess("srp")),
        BillLanguage("kk", "Қазақ", tess("kaz")),
        BillLanguage("el", "Ελληνικά", tess("ell")),
        BillLanguage("ka", "ქართული", tess("kat")),
        BillLanguage("hy", "Հայերեն", tess("hye")),
    )

    fun byCode(code: String?): BillLanguage? {
        val base = code?.lowercase()?.substringBefore('-')?.let { if (it == "in") "id" else if (it == "tl") "fil" else it }
        return all.firstOrNull { it.code == base }
    }
}

/** Languages the app's own screens are translated into (see backend/data/i18n). */
object AppLanguages {
    val all: List<Pair<String, String>> = listOf(
        "en" to "English", "hi" to "हिन्दी", "bn" to "বাংলা", "mr" to "मराठी", "ta" to "தமிழ்",
        "te" to "తెలుగు", "gu" to "ગુજરાતી", "kn" to "ಕನ್ನಡ", "ml" to "മലയാളം", "pa" to "ਪੰਜਾਬੀ",
        "ur" to "اردو", "ar" to "العربية", "sw" to "Kiswahili", "id" to "Bahasa Indonesia",
        "es" to "Español", "pt" to "Português", "fr" to "Français",
    )
}
