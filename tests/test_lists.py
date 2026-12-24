"""Lists as on GitHub: nested with 2 or 3 spaces, right after text, with paragraphs, numbered with "1)" (see _walk)."""
import html.parser
import importlib.machinery
import importlib.util
import os
import random
import re
import time
import unittest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_lists", SRC)
M = importlib.util.module_from_spec(importlib.util.spec_from_loader("mdview_lists", loader))
loader.exec_module(M)
F = "```"


class Shape(html.parser.HTMLParser):
    """The lists of HTML in brackets, "[a [b c]]" for ul and "1[...]" for ol from 1, with (code), >quote< and #heading#."""
    marks = {"li": ("(", ")"), "pre": ("{", "}"), "blockquote": (">", "<"), "h1": ("#", "#"), "table": ("|", "|")}

    def __init__(self, body):
        super().__init__()
        self.out = []
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        if tag in ("ul", "ol"):
            self.out.append("[" if tag == "ul" else dict(attrs).get("start", "1") + "[")
        elif tag in self.marks:
            self.out.append(self.marks[tag][0])

    def handle_endtag(self, tag):
        if tag in ("ul", "ol"):
            self.out.append("]")
        elif tag in self.marks:
            self.out.append(self.marks[tag][1])

    def handle_data(self, data):
        self.out.extend(data.split())


def shape(text):
    return " ".join(Shape(M.render_body(text)).out).replace("( ", "(").replace(" )", ")").replace("[ ", "[").replace(" ]", "]")


# (text, its lists): checked against markdown-it, which the Android app uses
CASES = [
    ("- a\n  - b\n    - c\n  - d\n- e", "[(a [(b [(c)]) (d)]) (e)]"),
    ("1. a\n   - b\n   - c\n2. d", "1[(a [(b) (c)]) (d)]"),
    ("1. a\n   1. b\n   2. c\n2. d", "1[(a 1[(b) (c)]) (d)]"),
    ("- a\n    - b\n        - c\n- d", "[(a [(b [(c)])]) (d)]"),
    ("- a\n\n  - b\n  - c\n- d", "[(a [(b) (c)]) (d)]"),
    ("- a\n  1. b\n  2. c\n- d", "[(a 1[(b) (c)]) (d)]"),
    ("- a\n\n  para\n\n- b", "[(a para) (b)]"),
    ("1. a\n\n   para\n\n   - x\n   - y\n\n2. b", "1[(a para [(x) (y)]) (b)]"),
    ("- a\n\n  para:\n  - b\n- c", "[(a para: [(b)]) (c)]"),
    ("- a\n  more\n  - b", "[(a more [(b)])]"),
    ("text:\n- a\n- b", "text: [(a) (b)]"),
    ("text:\n1. a\n2. b", "text: 1[(a) (b)]"),
    ("text\n2. b", "text 2. b"),   # a number at the start of a line of text
    ("1) a\n2) b", "1[(a) (b)]"),
    ("- a\n1. b", "[(a)] 1[(b)]"),
    ("- a\n-\n- b", "[(a) () (b)]"),
    ("100. a\n     - b\n101. c", "100[(a [(b)]) (c)]"),
    ("-   a\n    - b\n        - c", "[(a [(b [(c)])])]"),
    ("* a\n      * b", "[(a [(b)])]"),   # text on GitHub, but meant as a list
    ("- - a\n  - b\n- c", "[([(a) (b)]) (c)]"),
    ("- a\n\n      code\n- b", "[(a { code }) (b)]"),
    ("- a\n  > q\n- b", "[(a > q <) (b)]"),
    ("- a\n\n  # h\n- b", "[(a # h #) (b)]"),
    ("- a\n\n  | x | y |\n  |---|---|\n  | 1 | 2 |\n- b", "[(a | x y 1 2 |) (b)]"),
    ("> - a\n>   - b\n> - c", "> [(a [(b)]) (c)] <"),
    (f"> text\n> {F}js\n> x\n> {F}\n> more", "> text { x } more <"),
    (f"> [!NOTE]\n> - a\n>   {F}\n>   x\n>   {F}", "> ⓘ Note [(a { x })] <"),
    ("text\n\n    - code", "text { - code }"),
    ("<pre>\n  - x\n    1) y\n</pre>", "{ - x 1) y }"),
    ("<!--\n  - x\n-->\n- a", "[(a)]"),
    ("a - b\n- - -\nc", "a - b c"),
]


