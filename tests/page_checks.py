"""Checks of the preview page that both GUI suites run: documents with odd HTML, links, find and scroll sync."""
import http.server
import json
import os
import threading


def opener(w, folder, until):
    def open_md(name, text):
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        w.open_path(path)
        until(lambda: w.doc.reading_ready, 10)
        return w.doc
    return open_md


def page_checks(w, M, folder, check, until, js, live):
    open_md = opener(w, folder, until)
    size_checks(w, open_md, check, js)


def size_checks(w, open_md, check, js):
    d = open_md("page-chinese.md", "# N\n\n" + "\n\n".join("段落" * 50 for _ in range(1500)))
    check(js(d, "return document.querySelectorAll('article p').length") == 1500, "page: a 450 KB Chinese document is shown")
    w.close_doc(d)


FORGE = b"""<script>
console.log('__mdview__:copy:FORGED'); console.log('__mdview__:link:https://evil.invalid/forged');
window.open('https://evil.invalid/popup');
</script>frame"""


def page_frame_checks(w, folder, check, until, js, clipboard):
    """Qt only (GTK loads no frames): a web page in an <iframe> runs its own scripts, but can't pass for mdview."""
    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(FORGE)
            hits.append(self.path)

        def log_message(self, *a):
            pass

    from unittest.mock import patch
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtTest import QTest
    hits, opened = [], []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    before = clipboard()
    try:
        with patch.object(QDesktopServices, "openUrl", staticmethod(lambda u: opened.append(u.toString()) or True)):
            d = opener(w, folder, until)("page-frame.md", "# F\n\n<iframe src=\"http://127.0.0.1:%d/\"></iframe>\n\n"
                                         "<a id=\"blank\" href=\"https://ok.invalid/\" target=\"_blank\">x</a>\n" % server.server_port)
            until(lambda: hits, 10)
            until(lambda: opened, 1.5)
            check(hits and opened == [] and clipboard() == before,
                  "page: a frame can't copy, or open links without a click (%r, %r)" % (opened, clipboard()))
            opened.clear()
            spot = js(d, "var r=document.getElementById('blank').getBoundingClientRect(); return [r.left + 3, r.top + 8]")
            QTest.mouseClick(d.view.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(*map(int, spot)))   # a real click
            check(until(lambda: opened, 5) and opened == ["https://ok.invalid/"], "page: a target=_blank link opens: %r" % opened)
            w.close_doc(d)
    finally:
        server.shutdown()
        server.server_close()
