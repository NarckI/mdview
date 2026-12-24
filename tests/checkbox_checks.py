"""Checks shared by the GTK and Qt window suites: ticking task boxes in the preview, with real clicks and keys.
click(d, x, y) and key(d, name) send them to the page, insert(d, text) types at the start of the editor."""
import os
import time
from pathlib import Path
from unittest.mock import patch

HEAD = "# Tasks\n\nText before.\n\n"
DOC = HEAD + """- [ ] one *item*
- [x] two
  - [ ] nested
1. [X] numbered

> - [ ] quoted

<ul><li>[ ] raw item</li></ul>
<input type="checkbox" class="task" data-mdtask="4" id="raw">

<label>

- [ ] in a label <b id="words">click here</b>

</label>

- [ ] caf\u00e9 \U0001f600
- [ ] last

""" + "".join("Paragraph %d.\n\n" % n for n in range(60)) + "- [ ] far down\n"

# T: what the checks ask the page; boxes are found by their name
FIND = """var T = {all: function () { return [...document.querySelectorAll('article input')]; },
  box: function (name) { return T.all().filter(function (b) { return b.getAttribute('aria-label') === name; })[0]; },
  spot: function (el) { var r = el.getBoundingClientRect();
    if (r.top < 0 || r.bottom > innerHeight) { el.scrollIntoView({block: 'center'}); r = el.getBoundingClientRect(); }
    return [r.left + r.width / 2, r.top + r.height / 2]; }}; """


