"""Checks shared by the GTK and Qt window suites: `some-command | mdview -`, with real launches and real pipes."""
import json
import os
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

from comment_wiring_checks import SHOWN, Comments

TEXT = """# The *answer*: yes/no

Some words here. ![pic](dot.png)

- [ ] first
- [x] second

## Later

café 😀
"""


def png(width, height):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + b"\x80" * width) * height)) + chunk(b"IEND", b""))


def stdin_checks(w, M, src, ui, folder, check, until, js, insert, undo, suggested):
    """insert(d, text) types at the start, undo(d) takes one step back, suggested(d) is the path the save dialog opens with."""
    on, before, count = Comments(M, check, until, js), w.doc, len(w.docs)
    shell = Path(os.path.realpath(folder), "shell folder #1")
    shell.mkdir()
    shell.joinpath("dot.png").write_bytes(png(33, 7))
    env = dict(os.environ, MDVIEW_UI=ui, XDG_RUNTIME_DIR=os.path.dirname(M.instance_path(ui)))
    env.pop("MDVIEW_QT_NO_EXEC", None)

    def pipe(data, *args, wait=20):
        """The new tabs after a real launch with this on its standard input."""
        old = list(w.docs)
        with open(shell / "in.bin", "wb") as f:
            f.write(data)
        cat = subprocess.Popen([sys.executable, "-c", "import shutil, sys; shutil.copyfileobj(open('in.bin', 'rb'), sys.stdout.buffer)"],
                               cwd=shell, stdout=subprocess.PIPE)
        p = subprocess.Popen([sys.executable, src, *(args or ("-",))], cwd=shell, env=env, stdin=cat.stdout,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cat.stdout.close()
        joined = until(lambda: p.poll() is not None, wait)
        if not joined:   # it opened its own window
            p.kill()
        cat.wait()
        until(lambda: joined and p.returncode == 0 and len(w.docs) > len(old), 5)
        return [d for d in w.docs if d not in old]

    def close(*docs):
        for d in docs:
            with patch.object(w, "confirm_discard", return_value=True):
                w.close_doc(d)

    recent = list(w.history_store.recent)
    d, = pipe(TEXT.encode()) or [None]
    if not d:
        return check(False, "stdin: a piped text opens as a tab in the open window")
    check(w.doc is d and d.text() == TEXT and d.title() == "The answer yes no", "stdin: it opens as a tab in the open window, named after its heading")
    check(on.ready(d) and "café 😀" in js(d, "return document.querySelector('article').textContent"), "stdin: it is shown in the preview")
    check(not w.editing(), "stdin: without the editor")
    check(d.path is None and d.dirty and d.tab_mark() == "● ", "stdin: it is unsaved")
    check(w.history_store.recent == recent and not any("answer" in p for p in w.history_store.positions), "stdin: it isn't in Recent or the reading history")
    check(until(lambda: js(d, "return document.querySelector('article img').naturalWidth") == 33), "stdin: relative pictures come from the shell's folder")
    check(suggested(d) == str(shell / "The answer yes no.md"), "stdin: Save suggests that name in the shell's folder: %r" % suggested(d))

    # ---- it behaves like any document without a file
    insert(d, "x")
    until(lambda: not d.preview_busy())
    undo(d)
    check(d.text() == TEXT and d.dirty, "stdin: undoing every edit leaves it unsaved")
    until(lambda: not d.preview_busy())
    size = on.store.stat().st_size if on.store.exists() else 0
    check(on.add(d, "Some words", "Which?") and on.ask(d, SHOWN, [[2, "Which?", False]])
          and (on.store.stat().st_size if on.store.exists() else 0) == size, "stdin: a comment, kept in memory only")
    page = js(d, "return [MDT.key, MDT.n + 1]")
    d.on_task(json.dumps({"op": "tick", "key": page[0], "line": 4, "on": True, "n": page[1]}))   # what the page sends
    check(until(lambda: "- [x] first" in d.text(), 5) and d.dirty, "stdin: a task box can be ticked")
    until(lambda: not d.preview_busy())
    w.refresh_changes()
    w.poll()
    with patch.object(w, "message") as message:
        w.reload()
        w.hide_changes()
        w.actions["slideshow"]()
        show = w.slides
        check(show is not None and until(lambda: "Some words" in (js(show.ui, "return document.body.textContent") or "")) and not message.called,
              "stdin: slideshow")
        w.end_slides()
        for name, export in ((M.export_name(d), M.write_export), (M.docx_name(d), M.write_docx_export)):
            export(w, d, name)
        check(not message.called and "Some words" in (shell / "The answer yes no.html").read_text(encoding="utf-8")
              and any("media/" in n for n in zipfile.ZipFile(shell / "The answer yes no.docx").namelist()),
              "stdin: HTML and Word export: %r" % message.call_args_list)
    d.end_page()
    check(until(lambda: d.crashed) and until(lambda: on.ready(d)), "stdin: it comes back after its page crashed")
    settings, tabs = dict(w.settings), list(w.history_store.tabs)
    w.settings["restore_tabs"] = True
    w.save_session()
    check(all(w.history_store.tabs) and not any("answer" in p for p in w.history_store.tabs), "stdin: the session keeps only files")
    w.settings["restore_tabs"], w.history_store.tabs = settings["restore_tabs"], tabs
    saved, text = shell / "kept.md", d.text()
    with patch.object(w, "ask_save_name", return_value=None):
        w.save()
    check(d.dirty and d.path is None, "stdin: cancelling Save keeps it unsaved")
    with patch.object(w, "ask_save_name", return_value=str(saved)):
        w.save()
    check(saved.read_text(encoding="utf-8") == text and d.path == str(saved) and not d.dirty and on.stored(saved) == [(2, "Which?", False)],
          "stdin: Save writes it, with its comments")
    close(d)

    # ---- order, names, odd input
    names = [Path(folder, "stdin a.md"), Path(folder, "stdin b.md")]
    for p in names:
        p.write_text("# file\n")
    docs = pipe(b"no heading\r\n", str(names[0]), "-", str(names[1]), "-")
    check([d.title() for d in docs] == ["stdin a.md", "stdin", "stdin b.md"] and docs[1].fmt["newline"] == "\r\n",
          "stdin: files and text open in order, the text once: %r" % [d.title() for d in docs])
    more = pipe(b"caf\xe9")
    check([(d.title(), d.text(), d.fmt["encoding"]) for d in more] == [("stdin-2", "café", "cp1252")], "stdin: a second one has its own name; Windows-1252")
    junk = pipe(bytes(range(256)) * 400)
    check(len(junk) == 1 and on.ready(junk[0]) and len(junk[0].text()) > 90000, "stdin: binary junk")
    close(*docs, *more, *junk)

    # ---- large
    def large(n):
        return "# Large\n\n- [ ] box\n\n" + "\n".join("Line %d of a large text, é 😀.%s" % (i, "\n" * (i % 5 == 0)) for i in range(n)) + "\nTHE END\n"

    text = large(160000)
    d, = pipe(text.encode()) or [None]
    check(d is not None and len(text.encode()) > 5 << 20 and d.current_text() == text and d.large and d.dirty and d.title() == "Large",
          "stdin: 5 MB arrives whole")
    if d:
        check(not d.ready, "stdin: the editor of a large text is only filled when it is needed")
        saved = shell / "large.md"
        with patch.object(w, "ask_save_name", return_value=str(saved)):
            w.save()
        check(saved.read_text(encoding="utf-8") == text and not d.dirty and d.path == str(saved), "stdin: it is saved whole without the editor")
        d.ensure_buffer()
        check(d.text() == text and not d.dirty, "stdin: and is a saved file from then on")
        close(d)
    text = large(32000)
    d, = pipe(text.encode()) or [None]
    check(d is not None and d.large and until(lambda: d.reading_ready and not d.streaming, 60)
          and "THE END" in js(d, "return document.querySelector('article').lastElementChild.textContent"), "stdin: the preview of a large text fills in")
    if d:
        w.set_editing(True)
        check(d.ready and d.text() == text and d.dirty, "stdin: it is still unsaved with the editor open")
        insert(d, "New.\n\n")
        check(until(lambda: "New." in (js(d, "return document.querySelector('article').firstElementChild.textContent") or ""), 60),
              "stdin: the preview follows edits to it")
        undo(d)
        check(d.text() == text and d.dirty, "stdin: undoing them leaves it unsaved")
        w.set_editing(False)
        close(d)
    w.select(before)
    check(len(w.docs) == count, "stdin: nothing else was opened")
