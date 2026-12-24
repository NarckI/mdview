"""Checks shared by the GTK and Qt window suites: the page side of comments on passages (selection, card, marks, bar).
A stub in the page stands in for Python, so these look only at what the page draws and posts."""
import json
import os

DOC = """# Review

First paragraph with a word, *another word* and a third word
that goes on here.

Second paragraph is short.

- one item
- two item
    - nested item

| step | state |
|---|---|
| a | todo |
| b | done |

```python
def go():
    return  1
```

Energy $E = mc^2$ is inline.[^why]

Repeated line.

Between.

Repeated line.

<div class="md-notes"><div class="md-note-bar"><button class="md-note-save">Copy as prompt</button></div></div>
<table class="raw">
<tr><td>raw one</td></tr>
<tr><td>raw two</td></tr>
</table>

<p class="md-note-row mdnote" id="mdnotes">Raw &lt;b&gt; block</p>

""" + "".join("Filler %d.\n\n" % i for i in range(60)).replace("Filler 30.", "Broken<br>line here.") + """[^why]: Because of Einstein.
"""

# Python's part: keeps the list, answers a moment later. T.pick() selects from a text in one element to a text in another.
STUB = """
var T = window.T = {sent: [], list: [], draft: null, next: 1, refuse: false};
T.post = function (s) {
  var m = JSON.parse(s);
  if (m.op === 'keys') return;   /* see comment_key_checks */
  T.sent.push(JSON.parse(s));
  if (m.op === 'copy') return;
  if (m.op === 'draft') { T.draft = m.draft; return; }
  setTimeout(function () {
    if (m.op === 'add' && !T.refuse) { delete m.op; m.id = T.next++; m.stale = false; T.list.push(m); T.draft = null; }
    if (m.op === 'edit') { T.list.forEach(function (c) { if (c.id === m.id) c.note = m.note; }); T.draft = null; }
    if (m.op === 'delete') { T.list = T.list.filter(function (c) { return c.id !== m.id; }); T.draft = null; }
    if (m.op === 'clear') { T.list = []; T.draft = null; }
    T.answer();
  }, 30);
};
T.answer = function () { mdComments(JSON.parse(JSON.stringify(T.list)), JSON.parse(JSON.stringify(T.draft))); };
mdNoteHandler = function () { return {postMessage: T.post}; };
T.spot = function (el, text, end) {
  var w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), at = el.textContent.indexOf(text) + (end ? text.length : 0), n;
  while ((n = w.nextNode())) { if (at < n.length || (end && at === n.length)) return [n, at]; at -= n.length; }
};
T.pick = function (a, from, b, to) {
  var s = T.spot(a, from), e = T.spot(b || a, to || from, true);
  getSelection().setBaseAndExtent(s[0], s[1], e[0], e[1]);
};
T.el = function (sel, text) { return [...document.querySelectorAll('article ' + sel)].filter(e => e.textContent.includes(text))[0]; };
T.ui = function (cls) { return MDN.ui && MDN.ui.querySelector(cls); };
T.marked = function (name) { return [...((window.CSS && CSS.highlights && CSS.highlights.get(name || 'mdnote')) || [])].map(r => r.toString().replace(/\\s+/g, ' ')); };
T.type = function (t) { var x = T.ui('textarea'); x.value = t; x.dispatchEvent(new Event('input', {bubbles: true})); };
T.key = function (el, key, more) { el.dispatchEvent(new KeyboardEvent('keydown', Object.assign({key: key, bubbles: true, cancelable: true}, more || {}))); };
T.point = function (r) {
  var b = r.getClientRects()[0], o = {bubbles: true, cancelable: true, clientX: b.left + 3, clientY: b.top + b.height / 2, button: 0},
      el = document.elementFromPoint(o.clientX, o.clientY);
  el.dispatchEvent(new PointerEvent('pointerdown', o)); el.dispatchEvent(new PointerEvent('pointerup', o)); el.dispatchEvent(new MouseEvent('click', o));
};
mdComments([], null);
return 1;
"""


