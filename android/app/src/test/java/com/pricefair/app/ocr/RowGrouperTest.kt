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

    @Test
    fun emptyInput() {
        assertEquals(emptyList<String>(), RowGrouper.group(emptyList()))
    }
}
