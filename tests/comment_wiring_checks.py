"""Checks shared by the GTK and Qt window suites: comments on passages from the page to the disk and back. The real page
talks to the real window here; what the page draws is checked by comment_checks.py."""
import functools
import io
import json
import os
import re
import stat
import sys
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

PLAN = """# Plan

Intro to the plan.

Install the server on the new machine.

- buy milk
- call the bank

The old server stays up for a month.[^why]

## Risks

Nobody knows the password.

""" + "".join("Paragraph %d.\n\n" % i for i in range(40)) + "[^why]: Because people\n    are slow.\n"
SHOWN = "return MDN.list.map(c => [c.line, c.note, c.stale])"
CARD = "return MDN.card ? MDN.card.text.value : null"


class Comments:
    """What the user does in the page, and what is stored."""
    def __init__(self, M, check, until, js):
        self.M, self.check, self.until, self.js = M, check, until, js
        self.store = Path(M.CommentStore().path)

    def ask(self, d, code, want, sec=10):
        ok = self.until(lambda: self.js(d, code) == want, sec)
        if not ok:
            print("     got", self.js(d, code), "want", want, "for", code)
        return ok

    def ready(self, d, sec=10):
        return self.until(lambda: d.reading_ready and self.js(d, "return !!document.querySelector('article *') && MDN.page > 0") is True, sec)

    def select(self, d, text):
        self.check(self.js(d, "var q = " + json.dumps(text) + ", n, i, w = document.createTreeWalker(document.querySelector('article'),"
                   " NodeFilter.SHOW_TEXT); while ((n = w.nextNode())) if ((i = n.nodeValue.indexOf(q)) >= 0) {"
                   " getSelection().setBaseAndExtent(n, i, n, i + q.length); return 1; }") == 1, "selected: " + text)

    def write(self, d, text, note):
        """Select a passage, open the card, type."""
        self.select(d, text)
        d.new_comment()
        self.ask(d, CARD, "")
        self.type(d, note)

    def type(self, d, note):
        self.js(d, "MDN.card.text.value = %s; MDN.card.text.dispatchEvent(new Event('input')); return 1" % json.dumps(note))
        self.until(lambda: d.draft and d.draft.note == note)

    def save(self, d):
        self.js(d, "MDN.card.save.click(); return 1")
        return self.ask(d, CARD, None)

    def add(self, d, text, note):
        self.write(d, text, note)
        return self.save(d)

    def stored(self, path):
        """[(line, note, stale)] in comments.json."""
        return [(c.line, c.note, c.stale) for c in self.M.CommentStore().load(os.path.realpath(path))]


def rewrite(path, text):
    before = path.stat().st_mtime if path.exists() else 1e9
    path.write_text(text)
    os.utime(path, (before + 5, before + 5))


