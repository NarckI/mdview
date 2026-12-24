"""Fenced code, diagrams and formulas in lists: the preview's HTML and the HTML and Word exports."""
import importlib.machinery
import importlib.util
import io
import os
import sys
import time
import unittest
import zipfile
from html.parser import HTMLParser
from unittest import mock

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_fences_render", SRC)
_spec = importlib.util.spec_from_loader("mdview_fences_render", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)

F = "```"
VOID = ("br", "hr", "img", "input")


class Outline(HTMLParser):
    """[(list levels, kind, text)] of the code, diagrams and formulas, and what a browser would have to repair."""
    def __init__(self, body):
        super().__init__()
        self.open, self.blocks, self.wrong = [], [], []
        self.feed(body)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        if tag in ("div", "pre", "ul", "ol", "p") and any(t == "p" for t, _ in self.open):
            self.wrong.append(tag + " in p")
        cls = dict(attrs).get("class") or ""
        kind = "code" if tag == "pre" else cls[:-6] if cls in ("mermaid-block", "math-block") else ""
        if kind:
            self.blocks.append([sum(t == "li" for t, _ in self.open), kind, ""])
        self.open.append((tag, kind))

    def handle_endtag(self, tag):
        if tag not in VOID and (not self.open or self.open.pop()[0] != tag):
            self.wrong.append("/" + tag)

    def handle_data(self, data):
        if any(kind for _, kind in self.open):
            self.blocks[-1][2] += data


def fence(code, info="", indent=2, marks=F):
    return "\n".join(" " * indent + x if x else x for x in (marks + info, *code.split("\n"), marks))


class Case(unittest.TestCase):
    def blocks(self, text, *want):
        """Checks the blocks of a text and that no block is inside a <p>. Returns the HTML."""
        body = M.render_body(text)
        page = Outline(body)
        self.assertEqual([(k, kind, code.rstrip("\n")) for k, kind, code in page.blocks], list(want), body)
        self.assertEqual(page.wrong, [], body)
        self.assertNotRegex(body, "[\x02\x03\x1a]")
        return body


