"""Unit tests for mdview's pure functions. Run: python3 -m unittest discover tests
(tests/gui_test.py drives the real window and needs a display; see its docstring)."""
import importlib.machinery
import importlib.util
import os
import random
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_app", SRC)
_spec = importlib.util.spec_from_loader("mdview_app", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)


def flat(tree):
    for node in tree:
        yield node
        if node[2]:
            yield from flat(node[2])


def kinds(tree):
    return [(n[0], n[1]) for n in tree]


class ScanTree(unittest.TestCase):
    def test_top_level_blocks(self):
        text = "# H\n\npara\nmore\n\n---\n\n```\ncode\n\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n    indented\n"
        self.assertEqual(kinds(M.scan_tree(text)[0]),
                         [(0, "h"), (2, "p"), (5, "hr"), (7, "code"), (12, "table"), (16, "code")])

    def test_quote_children(self):
        tree, _ = M.scan_tree("> a\n>\n> ## h\n>\n> - x\n> - y\n")
        self.assertEqual(kinds(tree), [(0, "quote")])
        self.assertEqual(kinds(tree[0][2]), [(0, "p"), (2, "h"), (4, "ul")])
        self.assertEqual(kinds(tree[0][2][2][2]), [(4, "li"), (5, "li")])

    def test_nested_list_from_indented_marker(self):
        tree, _ = M.scan_tree("1. a\n2. b\n    - c\n    - d\n")
        li_b = tree[0][2][1]
        self.assertEqual(kinds(li_b[2]), [(1, "p"), (2, "ul")])

    def test_list_merges_and_sane_lists(self):
        self.assertEqual(kinds(M.scan_tree("- a\n\n- b\n\n1. c\n")[0]), [(0, "ul"), (4, "ol")])
        self.assertEqual(len(M.scan_tree("- a\n\n- b\n")[0][0][2]), 2)

    def test_interrupting_lines(self):
        # Python-Markdown lets these cut a paragraph short
        self.assertEqual(kinds(M.scan_tree("a\n# h\nb\n")[0]), [(0, "p"), (1, "h"), (2, "p")])
        self.assertEqual(kinds(M.scan_tree("a\n> q\n")[0]), [(0, "p"), (1, "quote")])
        self.assertEqual(kinds(M.scan_tree("a\n<div>x</div>\nb\n")[0]), [(0, "p"), (1, "html"), (2, "p")])

    def test_raw_html_spans_blank_lines(self):
        self.assertEqual(kinds(M.scan_tree("<div>\n\na\n\n</div>\nafter\n")[0]), [(0, "html"), (5, "p")])

    def test_refs_comments_and_non_refs(self):
        self.assertEqual(kinds(M.scan_tree("[a]: http://x\n\n<!-- c\nd -->\n\np\n")[0]), [(5, "p")])
        self.assertEqual(kinds(M.scan_tree("[^1]: a footnote, not a link definition\n")[0]), [(0, "p")])

    def test_bad_fence_opener_is_text(self):
        self.assertEqual(kinds(M.scan_tree("~~~:\nx\n~~~\n")[0])[0], (0, "p"))

    def test_keys(self):
        self.assertEqual(M.block_key("The [meson][meson] **build** system"), "the meson build")
        self.assertEqual(M.block_key("`<keygen>` is old"), "keygen is old")
        self.assertEqual(M.block_key("![logo](x.png)"), "")
        self.assertEqual(M.block_key("see <https://example.com> now"), "see https example")

    def test_matches_python_markdown_top_level_count(self):
        with open(os.path.join(os.path.dirname(SRC), "..", "README.md"), encoding="utf-8") as f:
            text = f.read()
        body = M.render_body(text)
        import html.parser

        class Top(html.parser.HTMLParser):
            def __init__(self):
                super().__init__()
                self.depth, self.n = 0, 0

            def handle_starttag(self, tag, attrs):
                if self.depth == 0:
                    self.n += 1
                if tag not in ("hr", "br", "img"):
                    self.depth += 1

            def handle_endtag(self, tag):
                self.depth -= 1
        t = Top()
        t.feed(body)
        self.assertEqual(len(M.scan_tree(text)[0]), t.n)