def comment_wiring_checks(w, M, folder, check, until, js, ui):
    """ui: insert(doc, text) types at the start, undo(doc), clipboard()."""
    before, on = w.doc, Comments(M, check, until, js)
    path, other = Path(folder, "agent plan.md"), Path(folder, "other plan.md")
    path.write_text(PLAN)
    other.write_text("# Other\n\nAnother file.\n")
    lines = PLAN.split("\n")
    server, milk = lines.index("Install the server on the new machine."), lines.index("- buy milk")
    w.open_path(str(path))
    d = w.doc
    on.ready(d)

    # ---- to the disk
    check(on.add(d, "the server", "Which one?") and on.stored(path) == [(server, "Which one?", False)], "a saved comment is on disk at once")
    check(sys.platform == "win32" or stat.S_IMODE(on.store.stat().st_mode) == 0o600, "comments.json is private")
    on.add(d, "Because people", "Which people?")
    c = d.comments[1]
    check((c.fn, c.line, c.end, c.source) == ("why", len(lines) - 3, len(lines) - 1, "[^why]: Because people\n    are slow."),
          "a comment in a footnote has the lines of the footnote: %r" % (c,))
    js(d, "mdNoteShow(MDN.list[1].id, false); return 1")
    until(lambda: d.draft and d.draft.id)
    on.type(d, "Who?")
    check(on.save(d) and on.stored(path)[1][1] == "Who?", "an edited note is stored")
    js(d, "mdNoteShow(MDN.list[1].id, false); return 1")
    until(lambda: d.draft and d.draft.id)
    js(d, "MDN.card.del.click(); return 1")
    check(on.ask(d, SHOWN, [[server, "Which one?", False]]) and len(on.stored(path)) == 1 and d.draft is None, "Delete removes it")

    # ---- the longest message there can be
    longest = json.dumps({"op": "add", "line": server, "end": server + 1, "quote": "\u20ac\"\n" * 6600, "note": "\u20ac'\n\\" * 2499 + "end"})
    js(d, "mdNotePost(%s); return 1" % longest)
    check(until(lambda: len(d.comments) == 2) and d.comments[1].note == json.loads(longest)["note"]
          and d.comments[1].quote == json.loads(longest)["quote"], "a very long comment arrives whole")
    js(d, "mdNotePost({op: 'delete', id: %d}); return 1" % d.comments[-1].id)
    until(lambda: len(d.comments) == 1)

    # ---- the text changes while a comment is being written
    on.write(d, "buy milk", "half a tho")
    js(d, "MDN.card.text.setSelectionRange(2, 5); return 1")
    longer = PLAN.replace("Intro to the plan.", "Intro to the plan.\n\nWritten by the agent.\n\nMore of it.")
    rewrite(path, longer)
    w.poll()
    check(until(lambda: "by the agent" in js(d, "return document.querySelector('article').textContent"))
          and on.ask(d, "return [MDN.card.text.value, MDN.card.text.selectionStart, MDN.card.text.selectionEnd, MDN.card.c.line]",
                     ["half a tho", 2, 5, milk + 4]), "a rewrite by the agent leaves the card, its text and caret alone")
    check(on.ask(d, SHOWN, [[server + 4, "Which one?", False]]) and on.stored(path) == [(server + 4, "Which one?", False)],
          "and the other comments follow their passages")
    on.type(d, "half a thought")
    check(on.save(d) and on.stored(path)[1] == (milk + 4, "half a thought", False), "it is saved where its passage is now")

    ui.insert(d, "mine\n\n")
    check(on.ask(d, SHOWN, [[server + 6, "Which one?", False], [milk + 6, "half a thought", False]]), "comments follow typing")
    check(on.stored(path)[0][0] == server + 4, "places in unsaved text aren't stored")
    ui.undo(d)
    check(on.ask(d, SHOWN, [[server + 4, "Which one?", False], [milk + 4, "half a thought", False]]), "and undo")
    ui.insert(d, "mine\n\n")
    on.ask(d, SHOWN, [[server + 6, "Which one?", False], [milk + 6, "half a thought", False]])
    w.actions["copy_comments"]()
    text = ui.clipboard()
    check(text == M.comments_prompt(str(path), d.comments, True) and "aren't saved" in text and "Line %d:" % (server + 7) in text,
          "the prompt of a tab with unsaved edits counts and mentions them")
    w.actions["reload"]()
    check(on.ask(d, SHOWN, [[server + 4, "Which one?", False], [milk + 4, "half a thought", False]]), "and Reload, which drops the edits")
    w.actions["copy_comments"]()
    check(ui.clipboard() == M.comments_prompt(str(path), d.comments) and "aren't saved" not in ui.clipboard(), "Copy as prompt")
    check(on.ask(d, "return MDN.toast.textContent", "2 comments copied"), "and it says so")

    on.write(d, "the password", "unfinished")
    good = [(server + 4, "Which one?", False), (milk + 4, "half a thought", False)]
    rewrite(path, "")
    w.poll()
    check(on.ask(d, SHOWN, [[line, note, True] for line, note, _ in good]) and on.stored(path) == good, "an empty file, while it is being written, loses nothing")
    rewrite(path, longer[:40])
    w.poll()
    on.ask(d, "return document.querySelector('article').textContent.includes('Intro')", True)
    with patch.object(M, "read_doc", side_effect=PermissionError("busy")):
        rewrite(path, longer)
        w.poll()
        check(d.load_failed and on.ask(d, CARD, "unfinished"), "a file that can't be read keeps the card open")
        w.actions["copy_comments"]()
        check("Which one?" in ui.clipboard() and "Cannot open" not in d.comments[0].source, "and its comments can still be copied")
    w.poll()
    check(on.ask(d, SHOWN, [list(c) for c in good]) and on.stored(path) == good, "afterwards every comment is back at its passage")
    check(d.draft.note == "unfinished" and not d.draft.stale and longer.split("\n")[d.draft.line] == "Nobody knows the password.",
          "and the draft, too")

    # ---- elsewhere and back
    js(d, "var t = MDN.card.text; t.value = 'unfinished!'; t.dispatchEvent(new Event('input')); return 1")   # no time to post it
    d.navigate(str(other))
    check(on.ready(d) and on.ask(d, SHOWN, []) and js(d, CARD) is None and not d.comments, "another file in the tab has its own comments")
    on.add(d, "Another", "For the other file")
    d.go(True)
    check(on.ready(d) and on.ask(d, SHOWN, [list(c) for c in good]) and on.ask(d, CARD, "unfinished!"),
          "back again: the comments and the draft up to the last key are there")
    with patch.object(w, "confirm_discard", return_value=True):
        w.close_doc(d)
    w.actions["reopen_tab"]()
    d = w.doc
    check(d.path == str(path) and on.ready(d) and on.ask(d, SHOWN, [list(c) for c in good]) and on.ask(d, CARD, "unfinished!"),
          "a closed tab comes back with its comments and draft")
    js(d, "[...MDN.ui.querySelectorAll('.md-note-keys button')][1].click(); return 1")
    check(until(lambda: d.draft is None), "Cancel drops the draft")

    # ---- a new window: a restart, and two windows at the same time
    second = type(w)()
    e = second.open_path(str(path))
    check(on.ready(e) and on.ask(e, SHOWN, [list(c) for c in good]), "another window (or the next start) shows the stored comments")
    on.add(e, "the password", "From the second window")
    on.add(d, "Paragraph 3.", "From the first")   # before it looked at the store
    check([c[1] for c in on.stored(path)] == ["Which one?", "half a thought", "From the second window", "From the first"]
          and on.ask(d, "return MDN.list.length", 4), "two windows add to the same list")
    second.poll()
    check(on.ask(e, "return MDN.list.length", 4) and len({c.id for c in e.comments}) == 4, "and each shows what the other one did")
    ids = [c.id for c in d.comments]
    js(e, "mdNotePost({op: 'delete', id: %d}); return 1" % ids[2])
    js(d, "mdNotePost({op: 'edit', id: %d, note: 'Changed'}); return 1" % ids[3])
    check(until(lambda: [c[1] for c in on.stored(path)] == ["Which one?", "half a thought", "Changed"]), "a delete and an edit both count")
    js(d, "mdNoteShow(%d, false); return 1" % ids[1])
    until(lambda: d.draft and d.draft.id)
    on.type(d, "half a thought, longer")
    js(e, "mdNotePost({op: 'delete', id: %d}); return 1" % ids[1])
    until(lambda: len(on.stored(path)) == 2)
    w.poll()
    check(on.ask(d, "return MDN.list.length", 2) and on.ask(d, CARD, "half a thought, longer"), "removed over there while it is edited here: the card stays")
    check(on.save(d) and on.stored(path)[-1] == (milk + 4, "half a thought, longer", False), "and Save brings it back")
    with patch.object(w, "sync_comments"):   # its timer could show the new one before the question
        on.add(e, "Paragraph 5.", "Not seen by the first window")
        with patch.object(w, "ask", return_value=False) as ask:
            js(d, "MDN.bar.lastChild.click(); return 1")
            check(until(lambda: ask.called) and ask.call_args.args[4] is True and "all 3 comments" in ask.call_args.args[0]
                  and len(on.stored(path)) == 4, "Remove all asks first, and Cancel is the default")
        with patch.object(w, "ask", return_value=True):
            w.clear_comments()
    check([c[1] for c in on.stored(path)] == ["Not seen by the first window"], "it only removes what was on the screen")
    w.poll()
    second.poll()
    check(on.ask(d, "return MDN.list.length", 1) and on.ask(e, "return MDN.list.length", 1), "both windows agree again")
    ui.close_window(second)

    # ---- trouble
    messages = []
    with patch.object(w, "message", messages.append), patch.object(M, "write_atomic", side_effect=OSError("disk full")):
        on.add(d, "Paragraph 6.", "No room")
        on.write(d, "Paragraph 7.", "for this one")
        on.save(d)
        check(until(lambda: messages) and len(messages) == 1 and "Could not save your comments" in messages[0]
              and on.ask(d, "return MDN.list.length", 3), "a full disk is reported once, and the comments stay")
        w.poll()
        with patch.object(w, "confirm_discard", return_value=True):
            w.close_doc(d)
        d = w.open_path(str(path))
        check(on.ready(d) and on.ask(d, "return MDN.list.length", 3), "also when the tab is closed and opened again")
        check(len(on.stored(path)) == 1, "nothing was stored")
    on.add(d, "Paragraph 8.", "Room again")
    check([c[1] for c in on.stored(path)] == ["Not seen by the first window", "No room", "for this one", "Room again"], "the next one stores them all")

    M.CommentStore().update(os.path.realpath(path), lambda cs: cs + [cs[0]._replace(id=n) for n in range(1, 197)])
    w.poll()
    on.ask(d, "return MDN.list.length", 200)
    with patch.object(w, "message", messages.append):
        messages.clear()
        on.write(d, "Paragraph 9.", "One too many")
        js(d, "MDN.card.save.click(); return 1")
        check(until(lambda: messages) and "200 comments" in messages[0] and on.ask(d, CARD, "One too many") and d.draft.note == "One too many"
              and len(on.stored(path)) == 200, "the 201st is refused and stays in the card")
    js(d, "[...MDN.ui.querySelectorAll('.md-note-keys button')][1].click(); return 1")
    until(lambda: d.draft is None)

    # ---- other things that forget what was read
    w.clear_recent()
    w.set_setting("mark_changes", False)
    w.set_setting("mark_changes", True)
    check(len(on.stored(path)) == 200 and len(d.comments) == 200, "Clear Recent and the marks preference leave the comments alone")
    w.actions["comment"]()
    with patch.object(w, "ask", return_value=True):
        w.clear_comments()
    w.clear_comments()
    check(on.ask(d, "return MDN.toast.textContent", "There are no comments to remove"), "Remove all without comments says so")
    check(on.ask(d, "return [MDN.list.length, !!MDN.bar]", [0, False]) and on.stored(path) == [] and
          [c[1] for c in on.stored(other)] == ["For the other file"], "Remove all leaves other files' comments")
    w.close_doc(d)

    # ---- untitled, then saved
    blank = w.new_blank()
    on.ready(w.doc)
    ui.insert(blank, "# Draft\n\nSome words here.\n")
    until(lambda: "Some words" in (js(blank, "return document.querySelector('article').textContent") or ""))
    size = on.store.stat().st_size
    on.add(blank, "Some words", "Which words?")
    on.write(blank, "Draft", "still writing")
    check(on.store.stat().st_size == size and on.ask(blank, SHOWN, [[2, "Which words?", False]]), "an untitled document's comments aren't stored")
    first, copy = Path(folder, "named now.md"), Path(folder, "copy of it.md")
    with patch.object(w, "ask_save_name", return_value=str(first)):
        w.save()
    check(on.stored(first) == [(2, "Which words?", False)], "they are when it gets a name")
    check(until(lambda: blank.reading_ready) and on.ask(blank, SHOWN, [[2, "Which words?", False]]) and on.ask(blank, CARD, "still writing"),
          "and the card is still open")
    on.save(blank)
    with patch.object(w, "ask_save_name", return_value=str(copy)):
        w.save_as()
    on.ready(blank)
    js(blank, "mdNotePost({op: 'delete', id: MDN.list[0].id}); return 1")
    check(until(lambda: len(on.stored(copy)) == 1) and len(on.stored(first)) == 2, "Save As copies them; the two files are separate after that")
    w.close_doc(blank)

    # ---- a large file
    big = Path(folder, "big plan.md")
    text = "\n".join("## Section %d\n\nText %d is here to make this file a large one, with enough words in every line.\n" % (i, i)
                     for i in range(13000))
    big.write_text(text)
    d = w.open_path(str(big))
    check(d.large and on.ready(d, 60) and until(lambda: not d.streaming, 60), "large file")
    on.add(d, "Text 9000", "In a large file")
    on.write(d, "Text 11000", "being written")
    rewrite(big, text.replace("Text 5 is", "New.\n\nText 5 was"))
    w.poll()
    line = text.split("\n").index("## Section 9000") + 2
    check(on.ask(d, SHOWN, [[line + 2, "In a large file", False]], 30) and on.stored(big) == [(line + 2, "In a large file", False)]
          and on.ask(d, "return MDN.card.text.value + ' ' + MDN.card.c.line", "being written %d" % (line + 2 + 2000 * 4)),
          "comments and draft in a large file follow a rewrite")
    check(on.ask(d, "return [...CSS.highlights.get('mdnote')].map(r => r.toString())", ["Text 9000"]), "and its mark is drawn")
    on.save(d)
    w.close_doc(d)
    w.select(before)


