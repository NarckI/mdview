"""Hostile or odd documents: deep nesting, markup that is never closed, slow expressions, merged cells, links of pictures."""
import importlib.machinery
import importlib.util
import io
import os
import re
import signal
import sys
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_leftovers", SRC)
M = importlib.util.module_from_spec(importlib.util.spec_from_loader("mdview_leftovers", loader))
loader.exec_module(M)
F = "```"
W = M.W


def words(text):
    return set(re.findall(r"\bitem\d+\b|\bend\b", text))


def body_of(text):
    """word/document.xml of the exported document."""
    data = zipfile.ZipFile(io.BytesIO(M.export_docx(text, "t", None))).read("word/document.xml")
    return ET.fromstring(data).find(W + "body")


def said(el):
    return "".join(t.text or "" for t in el.iter(W + "t"))


def nested(n, step=2, sep="\n"):
    return sep.join(" " * step * k + "- item%d" % k for k in range(n)) + "\n\nend"


class Deep(unittest.TestCase):
    DOCS = {
        "list": nested(300), "indented by 4": nested(300, 4), "with empty lines": nested(300, 4, "\n\n"),
        "numbers": "\n".join("   " * k + "1. item%d" % k for k in range(300)) + "\n\nend",
        "quotes": "> " * 5000 + "item0\n\nend", "on one line": "- " * 1000 + "item0\n\nend", "both": "> - " * 400 + "item0\n\nend",
        "list in quotes": "\n".join("> " * 5 + "    " * k + "- item%d" % k for k in range(300)) + "\n\nend",
        "elements": "<div>\n" * 3000 + "item0\n\nend", "inline": "x " + "<span>" * 3000 + "item0\n\nend",
        "raw lists": "<ul><li>" * 1000 + "item0 end", "tables": "<table><tr><td>" * 600 + "item0 end",
    }

    def test_nothing_is_lost(self):
        for name, text in self.DOCS.items():
            with self.subTest(name):
                began = time.monotonic()
                body = M.render_body(text)
                self.assertEqual(words(text) - words(body), set())
                self.assertNotIn("too deeply", body)
                M.scan_tree(text)
                self.assertEqual(words(text) - words(re.sub("<[^>]*>", " ", ET.tostring(body_of(text), "unicode"))), set())
                self.assertLess(time.monotonic() - began, 15)

    def test_in_a_thread(self):   # as large files are
        out = []
        thread = threading.Thread(target=lambda: out.append(M.render_chunk(self.DOCS["list"], "", 0)))
        thread.start()
        thread.join()
        self.assertEqual(words(out[0][0]), words(self.DOCS["list"]))
        self.assertNotIn("<pre>", out[0][0])

    def test_usual_depth_is_unchanged(self):
        body = M.render_body(nested(100))
        self.assertEqual(body.count("<ul>"), 100)
        self.assertEqual(M.render_body(nested(105)).count("<ul>"), 100)   # GitHub's limit too: the rest are items next to each other
        tree, depth = M.scan_tree(nested(100))[0], 0
        while tree:
            depth, tree = depth + 1, next((kid[2] for kid in tree if kid[1] in ("ul", "li") and kid[2]), None)
        self.assertGreaterEqual(depth, 199)

    def test_last_resort(self):
        def convert(*_):
            raise RecursionError
        convert, M.markdown.Markdown.convert = M.markdown.Markdown.convert, convert
        try:
            body = M.render_body("- [ ] a <b> $x$ [[#h|i]]", tasks=1)
        finally:
            M.markdown.Markdown.convert = convert
        self.assertIn("plain text", body)
        self.assertIn("<pre>- [ ] a &lt;b&gt; $x$ [[#h|i]]</pre>", body)


