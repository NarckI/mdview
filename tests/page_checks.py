"""Checks of the preview page that both GUI suites run: documents with odd HTML, links, find and scroll sync."""
import http.server
import json
import os
import threading


def opener(w, folder, until):
    def open_md(name, text):
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        w.open_path(path)
        until(lambda: w.doc.reading_ready, 10)
        return w.doc
    return open_md


def page_checks(w, M, folder, check, until, js, live):
    open_md = opener(w, folder, until)
    size_checks(w, open_md, check, js)
    trap_checks(open_md, check, until, js, live)
    html_checks(w, open_md, check, until, js, live)
    link_checks(w, open_md, check, until, js, live)
    sync_checks(w, M, open_md, check, js)
    find_checks(w, open_md, check, until, js)
    theme_checks(w, folder, check, until, js)
    late_scroll_checks(w, open_md, check, until, js)


def size_checks(w, open_md, check, js):
    d = open_md("page-chinese.md", "# N\n\n" + "\n\n".join("段落" * 50 for _ in range(1500)))
    check(js(d, "return document.querySelectorAll('article p').length") == 1500, "page: a 450 KB Chinese document is shown")
    w.close_doc(d)


# Everything here runs without a click when a page allows inline handlers. The document is parsed in a page that isn't
# shown and has no policy of its own (mdSet), so this checks that the policy of the real page still counts for it.
TRAPS = """# Traps

<img src="data:," onerror="document.title+=' img'">
<svg onload="document.title+=' svg'"><image href="data:," onerror="document.title+=' image'"/></svg>
<details open ontoggle="document.title+=' toggle'"><summary>s</summary>x</details>
<input autofocus onfocus="document.title+=' focus'">
<video><source src="data:," onerror="document.title+=' source'"></video>
<style onload="document.title+=' style'">b{}</style>
<div style="animation:mdtrap 1ms" onanimationend="document.title+=' animation'">a</div>
<style>@keyframes mdtrap{to{opacity:1}}</style>
<iframe srcdoc="<script>parent.document.title+=' frame'</script>"></iframe>
<script>document.title+=' script'</script>

END%s
"""


def trap_checks(open_md, check, until, js, live):
    d = open_md("page-traps.md", TRAPS % "")
    shown = lambda text: until(lambda: text in (js(d, "return document.querySelector('article').textContent") or ""), 5)
    check(shown("END"), "page: the document with traps is shown")
    until(lambda: js(d, "return document.title") != "page-traps.md", 1.5)
    check(js(d, "return document.title") == "page-traps.md", "page: no handler in a document runs: %r" % js(d, "return document.title"))
    live(d, TRAPS % " again")
    check(shown("END again"), "page: the edited document with traps is shown")
    until(lambda: js(d, "return document.title") != "page-traps.md", 1.5)
    check(js(d, "return document.title") == "page-traps.md", "page: nor after an edit: %r" % js(d, "return document.title"))


REAL = "var P = Document.prototype, one = P.querySelector.bind(document), all = P.querySelectorAll.bind(document); "
CLOBBER = """# Names

%s

Para one

```
code
```
"""