HIDDEN = [   # raw HTML with a SECRET that nobody sees between "Before" and "after"
    '<span style="display:none">SECRET</span>', '<span hidden>SECRET</span>', '<span style="visibility:hidden">SECRET</span>',
    '<span style="opacity:0">SECRET</span>', '<span style="font-size:0">SECRET</span>', '<span style="font-size:1px">SECRET</span>',
    '<span style="color:transparent">SECRET</span>', '<span style="color:rgba(0,0,0,0.02)">SECRET</span>',
    '<span style="color:#000;background:#000">SECRET</span>', '<span style="color:hsl(0 0% 40%);background:#666">SECRET</span>',
    '<span style="position:absolute;left:-9999px">SECRET</span>', '<span style="position:absolute;top:-9999px">SECRET</span>',
    '<span style="position:absolute;clip:rect(0,0,0,0)">SECRET</span>', '<span style="clip-path:inset(50%);display:inline-block">SECRET</span>',
    '<span style="display:inline-block;width:1px;height:1px;overflow:hidden">SECRET</span>',
    '<span style="display:inline-block;height:0;overflow:hidden">SECRET</span>',
    '<span style="display:inline-block;transform:scale(0)">SECRET</span>', '<span style="filter:opacity(0)">SECRET</span>',
    '<b style="display:none">x <i style="display:inline">SECRET</i></b>', '<datalist><option>SECRET</option></datalist>',
    '<video>SECRET</video>', '<canvas>SECRET</canvas>', '<button>SECRET</button>',
    '<span class="math-inline math-done" title="SECRET">10</span>', '<span class="math-inline">1<i hidden>0</i></span>',
    '<span class="mermaid-block mermaid-done">x<i hidden>SECRET</i></span>',
    '$10 % SECRET$', '$10\\phantom{SECRET}$', '$10\\phantom{\\text{СЕКРЕТ}}$', '$10\\def\\a{SECRET}$', '$10\\color{white}SECRET$',
]
VISIBLE = [   # looks a bit like it, but is seen
    '<span style="color:#888">OPEN</span>', '<span style="color:#fff;background:#24292f">OPEN</span>', '<sub>OPEN</sub>',
    '<span style="background:linear-gradient(red,blue);-webkit-background-clip:text;color:transparent">OPEN</span>',
    '<span style="overflow:hidden;display:inline-block">OPEN</span>', '<span class="hidden">OPEN</span>', '`OPEN`',
    '<span style="visibility:hidden"><b style="visibility:visible">OPEN</b></span>', '$OPEN_{ab}$', '==OPEN==',
]
HOSTILE = """# Hostile

""" + "".join("Before %d %s after.\n\n" % (i, html) for i, html in enumerate(HIDDEN + VISIBLE)) + """Above the box.

<details><summary>More</summary>

Inside the box.

</details>

Below the box.[^one]

Text between.[^two]

[^one]: First note text.

[^two]: Second note text
    in two lines.
"""


