"""Checks shared by the GTK and Qt window suites: typing in large files. The window goes on while they are rendered, the preview follows
also while the file is still being shown, and after many edits the page is what a new one would be. Arguments: see checkbox_checks.py;
insert(d, at, text) types at a character, undo(d) takes back one step, timer(fn) calls fn after 10 ms."""
import os
import random
import re
import time
from pathlib import Path
from unittest.mock import patch

from comment_wiring_checks import Comments
from large_tick_checks import PAGE

PART = ("## Part %d\n\nWords of part %d with *some* `code` and a [link][one].\n\n- item of %d\n- [ ] task %d\n\n  ```js\n  let a = %d;\n  ```\n\n"
        "| a | b |\n|---|---|\n| 1 | %d |\n\n> quote %d[^n]\n\n")
START, END = "# Start\n\nFirst words.\n\n", "[one]: https://example.com/1\n[^n]: The note\n"


def parts(n):
    return START + "".join(PART % ((k,) * 7) for k in range(n)) + END


def big_edit_checks(w, M, folder, check, until, js, insert, undo, timer):
    before, opened = w.doc, []

    def open_file(name, text, editor=True):
        path = os.path.join(folder, name)
        Path(path).write_text(text, encoding="utf-8")
        d = w.open_path(path)
        opened.append(d)
        w.set_editing(editor)
        return d

    def blocked(done, sec):
        """Waits, and returns the longest time in seconds that the window did nothing."""
        last, longest, going = [time.monotonic()], [0], [True]

        def beat():
            now = time.monotonic()
            longest[0], last[0] = max(longest[0], now - last[0]), now
            if going[0]:
                timer(beat)
        beat()
        check(until(done, sec), "large edits: it gets ready")
        going[0] = False
        return longest[0]

    def has(d, words):
        return js(d, "return document.querySelector('article').textContent.indexOf(%r) >= 0" % words) is True

    def settled(d):
        return until(lambda: not (d.preview_busy() or d.updating_preview or d.large and d.streaming) and d.reading_ready, 60)

    def shown(d):   # the number of a link to a footnote that has several depends on where the pieces are cut
        return re.sub(r"fnref\d*:", "fnref:", js(d, PAGE)), js(d, "return mdAnchors().map(function (a) { return a[0]; })"), list(d.headings), \
            js(d, "return [MD.total, MDT.key, document.querySelectorAll('mark.mdfind').length, MDN.marks.length]")

    render_chunk, render_body = M.render_chunk, M.render_body
    try:
        # ---- opening the editor: not every line of the file is laid out at once
        with patch.object(M, "render_chunk", lambda chunk, refs, line, *_: ["<p>x</p>", [], line]):
            d = open_file("big-editor.md", parts(12000), False)
            settled(d)
            w.set_editing(True)
            begun = time.monotonic()
            took = blocked(lambda: time.monotonic() - begun > 3 and not getattr(d, "fence_scan", False), 30)
            check(d.large and took < 1, "large edits: the editor opens without stopping the window for long (%.2f s)" % took)
            insert(d, 9, "x")
            took = blocked(lambda: "\n".join(d.chunks) == d.current_text(), 30)
            check(took < 1, "large edits: nor does typing (%.2f s)" % took)

        # ---- a file under 1 MB is rendered as a whole, but beside the window
        d = open_file("middle-size.md", parts(300))
        settled(d)

        def slow_body(*args, **more):
            if len(args[0]) > 20000:
                time.sleep(1.5)
            return render_body(*args, **more)
        with patch.object(M, "render_body", slow_body):
            insert(d, 9, "\n\nquick ")
            begun = time.monotonic()
            until(lambda: time.monotonic() - begun > .6, 2)
            insert(d, 11, "very ")   # while it renders the first one
            took = blocked(lambda: has(d, "very quick "), 20)
            check(not d.large and took < 1, "large edits: the window goes on while the preview is rendered (%.2f s)" % took)
        settled(d)
        check(js(d, "return MDT.key") == M.text_key(d.current_text()), "large edits: the page has the last text")

        with patch.object(M, "LARGE_CHARS", 1000), patch.object(M, "CHUNK_CHARS", 700):
            # ---- edits while the file is shown for the first time
            with patch.object(M, "render_chunk", lambda *args: time.sleep(.12) or render_chunk(*args)):
                d = open_file("still-coming.md", parts(60))
                until(lambda: len(d.chunks) > 3, 20)
                insert(d, d.current_text().index("words."), "early ")
                until(lambda: has(d, "First early words."), 20)
                check(d.streaming and has(d, "First early words."), "large edits: shown while the rest is still to come (%d pieces)" % len(d.chunks))
                until(lambda: len(d.chunks) > 12, 20)
                insert(d, d.current_text().index("Words of part 2 "), "More.\n\n")
                insert(d, d.current_text().index("Words of part 55 "), "Later.\n\n")
                settled(d)
            check("\n".join(d.chunks) == d.current_text() and has(d, "More.") and has(d, "Later."), "large edits: and all of it in the end")
            now = shown(d)
            d.start_render(d.current_text())
            until(lambda: not d.streaming, 30)
            settled(d)
            fresh = shown(d)
            check(now == fresh and len(now[1]) > 400, "large edits: that page is as a new one: %r" % [a == b for a, b in zip(now, fresh)])

            # ---- many edits
            rnd = random.Random(4)
            w.set_editing(False)   # so that it looks in the preview
            Comments(M, check, until, js).add(d, "Words of part 30 with", "why?")
            w.open_find()
            getattr(w.find_entry, "set_text" if hasattr(w.find_entry, "set_text") else "setText")("words of part")
            pieces = ["x", " words", "\n\n", "\n\n## New\n\n", "\n- [ ] more\n", "```", "\n```\nlet b;\n```\n", "\n\n> said[^n]\n\n", "[^n]", "\n\n[one]: https://example.com/%d\n\n"]
            for k in range(30):
                text = d.current_text()
                new = rnd.choice(pieces)
                at, there = rnd.randint(0, len(text) - len(END)), text.index("Words of part 30 ")
                insert(d, there - 1 if there <= at < text.index("\n", there) else at, new % k if "%d" in new else new)
                if k % 6 == 5:
                    undo(d)
                if k % 3 == 0:
                    until(lambda: False, rnd.choice([.05, .5]))   # some come while others are being rendered
                if k == 20:
                    now = d.current_text()
                    d.replace_text(now[:7000] + now[8500:])
                    d.update_large()
            settled(d)
            now, line = shown(d), [c.line for c in d.comments]
            check("\n".join(d.chunks) == d.current_text(), "large edits: the pieces are the text")
            check(line == [d.current_text().split("\n").index(next(x for x in d.current_text().split("\n") if x.startswith("Words of part 30 ")))]
                  and now[3][3] == 1, "large edits: a comment follows its passage: %r" % line)
            d.start_render(d.current_text())
            until(lambda: not d.streaming, 30)
            settled(d)
            fresh = shown(d)
            check(now == fresh and len(now[0]) > 20000 and now[3][2] > 40, "large edits: after many the page is as a new one: %r" % [a == b for a, b in zip(now, fresh)])
            for _ in range(200):
                if d.dirty:
                    undo(d)
            check(d.current_text() == parts(60), "large edits: all of it can be undone")
            settled(d)
            check("\n".join(d.chunks) == parts(60) and not has(d, "early"), "large edits: and the page follows")
    finally:
        w.close_find()
        w.set_editing(False)
        for d in opened:
            if d.comments:
                w.change_comments(d.comment_key, ("delete", {c.id for c in d.comments}), d)
            with patch.object(w, "confirm_discard", lambda d: True):
                w.close_doc(d)
        if before in w.docs:
            w.select(before)