class Quick(unittest.TestCase):
    def test_unclosed_markup(self):
        for piece in ("[", "<a ", "![", "[a](", "[[", "`", "`\n", "``a`", "`a", "*", "_", "_\n", "_a ", "*__a", "<", "&", "[^a", "x* ", "~~a", "\\"):
            for size, end in ((20000, ""), (6000, "_ "), (6000, ")"), (6000, ">")):
                with self.subTest(piece + " " + end):
                    text = (piece * size)[:size] + end
                    began = time.process_time()
                    M.render_body(text)
                    M.scan_tree(text)
                    M.md_spans(text)
                    self.assertLess(time.process_time() - began, 4)   # up to half a minute before; 1 s or less on an idle computer

    def test_same_html(self):
        for text, html in {
            "`a` ``b ` c`` `` ` `` \\`d e\\\\`f`": "<code>a</code> <code>b ` c</code> <code>`</code> `d e\\<code>f</code>",
            "`` a `b`": "<code>` a</code>b`", "``` a": "``` a",
            "[a [b] c](d) [e](f(g)h \"i\") ![j](k)": '<a href="d">a [b] c</a> <a href="f(g)h" title="i">e</a> <img alt="j" src="k" />',
            "[a [b](c)": '[a <a href="c">b</a>',
            "_a_ __b__ ___c___ d_e_f _g": "<em>a</em> <strong>b</strong> <strong><em>c</em></strong> d_e_f _g",
            "*a __b__ c* * d ** e": "<em>a <strong>b</strong> c</em> * d ** e",
            "a <a b &lt; c": "a &lt;a b &lt; c",
            "a <b x=\"1\">c</b> <3": "a <b x=\"1\">c</b> &lt;3",
        }.items():
            with self.subTest(text):
                self.assertEqual(M.render_body(text), "<p>%s</p>" % html)

    def test_many_long_links_stay(self):
        text = "\n".join("[a](http://x/%s)" % ("y" * 900) for _ in range(300))
        self.assertEqual(M.render_body(text).count("<a "), 300)


class Unclosed(unittest.TestCase):
    def test_details(self):
        body = M.render_body("a\n\n<details>\n<summary>S</summary>\n\n# Head\n\n- **x**\n")
        self.assertIn("<details open>\n<summary>S</summary>", body)
        self.assertIn('<h1 id="head">Head</h1>', body)   # it was text, all in one paragraph
        self.assertIn("<li><strong>x</strong></li>", body)

    def test_closed_ones_are_left_alone(self):
        text = "<details>\n<summary>S</summary>\n\n<details open><summary>T</summary>b</details>\n\n**x**\n</details>"
        self.assertEqual(M.render_body(text + "\n\n*a*").replace("\n\n<p>", "\n<p>"), text + "\n<p><em>a</em></p>")

    def test_empty_line_inside_a_part(self):   # cut there, a comment would swallow the rest of the document
        for name, part in (("comment", '<!-- old:\n\n<img src="b.png">\n-->'), ("attribute", '<a title="x\n\ny" href="u">item1</a>'),
                           ("style", "<style>\na{}\n\nb{}\n</style>"), ("script", "<script>\na()\n\nb()\n</script>"),
                           ("pre", "<pre>\nitem1\n\n  *item2*\n</pre>"), ("textarea", "<textarea>\na\n\nb\n</textarea>")):
            for tag in ('<p align="center">', "<div>", "<details>"):
                with self.subTest(name, tag=tag):
                    html = M.render_body("%s\n%s\n\n## item3\n\n**end**\n" % (tag, part))
                    self.assertIn(part, html)
                    self.assertRegex(html, r"<h2[^>]*>item3</h2>\s*<p><strong>end</strong></p>")

    def test_many_parts_in_time(self):
        began = time.monotonic()
        for part in ("<!-- ", '<a t="', "<style>", "<a b ", "<?", "\n<div>"):
            M.render_body("<div>\n" + part * 4000)
        self.assertLess(time.monotonic() - began, 30)

    def test_words_about_tags(self):
        for tag in ("details", "object", "button", "video"):
            self.assertEqual(M.render_body("The <%s> element.\n\nb" % tag), "<p>The &lt;%s> element.</p>\n<p>b</p>" % tag)
        self.assertEqual(M.show_unclosed("<details open><summary>a"), "<details open><summary>a")
        self.assertEqual(M.show_unclosed("<button>a</button><button>b"), "<button>a</button>&lt;button>b")
        self.assertEqual(M.show_unclosed('<video src="a"/>b'), '<video src="a"/></video>b')
        self.assertEqual(M.show_unclosed("<!-- <button> -->b"), "<!-- <button> -->b")

    def test_markdown_goes_on(self):
        self.assertEqual(M.render_body('<div align="center">\n<b>x</b>\n\n**y**\n'), '<div align="center">\n<b>x</b>\n<p><strong>y</strong></p>')
        self.assertEqual(M.render_body("<pre>\na\n\n**b**\n"), "<pre>\na\n\n**b**")   # as on GitHub
        began = time.monotonic()
        M.render_body("<div>\n\n" * 4000)
        self.assertLess(time.monotonic() - began, 6)


