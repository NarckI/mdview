#!/usr/bin/env python3
"""CI check on an emulator: an old mdview (made only for this) updates itself to the latest GitHub release.
Usage: update-test.py old.apk outdir [new.apk]. Taps through the app and Android's installer and keeps an unsaved draft.
With new.apk, that one is installed when Android asks, to check that this build opens the document again."""
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

APK, OUT = sys.argv[1:3]
NEW = sys.argv[3] if len(sys.argv) > 3 else None
PKG = "io.github.narcki.mdview"
os.makedirs(OUT, exist_ok=True)


def adb(*args, check=False):
    r = subprocess.run(["adb", *args], capture_output=True, timeout=60)
    if check and r.returncode:
        sys.exit(f"::error::adb {args}: {r.stderr.decode()}")
    return r.stdout


def version():
    m = re.search(r"versionName=(\S+)", adb("shell", "dumpsys", "package", PKG).decode())
    return m and m[1]


def screen():
    """[(package, text, checked, centre)] of what is on the screen."""
    adb("shell", "rm", "-f", "/sdcard/ui.xml")
    adb("shell", "uiautomator", "dump", "/sdcard/ui.xml")
    try:
        root = ET.fromstring(adb("shell", "cat", "/sdcard/ui.xml"))
    except ET.ParseError:
        return []
    out = []
    for n in root.iter("node"):
        a, b, c, d = map(int, re.findall(r"-?\d+", n.get("bounds", "[0,0][0,0]")))
        if a == c or b == d:
            continue   # hidden, such as the closed menu
        out.append((n.get("package"), (n.get("text") or n.get("content-desc") or "").strip(), n.get("checked"), ((a + c) // 2, (b + d) // 2),
                    n.get("checkable") == "true"))
    return out


shots = 0
def shot(name):
    global shots
    shots += 1
    with open(f"{OUT}/{shots:02d}-{name}.png", "wb") as f:
        f.write(adb("exec-out", "screencap", "-p"))


def tap(at, name):
    print("tap", name, at, flush=True)
    shot(name)
    adb("shell", "input", "tap", *map(str, at))


def fail(why):
    shot("failed")
    with open(f"{OUT}/logcat.txt", "wb") as f:
        f.write(adb("logcat", "-d"))
    for n in screen():
        print(n)
    sys.exit("::error::" + why)


def ask_by_hand():
    """☰ → Check for updates now. Prints what the app answers and what GitHub tells this machine."""
    head = subprocess.run(["curl", "-sI", "-m", "10", "https://api.github.com/repos/NarckI/mdview/releases/latest"], capture_output=True).stdout.decode(errors="replace")
    print("this machine asks GitHub:", re.findall(r"(?im)^(HTTP\S* \d+|x-ratelimit-remaining: \d+)", head), flush=True)
    menu = next((n for n in screen() if n[0] == PKG and n[1] == "Menu"), None)
    if not menu:
        return
    tap(menu[3], "menu")
    for _ in range(4):
        time.sleep(1)
        check = next((n for n in screen() if n[0] == PKG and n[1].startswith("Check for updates now") and n[3][1] < 600), None)
        if check:
            tap(check[3], "check-now")
            time.sleep(1)
            shot("answer")
            answer = [n[1] for n in screen() if n[0] == PKG and re.search("GitHub|updates:|latest version|available", n[1])]
            print("the app says:", answer, flush=True)
            return " ".join(answer)
        adb("shell", "input", "swipe", "120", "500", "120", "200", "300")


for left in ("com.android.settings", "com.google.android.packageinstaller"):   # pages left open by an earlier run
    adb("shell", "am", "force-stop", left)
adb("uninstall", PKG)
adb("install", APK, check=True)
old = version()
adb("shell", "am", "start", "-W", "-a", "android.intent.action.SEND", "-t", "text/plain", "--es", "android.intent.extra.TEXT",
    "'# kept through the update'", "-n", PKG + "/.MainActivity", check=True)
end, allowed, started, asked = time.time() + 300, 0, False, time.time()
answer = ""
while version() == old:
    if time.time() > end:
        fail("not updated in time" + (": GitHub's hourly limit for this machine is used up, run this job again" if "answered 403" in (answer or "") else ""))
    nodes = screen()
    app = [n for n in nodes if n[0] == PKG]
    other = [n for n in nodes if n[0] != PKG]
    button = next((n for n in app if n[1] == "Update"), None)
    pill = next((n for n in app if n[1].startswith("Update available") or re.fullmatch(r"⬆ ?\d+\.\d+\.\d+", n[1])), None)
    switch = next((n for n in other if n[4]), None)
    settings = next((n for n in other if n[1] == "Settings"), None)
    confirm = next((n for n in other if n[1] in ("Update", "Install", "UPDATE", "INSTALL")), None)
    if confirm and NEW:
        shot("installer-asks")
        adb("install", "-r", NEW, check=True)
    elif confirm:
        tap(confirm[3], "installer-update")
    elif switch and switch[2] == "false":   # "Allow from this source"
        tap(switch[3], "allow-source")
        allowed = time.time()
    elif switch and time.time() - allowed > 10:   # Android 15 goes on to its question by itself, others wait for Back
        shot("back")
        adb("shell", "input", "keyevent", "KEYCODE_BACK")
    elif settings:
        tap(settings[3], "open-settings")
    elif button:
        tap(button[3], "app-update")
        started = True
    elif pill and (not started or allowed):
        tap(pill[3], "pill")
    elif not started and time.time() - asked > 20:   # not offered: ask by hand, then the app says what is wrong
        answer = ask_by_hand()
        asked = time.time()
    elif allowed and not adb("shell", "pidof", PKG).strip():   # some Android versions stop the app here
        adb("shell", "am", "start", "-n", PKG + "/.MainActivity")
    time.sleep(2)
print("updated", old, "->", version(), "| asked to allow the source:", bool(allowed), flush=True)
time.sleep(3)
shot("updated")
opened = next((n for n in screen() if n[0] != PKG and n[1].lower() == "open"), None)
print("installer offers Open:", bool(opened))
if opened:
    tap(opened[3], "open")
else:
    adb("shell", "am", "start", "-n", PKG + "/.MainActivity")
for i in range(15):
    time.sleep(2)
    nodes = [n for n in screen() if n[0] == PKG]
    new_file = next((n for n in nodes if n[1] == "New file"), None)
    restore = next((n for n in nodes if n[1] == "Restore"), None)
    if restore and not NEW:
        tap(restore[3], "restore")
    elif new_file and not NEW and i > 1:   # releases up to 1.37.0 offer the text here instead of opening it
        tap(new_file[3], "new-file")
    elif any("kept through the update" in n[1] for n in nodes):
        shot("draft")
        print("update test OK")
        break
else:
    fail("the unsaved text is gone after the update")
