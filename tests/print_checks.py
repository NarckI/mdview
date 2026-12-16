"""Shared desktop checks. Callers replace the native print dialog with Cancel."""
import os
from unittest.mock import patch


def print_checks(w, folder, check, until, js, cancel):
    path = os.path.join(folder, "printing.md")
    dest = os.path.join(folder, "printing.pdf")
    source = "# Print test\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n$x^2$\n\n```mermaid\ngraph LR\n  A --> B\n```\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(source)
    old_theme, old_message = w.theme, w.message
    messages = []
    w.message = messages.append
    try:
        w.set_theme("dark")
        d = w.open_path(path)
        w.write_pdf(d, dest)
        check(messages and "try again" in messages.pop() and not w.print_job, "loading preview refuses PDF")
        dark = """return document.documentElement.dataset.theme === 'dark' &&
                  !!document.querySelector('.katex') && !!document.querySelector('.mermaid-block svg') &&
                  document.querySelector('.mermaid-block').mdTheme === 'dark'"""
        check(until(lambda: d.reading_ready and js(d, dark) is True), "dark math and diagram preview ready")
        w.write_pdf(d, path)
        check(messages and "source file" in messages.pop() and not w.print_job, "PDF refuses the source path")
        start = w.start_print

        def inspect_light(job):
            check(js(d, "return !mdDark() && document.querySelector('.mermaid-block').mdTheme === 'default'")
                  is True, "light diagram ready before PDF rendering")
            start(job)

        with patch.object(w, "start_print", inspect_light):
            w.write_pdf(d, dest)
            check(until(lambda: not w.print_job) and not messages, "PDF completes silently")
        with open(dest, "rb") as f:
            check(f.read(4) == b"%PDF" and os.path.getsize(dest) > 1024, "PDF header and size")
        check(until(lambda: js(d, dark) is True), "PDF restores the dark preview and diagram")
        if hasattr(d, "page"):   # Qt: the page background fills the PDF margins, so it is white while printing
            check(d.page.backgroundColor().name() == "#0d1117", "PDF restores the dark page background")
        w.write_pdf(d, os.path.join(folder, "missing-folder", "out.pdf"))
        check(until(lambda: not w.print_job) and messages and "Could not export PDF" in messages.pop(),
              "PDF failure reported")
        check(until(lambda: js(d, dark) is True), "failed PDF restores dark theme")
        with cancel as dialog:
            w.actions["print"]()
            check(until(lambda: dialog.called and not w.print_job), "Print opens the stub dialog")
            check(until(lambda: js(d, dark) is True), "cancel restores dark theme")
            d.load_failed = True
            try:
                w.actions["print"]()
                w.actions["export_pdf"]()
                w.write_pdf(d, dest + ".bad")
                check(not w.print_job and not messages and dialog.call_count == 1 and
                      not os.path.exists(dest + ".bad"), "failed load disables printing and PDF")
            finally:
                d.load_failed = False
    finally:
        w.message = old_message
        w.set_theme(old_theme)