class Chunks(unittest.TestCase):
    def test_split_round_trip(self):
        text = "\n\n".join("para %d " % i * 5 for i in range(400))
        chunks = M.split_chunks(text, 500)
        self.assertGreater(len(chunks), 10)
        self.assertEqual("\n".join(chunks), text)

    def test_chunk_diff_fuzz(self):
        rnd = random.Random(7)
        words = ["alpha", "- item", "# Head", "> quote", "```", "", "", "text here", "    code"]
        for _ in range(1500):
            text = "\n".join(rnd.choice(words) for _ in range(rnd.randint(0, 150)))
            old = M.split_chunks(text, 60)
            new = list(text)
            for _ in range(rnd.randint(1, 3)):
                k = rnd.randint(0, len(new))
                if rnd.random() < 0.5:
                    new[k:k] = list(rnd.choice(words) + rnd.choice(["\n", ""]))
                else:
                    del new[k:k + rnd.randint(1, 60)]
            new = "".join(new)
            p, q, mid = M.chunk_diff(old, new, 60)
            self.assertLessEqual(p + q, len(old))
            self.assertEqual("\n".join(old[:p] + mid + old[len(old) - q:]), new)

    def test_chunk_diff_small_edit_touches_one_chunk(self):
        text = "\n\n".join("para %d " % i * 5 for i in range(400))
        old = M.split_chunks(text, 500)
        new = text.replace("para 200 ", "para 200 EDIT ", 1)
        p, q, mid = M.chunk_diff(old, new, 500)
        self.assertEqual(len(old) - p - q, 1)
        self.assertEqual(len(mid), 1)

    def test_doc_refs(self):
        self.assertEqual(M.doc_refs("x\n[a]: http://a 'T'\n[^1]: note text\n  [b]: <b>\n"),
                         "[a]: http://a 'T'\n  [b]: <b>")


class Colouring(unittest.TestCase):
    def spans(self, text):
        return [(tag, text[a:b]) for tag, a, b in M.md_spans(text)]

    def test_block_rules(self):
        s = self.spans("Title\n=====\n\n    code *x*\n\n| a | b |\n|---|---|\n\n[r]: http://x\n")
        self.assertIn(("md-h", "Title\n====="), s)
        self.assertIn(("md-fence", "    code *x*"), s)
        self.assertNotIn(("md-italic", "*x*"), s)
        self.assertIn(("md-hr", "|---|---|"), s)
        self.assertIn(("md-link", "[r]: http://x"), s)

    def test_inline_rules(self):
        s = self.spans("a \\*not\\* *yes* <b>x</b> `*no*` [l](u)\n")
        self.assertIn(("md-italic", "*yes*"), s)
        self.assertIn(("md-html", "<b>"), s)
        self.assertIn(("md-code", "`*no*`"), s)
        self.assertIn(("md-link", "[l](u)"), s)
        self.assertEqual([t for t in s if t[0] == "md-italic"], [("md-italic", "*yes*")])

    def test_list_continuation_is_not_code(self):
        s = self.spans("- item\n\n    still the item\n")
        self.assertNotIn("md-fence", [t for t, _ in s])

    def test_window_matches_full_colouring(self):
        rnd = random.Random(3)
        pieces = ["# h", "para *it* **b**", "```py", "```", "> q", "- l", "    ind", "", "", "x | y", "|---|"]
        for _ in range(300):
            text = "\n".join(rnd.choice(pieces) for _ in range(rnd.randint(1, 80)))
            fences = M.fence_ranges(text)
            ends = [e for _, e in fences]
            self.assertEqual(sorted(M.window_spans(text, 0, fences, ends)), sorted(M.md_spans(text)))
            # a window in the middle colours fenced code it starts inside of
            a = rnd.randint(0, len(text))
            for tag, x, y in M.window_spans(text[a:], a, fences, ends):
                self.assertTrue(a <= x <= y <= len(text))


