"""Checks shared by the GTK and Qt window suites: ticks in large files. Nothing is rendered or laid out again, marks, comments,
the outline and the places for scrolling stay, and boxes in footnotes work. Arguments: see checkbox_checks.py."""
import os
import time
from pathlib import Path
from unittest.mock import patch

from checkbox_checks import FIND
from comment_wiring_checks import Comments

TEXT = ("---\ntitle: Large\n---\n\n# Start\n\nSee [^late] and [^two].\n\n"
        + "\n\n".join("## Part %d\n\nWords of part %d.\n\n- [ ] task %d\n- [x] done %d\n\n```\n- [ ] code %d\n```" % (n, n, n, n, n) for n in range(14))
        + "\n\n[^two]: Second\n\n    - [ ] note two\n    - [x] note ready\n\nText between.\n\n[^late]: First\n\n    1. [ ] note late\n\nEnd.\n")
# what is on the page, without what the window adds, and the state of each box
PAGE = ("return [...document.querySelectorAll('section.mdchunk')].map(function (s) { var c = s.cloneNode(true);"
        " c.querySelectorAll('.btn-copy').forEach(function (b) { b.remove(); });"
        " c.querySelectorAll('.mdnew').forEach(function (b) { b.classList.remove('mdnew'); if (!b.className) b.removeAttribute('class'); });"
        " return c.innerHTML.replace(/ checked=\"\"/g, ''); }).join('\\n').replace(/\\n+/g, '\\n')"
        " + [...document.querySelectorAll('input')].map(function (b) { return b.checked; })")


def large_tick_checks(w, M, folder, check, until, js, click, key, insert, undo):
    before, now = w.doc, [time.time()]
    path = os.path.join(folder, "large-ticks.md")

    def write(text):
        Path(path).write_text(text, encoding="utf-8")
        now[0] += 5
        os.utime(path, (now[0], now[0]))

    def ask(code):
        return js(d, FIND + code)

    def tick(name):
        # not at the edge, where the bars of the window lie over it
        click(d, *ask("var b = T.box('%s'), y = T.spot(b)[1]; if (y > innerHeight - 100) b.scrollIntoView({block: 'center'});"
                      " return T.spot(b)" % name))

    def on(name):
        return ask("return T.box('%s').checked" % name)

    def settled():
        return until(lambda: js(d, "return MDT.key") == M.text_key(d.current_text()) and not d.preview_busy(), 15)

    def ticked(old, new, name):
        """Click on a box: only that character changes, and the page follows."""
        want = d.current_text().replace(old, new)
        tick(name)
        return until(lambda: d.current_text() == want, 5) and settled() and on(name) is ("[x]" in new)

    w.set_editing(False)
    write(TEXT)
    with patch.object(M, "LARGE_CHARS", 1000), patch.object(M, "CHUNK_CHARS", 100):
        try:
            d = w.open_path(path)
            until(lambda: d.reading_ready and js(d, "return !!MDT.key") is True, 20)
            check(d.large and len(d.chunks) > 8, "large ticks: opened in %d pieces" % len(d.chunks))
            check(ask("return T.all().filter(function (b) { return b.disabled; }).length") == 0, "large ticks: every box can be ticked")

            # ---- news and a comment first, to see that they stay
            write(TEXT.replace("Words of part 3.", "Other words of part 3."))
            w.poll()
            check(until(lambda: js(d, "return document.querySelectorAll('.mdnew').length") == 1, 10) and settled(), "large ticks: news is marked")
            Comments(M, check, until, js).add(d, "Words of part 5.", "why?")
            text, rows = d.current_text(), list(d.headings)
            js(d, "document.querySelectorAll('section.mdchunk').forEach(function (s) { s.firstChild.mark = 1; }); return 1")
            ask("T.spot(T.box('task 3')); window.AT = scrollY; window.OLD = mdPoints(); return 1")
            with patch.object(M, "render_body", wraps=M.render_body) as body:
                check(ticked("[ ] task 3", "[x] task 3", "task 3"), "large ticks: ticked")
                check(not body.call_count, "large ticks: nothing is rendered again")
            kept = js(d, "return [[...document.querySelectorAll('section.mdchunk')].every(function (s) { return s.firstChild.mark; }),"
                         " scrollY === AT, mdPoints() === OLD]")
            check(kept == [True, True, True], "large ticks: nothing moves, and the places for scrolling stay: %r" % kept)
            same = js(d, "var a = JSON.stringify(mdPoints()); MD.anchors = MD.pts = null; return a === JSON.stringify(mdPoints())")
            check(same is True, "large ticks: they are the right ones")
            marked = js(d, "return [document.querySelectorAll('.mdnew').length, MDN.list.map(function (c) { return [c.quote, c.stale]; }),"
                           " MDN.marks.length]")
            check(marked == [1, [["Words of part 5.", False]], 1], "large ticks: news and comments stay marked: %r" % marked)
            check(list(d.headings) == rows and len(rows) == 15, "large ticks: the outline is the same")
            key(d, "Ctrl+Z")
            check(until(lambda: d.current_text() == text, 5) and settled() and on("task 3") is False, "large ticks: Ctrl+Z")
            key(d, "Ctrl+Shift+Z")
            check(until(lambda: "[x] task 3" in d.current_text(), 5) and settled() and on("task 3") is True, "large ticks: Ctrl+Shift+Z")

            # ---- footnotes
            check(ticked("[ ] note two", "[x] note two", "note two") and ticked("[ ] note late", "[x] note late", "note late")
                  and ticked("[x] note ready", "[ ] note ready", "note ready"), "large ticks: boxes in footnotes")
            check(js(d, "return [...document.querySelectorAll('section.mdchunk')].every(function (s) { return s.firstChild.mark; })") is True,
                  "large ticks: nothing is laid out again for those")
            key(d, "Ctrl+Z")
            check(until(lambda: "[x] note ready" in d.current_text(), 5) and settled() and on("note ready") is True,
                  "large ticks: Ctrl+Z in a footnote")
            spot = ask("return T.spot(T.box('note late'))")
            insert(d, "x")   # before the front matter: none any more
            insert(d, "One more line.\n\n")
            text = d.current_text()
            click(d, *spot)
            until(lambda: False, .3)
            check(d.current_text() == text and settled() and on("note late") is True,
                  "large ticks: a page from before an edit changes no footnote")
            check(ticked("[x] note late", "[ ] note late", "note late"), "large ticks: the footnote's box is on its new line")
            note = "[^two]: Second\n\n    - [x] note two\n    - [x] note ready\n\n"
            text = d.current_text()
            check(text.count(note) == 1, "large ticks: the footnote is there")
            d.replace_text("[^new]: n\n\nOne[^new][^two] more.\n\n" + note + text.replace(note, ""))   # moved, and other numbers
            d.update_large()
            settled()
            check(ticked("[x] note two", "[ ] note two", "note two") and ticked("[ ] note late", "[x] note late", "note late"),
                  "large ticks: after a footnote was moved")

            # ---- the page is what a new one would be
            shown = js(d, PAGE)
            d.start_render(d.current_text())
            until(lambda: not d.streaming, 20)
            settled()
            fresh = js(d, PAGE)
            check(len(fresh) > 3000 and fresh == shown, "large ticks: after all this the page is as a new one")

            # ---- with the editor
            w.set_editing(True)
            until(lambda: False, .4)
            check(ticked("[ ] task 9", "[x] task 9", "task 9") and ticked("[x] done 2", "[ ] done 2", "done 2"),
                  "large ticks: beside the editor")
            for _ in range(20):
                if d.dirty:
                    undo(d)
            check(d.current_text() == TEXT.replace("Words of part 3.", "Other words of part 3.") and settled(),
                  "large ticks: all of it can be undone")
        finally:
            w.set_editing(False)
            w.change_comments(d.comment_key, ("delete", {c.id for c in d.comments}), d)
            with patch.object(w, "confirm_discard", lambda d: True):
                w.close_doc(d)
            w.select(before)
    cover_checks(w, M, folder, check, until, js, click)