FORMULAS = [r"x_{ab}^2 + \frac{ab}{cd}", r"\mathrm{d}x \, \text{if } x > 0", r"\begin{cases} ab & x \\[2pt] cd & y \end{cases}",
            r"\operatorname{softmax}(z)", r"\begin{array}{cc} aa & bb \end{array}", r"\textcolor{red}{ab} + \color{blue} cd",
            r"\sqrt[ab]{x} \hspace{1em} \mathbb{RR} \mathcal{LM}", r"\overset{ab}{=} \underbrace{cd}_{\text{sum of it}}",
            r"5\% \quad 10\,\text{kg}", r"\text{слово 文字} = αβ", r"\lim_{xy \to \infty} \sin xy \tag{ab}"]
ORDINARY = """# Ordinary :rocket: \U0001f680

H<sub>2</sub>O, x<sup>2<sup>3</sup></sup>, <kbd>Ctrl</kbd>, ~~old~~, <small>small <small>print</small></small>, `code`, [link](x.md)[^n].

> quote with **bold**

[![Build](badge.svg)](https://example.com) \U0001f468\u200d\U0001f469\u200d\U0001f467 \u2705 text

Nearly <span style="color:#111">black</span> letters.

- [ ] open
- [x] done

| a | b |
|---|---|
| one | two |
| three | four |

```python
# comment
@deco
def go(x: int) -> str:
    'doc'
    return f"{x}" + 'y' * 0x1F  # end
```

```diff
- old
+ new
@@ 1,2 @@
```

```html
<!-- c --><a href="x" class='y'>&amp;</a> <script>let a = /r/g;</script>
```

""" + "".join("Formula %d: $%s$ end.\n\n" % x for x in enumerate(FORMULAS)) + "[^n]: The note.\n"


