# Builds the app and runs it on your own Android phone over Wi-Fi. It uses the live price server.
# Needs no admin rights and no USB drivers: the phone connects with Android's "Wireless debugging" (Android 11 or newer).
#
# Start it by double-clicking tools\phone-test.bat, or:
#   powershell -ExecutionPolicy Bypass -File tools\phone-test.ps1
# Add -SkipBuild to reuse the last app build.

param([switch]$SkipBuild)
$ErrorActionPreference = 'Stop'

$Root   = Split-Path $PSScriptRoot -Parent
$Tools  = Join-Path $env:USERPROFILE 'dev-tools'
$Sdk    = Join-Path $Tools 'android-sdk'
$Adb    = Join-Path $Sdk 'platform-tools\adb.exe'
$Gradle = Join-Path $Tools 'gradle-8.9\bin\gradle.bat'
$Apk    = Join-Path $Root 'android\app\build\outputs\apk\debug\app-debug.apk'

function Step($text) { Write-Host "`n== $text" -ForegroundColor Green }
function Fail($text) { Write-Host "`n$text" -ForegroundColor Red; Read-Host 'Press Enter to close'; exit 1 }

if (-not (Test-Path $Adb)) { Fail "adb not found at $Adb. Install the Android SDK platform-tools first (see README)." }

# 1. App ----------------------------------------------------------------------------------------
if (-not $SkipBuild -or -not (Test-Path $Apk)) {
    Step 'Building the app (about a minute)'
    $env:JAVA_HOME = (Get-ChildItem $Tools -Directory -Filter 'jdk-17*' | Select-Object -First 1).FullName
    $env:ANDROID_HOME = $Sdk
    Push-Location (Join-Path $Root 'android')
    & $Gradle assembleDebug --console=plain -q
    $built = $LASTEXITCODE -eq 0
    Pop-Location
    if (-not $built) { Fail 'The app did not build. Scroll up for the error.' }
}

# 2. Phone --------------------------------------------------------------------------------------
Step 'Phone'
& $Adb start-server | Out-Null
$connected = (& $Adb devices) -match "`tdevice$"
if (-not $connected) {
    Write-Host @'
On your Android phone (Android 11 or newer, on the SAME Wi-Fi as this computer):
  1. Settings > About phone > tap "Build number" 7 times (turns on Developer options).
  2. Settings > System > Developer options > turn on "Wireless debugging" > tap it.
  3. Tap "Pair device with pairing code". Keep that screen open.
'@
    $pair = Read-Host 'Type the IP address & port shown under the pairing code (example 192.168.1.23:37099)'
    & $Adb pair $pair.Trim()        # adb asks for the 6-digit code itself
    if ($LASTEXITCODE -ne 0) { Fail 'Pairing failed. Check both devices are on the same Wi-Fi and try again.' }
    Write-Host 'Paired. Now look at the main "Wireless debugging" screen on the phone.'
    $conn = Read-Host 'Type the IP address & port shown there (example 192.168.1.23:41235)'
    & $Adb connect $conn.Trim()
    $connected = (& $Adb devices) -match "`tdevice$"
    if (-not $connected) { Fail 'Could not connect. Some office or public Wi-Fi blocks devices from seeing each other; try a home network or phone hotspot.' }
}
Write-Host "Connected: $(($connected | Select-Object -First 1) -replace "`tdevice", '')"

Step 'Installing and opening the app'
& $Adb install -r $Apk
if ($LASTEXITCODE -ne 0) { Fail 'Install failed. If the phone asks to allow the install, tap Allow and run this again.' }
& $Adb shell am start -n com.pricefair.app/.MainActivity | Out-Null

Write-Host "`nDone. The app is open on your phone. Photograph a bill or type a few lines." -ForegroundColor Green
Read-Host 'Press Enter to close'
