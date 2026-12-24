"""Regression checks for the Qt window only (Windows and macOS), called from qt_gui_test.py."""
import os


def page_size_checks(w, D, check, until, js):
    """setHtml() shows nothing if the page is over 2 MB as a percent-encoded URL, which is far less text than 2 MB."""
    for name, text in [("links", "word [a](b) *x* `c`, " * 20), ("cyrillic", "привет мир " * 40), ("chinese", "漢字文書" * 40)]:
        path = os.path.join(D, "page-%s.md" % name)
        with open(path, "w", encoding="utf-8") as f:
            f.write("# Page %s\n\n" % name + (text + "\n\n") * 1100)
        d = w.open_path(path)
        check(until(lambda: d.reading_ready, 30) and js(d, "return document.querySelector('h1').textContent") == "Page " + name
              and js(d, "return document.querySelectorAll('p').length") == 1100, "medium-size page is shown: " + name)
        w.close_doc(d)


def loading_checks(w, D, check, until, js, pump):
    """The theme and the text can change while a page is still loading. That went to the page before it and was lost."""
    from PySide6.QtGui import QTextCursor
    path = os.path.join(D, "loading.md")
    with open(path, "w") as f:
        f.write("# Loading\n\n" + "some words and *more*\n\n" * 3000)
    theme = lambda: js(d, "return document.documentElement.getAttribute('data-theme')")
    old = w.theme
    w.set_theme("light")
    d = w.open_path(path)
    w.set_theme("dark")
    check(until(lambda: d.reading_ready, 30) and until(lambda: theme() == "dark", 3), "theme changed while a page loads")
    w.set_theme(old)
    w.close_doc(d)
    d = w.open_path(path)
    QTextCursor(d.editor.document()).insertText("# Typed\n\n")
    d.on_preview_timer()   # as after 250 ms, with the page still loading
    check(not d.reading_ready, "the page is still loading")
    until(lambda: d.reading_ready, 30)
    check(until(lambda: js(d, "return document.querySelector('h1').textContent") == "Typed", 3), "text typed while a page loads is shown")
    d.editor.document().setModified(False)
    w.close_doc(d)


def crash_checks(w, D, check, until, js, pump):
    """The page's process can die. The tab stayed blank for good, even after Reload."""
    import signal
    if os.name != "posix":
        return
    path = os.path.join(D, "crash.md")
    with open(path, "w") as f:
        f.write("# Crash\n\n" + "line\n\n" * 300)
    d = w.open_path(path)
    until(lambda: d.reading_ready, 30)
    title = lambda: js(d, "return document.querySelector('h1').textContent") if d.reading_ready else None
    js(d, "scrollTo(0, 3000); return 1")
    until(lambda: d.reading_line > 10, 5)
    line = d.reading_line

    def crash():
        os.kill(d.page.renderProcessPid(), signal.SIGKILL)
        return until(lambda: not d.reading_ready, 5)
    check(crash() and until(lambda: title() == "Crash", 15), "a page whose process died is shown again")
    check(until(lambda: abs(d.reading_line - line) < 5 and d.reading_line > 10, 5), "at the same place")
    crash()
    pump(0.5)
    check(not d.reading_ready, "not over and over if it keeps dying")
    w.select(d)
    w.reload()
    check(until(lambda: title() == "Crash", 15), "Reload shows it again")
    w.close_doc(d)
    with open(path, "w") as f:
        f.write("\n\n".join("## Part %d\n\n%s" % (i, "lorem ipsum " * 80) for i in range(1100)))
    d = w.open_path(path)
    parts = lambda: d.reading_ready and js(d, "return document.querySelectorAll('h2').length")
    check(d.large and until(lambda: parts() == 1100, 40) and crash() and until(lambda: parts() == 1100, 40), "also a large file")
    w.close_doc(d)


