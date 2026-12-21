@echo off
rem Double-click to run the app on your Android phone over Wi-Fi. No admin rights needed.
rem "-ExecutionPolicy Bypass" applies to this one run only; it changes no Windows setting.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0phone-test.ps1" %*