def checkbox_checks(w, M, folder, check, until, js, click, key, insert, undo):
    before, stamp = w.doc, [time.time()]

    def write(name, text):
        path = Path(folder, name)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        stamp[0] += 5
        os.utime(path, (stamp[0], stamp[0]))
        return str(path)

    def open_md(name, text):
        d = w.open_path(write(name, text))
        until(lambda: d.reading_ready, 20)
        until(lambda: js(d, "return !!MDT.key") is True)
        return d

    def ask(d, code):
        return js(d, FIND + code)

    def tick(d, name):
        spot = ask(d, "var b = T.box('%s'); return b && T.spot(b)" % name)
        if spot:
            click(d, *spot)
        return bool(spot)

    def on(d, name):
        return ask(d, "return T.box('%s').checked" % name)

    def settled(d, text=None):
        """The page shows the text of the tab (or this one)."""
        return until(lambda: js(d, "return MDT.key") == M.text_key(text or d.current_text()) and not d.preview_busy(), 15)

    def close(d):
        undo_all(d)
        w.close_doc(d)

    def undo_all(d):
        for _ in range(30):
            if d.dirty:
                undo(d)

    def pause(sec):
        until(lambda: False, sec)

    w.set_editing(False)
    try:
        # ---- one tick without the editor
        path = write("boxes.md", DOC)
        d = open_md("boxes.md", DOC)
        names = ask(d, "return T.all().map(function (b) { return b.disabled ? '-' : b.getAttribute('aria-label'); })")
        check(names == ["one item", "two", "nested", "numbered", "quoted", "-", None, "in a label click here",
                        "caf\u00e9 \U0001f600", "last", "far down"], "tasks: which boxes can be ticked, and their names: %r" % names)
        js(d, "document.querySelector('article p').mark = 1; window.scrollTo(0, 40); return 1")
        pause(0.1)
        check(not w.editing() and tick(d, "one item") and until(lambda: d.dirty, 5), "tasks: a click in the preview edits the text")
        one = DOC.replace("- [ ] one", "- [x] one")
        check(d.text() == one and Path(path).read_text() == DOC, "tasks: only that character, and not on disk")
        title = w.get_title() if hasattr(w, "get_title") else w.windowTitle()
        shown = w.save_btn.get_visible() if hasattr(w, "get_title") else w.save_act.isVisible()
        check(title.startswith("\u25cf ") and shown, "tasks: the tab is marked as unsaved and Save is offered")
        check(settled(d) and on(d, "one item") is True, "tasks: the preview follows")
        check(js(d, "return [document.querySelector('article p').mark, scrollY]") == [1, 40], "tasks: nothing in the page moves")
        check(ask(d, "return document.activeElement === T.box('one item')") is True, "tasks: the box has the focus")
        key(d, "Ctrl+Z")
        check(until(lambda: d.text() == DOC, 5) and not d.dirty, "tasks: Ctrl+Z in the preview takes the tick back")
        check(settled(d) and on(d, "one item") is False, "tasks: the preview shows that")
        key(d, "Ctrl+Shift+Z")
        check(until(lambda: d.text() == one, 5) and d.dirty, "tasks: Ctrl+Shift+Z ticks it again")
        key(d, "Ctrl+Z")
        until(lambda: d.text() == DOC, 5)
        settled(d)
        check(tick(d, "numbered") and until(lambda: "1. [ ] numbered" in d.text(), 5) and tick(d, "numbered")
              and until(lambda: "1. [x] numbered" in d.text(), 5), "tasks: a second click ticks it again")
        undo_all(d)
        settled(d)

        # ---- keys
        ask(d, "T.box('two').focus(); return 1")
        key(d, "Tab")
        check(until(lambda: ask(d, "return document.activeElement === T.box('nested')") is True, 3), "tasks: Tab goes to the next box")
        key(d, " ")
        check(until(lambda: "  - [x] nested" in d.text(), 5), "tasks: Space ticks it")
        key(d, " ")
        check(until(lambda: d.text() == DOC, 5) and settled(d), "tasks: and unticks it")
        check(ask(d, "return document.activeElement === T.box('nested')") is True, "tasks: the focus stays on it")
        at = js(d, "return scrollY")
        d.replace_text(DOC.replace("Text before", "Other text"))
        d.live_preview()
        check(until(lambda: "Other text" in (js(d, "return document.querySelector('article').textContent") or ""), 5)
              and ask(d, "return document.activeElement === T.box('nested')") is True and js(d, "return scrollY") == at,
              "tasks: also when the page is rendered anew")
        d.replace_text(DOC)
        d.live_preview()
        undo_all(d)
        settled(d)

        # ---- several at once
        for name in ("one item", "two", "nested", "quoted", "caf\u00e9 \U0001f600", "last"):
            tick(d, name)
        many = one.replace("[x] two", "[ ] two").replace("[ ] nested", "[x] nested").replace("[ ] quoted", "[x] quoted") \
            .replace("[ ] caf", "[x] caf").replace("[ ] last", "[x] last")
        check(until(lambda: d.text() == many, 5), "tasks: quick clicks all land")
        check(settled(d) and ask(d, "return T.all().map(function (b) { return +b.checked; }).join('')") == "10111000110",
              "tasks: and the page shows them")
        for _ in range(6):
            key(d, "Ctrl+Z")
        check(until(lambda: d.text() == DOC, 5) and not d.dirty, "tasks: each is an undo step of its own")
        settled(d)

        # ---- what must not tick
        ask(d, "T.all().filter(function (b) { return !b.disabled; }).forEach(function (b) { b.click(); b.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true})); }); return 1")
        click(d, *ask(d, "return T.spot(document.getElementById('words'))"))
        click(d, *ask(d, "return T.spot(document.getElementById('raw'))"))
        pause(0.4)
        state = ask(d, "return T.all().map(function (b) { return +b.checked; }).join('')")
        check(d.text() == DOC and state == "01010010000",
              "tasks: no scripted click, label or raw box changes the text: %s" % state)
        ask(d, "var s = document.createElement('style'); s.id = 'trap'; s.textContent = 'input.task { position:fixed; inset:0; width:100%; "
               "height:100%; opacity:.01; }'; document.head.appendChild(s); return 1")
        click(d, 300, 300)
        pause(0.4)
        check(d.text() == DOC, "tasks: a box stretched over the page isn't ticked")
        js(d, "document.getElementById('trap').remove(); return 1")

        # ---- a page that is older than the text
        spot = ask(d, "window.scrollTo(0, 0); return T.spot(T.box('two'))")
        insert(d, "- [ ] new\n")
        click(d, *spot)
        pause(0.2)
        check(d.text() == "- [ ] new\n" + DOC and settled(d) and on(d, "two") is True,
              "tasks: a click on a page from before an edit changes nothing")
        check(tick(d, "two") and until(lambda: d.text() == "- [ ] new\n" + DOC.replace("[x] two", "[ ] two"), 5),
              "tasks: after that the box is on its new line")
        close(d)

        # ---- together with the editor; other bytes stay
        raw = "- [ ] caf\u00e9\r\n- [X] b\t\r\n\r\n  c\r\n".encode("cp1252")
        d = open_md("boxes-crlf.md", raw)
        w.set_editing(True)
        insert(d, "a\n")
        settled(d)
        tick(d, "caf\u00e9")
        check(until(lambda: d.text().startswith("a\n- [x] caf\u00e9\n"), 5), "tasks: ticked beside the editor")
        settled(d)
        key(d, "Ctrl+Z")
        check(until(lambda: d.text().startswith("a\n- [ ] caf\u00e9\n"), 5), "tasks: undone without the typing before it")
        key(d, "Ctrl+Z")
        check(until(lambda: not d.dirty, 5) and d.text().startswith("- [ ] caf"), "tasks: with the editor open, Ctrl+Z then undoes the typing")
        settled(d)
        w.set_editing(False)
        pause(0.4)   # the page gets its new width
        tick(d, "caf\u00e9")
        until(lambda: d.dirty, 5)
        settled(d)
        tick(d, "b")
        until(lambda: "[ ] b" in d.text(), 5)
        w.save()
        saved = Path(d.path).read_bytes()
        check(saved == raw.replace(b"[ ] caf", b"[x] caf").replace(b"[X] b", b"[ ] b") and not d.dirty,
              "tasks: saved with nothing else changed: %r" % saved)
        settled(d)
        tick(d, "b")
        until(lambda: d.dirty, 5)
        write("boxes-crlf.md", b"- [ ] other\r\n")
        w.poll()
        check(d.disk_newer and d.dirty, "tasks: a newer file on disk is noticed, not loaded over the tick")
        d.load(d.path)
        check(until(lambda: on(d, "other") is False, 5), "tasks: reload")
        w.close_doc(d)

        # ---- the editor was used, then hidden: Ctrl+Z in the preview must not change what nobody sees
        d = open_md("boxes-typed.md", "- [ ] a\n")
        w.set_editing(True)
        insert(d, "typed\n\n")
        w.set_editing(False)
        pause(0.4)
        settled(d)
        tick(d, "a")
        until(lambda: "[x]" in d.text(), 5)
        settled(d)
        for _ in range(3):
            key(d, "Ctrl+Z")
        pause(0.3)
        check(d.text() == "typed\n\n- [ ] a\n", "tasks: without the editor Ctrl+Z only undoes ticks")
        close(d)

        # ---- "[x]" that turns into a link, and one that can't be opened
        d = open_md("boxes-link.md", "- [ ] a\n- [ ] b\n\n[x]: http://x.invalid\n")
        tick(d, "a")
        check(until(lambda: ask(d, "return T.all().length") == 1, 5) and d.text().startswith("- [x] a"),
              "tasks: a tick that makes another text of it is rendered")
        close(d)
        with patch.object(w, "message", lambda *a: None):
            d = w.open_path(os.path.join(folder, "no-such\n- [ ] file.md"))
            until(lambda: d.reading_ready)
            check(d.load_failed and js(d, "return [MDT.key, document.querySelectorAll('input:enabled').length]") == ["", 0],
                  "tasks: no boxes in an error message")
            w.close_doc(d)

        large_checks(w, M, check, until, js, open_md, ask, tick, on, settled, key, insert, close, pause)

        # ---- on paper
        d = open_md("boxes-print.md", "- [ ] a\n- [x] b\n")
        state = "return T.all().map(function (b) { return b.disabled; })"
        ask(d, "window.dispatchEvent(new Event('beforeprint')); return 1")
        paper = ask(d, state)
        ask(d, "window.dispatchEvent(new Event('afterprint')); return 1")
        check(paper == [True, True] and ask(d, state) == [False, False], "tasks: printed as before")
        ask(d, "window.addEventListener('beforeprint', function () { window.paper = T.all()[0].disabled; }); return 1")
        w.write_pdf(d, os.path.join(folder, "boxes.pdf"))
        check(until(lambda: not w.print_job, 20) and js(d, "return window.paper") is True and ask(d, state) == [False, False],
              "tasks: also in a PDF")
        w.close_doc(d)
    finally:
        w.set_editing(False)
        w.select(before)


