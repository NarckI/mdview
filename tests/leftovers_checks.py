"""Checks shared by the GTK and Qt window suites: slow expressions in both find bars, deep lists, tags that are never closed,
drawn fences in quotes, and text laid over a task box."""
import os
import time
from unittest.mock import patch

F = "```"
SLOW = r".*.*.*x$"   # WebKit gives up on (a+)+$ by itself, but not on this
TEXT = "# Slow\n\n" + "a" * 6000 + "b\n\nlast paragraph, ab\n"


def set_find(w, text, regex=False):
    """Type in the find bar."""
    gtk = hasattr(w.regex_chk, "set_active")
    w.find_entry.set_text("") if gtk else w.find_entry.setText("")
    w.regex_chk.set_active(regex) if gtk else w.regex_chk.setChecked(regex)
    w.find_entry.set_text(text) if gtk else w.find_entry.setText(text)


def label(w):
    return w.count_lbl.get_text() if hasattr(w.count_lbl, "get_text") else w.count_lbl.text()


def leftovers_checks(w, M, folder, check, until, js, insert):
    editing = w.editing()
    w.set_editing(False)

    def open_md(name, text):
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        d = w.open_path(path)
        until(lambda: d.reading_ready, 20)
        return d

    def close(d):
        with patch.object(w, "confirm_discard", lambda d: True):
            w.close_doc(d)

    # ---- find: an expression that never ends
    with patch.object(M, "FIND_SECONDS", 1):
        d = open_md("slow.md", TEXT)
        w.open_find()
        set_find(w, "a+b", True)
        check(until(lambda: label(w) == "1 of 2", 5), "slow find: a harmless expression: " + label(w))
        set_find(w, SLOW, True)
        began = time.monotonic()
        check(until(lambda: label(w) == M.SLOW_FIND, 15), "slow find: the preview's search is stopped (%s, %.1f s)" % (label(w), time.monotonic() - began))
        check(until(lambda: d.reading_ready, 15) and js(d, "return document.querySelector('h1').textContent") == "Slow",
              "slow find: the page is shown again")
        until(lambda: False, 1.5)
        check(d.reading_ready and label(w) == M.SLOW_FIND, "slow find: and not searched again")
        check(not d.crashed, "slow find: doesn't count as a crash")
        set_find(w, "a+b", True)
        check(until(lambda: label(w) == "1 of 2", 5), "slow find: the next expression works: " + label(w))
        set_find(w, SLOW, True)
        check(until(lambda: label(w) == M.SLOW_FIND, 15) and until(lambda: d.reading_ready, 15), "slow find: a second time in a row")
        set_find(w, "last (paragraph")
        set_find(w, "last paragraph")
        check(until(lambda: label(w) == "1 of 1", 5), "slow find: plain text still works: " + label(w))

        w.set_editing(True)
        until(lambda: d.ready, 5)
        insert(d, "typed ")
        began = time.monotonic()
        set_find(w, "(a+)+$", True)
        until(lambda: label(w) == M.SLOW_FIND, 5)
        took = time.monotonic() - began
        check(label(w) == M.SLOW_FIND and took < 5, "slow find: the editor's search is stopped (%s, %.1f s)" % (label(w), took))
        began = time.monotonic()
        w.find_step(False)
        w.replace_all()
        w.replace_current()
        check(time.monotonic() - began < .9 and d.text() == "typed " + TEXT and d.dirty,
              "slow find: the text and its changes are still there")
        insert(d, "more ")
        until(lambda: False, .3)
        check(label(w) == M.SLOW_FIND, "slow find: typing goes on without another search")
        set_find(w, "a+b", True)
        check(until(lambda: label(w) == "2 found", 5), "slow find: a harmless one in the editor: " + label(w))
        # The same one again, once the text it was slow in is gone
        set_find(w, "(a+)+$", True)
        check(until(lambda: label(w) == M.SLOW_FIND, 5), "slow find: stopped again")
        with patch.object(M, "find_spans", lambda *a: [(0, 1)]):
            set_find(w, "a+b", True)
            set_find(w, "(a+)+$", True)
            check(until(lambda: label(w) != M.SLOW_FIND, 5), "slow find: tried again after another expression: " + label(w))
        set_find(w, "")
        w.close_find()
        w.set_editing(False)
        close(d)

        # a tab that is closed while its page searches: the others go on, and nothing is asked of the closed one
        other = open_md("other.md", "# Other\n\nab\n")
        d = open_md("slow2.md", TEXT)
        w.open_find()
        set_find(w, SLOW, True)
        until(lambda: d.find_timer, 5)
        check(d.find_timer is not None, "slow find: the page tells that it begins")
        close(d)
        until(lambda: False, 2)
        check(d.find_timer is None and d not in w.docs, "slow find: a tab closed in the middle of it")
        w.select(other)
        set_find(w, "ab")
        check(until(lambda: label(w) == "1 of 1", 5) and js(other, "return document.querySelector('h1').textContent") == "Other",
              "slow find: the other tab still works: " + label(w))
        set_find(w, "")
        w.close_find()
        close(other)

    # ---- nothing disappears
    seen = "var w = document.createTreeWalker(document.querySelector('article'), NodeFilter.SHOW_TEXT), n, r; while ((n = w.nextNode())) " \
           "if (n.nodeValue.indexOf('%s') >= 0) { r = document.createRange(); r.selectNode(n); return r.getBoundingClientRect().height > 0; } return null"
    for name, tag in (("details", "<details>\n<summary>More</summary>"), ("object", "<object data=x>"), ("button", "<button>"),
                      ("dialog", "<dialog>"), ("video", "<video controls>")):
        d = open_md(name + ".md", "Before.\n\n%s\n\nInside **bold**.\n\n## Below\n\nlastword\n" % tag)
        check(until(lambda: js(d, seen % "lastword") is True, 5), "unclosed <%s>: what follows is shown" % name)
        check(js(d, "return document.querySelector('h2').id + document.querySelector('strong').textContent + mdSynced()") == "belowboldtrue",
              "unclosed <%s>: as Markdown" % name)
        close(d)
    d = open_md("deep.md", "\n".join("  " * n + "- item%d" % n for n in range(400)) + "\n\nlastword\n")
    check(until(lambda: js(d, seen % "item399") is True and js(d, seen % "lastword") is True, 10), "a list 400 deep is shown")
    close(d)

    # ---- fences in quotes, indented headings
    d = open_md("quoted.md", f"> a\n>\n> {F}mermaid\n> graph TD; A-->B\n> {F}\n>\n> {F}math\n> x^2\n> {F}\n\n  ## Indented\n\ntext\n")
    check(until(lambda: js(d, "return !!document.querySelector('blockquote .mermaid-block svg') && !!document.querySelector('blockquote .math-block .katex')")
                is True, 30), "a diagram and a formula in a quote are drawn")
    check([(row[1], row[3]) for row in d.headings] == [("Indented", 10)], "an indented heading is in the outline: %s" % (d.headings,))
    close(d)
    w.set_editing(editing)