def comment_visible_checks(w, M, folder, check, until, js, zoom):
    """Ordinary text is never taken for hidden, whatever the theme, the zoom and the change marks. zoom(doc, factor)."""
    on, path, old = Comments(M, check, until, js), Path(folder, "ordinary.md"), w.theme
    path.write_text(ORDINARY)
    w.open_path(str(path))
    d = w.doc
    on.ready(d)
    until(lambda: js(d, "return !document.querySelector('.math-inline:not(.math-done)')"))
    lost = ("MDN.styles = new Map(); var out = [], t = document.createTreeWalker(document.querySelector('article'), NodeFilter.SHOW_TEXT), n, p;"
            " while ((n = t.nextNode())) { p = n.parentNode; if (/\\S/.test(n.nodeValue) && !p.closest('button, .katex')"
            " && !(mdNoteSeen(p) && mdNoteLaid(n))) out.push(n.nodeValue); } return out")
    w.set_theme("light")
    until(lambda: js(d, "return mdDark()") is False)
    js(d, "var p = [...document.querySelectorAll('article p')].find(p => p.textContent.startsWith('Nearly')), r = document.createRange();"
          " r.selectNodeContents(p); window.T1 = mdNotePick(r); return 1")
    for theme in ("dark", "light"):
        w.set_theme(theme)
        until(lambda: js(d, "return mdDark()") == (theme == "dark"))
        got = js(d, "MDN.styles = new Map(); var m = mdNoteFind(T1); return [T1.quote, m.range && m.range.toString()]")
        check(got == ["Nearly black letters."] * 2, "%s: a comment made in the light theme is found: %r" % (theme, got))
        for factor in (1, 0.5, 2.5):
            zoom(d, factor)
            for marks in ("[]", "[[0, 1000]]"):
                until(lambda: js(d, "mdChanges(%s); return document.querySelectorAll('.mdnew').length > 0" % marks) is (marks != "[]"), 3)
                got = js(d, lost)
                got = [x for x in got if (x, theme) != ("black", "dark")]   # that one can't be read
                check(got == [], "all text counts as seen: %s, zoom %s, change marks %s: %r" % (theme, factor, marks, got))
        zoom(d, 1)
        got = js(d, "return [...document.querySelectorAll('article .math-inline')].map(mdNoteSource)")
        check(got == ["$%s$" % x for x in FORMULAS], "%s: formulas are quoted as their source: %r" % (theme, got))
        js(d, "mdFind('one', 'i', 100); return 1")
        check(set(js(d, lost)) <= {"black"}, "%s: also what the search has marked" % theme)
        js(d, "mdFind('', '', 100); return 1")
    w.set_theme(old)
    w.close_doc(d)