class Code(Case):
    def test_places(self):
        code = "let x;\n\n  y"
        js = fence(code, "js")
        for text in (f"- a\n{js}\n- b\n", f"- a\n\n{js}\n\n- b\n", f"- a\n\n{js}\n- b\n", f"- {js.lstrip()}\n- b\n",
                     f"- a\n{js}\n  after\n- b\n", f"- a\n{js}\n  after\n\n- b\n", f"- a\n\n{js}\n  after\n\n- b\n",
                     f"- {js.lstrip()}\n  after\n\n- b\n", f"1. a\n{fence(code, 'js', 3)}\n\n2. b\n"):
            with self.subTest(text):
                body = self.blocks(text, (1, "code", code))
                self.assertEqual(body.count("<li>"), 2)

    def test_text_around_stays_in_order(self):
        body = self.blocks(f"1. **Install** it:\n{fence('x', indent=3)}\n   then *go*\n\n2. b\n", (1, "code", "x"))
        self.assertRegex(body, r"(?s)<p><strong>Install</strong> it:</p>\s*<div class=\"codehilite\">.*</div>\s*"
                               r"<p>then <em>go</em></p>\s*</li>")

    def test_several_in_one_item(self):
        text = f"- a\n{fence('1')}\n{fence('2')}\n  mid\n{fence('3', marks='~~~')}\n- b\n"
        want = [(1, "code", c) for c in "123"]
        self.blocks(text, *want)
        self.blocks(text + "\n- c\n", *want)

    def test_nested(self):
        self.blocks(f"- a\n    - b\n{fence('x', indent=6)}\n    - c\n\n{fence('y', indent=6)}\n\n- d\n",
                    (2, "code", "x"), (2, "code", "y"))

    def test_what_is_not_indented_ends_the_list(self):
        for after, tag in (("text", "<p>text</p>"), ("# h", "<h1 id=\"h\">h</h1>"), ("---", "<hr />"), ("> q", "<blockquote>")):
            for text in (f"- a\n{fence('x')}\n{after}\n", f"- {fence('x').lstrip()}\n{after}\n"):
                with self.subTest(text):
                    body = self.blocks(text, (1, "code", "x"))
                    self.assertGreater(body.index(tag), body.index("</ul>"))

    def test_code_is_kept_as_written(self):
        for code in ("[^1] and [[Wiki]]", "<script>alert(1)</script>", "-->", "<!-- a", "$x$ and $5 \\$", "~~~\nx\n~~~~~",
                     "a\n\n\nb", "# h\n- a", "&amp; **b**", "a | b\n---|---", ""):
            for text in (f"- a\n{fence(code, marks='~~~~~~')}\n\nend\n", f"- a\n\n{fence(code, marks='``````')}\n- b\n"):
                with self.subTest(text):
                    self.blocks(text, (1, "code", code))
        self.blocks(f"- a\n  {F}\n\tx\n  {F}\n", (1, "code", "  x"))   # a tab reaches column 4

    def test_info_strings(self):
        for info, inside in (("rust,ignore", "<span"), ('js title="a.js"', "<span"), ("c++", "<span"), ("C#", "<span"),
                             ("nolang", "<code>x = 1"), ('python title="a" hl_lines="1"', 'class="hll"'),
                             ('python hl_lines="1"', 'class="hll"'), ('{.python hl_lines="1"}', 'class="hll"'),
                             ("{.python} more}", "<span"), ("{r, echo=FALSE}", "<code>x = 1")):
            for text in (f"- a\n{fence('x = 1', info)}\n", fence("x = 1", info, 0)):
                with self.subTest(text):
                    self.assertIn(inside, self.blocks(text, (text[0] == "-", "code", "x = 1")).replace("<span></span>", ""))

    def test_options_pygments_refuses(self):
        for options in ("lang=x", "style=x", "pygments_style=nope", "linenostart=x", "encoding=nope"):
            with self.subTest(options):
                self.blocks(fence("x", "{.python %s}" % options, 0), (0, "code", "x"))

    def test_info_string_cannot_add_html(self):
        bad = '"><img src=x onerror=alert(1)>'
        infos = [bad, "js" + bad, "js " + bad, "mermaid " + bad, "math " + bad, "{.js" + bad + "}", "{" + bad + "}"]
        infos += ["{.js %s='%s'}" % (k, bad) for k in "filename lineanchors linespans cssclass classprefix hl_lines title".split()]
        infos += ['{.js ."><img/src=x/onerror=y>}', '{."><img/src=x/onerror=y>}', '{#"><img/src=x/onerror=y>}']
        for pygments in (True, False):
            with mock.patch.dict(sys.modules, {} if pygments else {"pygments": None}):
                for info in infos:
                    for text in (f"- a\n{fence('x', info)}\n", fence("x", info, 0)):
                        for body in (M.render_body(text), M.export_html(text).split("<article>")[1]):
                            with self.subTest(text, pygments=pygments):
                                self.assertNotIn("<img", body)

    def test_without_pygments(self):
        with mock.patch.dict(sys.modules, {"pygments": None}):
            body = self.blocks(f"- a\n{fence('a < b', 'js title=x')}\n  t\n\n- b\n", (1, "code", "a < b"))
        self.assertIn('<pre><code class="language-js">a &lt; b', body)

    def test_other_places(self):
        self.blocks(f"para\n{fence('x')}\nmore\n", (0, "code", "x"))
        self.blocks(f"# h\n{fence('x', indent=0)}\n# i\n", (0, "code", "x"))
        body = self.blocks(f"<details>\n<summary>s</summary>\n\n{fence('x', indent=0)}\n\n</details>\n", (0, "code", "x"))
        self.assertLess(body.index("<pre>"), body.index("</details>"))
        self.blocks(f"1) a\n{fence('x', indent=3)}\n", (0, "code", "x"))   # not a list in Python-Markdown

    def test_quick(self):
        for text in (f"- a\n{fence('x')}\n" * 1000, "- a\n" + f"{fence('x')}\n  t\n" * 1000,
                     "- a" + " " * 200000 + "\n" + fence("x"), fence("x", "{" + ".a" * 100000 + "}", 0)):
            start = time.process_time()
            M.render_body(text)
            self.assertLess(time.process_time() - start, 5)


