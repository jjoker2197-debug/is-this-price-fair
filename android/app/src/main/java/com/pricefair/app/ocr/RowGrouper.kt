package com.pricefair.app.ocr

import kotlin.math.abs

/** One piece of text the OCR found, with its position on the photo (pixels). */
data class TextBox(val text: String, val left: Int, val top: Int, val right: Int, val bottom: Int) {
    val centerY: Float get() = (top + bottom) / 2f
    val height: Int get() = (bottom - top).coerceAtLeast(1)
}

/**
 * OCR returns text in blocks, often splitting a bill row into "Brake shoe" on the left and
 * "650.00" on the right. The server's parser needs whole rows, so we join pieces that sit on the
 * same horizontal line, left to right.
 */
object RowGrouper {
    /** Pieces whose vertical centres are within this share of a typical line height go in one row. */
    private const val SAME_ROW_TOLERANCE = 0.6f

    fun group(boxes: List<TextBox>): List<String> {
        val usable = boxes.filter { it.text.isNotBlank() }
        if (usable.isEmpty()) return emptyList()
        val heights = usable.map { it.height }.sorted()
        val tolerance = heights[heights.size / 2] * SAME_ROW_TOLERANCE

        val rows = mutableListOf<MutableList<TextBox>>()
        val rowCentres = mutableListOf<Float>()
        for (box in usable.sortedBy { it.centerY }) {
            val last = rows.lastIndex
            if (last >= 0 && abs(rowCentres[last] - box.centerY) <= tolerance) {
                rows[last].add(box)
                rowCentres[last] = rows[last].map { it.centerY }.average().toFloat()
            } else {
                rows.add(mutableListOf(box))
                rowCentres.add(box.centerY)
            }
        }
        return rows
            .map { row ->
                // Arabic, Urdu, Persian and Hebrew rows are read right to left.
                val ordered = if (isRightToLeft(row)) row.sortedByDescending { it.right } else row.sortedBy { it.left }
                ordered.joinToString(" ") { it.text.trim() }
            }
            .filter { it.isNotBlank() }
    }

    fun isRightToLeft(row: List<TextBox>): Boolean {
        var rtl = 0
        var ltr = 0
        for (ch in row.joinToString("") { it.text }) {
            when (Character.getDirectionality(ch)) {
                Character.DIRECTIONALITY_RIGHT_TO_LEFT, Character.DIRECTIONALITY_RIGHT_TO_LEFT_ARABIC -> rtl++
                Character.DIRECTIONALITY_LEFT_TO_RIGHT -> ltr++
            }
        }
        return rtl > ltr
    }
}
