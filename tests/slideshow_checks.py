"""Checks of the full-screen slideshow that both GUI suites run.

ui: what the suites do differently: key(show, name) and click(show, x, y) send real events to the window of the
slideshow, full(show) tells whether it asked to be full screen, edit(d, text) types at the start of the editor,
parents(call) gives the windows that the dialogs are on which call() opens."""
import os
from unittest.mock import patch

TALK = """---
title: Talk
---

# Start

Word one. [Later](#later) [Web](https://example.org/x) [Other](slides-other.md#there) [Same](slides-talk.md#sums)[^n]

- [ ] a box

---

## Later

<details><summary>More</summary>

hidden words

</details>

---

## Long

LONG

LASTWORDS

---

## Later

```
CODE
```

[Up](#later) and [again](#later-1)

---

## Sums

$$\\frac{a}{b}$$

```mermaid
graph LR
  A --> B
```

[^n]: A note from the end.
""".replace("LONG\n", "\n\n".join("Paragraph %d of the long slide. " % i + "Some words. " * 30 for i in range(30)) + "\n", 1
            ).replace("CODE", "one_long_line " * 60)

HOSTILE = """# Traps

<img name="body"><img name="activeElement"><img name="querySelector"><form><input name="closest"><input name="tagName"></form>
<input autofocus value="typed"> <button autofocus accesskey="x">Button</button>
<a href="https://example.org/trap" autofocus tabindex="1">trap</a>
<img src="data:," onerror="document.title='owned'"><script>document.title='owned'</script>
<svg onload="document.title='owned'"></svg><div id="MDS">a</div><div id="mdSlideDo">b</div>

---

# Second

<iframe srcdoc="<script>parent.document.title='owned'</script>"></iframe> end

---

# Third
"""


def slideshow_checks(w, M, folder, check, until, js, ui):
    def write(name, text):
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def open_md(name, text):
        w.open_path(write(name, text))
        until(lambda: w.doc.reading_ready, 10)
        return w.doc

    def start(n=None):
        w.actions["slideshow"]()
        show = w.slides
        until(lambda: at(show) == (n if n is not None else show.at) and show.at is not None, 10)
        return show

    def at(show):
        return js(show.ui, "return window.MDS ? MDS.n : -1")

    def turned(show, n):
        ok = until(lambda: at(show) == n, 5)
        until(lambda: js(show.ui, "return !mdSlideDrawing()") is True, 10)
        return ok

    def text(show):
        return js(show.ui, "return DOM.textContent(mdArticle())") or ""

    def spot(show, find):
        """The middle of an element of the slide."""
        return js(show.ui, "var r = %s.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]" % find)

    run = (w, M, check, until, js, ui, write, open_md, start, at, turned, text, spot)
    key_checks(*run)
    link_checks(*run)
    size_checks(*run)
    hostile_checks(*run)
    refusal_checks(*run)
    life_checks(*run)
    large_checks(*run)
    github_checks(*run)
    w.end_slides()


def key_checks(w, M, check, until, js, ui, write, open_md, start, at, turned, text, spot):
    d = open_md("slides-talk.md", TALK)
    show = start(0)
    check(ui.full(show), "slides: the window asks to be full screen")
    check(js(show.ui, "return MDS.bar.textContent") == "1 / 5", "slides: the number of the slide and how many there are")
    check("Word one" in text(show) and "title" not in text(show) and "A note from the end" in text(show),
          "slides: the first slide, with its footnote and without the front matter")
    check(js(show.ui, "return [document.querySelector('.task').disabled, !!MDT.key]") == [True, False], "slides: a task box can't be ticked")
    w.actions["slideshow"]()
    check(w.slides is show, "slides: no second slideshow at a time")
    for forward, back in zip(("Right", "Down", "PgDown", "Space", "Return"), ("Left", "Up", "PgUp", "Shift+Space", "Backspace")):
        ui.key(show, forward)
        went = turned(show, 1)
        ui.key(show, back)
        check(went and turned(show, 0), "slides: %s turns to the next one and %s back" % (forward, back))
    ui.key(show, "Left")
    until(lambda: False, .2)
    check(at(show) == 0, "slides: nothing before the first one")
    ui.key(show, "End")
    check(turned(show, 4) and "a" in text(show), "slides: End")
    ui.key(show, "Right")
    until(lambda: False, .2)
    check(at(show) == 4, "slides: nothing after the last one")
    ui.key(show, "Home")
    check(turned(show, 0), "slides: Home")
    ui.key(show, "Right")
    ui.key(show, "Right")   # before the first one is there
    check(turned(show, 2), "slides: two quick keys turn two slides")
    ui.key(show, "Esc")
    line = TALK.split("\n").index("## Long")
    check(w.slides is None and until(lambda: abs(d.reading_line - line) < 1, 5),
          "slides: Esc closes them and the preview is at the last one: %s, %s" % (d.reading_line, line))
    show = start(2)
    check(at(show) == 2, "slides: they start where the preview is")
    ui.key(show, "F5")
    check(w.slides is None, "slides: F5 closes them too")
    w.settings["shortcuts"] = {"slideshow": ["Ctrl+Alt+P"]}
    show = start(2)
    ui.key(show, "Ctrl+Alt+P")
    check(w.slides is None, "slides: so does the user's own key")
    w.settings["shortcuts"] = {}