class Fences(unittest.TestCase):
    def test_drawn_in_quotes(self):
        for kind, name in (("mermaid", "mermaid"), ("math", "math")):
            body = M.render_body(f"> a\n>\n> {F}{kind}\n> x < y\n>   $z$ [[#a|b]]\n> {F}\n>\n> b")
            self.assertIn(f'<div class="{name}-block">x &lt; y\n  $z$ [[#a|b]]</div>', body)
            self.assertEqual(body.count("<p>"), 2)
            self.assertIn(f'<div class="{name}-block">x</div>', M.render_body(f"> - a\n>\n>   {F}{kind}\n>   x\n>   {F}"))
        self.assertIn('<div class="math-block">$x$</div>', M.render_body("> ~~~math\n> $x$\n> ~~~"))
        self.assertNotIn("mermaid-block", M.render_body(f"> {F}mermaid\n> x"))   # not closed yet
        self.assertIn("Mermaid diagram", said(body_of(f"> {F}mermaid\n> x\n> {F}")))

    def test_first_in_a_list_in_a_quote(self):
        tree = M.scan_tree(f"> 1. {F}\n>    a\n>    {F}\n> 2. b")[0]
        self.assertEqual([(node[0], node[1]) for node in tree], [(0, "quote")])
        self.assertEqual([(node[0], node[1]) for node in tree[0][2]], [(0, "ol")])

    def test_indented_heading(self):
        for pad in (" ", "  ", "   "):
            for text, line in ((f"{pad}# A b", 0), (f"a\n{pad}## A b", 1), (f"- a\n\n- b\n{pad[:1]}# A b\n", 3)):
                with self.subTest(text):
                    self.assertRegex(M.render_body(text), r'<h[12] id="a-b">A b</h[12]>')
                    self.assertEqual([(node[0], node[3]) for node in M.scan_tree(text)[0] if node[1] == "h"], [(line, "a b")])
            self.assertIn("<h1", M.render_body(f"> a\n>\n> {pad}# A"))
            self.assertIn(("md-h", 0, len(pad) + 3), M.md_spans(pad + "# A"))
        for text in ("    # a", "  #a", "  ####### a", "<div>\n  # a\n</div>"):
            self.assertNotRegex(M.render_body(text), "<h[1-6]")


class Footnotes(unittest.TestCase):
    def test_defined_inside_another_one(self):
        text = "word[^b]\n\n[^b]:\n    first\n    [^1]: inner\n\n[^c]: last\n\n# end"
        body = M.render_body(text)
        for part in ("first", "inner", "last", 'id="end"', 'id="fn:b"', 'id="fn:c"'):
            self.assertIn(part, body)
        self.assertEqual(said(body_of(text)), "wordend")   # and it can be exported