def covered_box_checks(w, M, folder, check, until, js, click):
    """Needs a window that takes real clicks."""
    path = os.path.join(folder, "covered.md")
    cover = '<div style="position:relative;height:0"><b id="lure" style="position:absolute;left:0;top:%s;%s">click here to go on, please</b></div>\n\n'
    text = "# T\n\n" + cover % ("0", "pointer-events:none!important;background:#fff") + "- [ ] hidden\n- [ ] open\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    d = w.open_path(path)
    until(lambda: d.reading_ready and js(d, "return !!MDT.key") is True, 20)

    def spot(n):
        return js(d, "var r = [...document.querySelectorAll('input.task')][%d].getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]" % n)
    x, y = spot(0)
    over = js(d, "var r = document.getElementById('lure').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]")
    check(over[0] <= x <= over[2] and over[1] <= y <= over[3], "covered box: the words are over the box: %s %s" % ((x, y), over))
    click(d, x, y)
    until(lambda: False, .5)
    check(d.text() == text and not d.dirty, "covered box: a click on the words doesn't tick it")
    check(js(d, "return document.getElementById('lure').getAttribute('style')").replace(" ", "").count("pointer-events:none!important") == 1,
          "covered box: the page's styles are as before")
    click(d, *spot(1))
    check(until(lambda: d.text() == text.replace("[ ] open", "[x] open"), 5), "covered box: the one beside it can be ticked")
    with patch.object(w, "confirm_discard", lambda d: True):
        w.close_doc(d)