def large_checks(w, M, check, until, js, open_md, ask, tick, on, settled, key, insert, close, pause):
    text = "\n\n".join("# Part %d\n\n- [ ] task %d\n- [ ] again" % (n, n) for n in range(12)) + "\n\n[^1]: note\n\n    - [ ] in note\n\nx[^1]\n"
    with patch.object(M, "LARGE_CHARS", 100), patch.object(M, "CHUNK_CHARS", 60):
        d = open_md("boxes-big.md", text)
        check(d.large and not d.ready and len(d.chunks) > 5, "large tasks: opened without the editor")
        check(ask(d, "return T.all().filter(function (b) { return b.disabled; }).length") == 1,
              "large tasks: only a footnote's box, whose line isn't known, can't be ticked")
        js(d, "document.querySelectorAll('section.mdchunk').forEach(function (s) { s.firstChild.mark = 1; }); window.scrollTo(0, 100); return 1")
        for n in (2, 3):
            tick(d, "task %d" % n)
        want = text.replace("[ ] task 2", "[x] task 2").replace("[ ] task 3", "[x] task 3")
        check(until(lambda: d.dirty and d.text() == want, 5), "large tasks: ticked")
        check(settled(d) and on(d, "task 2") is on(d, "task 3") is True and "\n".join(d.chunks) == want, "large tasks: the page follows")
        kept = js(d, "return [[...document.querySelectorAll('section.mdchunk')].every(function (s) { return s.firstChild.mark; }), scrollY]")
        check(kept == [True, 100], "large tasks: no part is laid out again: %r" % kept)
        key(d, "Ctrl+Z")
        check(until(lambda: "[ ] task 3" in d.text(), 5) and settled(d) and on(d, "task 3") is False, "large tasks: undone")
        tick(d, "task 3")
        until(lambda: "[x] task 3" in d.text(), 5)
        key(d, "Ctrl+Z")   # before the page has it
        check(until(lambda: "[ ] task 3" in d.text() and on(d, "task 3") is False, 5) and settled(d) and on(d, "task 3") is False,
              "large tasks: undone at once")
        insert(d, "# New\n\n- [ ] first\n\n")
        settled(d)
        want = d.text().replace("[ ] task 7", "[x] task 7")
        check(tick(d, "task 7") and until(lambda: d.text() == want, 5), "large tasks: ticked on the line it has after an edit")
        check(settled(d) and on(d, "task 7") is True, "large tasks: the page follows that, too")
        close(d)