class Find(unittest.TestCase):
    def test_slow_expression_ends(self):
        for pattern, text in (("(a+)+$", "a" * 5000 + "b"), ("(a|b)*c", "ab" * 50000), (".*.*.*x", "a" * 3000), (r"(\w+\s?)*\.$", "word " * 2000)):
            with self.subTest(pattern):
                began = time.monotonic()
                with self.assertRaises(M.SlowFind), M.time_limit(.3):
                    M.find_spans(text, M.compile_query(pattern, True, False))
                self.assertLess(time.monotonic() - began, 5)

    def test_nothing_else_changes(self):
        before = signal.getsignal(signal.SIGALRM)
        with M.time_limit(.2):
            self.assertEqual(M.find_spans("a1b22", M.compile_query(r"\d+", True, False)), [(1, 2), (3, 5)])
        time.sleep(.3)
        self.assertEqual((signal.getsignal(signal.SIGALRM), signal.getitimer(signal.ITIMER_REAL)), (before, (0, 0)))
        with self.assertRaises(ZeroDivisionError), M.time_limit(1):
            1 / 0
        out = []
        thread = threading.Thread(target=lambda: [out.append(1) for _ in (0,) if self.limited()])   # no signals there
        thread.start()
        thread.join()
        self.assertEqual(out, [1])

    def limited(self):
        with M.time_limit(1):
            return True

    def test_not_tried_again(self):
        win, calls = M.ReadingWindow(), []
        pat = re.compile("(a+)+$")

        def slow():
            calls.append(1)
            raise M.SlowFind
        self.assertIsNone(win.find_in_time("tab", pat, slow))
        self.assertIsNone(win.find_in_time("tab", pat, slow))
        self.assertEqual(win.find_in_time("other tab", pat, lambda: 5), 5)
        self.assertEqual(win.find_in_time("tab", re.compile("a"), lambda: 6), 6)
        self.assertEqual(len(calls), 1)


class WordTables(unittest.TestCase):
    def rows(self, html):
        """Each cell as (text, columns, "" or "restart" or "continue")."""
        out = []
        for row in body_of(html).find(W + "tbl").findall(W + "tr"):
            out.append([])
            for cell in row.findall(W + "tc"):
                span, merge = cell.find(f"{W}tcPr/{W}gridSpan"), cell.find(f"{W}tcPr/{W}vMerge")
                out[-1].append((said(cell), int(span.get(W + "val")) if span is not None else 1,
                                "" if merge is None else merge.get(W + "val", "continue")))
                self.assertTrue(cell.findall(W + "p"))   # Word needs one
        return out

    def test_caption(self):
        parts = list(body_of("<table><caption>Prices <b>2026</b></caption><tr><td>a</td></tr></table>"))
        self.assertEqual([el.tag for el in parts[:2]], [W + "p", W + "tbl"])
        self.assertEqual(said(parts[0]), "Prices 2026")
        self.assertEqual(parts[0].find(f"{W}pPr/{W}jc").get(W + "val"), "center")

    def test_merged_cells(self):
        self.assertEqual(self.rows('<table><tr><th colspan="2">N</th><th rowspan="2">P</th></tr><tr><td>a</td><td>b</td></tr>'
                                   '<tr><td colspan="100%">c</td></tr></table>'),
                         [[("N", 2, ""), ("P", 1, "restart")], [("a", 1, ""), ("b", 1, ""), ("", 1, "continue")], [("c", 3, "")]])
        self.assertEqual(self.rows('<table><tr><td rowspan="0">a</td><td>b</td><td>c</td><td rowspan=2>d</td></tr><tr><td>e</td></tr>'
                                   '<tr></tr></table>'),
                         [[("a", 1, "restart"), ("b", 1, ""), ("c", 1, ""), ("d", 1, "restart")],
                          [("", 1, "continue"), ("e", 1, ""), ("", 1, ""), ("", 1, "continue")], [("", 1, "continue")]])

    def test_many_rowspans_in_time(self):
        began = time.monotonic()
        rows, cols = M.WordDocument.table_grid([[ET.Element("td", rowspan="1000")] for _ in range(4000)])
        self.assertLess(sum(map(len, rows)), 120000)
        self.assertLess(time.monotonic() - began, 5)

    def test_odd_numbers(self):
        self.assertEqual(self.rows('<table><tr><td colspan="x" rowspan="-1">a</td><td colspan="99999" rowspan="99999">b</td></tr></table>'),
                         [[("a", 1, ""), ("b", 1, "")]])

    def test_plain_tables_are_as_before(self):
        xml = ET.tostring(body_of("| a | b |\n|---|---|\n| 1 | 2 |\n"), "unicode")
        self.assertNotIn("tcPr", xml)
        self.assertEqual(xml.count("gridCol "), 2)


