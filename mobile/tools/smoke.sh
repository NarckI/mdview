#!/bin/sh
# CI smoke test on an emulator: install the APK, share Markdown text to it, check the page ran without
# JavaScript errors, and save screenshots + log (uploaded as the "android-smoke" artifact).
set -eu
APK="$1"; OUT="${2:-smoke}"
PKG=io.github.narcki.mdview
mkdir -p "$OUT"
adb install -r "$APK"
adb logcat -c
adb shell am start -W -n $PKG/.MainActivity
sleep 6
adb exec-out screencap -p > "$OUT/1-start.png"
adb shell am start -W -a android.intent.action.SEND -t text/plain \
  --es android.intent.extra.SUBJECT "smoke" \
  --es android.intent.extra.TEXT "'# mdview smoke test'" -n $PKG/.MainActivity
sleep 4
adb exec-out screencap -p > "$OUT/2-shared.png"
adb shell input keyevent KEYCODE_BACK
sleep 2
adb exec-out screencap -p > "$OUT/3-back.png"
adb logcat -d > "$OUT/logcat.txt" || { sleep 5; adb logcat -d > "$OUT/logcat.txt"; }   # the connection to the emulator can drop
grep -E "Capacitor|chromium|MdFile|AndroidRuntime" "$OUT/logcat.txt" | tail -80 || true
if ! adb shell pidof $PKG >/dev/null; then echo "::error::the app is not running"; exit 1; fi
# Capacitor's own "Error injecting safe area CSS" runs before the page exists; it is caught and retried.
# Only the app's own tags: system processes log unrelated lines such as "JavaBinder: *** Uncaught remote exception".
if grep -E "AndroidRuntime|Capacitor|chromium" "$OUT/logcat.txt" | grep -E "FATAL EXCEPTION|Uncaught|TypeError|ReferenceError" \
    | grep -v "safe area CSS"; then
  echo "::error::errors in the log"; exit 1
fi
echo "smoke test OK"
