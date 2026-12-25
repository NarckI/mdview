"""Checks of the small fixes of 1.41 that both GUI suites run."""
import os
from unittest.mock import patch

SIDES = ("return [MDS.n, scrollY, mdSlideRoom(), innerHeight].concat([...document.querySelectorAll('.mermaid-block')].map(function (e) {"
         "var r = e.getBoundingClientRect(); return [e.scrollLeft, e.scrollWidth, e.clientWidth, r.top, r.bottom]; }))")

WIDE = '<svg viewBox="0 0 9000 60" style="width:9000px"><rect width="9000" height="60"/></svg>'
TRAP = ('<div class="mermaid-block mermaid-done" dir="rtl">%s</div>\n\n'
        '<form class="mermaid-block mermaid-done"><input name="style"><input name="scrollLeft">%s</form>') % (WIDE, WIDE)


def wide_diagram_checks(w, M, folder, check, until, js, key):
    """A diagram that is too wide for one screen scrolls from side to side, with the same keys as the rest."""
    from slideshow_checks import diagram
    path = os.path.join(folder, "small-wide.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# First\n\n---\n\n# Wide\n\n" + "Words before it. " * 110 + "\n\n" + diagram(12, "LR") + "\n" + "Words between them. " * 200 +
                "\n\n" + diagram(20, "LR") + "\n" + "Words after it. " * 150 + "\n\nLASTWORDS\n\n---\n\n# Trap\n\n" + TRAP +
                "\n\n---\n\n# Last\n")
    w.open_path(path)
    until(lambda: w.doc.reading_ready, 10)
    w.actions["slideshow"]()
    show = w.slides

    def at():
        return js(show.ui, "return window.MDS ? MDS.n : -1")

    def drawn():
        until(lambda: js(show.ui, "return !mdSlideDrawing() && !DOM.classList(MDROOT).contains('md-wait')") is True, 10)

    until(lambda: at() == 0, 10)
    show.go(1, "top")
    until(lambda: at() == 1, 5)
    drawn()

    def walk(name, there):
        """What was on the screen after each key, until the slide is turned. Per diagram the parts seen of it, all of its height."""
        seen, stops = [[], []], 0
        now = js(show.ui, SIDES)
        while now[0] == 1 and stops < 60:
            for part, (left, _, width, top, bottom) in zip(seen, now[4:]):
                if top >= -2 and bottom <= now[3] + 2:
                    part.append((left, left + width))
            stops += 1
            key(show, name)
            until(lambda: js(show.ui, SIDES) != now, 3)
            now = js(show.ui, SIDES)
        check(now[0] == there, "small: %s goes through the slide and then turns it: %s stops, now %s" % (name, stops, now[0]))
        return seen

    size = js(show.ui, SIDES)
    scale = js(show.ui, "return [...document.querySelectorAll('.mermaid-block > svg')].map(function (s) {"
                        "var r = s.getBoundingClientRect(), b = s.viewBox.baseVal; return Math.min(r.width / b.width, r.height / b.height); })")
    check(min(scale) > .7 and all(x[1] > 1.5 * x[2] and x[0] == 0 for x in size[4:]), "small: wide diagrams can be read: %s, %s" % (scale, size))
    for name, there in (("PgDown", 2), ("PgUp", 0)):
        for part, (_, whole, *_) in zip(walk(name, there), size[4:]):
            part.sort()
            gaps = [b[0] - a[1] for a, b in zip(part, part[1:])]
            check(part and part[0][0] <= 2 and part[-1][1] >= whole - 2 and max(gaps, default=0) <= 0,
                  "small: %s shows all of a wide diagram: %s of %s" % (name, part, whole))
        if there == 2:
            key(show, "PgUp")
            until(lambda: at() == 1, 5)
            drawn()
            now = js(show.ui, SIDES)
            check(now[1] >= now[2] - 2 and all(x[0] + x[2] >= x[1] - 2 for x in now[4:]), "small: back begins at the end of the diagrams: %s" % now)
    show.go(2, "top")
    until(lambda: at() == 2, 5)
    until(lambda: js(show.ui, "return mdAll('svg').length") == 2, 3)
    for _ in range(8):
        if at() == 2:
            key(show, "PgDown")
            until(lambda: at() == 3, 1)
    check(at() == 3, "small: a document can't stop the keys with a diagram that doesn't scroll")
    w.end_slides()