def html_checks(w, open_md, check, until, js, live):
    """Raw HTML in a document can't break the page around it or mdview's script."""
    d = open_md("page-tags.md", "# Tags\n\nSet the <title> and the <textarea> here. <select> too\n\n## Two\n\n<script>\n\nAFTER\n")
    check(js(d, "return [typeof mdTag, document.querySelector('article').innerText.includes('Set the <title> and the <textarea> here.'), "
                "document.body.innerText.includes('AFTER'), !!document.getElementById('two')]") == ["function", True, True, True],
          "page: a tag that is mentioned but never closed is shown and hides nothing")
    d = open_md("page-stray.md", "# Stray\n\n<html data-theme=\"dark\" data-width=\"full\"><body style=\"display:none\">\n\n</article>\n\nBELOW\n")
    state = js(d, "return [document.querySelector('article').textContent.includes('BELOW'), getComputedStyle(document.body).display, "
                  "document.documentElement.getAttribute('data-width')]")
    check(state == [True, "block", None], "page: </article>, <html> and <body> in a document stay in it: %r" % state)
    live(d, "# Stray\n\nnew text\n")
    until(lambda: "new text" in (js(d, "return document.body.innerText") or ""), 5)
    check("BELOW" not in js(d, "return document.body.innerText"), "page: and an edit leaves nothing of it behind")
    for url in ("about:blank", "#x"):
        d = open_md("page-refresh%d.md" % len(url), "# Refresh\n\n<meta http-equiv=\"refresh\" content=\"0;url=%s\">\n\ntext\n" % url)
        until(lambda: False, .7)
        check(js(d, "return !!document.querySelector('article')") is True, "page: a refresh to %s doesn't replace the page" % url)

    bad = []
    for name in ("addEventListener", "querySelector", "querySelectorAll", "createElement", "getElementById", "createTreeWalker", "body"):
        text = CLOBBER % ('<img name="%s">' % name)
        d = open_md("page-img-%s.md" % name, text)
        got = js(d, REAL + "mdFind('Para', 'm', 50, false); return [MD.tree ? 1 : 0, all('.btn-copy').length, all('mark').length]")
        live(d, text + "\nEDITED\n")
        shown = until(lambda: js(d, REAL + "return one('article').textContent.includes('EDITED')") is True, 3)
        if got != [1, 1, 1] or not shown:
            bad.append((name, got, shown))
    for name in ("tagName", "classList", "getBoundingClientRect", "insertBefore", "children", "parentNode"):
        d = open_md("page-form-%s.md" % name, CLOBBER % ('<form><input name="%s"><pre>raw</pre><p>Para</p></form>' % name))
        got = js(d, "mdFind('Para', 'm', 50, false); mdScroll(3, .5); mdChanges([[2, 3]]); "
                    "return [document.querySelectorAll('.btn-copy').length, MDF.marks.length, mdPoints()[0].length > 2, MDC.groups.length]")
        if got != [2, 2, True, 1]:
            bad.append((name, got))
    check(not bad, "page: names in raw HTML don't stop find, copy buttons, marks or live preview: %r" % bad)
    check(js(d, "document.querySelector('article').innerHTML = '<pre>a <code>b</code> c\\n</pre>'; mdDecorate(); "
                "var got; mdCopy = function (t) { got = t; }; document.querySelector('.btn-copy').click(); return got") == "a b c",
          "page: the copy button takes the whole block")


def link_checks(w, open_md, check, until, js, live):
    filler = "\n\n".join("Paragraph %d." % i for i in range(120))
    other = open_md("page-other.md", "# Other\n\n" + filler + "\n\n<a name=\"old\"></a>\n\nplace\n\n" + filler).path
    d = open_md("page-links.md", "# Links\n\n" + filler + "\n\n[up](#top) [first](#) [old](#anchor) [bad](#50%-off) [gone](about:blank) "
                "[self](page-links.md)\n\n" + filler + "\n\n<a name=\"anchor\"></a>\n\n<p id=\"50%-off\">x</p>\n\n"
                "<details><summary>s</summary><p id=\"folded\">zebra</p></details>\n\n[in](#folded)\n\n" + filler)

    def follow(label):
        js(d, "scrollTo(0, 2000); [...document.querySelectorAll('article a')].find(a => a.textContent === '%s').click(); return 1" % label)
        until(lambda: False, .15)
        return js(d, "return scrollY")
    got = {label: follow(label) for label in ("up", "first", "old", "bad", "in")}
    check(got["up"] == got["first"] == 0, "page: #top and # go to the top: %r" % got)
    check(got["old"] > 3000 and got["bad"] > 3000, "page: links find <a name> and ids with a %% sign: %r" % got)
    check(got["in"] > 3000 and js(d, "return document.querySelector('details').open") is True, "page: a link into <details> opens it")
    follow("gone")
    until(lambda: False, .5)
    check(js(d, "return !!document.querySelector('article')") is True, "page: a link to about:blank doesn't empty the page")
    live(d, "# Links edited\n\n[self](page-links.md)\n")
    until(lambda: "edited" in (js(d, "return document.querySelector('h1').textContent") or ""), 5)
    follow("self")
    until(lambda: False, .7)
    check("edited" in (js(d, "return document.querySelector('h1').textContent") or ""), "page: a link to the file itself keeps the edits in view")
    d = open_md("page-links2.md", "# Two\n")
    d.navigate(other, "old")
    check(until(lambda: (js(d, "return typeof mdTag === 'function' ? scrollY : 0") or 0) > 1000, 8), "page: a link to <a name> in another file")