class Drawn(Case):
    def test_in_lists(self):
        for kind, code in (("mermaid", "graph TD\n\n  A-->B"), ("math", "a_b < c_d")):
            for info in (kind, kind.title() + ' title="x"'):
                box = fence(code, info)
                for text in (f"- a $x$\n{box}\n- b\n", f"- a\n\n{box}\n\n- b\n", f"- {box.lstrip()}\n- b\n",
                             f"- a\n{box}\n  after\n\n- b\n"):
                    with self.subTest(text):
                        self.blocks(text, (1, kind, code))
                self.blocks(f"- a\n    - b\n{fence(code, info, 6)}\n{fence('$x$', indent=6)}\n", (2, kind, code), (2, "code", "$x$"))

    def test_tabs(self):
        self.blocks(f"-\ta\n\n\t{F}mermaid\n\tgraph TD\n\t\tA-->B\n\t{F}\n", (1, "mermaid", "graph TD\n    A-->B"))

    def test_dollars_in_code_stay(self):
        body = self.blocks(f"- $a$\n{fence('echo $x $y$')}\n- $b$\n", (1, "code", "echo $x $y$"))
        self.assertEqual(body.count('class="math-inline"'), 2)

    def test_only_closed_ones_are_drawn(self):
        """While one is typed, the text after it stays as it is and no half diagram shows errors."""
        body = self.blocks(f"{F}mermaid\ngraph TD\n\nrest $x$ **b**\n")
        self.assertIn('rest <span class="math-inline">x</span> <strong>b</strong>', body)
        self.blocks(f"- a\n  {F}mermaid\n  graph $x$\n\nrest\n", (1, "code", "graph $x$"))

    def test_in_html(self):
        self.blocks(f"<details>\n<summary>s</summary>\n\n{fence('pie', 'mermaid', 0)}\n\n</details>\n", (0, "mermaid", "pie"))
        self.blocks(f"<pre>\n{fence('pie', 'mermaid', 0)}\n</pre>\n", (0, "code", f"\n\n{F}mermaid\npie\n{F}\n\n".rstrip()))


class Exports(Case):
    TEXT = (f"1. one\n{fence('a <b>' + chr(10) * 2 + '  $x$', 'js title=q', 3)}\n\n2. two\n\n{fence('pie', 'mermaid', 3)}\n\n"
            f"3. {fence('m', indent=3).lstrip()}\n   after\n4. four\n\n- x\n    - y\n{fence('n', indent=6)}\n    - z\n\nEnd\n")

    def test_html(self):
        page = Outline(M.export_html(self.TEXT).split("<body>")[1].split("</body>")[0])
        self.assertEqual([(k, kind, c.rstrip("\n")) for k, kind, c in page.blocks],
                         [(1, "code", "a <b>\n\n  $x$"), (1, "mermaid", "pie"), (1, "code", "m"), (2, "code", "n")])
        self.assertEqual(page.wrong, [])

    def test_word(self):
        with zipfile.ZipFile(io.BytesIO(M.export_docx(self.TEXT, "t", None))) as z:
            root = M.ET.fromstring(z.read("word/document.xml"))
        got = []
        for p in root.iter(M.W + "p"):
            style, num, ind = (p.find(f"{M.W}pPr/{M.W}{x}") for x in ("pStyle", "numPr", "ind"))
            got.append((style.get(M.W + "val"), num is not None and tuple(e.get(M.W + "val") for e in num),
                        ind is not None and int(ind.get(M.W + "left")), "".join(t.text or "" for t in p.iter(M.W + "t"))))
        one = ("0", "2")
        self.assertEqual(got, [
            ("Normal", one, False, "one"), ("Code", False, 720, "a <b>"), ("Code", False, 720, ""), ("Code", False, 720, "  $x$"),
            ("Normal", one, False, "two"), ("Normal", False, 720, "Mermaid diagram"), ("Code", False, 720, "pie"),
            ("Code", one, False, "m"), ("Normal", False, 720, "after"), ("Normal", one, False, "four"),
            ("Normal", ("0", "1"), False, "x"), ("Normal", ("1", "1"), False, "y"), ("Code", False, 1440, "n"),
            ("Normal", ("1", "1"), False, "z"), ("Normal", False, False, "End")])


if __name__ == "__main__":
    unittest.main()
