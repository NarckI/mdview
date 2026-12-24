"""Run every test suite at the same time and print one summary.

    python3 tests/run_all.py                 all suites: unit, gtk, qt, mobile
    python3 tests/run_all.py unit gtk        only these

Each suite gets its own temporary folder, its own fake xdg-open/gio (a suite fails if it tries to launch an app)
and its own log. The exit status is 0 only if every suite asked for ran and passed: a suite that can't run here
counts as a failure, so leave it out by name instead.

The GTK suite runs in parts, each in its own invisible X server, so it needs Xvfb (sudo apt install xvfb). Nothing is
opened on the desktop without being asked for: MDVIEW_TEST_WINDOWS=1 uses Xephyr, whose windows pop up meanwhile.

The Qt suite needs PySide6. Point MDVIEW_QT_PYTHON at a Python that has it:
    python3 -m venv v && v/bin/pip install -c requirements-build.txt pyside6 markdown pygments
"""
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QT_PYTHON = os.environ.get("MDVIEW_QT_PYTHON") or sys.executable
TIMEOUT = 300
GTK_PARTS = "1234"   # the parts in SECTIONS of gui_test.py (Qt has two); run at the same time because the whole takes minutes
SUITES = {
    "unit": [sys.executable, "-u", "-m", "unittest", "discover", "tests"],
    **{"gtk" + part: [sys.executable, "-u", "tests/gui_test.py"] for part in GTK_PARTS},
    **{"qt" + part: [QT_PYTHON, "-u", "tests/qt_gui_test.py"] for part in "12"},
    "mobile": ["node", "--test", "test/*.test.js"],
}
GTK, QT = ["gtk" + part for part in GTK_PARTS], ["qt1", "qt2"]
EXTRA_ENV = {**{"gtk" + part: {"MDVIEW_GTK_PART": part} for part in GTK_PARTS},
             **{"qt" + part: {"MDVIEW_QT_PART": part, "QT_QPA_PLATFORM": "offscreen",
                              "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu"} for part in "12"}}


X_SERVER = next(([path, *args] for path, args in [
    (shutil.which("Xvfb"), ["-screen", "0", "1600x1000x24"]),
    (os.environ.get("MDVIEW_TEST_WINDOWS") and shutil.which("Xephyr"), ["-screen", "1600x1000", "-ac"])] if path), None)


def start_x():
    """A new X server and its display name."""
    read, write = os.pipe()
    server = subprocess.Popen(X_SERVER + ["-displayfd", str(write)], pass_fds=[write], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, start_new_session=True)
    os.close(write)
    with os.fdopen(read) as f:
        number = f.readline().strip()
    if not number:
        sys.exit("%s did not start" % X_SERVER[0])
    return server, ":" + number


def cannot_run(name):
    if name in GTK and not X_SERVER:
        return "needs Xvfb (sudo apt install xvfb), or see MDVIEW_TEST_WINDOWS above"
    if name in QT and subprocess.run([QT_PYTHON, "-c", "import PySide6"], capture_output=True).returncode:
        return "no PySide6 in " + QT_PYTHON + " (set MDVIEW_QT_PYTHON)"
    if name == "mobile" and not os.path.isdir(os.path.join(ROOT, "mobile", "node_modules")):
        return "run npm ci in mobile/ first"
    return ""


def launchers(temp, *args):
    env = dict(os.environ, RUNNER_TEMP=temp)
    env.pop("GITHUB_PATH", None)
    return subprocess.run(["sh", "tests/ci/fake-launchers.sh", *args], cwd=ROOT, env=env, capture_output=True, text=True)


def start(name, logs, servers):
    temp = os.path.join(logs, name)
    os.makedirs(temp)
    launchers(temp).check_returncode()
    env = dict(os.environ, TMPDIR=temp, RUNNER_TEMP=temp, **EXTRA_ENV.get(name, {}))
    env["PATH"] = os.path.join(temp, "mdview-fake-bin") + os.pathsep + env["PATH"]
    command = SUITES[name]
    if name in GTK:
        server, env["DISPLAY"] = start_x()
        servers.append(server)
        if shutil.which("dbus-run-session"):
            command = ["dbus-run-session", "--", *command]
    with open(os.path.join(logs, name + ".log"), "w") as log:
        # Its own process group, so a suite that hangs is stopped together with the web processes it started.
        return subprocess.Popen(command, cwd=os.path.join(ROOT, "mobile") if name == "mobile" else ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)


def summary(name, text):
    """How many tests ran, and one line about it."""
    if name in GTK + QT:
        count, skipped = len(re.findall(r"^PASS ", text, re.M)), 0
    else:
        ran = re.findall(r"^Ran (\d+) |^\S+ pass (\d+)$", text, re.M)
        count = int("".join(ran[-1])) if ran else 0
        skipped = sum(int(n) for n in re.findall(r"skipped[= ](\d+)", text))
    return count - skipped * (name == "unit"), "%d tests" % count + (", %d of them SKIPPED" % skipped if skipped else "")


def main(names):
    names = [part for n in names for part in ({"gtk": GTK, "qt": QT}.get(n, [n]))]
    unknown = [n for n in names if n not in SUITES]
    if unknown:
        sys.exit("Unknown suite: %s (choose from %s)" % (", ".join(unknown), ", ".join(SUITES)))
    names = names or list(SUITES)
    logs = tempfile.mkdtemp(prefix="mdview-tests-")
    began, running, bad, servers = time.monotonic(), {}, [], []
    try:
        run(names, logs, began, running, bad, servers)
    finally:
        for proc in [*running.values(), *servers]:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
    print("\nLogs: " + logs)
    print("Failed: " + ", ".join(bad) if bad else "All passed.")
    return 1 if bad else 0


def run(names, logs, began, running, bad, servers):
    for name in names:
        reason = cannot_run(name)
        if reason:
            bad.append(name)
            print("NOT RUN %-7s %s" % (name, reason), flush=True)
        else:
            running[name] = start(name, logs, servers)
    while running:
        time.sleep(0.2)
        for name, proc in list(running.items()):
            took = time.monotonic() - began
            if proc.poll() is None and took < TIMEOUT:
                continue
            late = proc.poll() is None
            if late:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            del running[name]
            with open(os.path.join(logs, name + ".log"), errors="replace") as f:
                text = f.read()
            opened = launchers(os.path.join(logs, name), "--check")
            count, line = summary(name, text)
            ok = not late and proc.returncode == 0 and opened.returncode == 0 and count > 0
            print("%s %-7s %4.0f s  %s" % ("ok     " if ok else "FAILED ", name, took, line), flush=True)
            if ok:
                continue
            bad.append(name)
            lines = [ln for ln in text.splitlines() if re.match(r"FAIL|ERROR|not ok|✖|Traceback|\w*Error:", ln)]
            for line in ["nothing ran"] * (not count) + ["stopped after %d s" % TIMEOUT] * late + lines[:20] + opened.stdout.splitlines() * bool(opened.returncode):
                print("    " + line)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
