plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Real phones are ARM; the computer that tests the app needs -Ppricefair.abis=x86_64.
val abis = ((project.findProperty("pricefair.abis") as String?) ?: "arm64-v8a,armeabi-v7a").split(",")
// The key that signs releases. Without it a throwaway debug key is used, and an update cannot replace an older install.
val signingFile: String? = System.getenv("PRICEFAIR_KEYSTORE")?.takeIf { it.isNotBlank() }

android {
    namespace = "com.pricefair.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.pricefair.app"
        minSdk = 26          // Android 8.0: covers older, low-cost phones
        targetSdk = 35
        versionCode = 10
        versionName = "1.0.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += abis }
    }

    signingConfigs {
        if (signingFile != null) create("release") {
            storeFile = file(signingFile)
            storePassword = System.getenv("PRICEFAIR_KEYSTORE_PASSWORD")
            keyAlias = System.getenv("PRICEFAIR_KEY_ALIAS") ?: "pricefair"
            keyPassword = System.getenv("PRICEFAIR_KEYSTORE_PASSWORD")
        }
    }

    buildTypes {
        release {
            signingConfig = signingConfigs.getByName(if (signingFile != null) "release" else "debug")
        }
    }

    // Lists the app's translations for Android 13+ per-app language settings.
    androidResources {
        generateLocaleConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }

    // The screens are the website's own files, so both always look and work the same.
    sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("webAssets"))
}

val copyWeb by tasks.registering(Sync::class) {
    from(rootProject.file("../web")) { exclude("sw.js", "manifest.webmanifest", "icon-*.png") }
    into(layout.buildDirectory.dir("webAssets/web"))
}
tasks.named("preBuild") { dependsOn(copyWeb) }

dependencies {
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("androidx.exifinterface:exifinterface:1.3.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.9.0")

    // On-device text reading: free, offline, the photo never leaves the phone.
    // Latin and Devanagari are built in; Chinese, Japanese and Korean are fetched by Google Play services on first use.
    implementation("com.google.mlkit:text-recognition:16.0.1")
    implementation("com.google.mlkit:text-recognition-devanagari:16.0.1")
    implementation("com.google.android.gms:play-services-mlkit-text-recognition-chinese:16.0.1")
    implementation("com.google.android.gms:play-services-mlkit-text-recognition-japanese:16.0.1")
    implementation("com.google.android.gms:play-services-mlkit-text-recognition-korean:16.0.1")
    implementation("com.google.android.gms:play-services-base:18.5.0")
    // Every other script (Bengali, Tamil, Telugu, Arabic, Urdu, Thai, Russian...): Tesseract, Apache 2.0.
    // If Gradle can't find this version, use the latest from https://github.com/adaptech-cz/Tesseract4Android
    implementation("cz.adaptech.tesseract4android:tesseract4android:4.9.0")

    testImplementation("junit:junit:4.13.2")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test:core-ktx:1.6.1")
    androidTestImplementation("androidx.test.ext:junit-ktx:1.2.1")
}