def link_checks(w, M, check, until, js, ui, write, open_md, start, at, turned, text, spot):
    other = write("slides-other.md", "# Other\n\n## There\n")
    d = open_md("slides-talk.md", TALK)
    d.js("window.scrollTo(0, 0)")
    until(lambda: d.reading_line < 1, 5)
    show, followed = start(0), []

    def link(name):
        ui.click(show, *spot(show, "[...document.links].find(function (a) { return a.textContent === '%s'; })" % name))

    with patch.object(w, "follow_link", lambda uri, what: followed.append((uri if isinstance(uri, str) else uri.toString(), what))):
        link("Web")
        until(lambda: followed, 5)
        until(lambda: False, .2)
        check(followed == [("https://example.org/x", "web")] and at(show) == 0, "slides: a web link is followed and doesn't turn the slide: %s" % followed)
    link("Later")
    check(turned(show, 1), "slides: a link to a heading goes to its slide")
    ui.click(show, *spot(show, "document.querySelector('summary')"))
    check(until(lambda: js(show.ui, "return document.querySelector('details').open"), 5) and at(show) == 1, "slides: a click on a summary opens it")
    ui.click(show, 40, 40)
    check(turned(show, 2), "slides: a click turns the slide")
    show.go(3, "top")
    turned(show, 3)
    check(js(show.ui, "return DOM.querySelector(document, 'article h2').id") == "later-1", "slides: headings have the ids of the document")
    link("again")
    until(lambda: False, .2)
    check(at(show) == 3, "slides: a link to the slide that is shown stays there")
    link("Up")
    check(turned(show, 1), "slides: a link to the first of two headings with one name")
    ui.key(show, "Home")
    turned(show, 0)
    link("Same")
    check(turned(show, 4) and w.slides is show, "slides: a link to this file by its name goes to the slide")
    ui.key(show, "Home")
    turned(show, 0)
    link("Other")
    check(until(lambda: w.doc.path == other and w.doc.reading_ready, 10) and w.slides is None,
          "slides: a link to another Markdown file closes them and opens it")
    w.nav(True)
    until(lambda: w.doc.path != other and w.doc.reading_ready, 10)