class Lists(unittest.TestCase):
    def test_cases(self):
        for text, want in CASES:
            with self.subTest(text):
                self.assertEqual(shape(text), want)

    def test_tabs(self):
        self.assertEqual(shape("- a\n\t- b\n\t\t- c\n- d"), "[(a [(b [(c)])]) (d)]")

    def test_tasks(self):
        body = M.render_body("- [ ] a\n  - [x] b\n- [ ] c")
        self.assertEqual(body.count('type="checkbox"'), 3)
        self.assertEqual(shape("- [ ] a\n  - [x] b\n- [ ] c"), "[(a [(b)]) (c)]")

    def test_raw_html_and_code_keep_their_spaces(self):
        raw = "<pre>\n  - x\n      - y\n</pre>"
        self.assertIn(raw, M.render_body("- a\n\n" + raw))
        self.assertIn("  - x\n      - y", M.render_body(f"- a\n  {F}\n    - x\n        - y\n  {F}"))

    def test_lines_for_scroll_sync(self):
        tree = M.scan_tree("text:\n- a\n  - b\n\n    more\n1) c\n\n> - d\n>   - e")[0]

        def lines(nodes):
            return [(k, n, lines(kids)) if kids else (k, n) for n, k, kids, _ in nodes]
        self.assertEqual(lines(tree), [
            ("p", 0),
            ("ul", 1, [("li", 1, [("p", 1), ("ul", 2, [("li", 2, [("p", 2), ("p", 4)])])])]),
            ("ol", 5, [("li", 5, [("p", 5)])]),
            ("quote", 7, [("ul", 7, [("li", 7, [("p", 7), ("ul", 8, [("li", 8, [("p", 8)])])])])])])

    def test_word_export(self):
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(M.export_docx("1. a\n   - b\n2. c", "t", None))) as z:
            xml = z.read("word/document.xml").decode()
        self.assertEqual(re.findall(r'<w:ilvl w:val="(\d)"', xml), ["0", "1", "0"])


def document(rnd):
    """Nested lists as people write them. Returns the text and its lists as shape() shows them."""
    out, word = [], iter(range(10 ** 6))

    def items(pad, level):
        kind, loose = rnd.choice(["-", "*", "1.", "1)"]), rnd.random() < .4
        want = []
        for k in range(rnd.randint(1, 3)):
            marker = kind if kind in "-*" else "%d%s" % (k + 1, kind[1])
            name = "w%d" % next(word)
            out.append(" " * pad + marker + " " + name)
            inner, parts = pad + len(marker) + 1, [name]
            if rnd.random() < .3:
                name = "w%d" % next(word)
                out.extend(["", " " * inner + name])
                parts.append(name)
            if rnd.random() < .2:
                name = "w%d" % next(word)
                out.extend([" " * inner + F, " " * inner + name, " " * inner + F])
                parts.append("{ %s }" % name)
            if level < 3 and rnd.random() < .5:
                if rnd.random() < .3:
                    out.append("")
                parts.append(items(inner, level + 1))
            want.append("(%s)" % " ".join(parts))
            if loose:
                out.append("")
        return ("[%s]" if kind in "-*" else "1[%s]") % " ".join(want)
    want = []
    for _ in range(rnd.randint(1, 3)):
        name = "w%d" % next(word)
        out.append(name)
        if rnd.random() < .5:
            out.append("")
        want += [name, items(0, 0)]
        out.append("")
    return "\n".join(out), " ".join(want)


class Random(unittest.TestCase):
    def test_nesting(self):
        for seed in range(250):
            rnd = random.Random(seed)
            text, want = document(rnd)
            with self.subTest(seed=seed):
                self.assertEqual(shape(text), want, text)
                self.assertEqual(shape("\n".join(("> " + x).rstrip() for x in text.split("\n"))), "> %s <" % want, text)
                chunks = M.split_chunks(text, 20)
                self.assertEqual(" ".join(shape(c) for c in chunks), want, text)

    def test_speed(self):
        for text in ("- a\n  - b\n" * 20000, "- " * 20000, "1) " * 20000, "-\n\n" * 20000, "<div>\n\n" * 20000, "<!--\n\n" * 20000,
                     ">" * 20000 + " - a", "> - a\n\n" * 10000, "> - a\n>   - b\n" * 10000):
            start = time.perf_counter()
            M.markdown_lines(text.split("\n"), lambda f, _: "x")
            self.assertLess(time.perf_counter() - start, 3, text[:20])


if __name__ == "__main__":
    unittest.main()