def sync_checks(w, M, open_md, check, js):
    filler = "\n\n".join("Paragraph %d." % i for i in range(200))
    for name, block in (("style", "<style>\n.zz { color: red }\n</style>"), ("hidden", "<div style=\"display:none\">x</div>"),
                        ("absolute", "<div style=\"position:absolute; top:9000px\">x</div>")):
        text = "# Sync\n\n" + block + "\n\n" + filler
        d = open_md("page-sync-%s.md" % name, text)
        off = [js(d, "MD.pts = null; mdScroll(%d, .5); return [...document.querySelectorAll('p')].find(p => p.textContent === "
                     "'Paragraph %d.').getBoundingClientRect().top" % (text.split("\n").index("Paragraph %d." % n), n)) for n in (100, 30)]
        check(all(isinstance(y, (int, float)) and abs(y) < 5 for y in off), "page: scroll sync with a %s block: %r" % (name, off))
    text = LISTS % filler
    d = open_md("page-sync-list.md", text)
    source = text.split("\n")
    want = [n for n, line in enumerate(source) if line.strip() in ("```bash", '```js title="a.js"', "- ```", "```mermaid")]
    got = js(d, "return mdAnchors().filter(a => a[2] === 'code').map(a => a[0])")
    check(got == want, "page: code blocks in lists have their lines: %r, not %r" % (got, want))
    want = [n for n, line in enumerate(source) if "item" in line]
    got = js(d, "const items = [...document.querySelectorAll('li')].filter(x => /^\\s*item/.test(x.textContent));"
                "return items.map(x => Math.min(...mdAnchors().filter(a => x === a[1] || x.contains(a[1])).map(a => a[0])))")
    check(got == want and len(want) == 5, "page: nested list items have their lines: %r, not %r" % (got, want))
    line = source.index("   # step 2")
    off = js(d, "MD.pts = null; mdScroll(%d, .5); return [...document.querySelectorAll('pre')].find(p => p.textContent.includes("
                "'step 2')).getBoundingClientRect().top" % (line - 1))
    check(isinstance(off, (int, float)) and abs(off) < 40, "page: scroll sync to a code block in a list: %r" % off)
    check([row[-1] for row in M.document_headings(text)] == [0, source.index("## After")], "page: comments in code aren't headings")


LISTS = """# Lists

%s

1. First

   ```bash
   # step 1
   - x
   ```

2. Second
   ```bash
   # step 2

   | a | b |
   ```
   and text

    - Deeper

        ```js title="a.js"
        [x]: y
        ```

- ```
  1. x
  ```

  ```mermaid
  graph TD
  ```

Text:
- item
  - item

    more
    1) item
       - item
- item

## After

""" + "text\n\n" * 60


FIND = """# Find

<textarea id="box">foo bar</textarea>

| a | b |
|---|---|
| foo 1 | bar 2 |

<details><summary>s</summary><p id="folded">zebra</p></details>

<mark class="mdfind">own</mark>

$x^2$ end
"""


def find_checks(w, open_md, check, until, js):
    d = open_md("page-find.md", FIND)
    until(lambda: js(d, "return document.querySelectorAll('.katex').length") == 1, 15)

    def find(q):
        return js(d, "mdFind(%s, 'mi', 5000, false); return [MDF.marks.length, document.querySelector('#box').value]" % json.dumps(q))
    cells = "return [...document.querySelectorAll('td')].map(t => t.offsetLeft + ',' + t.offsetWidth).join(' ')"
    html, places = js(d, "return document.querySelector('article').innerHTML"), js(d, cells)
    check(find("foo") == [1, "foo bar"], "page: find leaves a text box alone")
    check(find("1\\s+bar")[0] == 1 and js(d, cells) == places, "page: a match over two cells doesn't move the table")
    check(find("x")[0] == 1, "page: a formula's letter is found once, where it can be seen")
    check(find("zebra")[0] == 1 and js(d, "return document.querySelector('details').open") is True, "page: a match in <details> opens it")
    js(d, "document.querySelector('details').open = false; mdFindClear(true); return 1")
    check(js(d, "return document.querySelector('article').innerHTML") == html, "page: closing find restores the page exactly")
    d = open_md("page-find2.md", "# Draw\n\n```mermaid\ngraph TD\n  Start --> Finish\n```\n")
    until(lambda: js(d, "return document.querySelectorAll('.mermaid-block svg').length") == 1, 25)
    js(d, "mdFind('Start', 'm', 100, false); return 1")
    live = "return [MDF.marks.length, MDF.marks.every(m => m[0].isConnected), MDMM.theme]"
    was = js(d, live)
    js(d, "document.documentElement.setAttribute('data-theme', mdDark() ? 'light' : 'dark'); return 1")
    until(lambda: js(d, live)[2] != was[2] and js(d, live)[1], 10)
    check(js(d, live)[:2] == was[:2] == [1, True], "page: matches in a diagram are marked again when it is redrawn: %r %r" % (was, js(d, live)))