def size_checks(w, M, check, until, js, ui, write, open_md, start, at, turned, text, spot):
    open_md("slides-talk.md", TALK)
    show = start()
    state = "return {zoom: +mdArticle().style.zoom, room: mdSlideRoom(), wide: MDROOT.scrollWidth - innerWidth, y: scrollY, h: innerHeight}"
    show.go(1, "top")
    turned(show, 1)
    short = js(show.ui, state)
    check(short["zoom"] > 1.15 and short["room"] <= 1, "slides: the text is larger than in the preview: %s" % short)
    show.go(2, "top")
    turned(show, 2)
    tall = js(show.ui, state)
    check(1.1 < tall["zoom"] < short["zoom"] and tall["room"] > 300 and tall["y"] == 0, "slides: a tall one gets smaller, then scrolls: %s" % tall)
    seen, presses, last = [0], 0, "var r = [...document.querySelectorAll('article p')].pop().getBoundingClientRect(); return r.bottom <= innerHeight"
    while at(show) == 2 and presses < 40 and not js(show.ui, last):
        ui.key(show, "Space")
        presses += 1
        until(lambda: js(show.ui, "return scrollY") > seen[-1], 3)
        seen.append(js(show.ui, "return scrollY"))
    check(at(show) == 2 and presses > 1 and max(b - a for a, b in zip(seen, seen[1:])) < tall["h"],
          "slides: every part of it can be read with the forward key: %s" % seen)
    ui.key(show, "Space")
    check(turned(show, 3), "slides: and then the next one comes")
    code = js(show.ui, "var p = document.querySelector('article pre'); return [p.scrollWidth - p.clientWidth, mdSlideRoom()]")
    check(code[0] <= 1 and code[1] <= 1, "slides: a long line of code goes on below: %s" % code)
    ui.key(show, "Left")
    turned(show, 2)
    check(until(lambda: (js(show.ui, state) or {}).get("y", 0) > 300, 5), "slides: back shows the end of the tall one")
    ui.key(show, "Left")
    check(until(lambda: (js(show.ui, state) or {}).get("y", 0) < seen[-1] - 100, 5) and at(show) == 2, "slides: and scrolls up first")
    ui.key(show, "End")
    turned(show, 4)
    drawn = js(show.ui, "return [document.querySelector('.katex').getBoundingClientRect().height, "
                        "document.querySelector('.mermaid-block svg').getBoundingClientRect().width, mdSlideRoom(), MDROOT.className]")
    check(drawn[0] > 20 and drawn[1] > 100 and drawn[2] <= 1 and "md-wait" not in drawn[3], "slides: formulas and diagrams have their size: %s" % drawn)
    was = w.theme
    w.set_theme("dark" if was != "dark" else "light")
    check(until(lambda: js(show.ui, "return MDROOT.getAttribute('data-theme')") == w.page_theme(), 5), "slides: another theme reaches them")
    w.set_theme(was)
    check(until(lambda: "md-idle" in js(show.ui, "return MDROOT.className"), 5), "slides: the pointer goes away")
    ui.key(show, "Esc")


def hostile_checks(w, M, check, until, js, ui, write, open_md, start, at, turned, text, spot):
    open_md("slides-hostile.md", HOSTILE)
    followed = []
    with patch.object(w, "follow_link", lambda *a: followed.append(a)):
        show = start(0)
        until(lambda: False, .5)   # autofocus, handlers
        ui.key(show, "Return")
        check(turned(show, 1) and not followed, "slides: a document can't take the keys with autofocus: %s" % followed)
        ui.key(show, "Space")
        check(turned(show, 2), "slides: nor a frame")
        ui.key(show, "Home")
        check(turned(show, 0) and until(lambda: js(show.ui, "return MDS.bar.textContent") == "1 / 3", 3), "slides: nor names of elements")
        check(js(show.ui, "return Object.getOwnPropertyDescriptor(Document.prototype, 'title').get.call(document)") != "owned",
              "slides: no script or handler of a document runs")
        ui.key(show, "Esc")
        check(w.slides is None, "slides: Esc always closes them")


def refusal_checks(w, M, check, until, js, ui, write, open_md, start, at, turned, text, spot):
    said = []
    with patch.object(w, "message", said.append):
        w.open_path(os.path.join(os.path.dirname(w.doc.path), "slides-missing.md"))
        until(lambda: w.doc.reading_ready, 10)
        failed = w.doc
        w.show_slides()
        check(w.slides is None and len(said) == 1, "slides: refused for a file that didn't open: %s" % said)
        w.close_doc(failed)
        for name, body in (("slides-empty.md", "\n \n"), ("slides-front.md", "---\ntitle: x\n---\n\n")):
            open_md(name, body)
            w.show_slides()
            check(w.slides is None and said.pop() == M.NO_SLIDES, "slides: refused for an empty document (%s)" % name)
        open_md("slides-comment.md", "<!-- nothing -->\n")
        w.show_slides()
        check(until(lambda: w.slides is None, 5) and said.pop() == M.NO_SLIDES, "slides: nothing to show but a comment")
        w.open_path(write("slides-loading.md", "# A\n"))
        w.show_slides()
        check(w.slides is None and "still loading" in said.pop(), "slides: refused while the tab is loading")
        until(lambda: w.doc.reading_ready, 10)