def comment_hostile_checks(w, M, folder, check, until, js, ui):
    """Documents that hide text or get in the way of the page's script, and the moments in which something can get lost."""
    before, on = w.doc, Comments(M, check, until, js)
    path, other = Path(folder, "hostile.md"), Path(folder, "hostile other.md")
    path.write_text(HOSTILE)
    other.write_text("# Other\n\nAnother file.\n")
    w.open_path(str(path))
    d = w.doc
    on.ready(d)
    until(lambda: js(d, "return !document.querySelector('article > p > .math-inline:not(.math-done)')"))

    # ---- a quote has what is seen, and its passage is found again
    pick = ("var ps = [...document.querySelectorAll('article p')], a = ps.find(p => p.textContent.startsWith(%s)), b = ps.find(p =>"
            " p.textContent.startsWith(%s)), r = document.createRange(), c, m; r.setStart(a, 0); r.setEnd(b, b.childNodes.length);"
            " c = mdNotePick(r); m = c && mdNoteFind(c); return [c && c.quote, !!(m && m.range), c && c.nth]")
    for i, html in enumerate(HIDDEN + VISIBLE):
        name = json.dumps("Before %d " % i)
        quote, found, nth = js(d, pick % (name, name))
        seen = "OPEN" in quote if i >= len(HIDDEN) else not re.search("SECRET|СЕКРЕТ", quote)
        check(seen and quote.startswith("Before %d" % i) and quote.endswith("after.") and not nth,
              "%s: %s -> %r" % ("seen" if i >= len(HIDDEN) else "hidden", html, quote))
        check(found or re.search("-9999|1px;h|height:0|scale", html), "found again: " + html)   # else its block is outlined
    box = [pick % (json.dumps("Above the box"), json.dumps("Below the box")), "document.querySelector('details').open = %s;"]
    check(js(d, box[0])[:2] == ["Above the box.\nMore\nBelow the box.1", True], "a closed <details> isn't quoted: %r" % js(d, box[0]))
    check(js(d, box[1] % "true" + box[0])[:2] == ["Above the box.\nMore\nInside the box.\nBelow the box.1", True], "an open one is")
    js(d, box[1] % "true" + "return 1")
    on.add(d, "Inside the box", "What is in it?")
    marked = "mdNotePaint(); return MDN.marks.filter(m => m.range).map(m => m.range.toString())"
    check(js(d, marked) == ["Inside the box"] and js(d, box[1] % "false" + marked) == ["Inside the box"],
          "the mark in a <details> stays when it is closed")

    # ---- two footnotes
    js(d, "var a = document.getElementById('fn:one').querySelector('p').firstChild, b = document.getElementById('fn:two').querySelector('p').firstChild;"
          " getSelection().setBaseAndExtent(a, 0, b, 11); return 1")
    d.new_comment()
    on.ask(d, CARD, "")
    on.type(d, "Both?")
    on.save(d)
    c, lines = d.comments[-1], HOSTILE.split("\n")
    check((c.line, c.end) == (lines.index("[^one]: First note text."), len(lines) - 1) and "Second note" in c.quote,
          "a comment on two footnotes has the lines of both: %r" % (c,))
    check(any("Second note" in text for text in js(d, marked)), "and is marked")

    # ---- names that hide the browser's own
    names = js(d, "return Object.keys(DOM)")
    form = "<form>%s</form>" % "".join('<input name="%s">' % name for name in names if name not in ("tagName", "querySelectorAll"))
    images = "".join('<img name="%s">' % name for name in ("body", "createRange", "activeElement", "createTextNode", "compareDocumentPosition"))
    text = "# Names\n\n<div>Hello big %s world.</div>\n\n%s\n\nMore text here.\n" % (form, images)
    other.write_text(text)
    d = w.open_path(str(other)) or w.doc
    on.ready(d)
    check(js(d, "return document.querySelector('form').nextSibling.nodeName + document.body.nodeName") == "INPUTIMG", "the names are taken")
    check(on.add(d, "Hello big", "one") and on.add(d, "world", "two") and on.add(d, "More text", "three"), "comments work all the same")
    check(sorted(js(d, marked)) == ["Hello big", "More text", "world"], "and are marked: %r" % js(d, marked))
    js(d, "var a = document.querySelector('article'); getSelection().selectAllChildren(a); return 1")
    check("world" in js(d, "return mdNotePick(mdNoteSelected()).quote"), "the whole document can be selected")
    js(d, "mdNoteShow(MDN.list[1].id, true); mdNoteList(true); mdNoteClose(true); mdNoteList(false); return 1")
    w.close_doc(d)

    # ---- the last words before the tab closes or shows another file
    path.write_text(PLAN)
    other.write_text("# Other\n\nAnother file.\n")
    w.open_path(str(before.path)) if before.path else None
    d = next(x for x in w.docs if x.path == str(path))
    w.select(d)
    d.load(str(path))
    on.ready(d)
    until(lambda: js(d, "return document.querySelector('article').textContent.includes('buy milk')"))
    on.write(d, "buy milk", "first")
    now = "MDN.card.text.value = %s; MDN.card.text.dispatchEvent(new Event('input')); return 1"
    js(d, now % json.dumps("first and the last words"))
    d.navigate(str(other))
    on.ready(d)
    d.navigate(str(path))
    on.ready(d)
    check(on.ask(d, CARD, "first and the last words"), "following a link right after typing loses nothing")
    js(d, now % json.dumps("even more words"))
    w.open_path(str(other))
    w.close_doc(d)

    # ---- the same file in two tabs, both with a draft
    e = w.doc
    on.ready(e)
    d = w.open_path(str(path)) or w.doc
    on.ready(d)
    check(on.ask(d, CARD, "even more words"), "closing the tab right after typing loses nothing")
    e.navigate(str(path))
    on.ready(e)
    on.write(e, "call the bank", "from the second tab")
    w.open_path(str(before.path) if before.path else str(Path(folder, "hostile.md")))
    w.close_doc(d)
    w.close_doc(e)
    d = w.open_path(str(path)) or w.doc
    on.ready(d)
    check(on.ask(d, CARD, "from the second tab"), "one of two drafts comes back first")
    js(d, "MDN.card.save.click(); return 1")
    check(on.ask(d, CARD, "even more words"), "when it is saved, the other one opens")
    on.save(d)
    check(until(lambda: {"from the second tab", "even more words"} <= {note for _, note, _ in on.stored(path)}) and not w.comment_drafts,
          "both can be saved: %r" % on.stored(path))

    # ---- copying while a comment is being edited
    n = len(d.comments)
    js(d, "mdNoteShow(MDN.list[MDN.list.length - 1].id, false); return 1")
    until(lambda: d.draft and d.draft.id)
    on.type(d, "changed, not saved")
    d.copy_comments()
    check(on.ask(d, "return MDN.toast.textContent", "%d comments copied, without the change you haven't saved" % n)
          and "changed, not saved" not in ui.clipboard(), "copying says that the open change isn't in it")
    js(d, "mdNoteClose(true); return 1")
    until(lambda: d.draft is None)
    d.copy_comments()
    check(on.ask(d, "return MDN.toast.textContent", "%d comments copied" % n), "and doesn't when there is none")

    # ---- a file that can't be opened
    was = on.stored(path)
    path.unlink()
    d.load(str(path))
    until(lambda: "Cannot open" in js(d, "return document.querySelector('article').textContent"))
    on.select(d, "Cannot open")
    d.new_comment()
    check(on.ask(d, "return MDN.toast.textContent", "This file could not be opened, so there is nothing to comment on")
          and js(d, CARD) is None, "no comments on the page that says so")
    js(d, "mdNotePost({op: 'add', line: 0, end: 1, quote: 'Cannot open file', note: 'x'}); return 1")
    until(lambda: False, 0.5)
    check(on.stored(path) == was and len(js(d, SHOWN)) == n, "not even if the page asks: %r" % on.stored(path))
    path.write_text(PLAN)
    d.load(str(path))
    check(until(lambda: "buy milk" in js(d, "return document.querySelector('article').textContent"))
          and on.ask(d, SHOWN, [list(c) for c in was]), "the comments are back with the file")
    on.select(d, "Nobody knows")
    d.new_comment()
    check(on.ask(d, CARD, ""), "and new ones can be made")
    js(d, "mdNoteClose(true); return 1")
    until(lambda: d.draft is None)
    d.win.change_comments(d.comment_key, ("delete", {c.id for c in d.comments}), d)
    if before in w.docs:
        w.select(before)
    for x in [x for x in w.docs if x.path in (str(path), str(other))]:
        if len(w.docs) > 1:
            w.close_doc(x)