def cover_checks(w, M, folder, check, until, js, click):
    """Words over a box that let the click through: also when the style isn't their own."""
    words = '<b style="position:absolute;left:0;top:0;background:#fff">click here to go on, please</b>'
    lay = '<div %s style="position:relative;height:0;%s">' + words + "</div>\n\n- [ ] hidden\n"
    for name, text in {"from an element around it": lay % ("", "pointer-events:none"),
                       "from a style sheet": "<style>.over { pointer-events:none }</style>\n\n" + lay % ('class="over"', ""),
                       "with an escape in it": lay % ("", "pointer-\\65vents:none"),
                       "inert": lay % ("inert", ""),
                       "inert, by its style": lay % ("", "interactivity:inert")}.items():
        path = os.path.join(folder, "over-%d.md" % len(name))
        Path(path).write_text("# T\n\n" + text, encoding="utf-8")
        d = w.open_path(path)
        until(lambda: d.reading_ready and js(d, "return !!MDT.key") is True, 20)
        x, y = js(d, FIND + "return T.spot(T.box('hidden'))")
        there = js(d, "var b = document.querySelector('article b'), r = b.getBoundingClientRect(); return [getComputedStyle(b).pointerEvents,"
                      " r.left <= %f && r.right >= %f && r.top <= %f && r.bottom >= %f]" % (x, x, y, y))
        click(d, x, y)
        until(lambda: d.dirty, .5)
        check(there == ["auto" if "inert" in name else "none", True] and not d.dirty, "covered box: %s %r" % (name, there))
        with patch.object(w, "confirm_discard", lambda d: True):
            w.close_doc(d)
