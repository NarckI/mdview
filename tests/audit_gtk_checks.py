"""Checks shared by the GTK and Qt window suites: a page that is still loading or being rendered when its text, the
theme or the file changes."""
import os
import time
from pathlib import Path
from unittest.mock import patch


def page_race_checks(w, M, folder, check, until, js, insert, undo):
    stamp = [time.time()]

    def write(name, text):
        path = Path(folder, name)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        stamp[0] += 5
        os.utime(path, (stamp[0], stamp[0]))
        return str(path)

    def shown(d):
        return (js(d, "return document.querySelector('article').textContent") or "").split()

    before, theme = w.doc, w.theme
    try:
        path = write("race.md", "one\n")
        d = w.open_path(path)
        write("race.md", "two\n")
        w.poll()
        check(d.text() == "two\n" and until(lambda: d.reading_ready) and until(lambda: shown(d) == ["two"], 2),
              "a file that changes while its page loads is shown as it is now")
        w.close_doc(d)

        w.set_theme("light")
        d = w.open_path(path)
        w.set_theme("dark")
        check(until(lambda: d.reading_ready)
              and until(lambda: js(d, "return document.documentElement.dataset.theme") == "dark", 2),
              "a theme chosen while the page loads reaches it")
        w.close_doc(d)

        path = write("nul.md", b"start\0end\n")
        d = w.open_path(path)
        insert(d, "x")
        d.save()
        check(Path(path).read_bytes() == b"xstart\0end\n", "saving a file with a NUL character keeps what follows it")
        w.close_doc(d)

        # Files in large file mode, with a slow renderer
        real, pause = M.chunk_renderer, [0.1]

        def slow(*args):
            render = real(*args)

            def item(*a):
                time.sleep(pause[0])
                return render(*a)
            return item

        with patch.object(M, "LARGE_CHARS", 100), patch.object(M, "CHUNK_CHARS", 20), patch.object(M, "chunk_renderer", slow):
            big = write("race-big.md", "\n\n".join("# Part%d\n\nlorem ipsum dolor" % i for i in range(20)))
            small = write("race-small.md", "# Small\n")
            for leave, how in ((lambda: d.navigate(small), "following a link"),
                               (lambda: (write("race-big.md", "# Small\n"), w.poll()), "the file getting shorter")):
                d = w.open_path(big)
                until(lambda: len(d.chunks) > 2)
                check(d.streaming, "large file is still being rendered")
                leave()
                until(lambda: d.reading_ready)
                check(not until(lambda: shown(d) != ["Small"] or len(d.headings) != 1, 1.5),
                      "the rest of a large file stays out of the page after " + how)
                w.close_doc(d)

            write("race-big.md", "\n\n".join("# Part%d\n\nlorem ipsum dolor" % i for i in range(8)))
            pause[0] = 0
            d = w.open_path(big)
            until(lambda: d.reading_ready)
            w.set_editing(True)
            pause[0] = 1
            insert(d, "EDITED\n\n")
            check(until(lambda: d.updating_preview, 5), "large file: update started")
            undo(d)
            pause[0] = 0
            until(lambda: "EDITED" in "".join(shown(d)), 3)   # it may show for a moment
            check(until(lambda: not d.updating_preview and "EDITED" not in "".join(shown(d)), 4) and not d.dirty,
                  "large file: an edit undone while it is rendered leaves the preview")
            w.close_doc(d)
    finally:
        w.set_theme(theme)
        w.select(before)