def pdf_content(path):
    """What a PDF draws, without its dates and ids."""
    out = []
    for raw in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", Path(path).read_bytes(), re.S):
        try:
            out.append(zlib.decompress(raw))
        except zlib.error:
            out.append(raw)
    return out


def comment_export_checks(w, M, folder, check, until, js):
    """Prints and exports are the same with and without comments."""
    before, on = w.doc, Comments(M, check, until, js)
    path = Path(folder, "exported.md")
    path.write_text(PLAN)
    d = w.open_path(str(path))
    on.ready(d)

    def exports(name):
        html, docx, pdf = (Path(folder, name + ext) for ext in (".html", ".docx", ".pdf"))
        M.write_export(w, d, str(html))
        M.write_docx_export(w, d, str(docx))
        w.write_pdf(d, str(pdf))
        until(lambda: not w.print_job)
        with zipfile.ZipFile(io.BytesIO(docx.read_bytes())) as z:
            word = {n: z.read(n) for n in z.namelist()}
        return html.read_bytes(), word, pdf_content(pdf)

    plain, again = exports("plain"), exports("again")
    check(plain == again and len(plain[2]) > 1, "exports can be compared")
    on.add(d, "the server", "SECRETNOTE one")
    on.add(d, "call the bank", "SECRETNOTE two")
    js(d, "MDN.bar.firstChild.click(); return 1")   # the list
    on.write(d, "Paragraph 2.", "SECRETNOTE three")
    check(on.ask(d, "return [CSS.highlights.get('mdnote').size, CSS.highlights.get('mddraft').size]", [2, 1]), "marks are on the screen")
    noted = exports("noted")
    check(noted[0] == plain[0] and b"SECRETNOTE" not in noted[0], "Export HTML has no comments")
    check(noted[1] == plain[1], "Export Word has no comments")
    check(noted[2] == plain[2], "Export PDF draws exactly the same: %s" % [len(a) for a in (plain[2], noted[2])])
    check(on.ask(d, "return [CSS.highlights.get('mdnote').size, CSS.highlights.get('mddraft').size]", [2, 1]), "and the marks are back")
    js(d, "[...MDN.ui.querySelectorAll('.md-note-keys button')][1].click(); return 1")
    until(lambda: d.draft is None)
    w.close_doc(d)
    w.select(before)


