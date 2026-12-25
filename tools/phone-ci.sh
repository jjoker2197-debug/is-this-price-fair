#!/bin/sh
# Run by .github/workflows/android-test.yml when the virtual phone is up: tests, then screenshots.
A=android/app/build/outputs/apk
adb shell settings put global hide_error_dialogs 1   # the slow virtual phone's own warnings would cover the app
adb install -r $A/debug/app-debug.apk
adb install -r $A/androidTest/debug/app-debug-androidTest.apk
adb logcat -c
adb shell am instrument -w com.pricefair.app.test/androidx.test.runner.AndroidJUnitRunner 2>&1 | tee out/test.log
adb pull /sdcard/Android/data/com.pricefair.app/files/screens/. out/
adb logcat -d | grep -E "chromium|AndroidRuntime|WebViewAssetLoader: Unable|FileNotFound" | tail -n 60 > out/logcat.txt
grep -q "^OK (" out/test.log