def character_checks(w, D, check):
    """Saving must not change characters the user didn't touch, and Shift+Enter is a line break like Enter."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    path = os.path.join(D, "characters.md")
    text = "# A\n" + "".join("a%cb\n" % c for c in range(1, 0x10000) if not 0xd800 <= c < 0xe000 and c != 13
                             and not 0xfde9 <= c <= 0xfdeb) + "\U0001f600\u2029\u0301 end\n"
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    d = w.open_path(path)
    w.set_editing(True)
    check(d.text() == text, "the editor has every character of the file")
    d.editor.moveCursor(d.editor.textCursor().MoveOperation.End)
    for key, mods in [(Qt.Key.Key_X, Qt.KeyboardModifier.NoModifier), (Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier),
                      (Qt.Key.Key_Y, Qt.KeyboardModifier.NoModifier)]:
        QTest.keyClick(d.editor, key, mods)
    d.save()
    with open(path, encoding="utf-8", newline="") as f:
        saved = f.read()
    check(saved == text + "x\ny", "a save keeps them, and Shift+Enter is saved as a new line: %a" % saved[-6:])
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("new\u2029line")
    d.load(path)
    check(d.text() == "new\u2029line", "also after a reload")
    w.close_doc(d)


def download_checks(w, M, D, check, until, pump):
    """An update that can't be written left its progress window open for good, and the update button did nothing."""
    import builtins
    import errno
    import http.server
    import threading
    from unittest.mock import patch

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "4000000")
            self.end_headers()
            try:
                for _ in range(40):
                    self.wfile.write(b"x" * 100000)
                    if go.wait(0.05):
                        break
            except OSError:
                pass

        def log_message(self, *a):
            pass

    class FullDisk:
        def __init__(self, f):
            self.f = f

        def write(self, data):
            raise OSError(errno.ENOSPC, "No space left on device")

        def close(self):
            self.f.close()

    def full_open(path, mode="r", *a, **k):
        f = builtins.open(path, mode, *a, **k)
        return FullDisk(f) if str(path).endswith(".part") and "w" in mode else f

    go, messages, started = threading.Event(), [], []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    rel = {"version": "99.0.0", "download": "http://127.0.0.1:%d/" % server.server_port, "name": "full.exe",
           "size": None, "sha256": None, "page": "", "notes": ""}
    part = os.path.join(M.cache_home(), "updates", "full.exe.part")
    with patch.object(w, "message", messages.append), patch.object(w, "run_installer", lambda *a: started.append(a)):
        with patch.object(M, "open", full_open, create=True):
            w.install_release(rel)
            check(until(lambda: not w.installing, 5) and len(messages) == 1 and "No space" in messages[0] and not started
                  and not os.path.exists(part), "update: a full disk is reported: %r" % messages)
        w.installing = None
        messages.clear()
        w.install_release(rel)
        until(lambda: os.path.exists(part) and os.path.getsize(part), 5)
        w.installing.canceled.emit()
        check(until(lambda: not w.installing, 5) and not messages and not started and not os.path.exists(part),
              "update: Cancel stops the download without a message: %r" % messages)
        go.set()
        blob = os.path.join(D, "blob.exe")
        with open(blob, "wb") as f:
            f.write(b"x")
        from PySide6.QtCore import QUrl
        real = os.replace
        with patch.object(M.os, "replace", lambda a, b: real(a, b) if not str(a).endswith(".part") else busy()):
            def busy():
                raise PermissionError(13, "The file is in use")
            w.install_release(dict(rel, download=QUrl.fromLocalFile(blob).toString()))
            check(until(lambda: not w.installing, 5) and len(messages) == 1 and "in use" in messages[0] and not started,
                  "update: a file that can't be renamed is reported: %r" % messages)
        w.installing = None
    server.shutdown()
    server.server_close()


def restart_checks(w, M, D, check):
    """Restarting on an update. If it fails, edits the user chose to discard are still there and must not look saved."""
    from unittest.mock import patch
    from PySide6.QtGui import QTextCursor
    path = os.path.join(D, "restart.md")
    with open(path, "w") as f:
        f.write("# Restart\n")
    d, messages = w.open_path(path), []
    QTextCursor(d.editor.document()).insertText("mine ")
    w.history_store.remember(path, 1, 0.5)
    with (patch.object(M.os, "execv", side_effect=OSError("no Python")), patch.object(w, "confirm_all", lambda: True),
          patch.object(w, "message", messages.append), patch.dict(os.environ)):
        type(w).restart_into(w, "new-mdview")   # qt_gui_test.py has put its own in the window
    check(len(messages) == 1 and d.dirty and d.text().startswith("mine"), "a restart that fails leaves unsaved edits marked as unsaved")
    check(path in M.ReadingHistory().positions, "restarting stores the reading places first")
    d.editor.document().setModified(False)
    w.close_doc(d)


def cancelled_start_checks(M, D, check):
    """mdview FILE.docx, and then Cancel in the dialog that asks where to save the Markdown."""
    from unittest.mock import patch
    from PySide6.QtWidgets import QFileDialog
    with patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: ("", "")):
        other = M.run_qt(["mdview", os.path.join(D, "report.docx")])
    check(len(other.docs) == 1 and other.docs[0].path is None, "a cancelled conversion leaves a blank document, not an empty window")
    other.close()


def qt_checks(w, M, D, check, until, js, pump):
    character_checks(w, D, check)
    page_size_checks(w, D, check, until, js)
    loading_checks(w, D, check, until, js, pump)
    crash_checks(w, D, check, until, js, pump)
    download_checks(w, M, D, check, until, pump)
    cancelled_start_checks(M, D, check)
    restart_checks(w, M, D, check)
