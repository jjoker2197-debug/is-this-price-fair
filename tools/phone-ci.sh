#!/bin/sh
# Run by .github/workflows/android-test.yml when the virtual phone is up: tests, then screenshots.
A=android/app/build/outputs/apk
adb install -r $A/debug/app-debug.apk
adb install -r $A/androidTest/debug/app-debug-androidTest.apk
adb shell am instrument -w com.pricefair.app.test/androidx.test.runner.AndroidJUnitRunner 2>&1 | tee out/test.log
adb shell pm clear com.pricefair.app
adb logcat -c
adb shell am start -n com.pricefair.app/.MainActivity
sleep 12; adb exec-out screencap -p > out/1-welcome.png
W=$(adb shell wm size | sed 's/.*: //'); echo "$W" > out/size.txt
adb shell input tap 540 2250; sleep 6; adb exec-out screencap -p > out/2-home.png   # Skip
adb shell input swipe 540 1900 540 500 300; sleep 4; adb exec-out screencap -p > out/3-kinds.png
adb logcat -d | grep -iE "chromium|pricefair|AndroidRuntime" | tail -n 80 > out/logcat.txt
grep -q "^OK (" out/test.log