class PictureLinks(unittest.TestCase):
    def convert(self, name, parts):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, name)
            with zipfile.ZipFile(path, "w") as z:
                for part, data in parts.items():
                    z.writestr(part, data)
            return M.convert_to_markdown(path).strip()

    def docx(self, body):
        rel = '<Relationship Id="%s" Type="t" Target="%s"%s/>'
        out = ' TargetMode="External"'
        spaces = " ".join(f'xmlns:{k}="{v[1:-1]}"' for k, v in (("w", M.W), ("r", M.R), ("wp", M.WP), ("a", M.A)))
        return self.convert("t.docx", {
            "word/document.xml": f'<w:document {spaces} xmlns:v="urn:schemas-microsoft-com:vml"><w:body><w:p>{body}</w:p></w:body></w:document>',
            "word/media/i.png": b"x", "word/_rels/document.xml.rels":
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + rel % ("rId1", "media/i.png", "") + rel % ("rId2", "https://a.b/c (d)", out) + "</Relationships>"})

    def test_word(self):
        linked = "[![alt](media/i.png)](https://a.b/c%20%28d%29)"
        click = '<a:hlinkClick r:id="rId2"/>'
        picture = '<w:r><w:drawing><wp:docPr descr="alt">%s</wp:docPr><a:blip r:embed="rId1"/></w:drawing></w:r>'
        self.assertEqual(self.docx(picture % ""), "![alt](media/i.png)")
        self.assertEqual(self.docx(picture % click), linked)
        self.assertEqual(self.docx('<w:hyperlink r:id="rId2">%s</w:hyperlink>' % picture % ""), linked)
        self.assertEqual(self.docx(picture % click.replace("rId2", "rId7")), "![alt](media/i.png)")
        self.assertEqual(self.docx('<w:r><w:pict><v:shape href="http://x"><v:imagedata r:id="rId1"/></v:shape></w:pict></w:r>'),
                         "[![](media/i.png)](http://x)")

    def test_opendocument(self):
        names = {"office": M.OFFICE, "text": M.TEXT, "draw": M.DRAW, "xlink": M.XLINK, "svg": M.SVG}
        spaces = " ".join(f'xmlns:{k}="{v[1:-1]}"' for k, v in names.items())
        frame = '<draw:frame><draw:image xlink:href="Pictures/i.png"/><svg:desc>alt</svg:desc></draw:frame>'
        for body, md in ((frame, "![alt](media/i.png)"),
                         (f'<draw:a xlink:href="http://x">{frame}</draw:a>', "[![alt](media/i.png)](http://x)"),
                         (f'<text:a xlink:href="../a.md">{frame}</text:a>', "[![alt](media/i.png)](a.md)")):
            self.assertEqual(self.convert("t.odt", {"Pictures/i.png": b"x", "content.xml":
                             f"<office:document-content {spaces}><office:body><office:text><text:p>{body}</text:p></office:text>"
                             "</office:body></office:document-content>"}), md)


if __name__ == "__main__":
    unittest.main()