def life_checks(w, M, check, until, js, ui, write, open_md, start, at, turned, text, spot):
    d = open_md("slides-life.md", "# One\n\n# Two\n")
    w.set_editing(True)
    ui.edit(d, "# New\n\n")
    show = start(1)
    check(at(show) == 1, "slides: they start where the caret was moved to")
    ui.key(show, "Home")
    check(turned(show, 0) and "New" in text(show) and len(show.deck) == 3, "slides: unsaved edits are shown")
    ui.key(show, "Esc")
    d.save()
    w.set_editing(False)
    show = start(0)
    with open(d.path, "w") as f:
        f.write("# Only this\n")
    d.load(d.path)
    until(lambda: "Only" in (js(d, "return document.body.textContent") or ""), 5)
    ui.key(show, "End")
    check(turned(show, 2) and "Two" in text(show), "slides: the file changed meanwhile, they go on")
    ui.key(show, "Esc")
    check(w.slides is None and until(lambda: js(d, "return 1") == 1, 5), "slides: and closing them is fine")

    d = open_md("slides-read.md", "\n\n".join("# Part %d\n\n" % i + "words\n\n" * 60 for i in range(4)))
    js(d, "document.querySelectorAll('h1')[1].scrollIntoView(); return 1")
    until(lambda: d.reading_line > 100, 5)
    w.set_editing(True)
    until(lambda: False, .5)
    show = start(1)
    check(at(show) == 1, "slides: with the editor just opened they start at the place that was read: %s" % at(show))
    # An older slide can come in when keys have already asked for a later one.
    want = js(show.ui, "mdSlide(0, '<p>a</p>', true, 'top'); mdSlideDo('next', 'Right'); mdSlideDo('next', 'Right');"
                       "mdSlide(1, '<p>b</p>', true, 'top'); var w = MDS.want; mdSlideDo('next', 'Right'); return [w, MDS.want]")
    check(want == [2, 3] and turned(show, 3), "slides: no key is lost while a slide is on its way: %s" % want)
    rel = {"version": "99.0.0", "notes": "", "page": "https://example.org/", "download": None}
    with patch.object(w, "release", rel, create=True):
        on = ui.parents(lambda: (type(w).info(w, "Up to date"), getattr(w, "show_update", None) or w.show_release)[1]())
    check(on == [show.ui, show.ui], "slides: messages about updates are on them, not behind: %s" % on)
    ui.key(show, "Esc")
    w.set_editing(False)

    open_md("slides-other.md", "# Other\n")
    d = open_md("slides-close.md", "# One\n\n# Two\n")
    start(0)
    w.close_doc(d)
    check(w.slides is None and d not in w.docs, "slides: closing the tab closes them")
    start(0)
    w.save_session()
    check(w.slides is None, "slides: so does closing the window")

    said = []
    with patch.object(w, "message", said.append):
        ui.crash(start(0))
        check(until(lambda: w.slides is None and said, 10), "slides: closed with a message if their page dies: %s" % said)


def large_checks(w, M, check, until, js, ui, write, open_md, start, at, turned, text, spot):
    part = "## Part %d\n\n" + "Some words of a large file. " * 40 + "[ref]\n\n"
    d = open_md("slides-large.md", "".join(part % i for i in range(1200)) + "## End[^z]\n\n[ref]: https://example.org/r\n[^z]: Znote\n")
    until(lambda: not d.streaming, 60)
    check(d.large, "slides: a large file")
    show = start(0)
    check(len(show.deck) == 1201 and js(show.ui, "return document.links[0].href") == "https://example.org/r", "slides: its first slide, with a link defined at the end")
    ui.key(show, "End")
    check(turned(show, 1200) and "Znote" in text(show), "slides: its last one, with its footnote")
    ui.key(show, "Esc")
    w.close_doc(d)
    d = open_md("slides-one.md", "Start\n\n" + ("A long text without headings. " * 20 + "\n\n") * 2000 + "LASTWORDS\n")
    show = start(0)
    check(until(lambda: "LASTWORDS" in text(show), 30) and js(show.ui, "return MDS.whole && MDS.count === 1"), "slides: one very long slide comes in pieces")
    ui.key(show, "Esc")
    w.close_doc(d)


def github_checks(w, M, check, until, js, ui, write, open_md, start, at, turned, text, spot):
    from github_checks import FakeAPI
    before, w.github = w.github, M.GitHub(opener=FakeAPI())
    w.open_github("demo/book")
    until(lambda: w.doc.repo and w.doc.reading_ready, 10)
    d, show = w.doc, start(0)
    check(js(show.ui, "return [document.querySelector('article img').src.indexOf('data:image/png'), window.bad || 0, "
                      "document.querySelector('meta[http-equiv]').content.indexOf(\"default-src 'none'\") > 0]") == [0, 0, True],
          "slides: a GitHub file, with its pictures and its stricter rules")
    ui.click(show, *spot(show, "document.querySelector('article a')"))
    check(until(lambda: d.repo_path == "docs/A B.md" and d.reading_ready, 10) and w.slides is None, "slides: a link in it opens the other file")
    w.close_doc(d)
    w.github = before
