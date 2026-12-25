#!/usr/bin/env python3
"""CI check on an emulator: the document is still there after Android made the app's screen anew.
Usage: reopen-test.py outdir (the app is installed already). Another font size makes the screen anew at once; "am kill" in the
background is what Android does to free memory. Also: a newly shared text wins, a fresh start shows the start page, and a copy is
saved when the app was ended behind the file picker."""
import os
import re
import struct
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

OUT = sys.argv[1]
PKG = "io.github.narcki.mdview"
START_PAGE = "New file"   # a button only the start page has
FILE = "mdview-reopen.md"
os.makedirs(OUT, exist_ok=True)


def adb(*args):
    """Output of adb, "" if it didn't answer in time. Arguments for the phone's shell must be quoted for it."""
    try:
        r = subprocess.run(["adb", *args], capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        print("no answer from adb", args, flush=True)
        return b""
    if r.returncode and args[0] != "logcat":
        print("adb", args, "->", r.returncode, r.stderr.decode(errors="replace").strip()[:300], flush=True)
    return r.stdout


def shell(command):
    return adb("shell", command).decode(errors="replace").strip()


def screen():
    """What is on the screen (see dump), without the message that another app hangs, such as the launcher of a slow emulator."""
    nodes = dump()
    hangs = next((t for p, t, _ in nodes if p == "android" and "responding" in t), "")
    wait = next((c for p, t, c in nodes if p == "android" and t == "Wait"), None)
    if not hangs or not wait or "mdview" in hangs:
        return nodes
    print("closing a message of Android:", hangs, flush=True)
    shell("input tap %d %d" % wait)
    time.sleep(1)
    return dump()


def dump():
    """[(package, text, centre)] of what is on the screen. Often empty just after the page was loaded: ask again."""
    shell("rm -f /sdcard/ui.xml; uiautomator dump /sdcard/ui.xml >/dev/null 2>&1")
    try:
        root = ET.fromstring(adb("exec-out", "cat", "/sdcard/ui.xml"))
    except ET.ParseError:
        return []
    out = []
    for n in root.iter("node"):
        a, b, c, d = map(int, re.findall(r"-?\d+", n.get("bounds", "[0,0][0,0]")))
        said = (n.get("text") or n.get("content-desc") or "").strip()
        if said and a != c and b != d:   # no size: hidden, such as the closed menu
            out.append((n.get("package"), said, ((a + c) // 2, (b + d) // 2)))
    return out


def created():
    """How often Android made the app's screen since the event log was cleared."""
    log = adb("logcat", "-b", "events", "-d").decode(errors="replace")
    return len(re.findall(r"on_create_called.*" + re.escape(PKG), log))


shots = 0
def shot(name):
    global shots
    shots += 1
    with open(f"{OUT}/{shots:02d}-{name}.png", "wb") as f:
        f.write(adb("exec-out", "screencap", "-p"))


def picture():
    """(width, rows) of the app's part of the screen: no status bar, no shadow of the closed menu, no gesture bar."""
    raw = adb("exec-out", "screencap")
    if len(raw) < 16:
        return 0, []
    width, height = struct.unpack("<II", raw[:8])
    pixels, left = raw[len(raw) - width * height * 4:], width // 10
    return width - left, [pixels[(y * width + left) * 4:(y + 1) * width * 4] for y in range(height * 5 // 100, height * 90 // 100)]


def same_picture(one, other):
    """Whether two pictures show the same, but for a few pixels."""
    if not one[1] or one[0] != other[0] or len(one[1]) != len(other[1]):
        return False
    differ = sum(abs(p - q) > 40 for a, b in zip(one[1], other[1]) if a != b for p, q in zip(a[1::4], b[1::4]))
    return differ <= one[0] * len(one[1]) // 2000


def fail(why):
    print("---- on the screen:")
    for n in screen():
        print("  ", n)
    shot("failed")
    log = (adb("logcat", "-d") or adb("logcat", "-d")).decode(errors="replace")   # the connection can drop
    with open(f"{OUT}/logcat.txt", "w") as f:
        f.write(log)
    events = adb("logcat", "-b", "events", "-d").decode(errors="replace")
    print("---- life of the screen:")
    print("\n".join([l for l in events.splitlines() if PKG in l and re.search(r"\b[aw]m_", l)][-40:]))
    print("---- log of the app:")
    print("\n".join([l for l in log.splitlines() if re.search(r"chromium|Capacitor|AndroidRuntime|" + re.escape(PKG), l)][-40:]))
    print("---- font_scale:", shell("settings get system font_scale"), "| process:", shell(f"pidof {PKG}") or "none", flush=True)
    sys.exit("::error::" + why)


scale = "1.0"
shown = {}   # {(words, font size): the picture of them, once uiautomator had read the words there}


def wait_for(words, step, without=None, limit=45):
    """Until the app shows these words, twice in a row: a page about to be replaced doesn't count.
    uiautomator often keeps an old state of a WebView whose screen was made anew: the document is there, but not its text (3 of 4
    runs, 2026-12-25). Then the screen has to look exactly as it did when the same words were read at the same font size: see learn."""
    end, hits, seen = time.time() + limit, 0, []
    while time.time() < end:
        found = screen()
        nodes = [t for p, t, _ in found if p == PKG]
        seen = nodes or seen
        bad = [t for p, t, _ in found if p == "android" and "mdview" in t]   # it hangs or crashed
        bad += [t for t in nodes if "stopped unexpectedly" in t or (without and without in t)]
        if bad:
            fail(f"{step}: the app shows {bad[0]!r}")
        read = any(words in t for t in nodes)
        alike = not read and nodes and (words, scale) in shown and same_picture(picture(), shown[words, scale])
        hits = hits + 1 if read or alike else 0
        if hits == 2:
            if read:
                shown.setdefault((words, scale), picture())
            shot(re.sub(r"\W+", "-", step))
            print("ok:", step, "" if read else "(by its picture, uiautomator has no text)", flush=True)
            return
        time.sleep(1)
    what = "the start page, the document is gone" if any(START_PAGE in t for t in seen) else f"last seen {seen[:12]}"
    fail(f"{step}: {words!r} not shown after {limit} s, but {what}")


def messages():
    """How often Android said that another app hangs."""
    log = adb("logcat", "-d").decode(errors="replace")
    return len([l for l in log.splitlines() if "Application Not Responding" in l and "Setting back callback OnBack" in l and PKG not in l])


def button(words):
    return next((c for p, t, c in screen() if p == PKG and t == words), None)


def tap(words):
    """Such a message can come up just before the tap and take it (2026-12-25). Only then the button is tapped again."""
    before = messages()
    for _ in range(15):
        at = button(words)
        if at:
            shell("input tap %d %d" % at)
            time.sleep(2)
            if messages() == before or not button(words):
                return
            print("a message of Android took the tap on", words, flush=True)
            before = messages()
        time.sleep(1)
    fail(f"no button {words!r}, or it did nothing")


def share(text):
    print(shell(f"am start -W -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT '# {text}' -n {PKG}/.MainActivity"))


def from_launcher():
    print(shell(f"am start -W -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -n {PKG}/.MainActivity"))


def font(size):
    """Changes the font size and waits until Android has made the screen anew for it."""
    global scale
    scale = size
    before = created()
    shell(f"settings put system font_scale {scale}")
    for _ in range(20):
        if created() > before:
            return
        time.sleep(1)
    fail(f"font size {scale}: Android did not make the screen anew, so this checks nothing (is fontScale in configChanges now?)")


def font_before_start(size):
    global scale
    scale = size
    shell(f"am force-stop {PKG}; settings put system font_scale {size}")
    time.sleep(2)


def learn(words, size, show):
    """The picture of these words at this font size, in an app that was just started: there uiautomator can read them."""
    font_before_start(size)
    show()
    wait_for(words, f"to compare with: {words}, font size {size}")
    if (words, size) not in shown:
        fail(f"{words!r} could not be read in a fresh app")
    shell(f"am force-stop {PKG}")


def killed():
    """Ends the process in the background, as Android does when memory is short."""
    shell("input keyevent KEYCODE_HOME")
    for _ in range(15):
        time.sleep(2)
        shell(f"am kill {PKG}")
        if not shell(f"pidof {PKG}"):
            return
    fail("the app could not be ended in the background: 'am kill' did nothing")


def copies(words):
    """The files that hold these words."""
    return shell(f"grep -rl '{words}' /sdcard/Download /sdcard/Documents 2>/dev/null").splitlines()


def save_behind_picker(words):
    """Save a copy, and the app is ended while the file picker is open: the copy must still be written, and the text stay open."""
    shell(f"am force-stop {PKG}")   # else mdview asks first whether to save the text that is open
    share(words)
    wait_for(words, "a text to save")
    tap("Menu")
    tap("Save a copy…")
    save = None
    for _ in range(20):
        save = next((c for p, t, c in screen() if "documentsui" in p and t.lower() == "save"), None)
        if save:
            break
        time.sleep(1)
    if not save:
        shot("no-picker")
        shell("input keyevent KEYCODE_BACK")
        return print("::warning::not checked: the file picker has no Save button this script can find", flush=True)
    for _ in range(15):
        shell(f"am kill {PKG}")
        time.sleep(1)
        if not shell(f"pidof {PKG}"):
            break
    else:
        shell("input keyevent KEYCODE_BACK")
        return print("::warning::not checked: the app could not be ended behind the file picker", flush=True)
    shell("input tap %d %d" % save)
    for _ in range(30):
        time.sleep(1)
        if copies(words):
            break
    else:
        fail("the app was ended behind the file picker, and the copy was not written")
    for _ in range(15):   # the page is only loading when the copy is written
        read = any(words in t for p, t, _ in screen() if p == PKG)
        if read:
            break
        time.sleep(2)
    shot("saved-behind-the-picker")
    if not read:
        print("::warning::the copy was written, but uiautomator does not read the text in the app: look at the picture", flush=True)
    print("ok: a copy saved although the app was ended behind the file picker:", copies(words), flush=True)


def check():
    learn("kept on the screen", "1.15", lambda: share("kept on the screen"))
    learn("shared after the file", "1.15", lambda: share("shared after the file"))
    learn("kept on the screen", "1.0", lambda: share("kept on the screen"))
    learn("sent just before the end", "1.0", lambda: share("sent just before the end"))
    from_launcher()
    wait_for(START_PAGE, "a fresh start before all")
    share("kept on the screen")
    wait_for("kept on the screen", "shared text")
    font("1.15")
    wait_for("kept on the screen", "after another font size")
    font("1.0")
    wait_for("kept on the screen", "after the font size changed back")
    killed()
    from_launcher()
    wait_for("kept on the screen", "after it was ended in the background")

    shell("input keyevent KEYCODE_BACK")
    tap("Discard")
    wait_for(START_PAGE, "closed")
    killed()
    from_launcher()   # Android sends the first intent, the shared text, a second time here
    wait_for(START_PAGE, "a closed text stays closed", without="kept on the screen")

    share("an older text")
    wait_for("an older text", "another text")
    killed()
    share("the newest text")
    wait_for("the newest text", "a new text wins over the one that was open", without="an older text")

    # Ended before the page has shown it, perhaps before it has asked for it.
    killed()
    share("sent just before the end")
    killed()
    from_launcher()
    wait_for("sent just before the end", "a text that came just before the end", without="the newest text")

    save_behind_picker("saved behind the picker")

    shell(f"am force-stop {PKG}")
    from_launcher()
    wait_for(START_PAGE, "a fresh start", without="saved behind the picker")

    # A file of another app, only lent. Not every Android lets this script lend one: then it is only said.
    shell(f"am force-stop {PKG}; echo '# a lent file' > /sdcard/Download/{FILE}")
    shell(f"content call --uri content://media --method scan_file --arg /sdcard/Download/{FILE}")
    row = shell(f"""content query --uri content://media/external/file --projection _id --where "_display_name='{FILE}'\"""")
    number = re.search(r"_id=(\d+)", row)
    lend = (f"am start -W -a android.intent.action.VIEW -t text/markdown --grant-read-uri-permission "
            f"-d content://media/external/file/{number[1] if number else 0} -n {PKG}/.MainActivity")
    shell(lend)
    for _ in range(15):
        if any("a lent file" in t for _, t, _ in screen()):
            break
        time.sleep(1)
    else:
        shot("not-lent")
        return print("::warning::not checked: a file from another app, this script could not lend one:", row[:200], [t for _, t, _ in screen()][:12])
    learn("a lent file", "1.15", lambda: shell(lend))
    font_before_start("1.0")
    shell(lend)
    wait_for("a lent file", "a lent file")
    font("1.15")
    wait_for("a lent file", "a lent file after another font size")
    share("shared after the file")
    wait_for("shared after the file", "a text after the file")
    killed()
    from_launcher()   # Android sends the first intent, the file, a second time here
    wait_for("shared after the file", "the text opened last, not the first file", without="a lent file")


old = shell("settings get system font_scale")
shell(f"am force-stop {PKG}")
adb("logcat", "-c")
adb("logcat", "-b", "events", "-c")
shell("settings put system font_scale 1.0")
try:
    check()
finally:
    shell(f"settings put system font_scale {old if re.fullmatch(r'[0-9.]+', old) else '1.0'}; rm -f /sdcard/Download/{FILE} /sdcard/ui.xml; am force-stop {PKG}")
    for path in copies("saved behind the picker"):
        shell(f"rm -f '{path}'")
print("reopen test OK")
