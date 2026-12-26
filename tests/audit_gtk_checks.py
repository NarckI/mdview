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


def tab_checks(w, M, folder, check, until, js, insert, undo):
    before = w.doc
    new = os.path.join(folder, "not-there-yet.md")
    w.open_argument(new)
    d, count = w.doc, len(w.docs)
    w.open_argument(new)
    check(len(w.docs) == count and w.doc is d, "launching a file that doesn't exist yet a second time selects its tab")
    w.close_doc(d)

    first, second = str(Path(folder, "back-one.md")), str(Path(folder, "back-two.md"))
    Path(first).write_text("one\n")
    Path(second).write_text("two\n")
    d = w.open_path(first)
    d.navigate(second)
    insert(d, "typed ")
    with patch.object(w, "ask_save_name", return_value=first):
        d.save(save_as=True)
    d.go(True)
    undo(d)
    check(d.path == first and d.text() == "two\n" and not d.back and not d.fwd,
          "Back doesn't load the file the tab was saved as again, so undo still works")
    undone = Path(first).read_text()
    check(undone == "typed two\n", "Save As over the file before it wrote the edits")
    w.actions["reload"]()

    until(lambda: d.reading_ready and not d.preview_busy())
    target, link = Path(folder, "target.pdf"), Path(folder, "link.pdf")
    if os.name == "posix":
        target.write_bytes(b"old")
        target.chmod(0o640)
        link.symlink_to(target)
        w.write_pdf(d, str(link))
        until(lambda: not w.print_job)
        check(link.is_symlink() and target.read_bytes()[:4] == b"%PDF" and target.stat().st_mode & 0o777 == 0o640,
              "exporting over a PDF keeps its permissions and the link to it")
        target.write_bytes(b"old")
        target.chmod(0o444)
        with patch.object(w, "message") as message:   # the real one waits for a click
            w.write_pdf(d, str(target))
            until(lambda: not w.print_job)
        check(target.read_bytes() == b"old" and message.called, "exporting doesn't replace a read-only PDF, and says so")
        plain, page = Path(folder, "plain.pdf"), Path(folder, "plain.html")
        w.write_pdf(d, str(plain))
        until(lambda: not w.print_job)
        M.write_export(w, d, str(page))
        check(plain.stat().st_mode == page.stat().st_mode, "a new PDF has the usual permissions")
    w.close_doc(d)
    w.select(before)


def web_processes():
    """How many page processes this window has (Linux)."""
    names, parents = {}, {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            head, _, rest = Path("/proc", pid, "stat").read_text().rpartition(")")
        except OSError:
            continue
        names[int(pid)], parents[int(pid)] = head.partition("(")[2], int(rest.split()[1])

    def ours(pid):
        while pid and pid != os.getpid():
            pid = parents.get(pid)
        return bool(pid)
    return sum(name.startswith("WebKitWebProc") and ours(pid) for pid, name in names.items())


def gtk_page_checks(w, M, folder, check, until, js, insert):
    before = w.doc
    path = Path(folder, "process.md")
    path.write_text("some text\n")
    count = web_processes()
    for _ in range(3):
        d = w.open_path(str(path))
        until(lambda: d.reading_ready)
        w.close_doc(d)
    check(count and until(lambda: web_processes() <= count, 5), "closing a tab ends its web process")
    d = w.open_path(str(path))
    until(lambda: d.reading_ready)
    count = web_processes()
    for _ in range(2):
        w.actions["slideshow"]()
        show = w.slides
        shown_slides = until(lambda: show.loaded, 10)
        w.end_slides()
        check(shown_slides and until(lambda: web_processes() <= count, 5), "ending a slideshow ends its web process")
    check(not w.slides and d.reading_ready and not d.page_lost, "and leaves the page of the document alone")
    w.close_doc(d)

    def shown():
        return str(js(d, "return document.querySelector('article').textContent"))

    d = w.open_path(str(path))
    until(lambda: d.reading_ready)
    insert(d, "typed ")
    d.view.terminate_web_process()
    check(until(lambda: d.page_lost, 5) and until(lambda: d.reading_ready and "typed some text" in shown(), 5) and d.dirty,
          "the preview comes back after its web process died, with the edits")
    d.view.terminate_web_process()
    until(lambda: d.page_lost, 5)
    check(not until(lambda: not d.page_lost, 0.5), "a page that keeps dying isn't shown again and again")
    w.actions["reload"]()
    check(until(lambda: d.reading_ready and "some text" in shown(), 5), "Reload shows it again")
    with patch.object(d, "check_disk", side_effect=RecursionError):
        check(w.poll() is True, "an error in the regular check doesn't end it")
    w.history_store.remember(d.path, 1, 0.5)
    with patch.object(M.os, "execv") as execv, patch.dict(os.environ):
        w.restart_into("new-mdview")
    check(execv.called and d.path in M.ReadingHistory().positions, "restarting on an update stores the reading places first")
    w.close_doc(d)
    w.select(before)