def comment_key_checks(w, M, folder, check, until, js, press, find_open, clipboard):
    """Real key events while a comment is being written. press(key like "Ctrl+A")."""
    before, on = w.doc, Comments(M, check, until, js)
    path = Path(folder, "keys.md")
    path.write_text(PLAN)
    d = w.open_path(str(path))
    on.ready(d)
    w.set_editing(True)
    text = d.text()
    on.select(d, "the server")
    press("Ctrl+Shift+M")   # the editor has the focus
    check(on.ask(d, CARD, ""), "the shortcut opens the card")

    def typed(keys, want, message):
        for key in keys:
            press(key)
        ok = on.ask(d, "var t = MDN.card && MDN.card.text; return t && [t.value.slice(0, t.selectionStart), t.value.slice(t.selectionStart, t.selectionEnd), t.value.slice(t.selectionEnd)]", want, 3)
        check(ok, message)

    typed("a b", ["a b", "", ""], "and the keys go into it, not into the editor")
    typed(["Home", "x"], ["x", "", "a b"], "Home")
    typed(["End", "y"], ["xa by", "", ""], "End")
    typed(["Ctrl+A"], ["", "xa by", ""], "Ctrl+A selects the note")
    press("Ctrl+C")
    check(until(lambda: clipboard() == "xa by", 3), "Ctrl+C copies from it")
    typed(["End", "Ctrl+V"], ["xa byxa by", "", ""], "Ctrl+V")
    typed(["Ctrl+A", "Ctrl+X"], ["", "", ""], "Ctrl+X")
    typed(["Ctrl+Z"], ["", "xa byxa by", ""], "Ctrl+Z undoes in the note")
    typed(["Ctrl+Shift+Z"], ["", "", ""], "Ctrl+Shift+Z redoes")
    typed(["Ctrl+Z"], ["", "xa byxa by", ""], "Ctrl+Z again")
    typed(["End", "Ctrl+Backspace"], ["xa byxa ", "", ""], "Ctrl+Backspace")
    w.set_action_keys("theme", ["Ctrl+Backspace"])
    theme = w.theme
    typed(["Ctrl+Backspace"], ["xa ", "", ""], "Ctrl+Backspace, also if it is a shortcut")
    check(w.theme == theme, "which isn't run")
    w.set_action_keys("theme", ["Ctrl+D"])
    check(d.text() == text and not d.dirty, "the editor didn't change")

    w.actions["find"]()
    d.focus_view()
    js(d, "MDN.card.text.focus(); return 1")
    until(lambda: d.card_keys)
    press("Esc")
    check(on.ask(d, CARD, None, 3) and until(lambda: d.draft is None) and find_open(), "Esc cancels the card and leaves the find bar open")
    press("Esc")
    on.add(d, "the server", "Listed")
    if not find_open():
        w.actions["find"]()
    d.focus_view()
    js(d, "MDN.bar.firstChild.focus(); MDN.bar.firstChild.click(); return 1")
    until(lambda: d.card_keys)
    press("Esc")
    check(on.ask(d, "return !MDN.rows", True, 3) and find_open(), "Esc closes the list of comments, not the find bar")
    w.close_find()

    on.select(d, "buy milk")
    press("Ctrl+Shift+M")
    on.ask(d, CARD, "")
    for key in "ok":
        press(key)
    press("Ctrl+Return")
    check(on.ask(d, CARD, None, 3) and [c.note for c in d.comments] == ["Listed", "ok"], "Ctrl+Enter saves")
    press("Ctrl+Shift+C")
    check(until(lambda: clipboard() == M.comments_prompt(str(path), d.comments), 3), "Ctrl+Shift+C copies the prompt")
    on.select(d, "the password")
    press("Ctrl+Shift+M")
    on.ask(d, CARD, "")
    press("z")
    on.ask(d, CARD, "z")
    path.write_text(PLAN + "\nmore\n")
    os.utime(path, (2e9, 2e9))
    w.poll()
    until(lambda: "more" in js(d, "return document.querySelector('article').textContent"))
    press("q")
    check(on.ask(d, CARD, "zq", 3), "after a reload the next key still goes into the card")
    press("Ctrl+S")
    check(on.ask(d, CARD, "zq", 3), "app shortcuts leave the card open")
    press("Esc")
    on.ask(d, CARD, None, 3)
    w.set_editing(False)
    w.close_doc(d)
    w.select(before)


repo_prompt = functools.partial(str.format, "Please address these comments on `{}: {}`:")


def comment_repo_checks(w, M, d, check, until, js, clipboard):
    """In a tab with README.md of the repository demo/book."""
    on = Comments(M, check, until, js)
    size = on.store.stat().st_size if on.store.exists() else 0
    on.ready(d)
    on.add(d, "Welcome", "To whom?")
    on.write(d, "Next", "half")
    w.copy_comments()
    check(clipboard().startswith(repo_prompt("demo/book", "README.md")), "a GitHub file's prompt names the repository and the path")
    js(d, "document.querySelector('article a').click(); return true")
    check(until(lambda: d.repo_path == "docs/A B.md" and d.reading_ready) and on.ask(d, SHOWN, []) and js(d, CARD) is None,
          "another file of the repository has its own comments")
    d.go(True)
    check(until(lambda: d.repo_path == "README.md" and d.reading_ready) and on.ask(d, SHOWN, [[0, "To whom?", False]])
          and on.ask(d, CARD, "half"), "back again, comments and draft are there")
    check((on.store.stat().st_size if on.store.exists() else 0) == size, "comments on GitHub files aren't stored")
    js(d, "[...MDN.ui.querySelectorAll('.md-note-keys button')][1].click(); return 1")
    until(lambda: d.draft is None)