def late_scroll_checks(w, open_md, check, until, js):
    """Scrolling the editor just after an edit, before the preview has it. Once 62 px off in large files on a busy computer."""
    text = "# Late\n\n" + "\n\n".join("## Part %d\n\ntext" % i for i in range(200))
    d = open_md("page-late.md", text)
    w.set_editing(True)
    until(lambda: False, .8)
    line = text.split("\n").index("## Part 100") + 20
    if hasattr(d, "buffer"):   # GTK
        d.buffer.insert(d.buffer.get_start_iter(), "new\n\n" * 10)
        place = d.buffer.get_iter_at_line(line)
        until(lambda: False, .1)   # GTK lays the lines out
        d.editor_sw.get_vadjustment().set_value(d.editor.get_line_yrange(place[1] if isinstance(place, tuple) else place)[0])
    else:
        from PySide6.QtGui import QTextCursor
        QTextCursor(d.editor.document()).insertText("new\n\n" * 10)
        d.editor.verticalScrollBar().setValue(line)
    early = d.preview_busy()
    until(lambda: js(d, "return document.querySelector('article').textContent.indexOf('new')") == 0 and not d.preview_busy(), 10)
    until(lambda: False, .5)
    y = js(d, "return [...document.querySelectorAll('h2')].find(h => h.textContent === 'Part 100').getBoundingClientRect().top")
    check(early and abs(d.top_line() - line) < 1 and abs(y) < 40,
          "page: the preview follows an editor scroll from before its update (%s px, line %s of %s)" % (y, d.top_line(), line))
    if hasattr(d, "buffer"):
        d.dirty = False
    else:
        d.editor.document().setModified(False)
    w.set_editing(False)


def theme_checks(w, folder, check, until, js):
    path = os.path.join(folder, "page-theme.md")
    with open(path, "w") as f:
        f.write("# T\n\n" + "x y\n\n" * 4000)
    old = w.theme
    w.set_theme("light")
    w.open_path(path)
    w.set_theme("dark")
    until(lambda: w.doc.reading_ready, 15)
    check(until(lambda: js(w.doc, "return document.documentElement.getAttribute('data-theme')") == "dark", 2),
          "page: a theme picked while the page loads")
    w.set_theme(old)


FORGE = b"""<script>
console.log('__mdview__:copy:FORGED'); console.log('__mdview__:link:https://evil.invalid/forged');
window.open('https://evil.invalid/popup');
</script>frame"""


def page_frame_checks(w, folder, check, until, js, clipboard):
    """Qt only (GTK loads no frames): a web page in an <iframe> runs its own scripts, but can't pass for mdview."""
    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(FORGE)
            hits.append(self.path)

        def log_message(self, *a):
            pass

    from unittest.mock import patch
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtTest import QTest
    hits, opened = [], []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    before = clipboard()
    try:
        with patch.object(QDesktopServices, "openUrl", staticmethod(lambda u: opened.append(u.toString()) or True)):
            d = opener(w, folder, until)("page-frame.md", "# F\n\n<iframe src=\"http://127.0.0.1:%d/\"></iframe>\n\n"
                                         "<a id=\"blank\" href=\"https://ok.invalid/\" target=\"_blank\">x</a>\n" % server.server_port)
            until(lambda: hits, 10)
            until(lambda: opened, 1.5)
            check(hits and opened == [] and clipboard() == before,
                  "page: a frame can't copy, or open links without a click (%r, %r)" % (opened, clipboard()))
            opened.clear()
            spot = js(d, "var r=document.getElementById('blank').getBoundingClientRect(); return [r.left + 3, r.top + 8]")
            QTest.mouseClick(d.view.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(*map(int, spot)))   # a real click
            check(until(lambda: opened, 5) and opened == ["https://ok.invalid/"], "page: a target=_blank link opens: %r" % opened)
            w.close_doc(d)
    finally:
        server.shutdown()
        server.server_close()
