package com.pricefair.app

import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.os.LocaleListCompat
import com.pricefair.app.ui.PriceFairApp
import com.pricefair.app.ui.PriceFairTheme

class MainActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // English is the starting language. People switch to their own language from the welcome
        // screen or the globe button; Android remembers the choice.
        if (AppCompatDelegate.getApplicationLocales().isEmpty) {
            AppCompatDelegate.setApplicationLocales(LocaleListCompat.forLanguageTags("en"))
        }
        enableEdgeToEdge()
        setContent {
            PriceFairTheme {
                PriceFairApp()
            }
        }
    }
}