def comment_checks(w, folder, check, until, js):
    before, old_theme = w.doc, w.theme
    path = os.path.join(folder, "comments.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(DOC)
    lines = DOC.split("\n")
    w.open_path(path)
    d = w.doc
    until(lambda: d.reading_ready and js(d, "return !!document.querySelector('.katex')"))
    js(d, STUB)

    def ask(code, want=True, sec=5):
        ok = until(lambda: js(d, "return " + code) == want, sec)
        if not ok:
            print("     got", js(d, "return " + code), "want", want, "for", code)
        return ok

    def comment(pick, note):
        """Select, press the button, write and save. Returns the message."""
        js(d, pick + "; getSelection().focusNode.parentNode.scrollIntoView({block: 'center'}); return 1")
        if not ask("!!T.ui('.md-note-new')"):
            return {}
        js(d, "T.sent = []; T.ui('.md-note-new').click(); return 1")
        ask("!!T.ui('textarea')")
        js(d, "T.type(%s); T.ui('.md-note-save').click(); return 1" % json.dumps(note))
        ask("!T.ui('.md-note-card')")
        return next(iter(js(d, "return T.sent.filter(m => m.op === 'add')") or []), {})

    def reads(m, first, end, quote):
        ok = (m.get("line"), m.get("quote")) == (first, quote) and "\n".join(lines[first:m["end"]]).rstrip() == "\n".join(lines[first:end])
        if not ok:
            print("     got", m, "want", first, end, quote)
        return ok

    check(js(d, "return !document.querySelector('body > .md-notes') || !T.ui('.md-note-bar')") is True, "no comment bar without comments")
    look = ("return [document.documentElement.scrollHeight, mdAnchors().length,"
            " document.querySelector('article').innerHTML.replaceAll(' class=\"mdnote\"', '')]")   # the outline is only a class
    layout = js(d, look)
    check(reads(comment("T.pick(T.el('p', 'First'), 'third word', null, 'that goes on')", "one"), 2, 4, "third word that goes on")
          and ask("T.marked()", ["third word that goes on"]), "a passage in a paragraph is posted with its lines and coloured")
    check(ask("T.ui('.md-note-bar button').textContent", "1 comment"), "the bar counts the comments")
    check(reads(comment("T.pick(T.el('p', 'First'), 'goes on', T.el('p', 'Second'), 'Second paragraph')", "two"), 2, 6,
                "goes on here.\nSecond paragraph"), "a selection over two paragraphs")
    check(reads(comment("T.pick(T.el('li', 'two item'), 'two')", "three"), 8, 9, "two"), "in a list item, without the nested one")
    check(reads(comment("T.pick(T.el('td', 'b'), 'b', T.el('td', 'done'), 'done')", "four"), 14, 15, "b\tdone")
          and ask("T.marked().includes('bdone') || T.marked().includes('b done')"), "in a table, only that row")
    check(reads(comment("T.pick(T.el('pre', 'def go'), 'def go():', null, '1')", "five"), 16, 20, "def go():\n    return  1"),
          "in a code block, with its spaces")
    check(reads(comment("T.pick(T.el('p', 'Energy'), 'Energy', null, 'is inline')", "six"), 21, 22, "Energy $E = mc^2$ is inline"),
          "a formula is quoted as its source")
    m = comment("T.pick(T.el('.footnote li', 'Because'), 'Because of')", "seven")
    check((m.get("fn"), m.get("line"), m.get("quote")) == ("why", 21, "Because of") and ask("T.marked().includes('Because of')"),
          "a footnote is posted with its label")
    m = comment("T.pick([...document.querySelectorAll('article p')].filter(e => e.textContent === 'Repeated line.')[1], 'Repeated line.')", "eight")
    check(reads(m, 27, 28, "Repeated line.") and "nth" not in m, "the second of two equal paragraphs")
    m = comment("var p = T.el('p', 'First'), n = p.childNodes[2].nodeValue.indexOf('word');"
                "getSelection().setBaseAndExtent(p.childNodes[2], n, p.childNodes[2], n + 4)", "nine")
    check(m.get("nth") == 2 and ask("[...CSS.highlights.get('mdnote')].filter(r => r.toString() === 'word')"
                                    ".every(r => r.startContainer === T.el('p', 'First').childNodes[2])"),
          "the third equal word in one paragraph")
    check(js(d, look) == layout,
          "comments change neither the document nor its height")

    js(d, "T.p = T.el('p', 'Second'); getSelection().setBaseAndExtent(T.p.firstChild, 0, T.el('li', 'one'), 0); return 1")
    check(ask("(function (c) { return [c.line, c.end, c.quote]; })(mdNotePick(mdNoteSelected()))", [5, 7, "Second paragraph is short."]),
          "a triple click's selection, which ends in the next block, is only this one")
    js(d, "T.pick(T.el('table.raw td', 'raw two'), 'raw two'); return 1")
    raw = lines.index('<table class="raw">')
    check(ask("(function (c) { return [c.line, c.end, c.quote]; })(mdNotePick(mdNoteSelected()))", [raw, raw + 5, "raw two"]),
          "a table written in HTML is one block")
    js(d, "T.pick(T.el('p', 'Broken'), 'Broken', null, 'line'); return 1")
    check(ask("(function (c) { var m = mdNoteFind(c); return [c.quote, m.range.toString(), m.range.startContainer.parentNode === T.el('p', 'Broken')]; })"
              "(mdNotePick(mdNoteSelected()))", ["Broken\nline", "Brokenline", True]), "a block that couldn't be paired with its line is still found")
    js(d, "getSelection().removeAllRanges(); return 1")

    marked = js(d, "return T.marked()")
    js(d, "mdFind('word', 'g', 100, false); return 1")
    check(ask("[MDF.marks.length, T.marked().join('|')]", [3, "|".join(marked)]), "find works in marked passages and keeps the colours")
    js(d, "mdFindClear(true); return 1")
    check(ask("T.marked()", marked), "closing find keeps them, too")

    js(d, "scrollTo(0, 0); T.sent = []; T.point([...CSS.highlights.get('mdnote')].filter(r => r.toString() === 'two')[0]); return 1")
    check(ask("T.ui('textarea') && T.ui('textarea').value", "three") and ask("T.marked('mddraft')", ["two"]),
          "a click on a marked passage opens its comment")
    js(d, "T.type('three, edited'); T.key(T.ui('textarea'), 'Enter', {ctrlKey: true}); return 1")
    check(ask("!T.ui('.md-note-card') && T.list[2].note", "three, edited"), "Ctrl+Enter saves the edit")

    js(d, "T.ui('.md-note-bar button').click(); return 1")
    check(ask("[...MDN.ui.querySelectorAll('.md-note-row')].map(r => r.lastChild.textContent)",
              ["one", "two", "nine", "three, edited", "four", "five", "six", "seven", "eight"]), "the list is in document order")
    js(d, "T.list[7].stale = true; T.answer(); return 1")
    check(ask("[...MDN.ui.querySelectorAll('.md-note-row')].map(r => r.firstChild.textContent).filter(t => t.includes('changed'))",
              ["Line 28 \u00b7 passage changed"]) and ask("!T.marked().includes('Repeated line.')"), "a stale comment is only in the list")
    js(d, "scrollTo(0, 0); [...MDN.ui.querySelectorAll('.md-note-row')][7].click(); return 1")
    check(ask("scrollY > 200 && T.ui('textarea').value", "seven")
          and ask("[...CSS.highlights.get('mddraft')].map(r => r.getBoundingClientRect()).every(b => b.top >= 0 && b.bottom <= innerHeight)"),
          "choosing one scrolls to it and opens it")
    js(d, "T.key(T.ui('textarea'), 'Escape'); return 1")
    check(ask("!T.ui('.md-note-card') && document.activeElement === T.ui('.md-note-bar button') && T.draft === null"),
          "Esc closes the card, drops the draft and gives the focus back")

    redraw = ("var a = document.querySelector('article'); a.querySelectorAll('.math-done').forEach(e => { e.textContent = e.title;"
              " e.removeAttribute('title'); e.classList.remove('math-done'); });"   # as Python sends it: not drawn yet
              " a.innerHTML = a.innerHTML; MD.anchors = null; mdTag(MD.tree, MD.total); return 1")
    js(d, "scrollTo(0, 0); T.pick(T.el('p', 'Second'), 'short'); mdCommentNew(); T.type('half a thought');"
          "T.ui('textarea').setSelectionRange(4, 6); return 1")
    check(ask("T.draft && T.draft.note", "half a thought"), "a draft is posted while typing")
    js(d, "T.type('half a thought more'); T.ui('textarea').setSelectionRange(4, 6); MDN.list = T.list; MDN.draft = T.draft;" + redraw)
    check(ask("[T.ui('textarea').value, T.ui('textarea').selectionStart, T.ui('textarea').selectionEnd,"
              " document.activeElement === T.ui('textarea'), T.marked('mddraft').join()]", ["half a thought more", 4, 6, True, "short"]),
          "a redraw keeps the card, its text, caret and focus")
    js(d, "T.refuse = true; T.ui('.md-note-save').click(); return 1")
    check(ask("T.sent[T.sent.length - 1].op", "add") and ask("T.ui('textarea').value === 'half a thought more' && !T.ui('.md-note-save').disabled"),
          "a comment Python refuses stays in the card")
    js(d, "T.refuse = false; [...MDN.ui.querySelectorAll('.md-note-keys button')][1].click(); MDN.draft = {id: 0, line: 5, end: 6, quote: 'short', note: 'old'}; mdMarkComments(); return 1")
    check(ask("!T.ui('.md-note-card')"), "a late script doesn't bring back a cancelled draft")
    js(d, "mdComments(T.list, null); mdComments(T.list, {id: 0, line: 5, end: 6, quote: 'short', note: 'kept'}); return 1")
    check(ask("T.ui('textarea') && T.ui('textarea').value", "kept"), "a kept draft opens again")
    js(d, "T.key(T.ui('textarea'), 'Escape'); getSelection().removeAllRanges(); T.sent = []; mdCommentNew(); return 1")
    check(ask("[T.ui('.md-note-say').textContent, T.sent.length]", ["Select some text in the preview first", 0]),
          "the shortcut without a selection only says so")

    js(d, "T.sent = []; document.querySelectorAll('article .md-notes, article .md-notes *, article .mdnote')"
          ".forEach(e => e.click()); return 1")
    check(ask("[T.sent.length, !!T.ui('.md-note-card')]", [0, False]) and js(d, "mdMarkComments(); return !!document.querySelector('article #mdnotes.mdnote')") is True,
          "a document that copies the class names gets nothing from them")
    # WebKitGTK can't colour "two item" next to its nested list, so the item is outlined there
    shown = "[...document.querySelectorAll('article .mdnote:not(#mdnotes)')].map(e => e.tagName).join()"
    outlined = js(d, "return " + shown)
    check(outlined == ("" if "Chrome/" in js(d, "return navigator.userAgent") else "LI"), "only what can't be coloured is outlined: %r" % outlined)
    js(d, "T.can = mdNoteCan; mdNoteCan = function () { return false; }; mdMarkComments(); return 1")
    check(ask(shown, "P,P,LI,TR,DIV,P,LI"),
          "without the highlight API the blocks are outlined")
    js(d, "mdNoteCan = T.can; mdMarkComments(); return 1")
    check(ask("[" + shown + ", T.marked().length]", [outlined, 8]), "and not with it")

    for theme in ("dark", "light"):
        w.set_theme(theme)
        until(lambda: js(d, "return document.documentElement.dataset.theme") == theme, 3)
        colors = js(d, "var c = getComputedStyle(T.ui('.md-note-bar')); return [c.backgroundColor, c.color]")
        check(colors == (["rgb(13, 17, 23)", "rgb(230, 237, 243)"] if theme == "dark" else ["rgb(255, 255, 255)", "rgb(31, 35, 40)"]),
              theme + " comment bar")
    js(d, "T.sent = []; var b = T.ui('.md-note-bar').children; b[1].click(); b[2].click(); return 1")
    check(ask("[T.sent.map(m => m.op).join(), !!T.ui('.md-note-bar'), T.marked().length]", ["copy,clear", False, 0]),
          "copy and remove all are posted; an empty list hides the bar")
    w.set_theme(old_theme)
    w.close_doc(d)
    w.select(before)