def pseudo_box_checks(w, M, folder, check, until, js, click):
    """Words of ::after over a task box: a click on them doesn't tick it. Needs a window that takes real clicks."""
    path = os.path.join(folder, "small-covered.md")
    text = ("<style>#lure::after { content:'click here to go on, please'; position:absolute; left:0; top:0; background:#fff; line-height:25px;"
            " pointer-events:none!important } #lure { position:relative; height:0 }</style>\n\n# T\n\n"
            "<div id=\"lure\"></div>\n\n- [ ] hidden\n- [ ] open\n")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    d = w.open_path(path)
    until(lambda: d.reading_ready and js(d, "return !!MDT.key") is True, 20)

    def spot(n):
        return js(d, "var r = [...document.querySelectorAll('input.task')][%d].getBoundingClientRect();"
                     "return [r.left + r.width / 2, r.top + r.height / 2]" % n)
    styles = "return document.querySelectorAll('style').length"
    before = js(d, styles)
    check("click here" in js(d, "return getComputedStyle(document.getElementById('lure'), '::after').content"),
          "small: a document can lay words of ::after over a box")
    click(d, *spot(0))
    until(lambda: False, .5)
    check(d.text() == text and not d.dirty, "small: a click on words of ::after over a box doesn't tick it")
    check(js(d, styles) == before, "small: the page's style sheets are as before")
    click(d, *spot(1))
    check(until(lambda: d.text() == text.replace("[ ] open", "[x] open"), 5), "small: the box beside it can be ticked")
    with patch.object(w, "confirm_discard", lambda d: True):
        w.close_doc(d)

    # The same words from elsewhere on the page, and with a transition that keeps pointer-events as they were for long
    words = ("content:'click here to go on, please'; position:absolute; left:0; top:0; width:900px; height:700px; background:#fff; z-index:5;"
             " pointer-events:none!important;")
    late = " transition:pointer-events 1000s allow-discrete;"
    for n, (what, css) in enumerate((("body::after", "body::after{%s}" % words), ("html::before", "html::before{%s}" % words),
                                     ("::after with a transition", "#lure::after{%s%s}" % (words, late)),
                                     ("an element with a transition", "#lure{%s%s}" % (words, late)))):
        path = os.path.join(folder, "small-covered-%d.md" % n)
        text = "<style>%s</style>\n\n# T\n\n<div id=\"lure\" style=\"color:red\">x</div>\n\n- [ ] hidden\n" % css
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        d = w.open_path(path)
        until(lambda: d.reading_ready and js(d, "return !!MDT.key") is True, 20)
        click(d, *spot(0))
        until(lambda: False, .5)
        check(d.text() == text and not d.dirty, "small: nor on %s" % what)
        check(js(d, "return document.getElementById('lure').getAttribute('style').replace(/[ ;]/g, '')") == "color:red",
              "small: the element's own style is as before")
        with patch.object(w, "confirm_discard", lambda d: True):
            w.close_doc(d)


def foreign_window_checks(w, M, src, folder, check, until):
    """Qt: a launch that finds somebody else's window (see foreign_server) sends it nothing and opens its own."""
    import subprocess
    import sys
    from pathlib import Path
    code = ("import importlib.machinery, importlib.util, sys\n"
            "loader = importlib.machinery.SourceFileLoader('mdview_app', sys.argv[1])\n"
            "M = importlib.util.module_from_spec(importlib.util.spec_from_loader('mdview_app', loader))\n"
            "loader.exec_module(M)\n"
            "WHOSE = sys.argv[2]\n"
            "M.foreign_server = lambda handle: handle < 1 or WHOSE == 'theirs'\n"
            "sys.argv = ['mdview', sys.argv[3]]\n"
            "sys.exit(M.main())")
    env = dict(os.environ, MDVIEW_UI="qt", XDG_RUNTIME_DIR=os.path.dirname(M.instance_path("qt")))
    env.pop("MDVIEW_QT_NO_EXEC", None)
    before, names = w.doc, []
    for whose in ("theirs", "ours"):
        name = "small-%s.md" % whose
        Path(folder, name).write_text("# " + name)
        with patch.object(w, "open_launch", wraps=w.open_launch) as got:
            p = subprocess.Popen([sys.executable, "-c", code, src, whose, os.path.join(folder, name)], env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            until(lambda: p.poll() is not None or got.called, 6)
            until(lambda: p.poll() is not None, 3)
            names.append((p.poll(), got.called))
            p.kill()
            p.wait()
    check(names[0] == (None, False), "small: another user's window gets nothing, the launch has its own: %s" % names)
    check(names[1] == (0, True), "small: the user's own window gets the file: %s" % names)
    for d in [d for d in w.docs if os.path.basename(d.path or "").startswith("small-ours")]:
        w.close_doc(d)
    w.select(before)
