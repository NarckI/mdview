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


def qt_checks(w, D, check, until, js):
    page_size_checks(w, D, check, until, js)
