package com.pricefair.app.ocr

import org.junit.Assert.assertEquals
import org.junit.Test

class RowGrouperTest {
    @Test
    fun joinsLeftAndRightPiecesOfTheSameRow() {
        val boxes = listOf(
            TextBox("650.00", 600, 102, 680, 122),      // right column, slightly lower
            TextBox("Brake shoe front", 20, 100, 300, 120),
            TextBox("Engine oil", 20, 140, 200, 160),
            TextBox("450", 620, 141, 680, 161),
        )
        assertEquals(listOf("Brake shoe front 650.00", "Engine oil 450"), RowGrouper.group(boxes))
    }

    @Test
    fun keepsSeparateRowsApart() {
        val boxes = listOf(
            TextBox("Total", 20, 300, 100, 320),
            TextBox("Labour", 20, 270, 120, 290),
        )
        assertEquals(listOf("Labour", "Total"), RowGrouper.group(boxes))
    }

    @Test
    fun arabicRowsAreReadRightToLeft() {
        val boxes = listOf(
            TextBox("450", 20, 100, 80, 120),            // amount on the left in an Arabic bill
            TextBox("زيت المحرك", 400, 100, 680, 120),   // description on the right
        )
        assertEquals(listOf("زيت المحرك 450"), RowGrouper.group(boxes))
    }

    /** A bill with items on the left and three columns of numbers on the right, turned by [tilt]. */
    private fun tilted(tilt: Double) = listOf("Masala Dosa" to "180.00", "Butter Naan" to "200.00", "Filter Coffee" to "80.00", "Total" to "460.00")
        .flatMapIndexed { row, (name, price) ->
            fun box(text: String, x: Int, width: Int): TextBox {
                val y = (200 + row * 46 + (x + width / 2) * tilt).toInt()
                return TextBox(text, x, y, x + width, y + 30)
            }
            listOf(box(name, 60, 190), box("2", 560, 15), box(price, 840, 100))
        }

    @Test
    fun tiltedPhotosKeepItemsWithTheirPrices() {
        val expected = listOf("Masala Dosa 2 180.00", "Butter Naan 2 200.00", "Filter Coffee 2 80.00", "Total 2 460.00")
        for (degrees in -5..5) {
            assertEquals("$degrees degrees", expected, RowGrouper.group(tilted(Math.tan(Math.toRadians(degrees.toDouble())))))
        }
    }

    @Test
    fun emptyInput() {
        assertEquals(emptyList<String>(), RowGrouper.group(emptyList()))
    }
}
