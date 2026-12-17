"""Shared GTK and Qt checks for front matter, source positions and PDF output."""
import os
import shutil
import subprocess


def front_checks(w, folder, check, until, js):
    front = os.path.join(folder, "front.md")
    source = "---\ntitle: SecretValue\n---\n# Heading"
    with open(front, "w") as f:
        f.write(source)
    preview = w.open_path(front)
    check(until(lambda: preview.reading_ready), "front matter page loaded")
    for show in (True, False, True):
        w.set_setting("show_front", show)
        check(until(lambda: js(preview, "return !!document.querySelector('article .front-matter')") is show)
              and preview.text() == source and preview.heading_lines == [3]
              and js(preview, "return mdAnchors().map(a=>a[0])") == ([0, 3] if show else [3]),
              f"show front matter {show} keeps source, outline and scroll mapping")
        if shutil.which("pdftotext"):
            dest = os.path.join(folder, f"front-{show}.pdf")
            w.write_pdf(preview, dest)
            check(until(lambda: not w.print_job) and os.path.isfile(dest), "front matter PDF completed")
            content = subprocess.check_output(["pdftotext", dest, "-"], timeout=15)
            check(b"Heading" in content and (b"SecretValue" in content) == show, f"PDF front matter {show}")
        if not show:
            w.set_editing(False)
            w.toggle_bookmark()
            check(w.history_store.bookmarks[front] == {3: "Heading"}, "view bookmark skips hidden metadata")
            w.clear_bookmarks()
            check(front not in w.history_store.bookmarks, "remove all bookmarks for the current file")
    w.close_doc(preview)
