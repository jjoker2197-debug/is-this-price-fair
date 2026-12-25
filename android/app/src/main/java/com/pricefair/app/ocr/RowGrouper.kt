package com.pricefair.app.ocr

import kotlin.math.abs

/** One piece of text the OCR found, with its position on the photo (pixels). */
data class TextBox(val text: String, val left: Int, val top: Int, val right: Int, val bottom: Int) {
    val centerX: Float get() = (left + right) / 2f
    val centerY: Float get() = (top + bottom) / 2f
    val height: Int get() = (bottom - top).coerceAtLeast(1)
}

/**
 * OCR returns text in blocks, often splitting a bill row into "Brake shoe" on the left and
 * "650.00" on the right. The server's parser needs whole rows, so we join pieces that sit on the
 * same line, left to right. Photos are rarely straight, so the tilt of the paper is worked out first:
 * at 2 degrees, the price at the right edge already sits a whole row higher than its item.
 */
object RowGrouper {
    /** Pieces whose vertical centres are within this share of a typical line height go in one row. */
    private const val SAME_ROW_TOLERANCE = 0.6f

    /** Tilts tried, as rise over run: up to about 7 degrees each way, the smallest first. */
    private val TILTS = (0..60).flatMap { if (it == 0) listOf(0f) else listOf(it * 0.002f, it * -0.002f) }

    fun group(boxes: List<TextBox>): List<String> {
        val usable = boxes.filter { it.text.isNotBlank() }
        if (usable.isEmpty()) return emptyList()
        val heights = usable.map { it.height }.sorted()
        val tolerance = heights[heights.size / 2] * SAME_ROW_TOLERANCE
        // At the right tilt the pieces fall into the fewest rows, and lie closest to the middle of their row.
        val rows = TILTS.map { rowsAt(it, usable, tolerance) }.minBy { it.second }.first
        return rows
            .map { row ->
                // Arabic, Urdu, Persian and Hebrew rows are read right to left.
                val ordered = if (isRightToLeft(row)) row.sortedByDescending { it.right } else row.sortedBy { it.left }
                ordered.joinToString(" ") { it.text.trim() }
            }
            .filter { it.isNotBlank() }
    }

    /** The rows when the paper is tilted this much, and how untidy they are (lower is better). */
    private fun rowsAt(tilt: Float, boxes: List<TextBox>, tolerance: Float): Pair<List<List<TextBox>>, Float> {
        fun level(box: TextBox) = box.centerY - box.centerX * tilt
        val rows = mutableListOf<MutableList<TextBox>>()
        var centre = 0f
        for (box in boxes.sortedBy(::level)) {
            if (rows.isNotEmpty() && abs(centre - level(box)) <= tolerance) rows.last().add(box) else rows.add(mutableListOf(box))
            centre = rows.last().map(::level).average().toFloat()
        }
        val untidy = rows.sumOf { row ->
            val middle = row.map(::level).average()
            row.sumOf { abs(level(it) - middle) }
        } / tolerance / boxes.size
        return rows to rows.size + untidy.toFloat()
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