class FindAndUndo(unittest.TestCase):
    def test_js_regex(self):
        self.assertEqual(M.js_regex(r"(?P<w>\w+) (?P=w)", True), (r"(?<w>\w+) \k<w>", "m"))
        self.assertEqual(M.js_regex(r"\Aa\Z", False), (r"(?<![\s\S])a(?![\s\S])", "mi"))
        self.assertEqual(M.js_regex(r"(?s)a.b(?#note)", True), ("a.b", "ms"))
        self.assertEqual(M.js_regex(r"[]a]\A", True)[0], r"[\]a](?<![\s\S])")
        self.assertEqual(M.js_regex(r"[\Z]", True)[0], r"[\Z]")
        with self.assertRaises(ValueError):
            M.js_regex(r"(?x) a b", True)

    def test_text_change(self):
        self.assertEqual(M.text_change("hello world", "hello brave world"), (6, "", "brave "))
        self.assertEqual(M.text_change("abc", "abc"), (3, "", ""))
        self.assertEqual(M.text_change("aXc", "aYc"), (1, "X", "Y"))
        rnd = random.Random(1)
        for _ in range(500):
            a = "".join(rnd.choice("ab\n") for _ in range(rnd.randint(0, 40)))
            b = "".join(rnd.choice("ab\n") for _ in range(rnd.randint(0, 40)))
            off, rem, ins = M.text_change(a, b)
            self.assertEqual(a[:off] + ins + a[off + len(rem):], b)

    def test_undo_push_is_its_own_step(self):
        h = M.UndoStack()
        h.record("ins", 0, "a", 0.0)
        h.push([("del", 0, "a"), ("ins", 0, "b")])
        h.record("ins", 1, "c", 0.1)
        self.assertEqual(len(h.undo), 3)
        h.mark_clean()
        self.assertTrue(h.is_clean())


class Updates(unittest.TestCase):
    REL = {"tag_name": "v1.12.0", "html_url": "https://github.com/NarckI/mdview/releases/tag/v1.12.0",
           "body": "- Something new", "draft": False, "prerelease": False,
           "assets": [{"name": "mdview-1.12.0-windows-setup.exe", "browser_download_url": "W"},
                      {"name": "mdview-1.12.0-macos.dmg", "browser_download_url": "M"},
                      {"name": "mdview_1.12.0_all.deb", "browser_download_url": "L"}]}

    def test_version_matches_package(self):
        root = os.path.dirname(SRC)
        control = open(os.path.join(root, "..", "packaging", "DEBIAN", "control")).read()
        self.assertIn("Version: %s\n" % M.VERSION, control)

    def test_newer(self):
        self.assertTrue(M.is_newer("1.10.0", "1.9.9"))
        self.assertTrue(M.is_newer("v2.0", "1.99.99"))
        self.assertFalse(M.is_newer("1.11.0", "1.11.0"))
        self.assertFalse(M.is_newer("1.2.0", "1.10.0"))
        self.assertFalse(M.is_newer("", "1.0.0"))
        self.assertFalse(M.is_newer("garbage", "1.0.0"))

    def test_parse_release_picks_platform_download(self):
        for plat, url in (("windows", "W"), ("macos", "M"), ("linux", "L")):
            r = M.parse_release(self.REL, plat)
            self.assertEqual((r["version"], r["download"]), ("1.12.0", url))
        self.assertEqual(M.parse_release(self.REL, "linux")["notes"], "- Something new")

    def test_parse_release_rejects(self):
        self.assertIsNone(M.parse_release(dict(self.REL, draft=True)))
        self.assertIsNone(M.parse_release(dict(self.REL, prerelease=True)))
        self.assertIsNone(M.parse_release(dict(self.REL, tag_name="nightly")))
        self.assertIsNone(M.parse_release([]))
        r = M.parse_release(dict(self.REL, assets=[]), "windows")
        self.assertIsNone(r["download"])   # falls back to the release page
        self.assertTrue(r["page"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()
