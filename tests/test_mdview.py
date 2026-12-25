"""Unit tests for mdview's pure functions. Run: python3 -m unittest discover tests
(tests/gui_test.py drives the real window and needs a display; see its docstring)."""
import importlib.machinery
import importlib.util
import io
import os
import posixpath
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_app", SRC)
_spec = importlib.util.spec_from_loader("mdview_app", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)


def setUpModule():
    cache = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(cache.cleanup)
    M.cache_home = lambda: cache.name
    M.RENDER_CACHE_DIR = os.path.join(cache.name, "chunks")


class Diagnostics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(M, "cache_home", return_value=tmp.name)
        patch.start()
        self.addCleanup(patch.stop)

    def test_log_cap(self):
        path = Path(M.cache_home(), "errors.log")
        M.log_error("x" * (M.ERROR_LOG_BYTES + 1))
        self.assertLessEqual(path.stat().st_size, M.ERROR_LOG_BYTES)
        M.log_error("latest")
        self.assertLessEqual(path.stat().st_size, M.ERROR_LOG_BYTES)
        self.assertIn("latest", path.read_text())

    def test_diagnostics(self):
        self.assertIn("mdview " + M.VERSION, M.diagnostics_text("gtk"))
        for i in range(55):
            M.log_error(f"entry {i:02}")
        with mock.patch.object(M.sys, "__excepthook__") as hook:
            try:
                raise ValueError("private document text")
            except ValueError:
                M.exception_hook(*M.sys.exc_info())
            hook.assert_called_once()
        report = M.diagnostics_text("qt", "Qt test")
        for part in ("(qt)", "Qt test", M.platform.platform(), "Python ", "Python-Markdown",
                     "Pygments", os.path.dirname(M.SETTINGS_FILE), M.cache_home(), "entry 54", "ValueError"):
            self.assertIn(part, report)
        self.assertEqual(report.count("entry "), 49)
        self.assertNotIn("entry 00", report)
        self.assertNotIn("private document text", report)


def flat(tree):
    for node in tree:
        yield node
        if node[2]:
            yield from flat(node[2])


def kinds(tree):
    return [(n[0], n[1]) for n in tree]


class DocFiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "note.md"

    def test_edit_cp1252(self):
        lines = [b"caf\xe9\r\n", b"line2\r\n", b"\x80\r\n"]
        self.path.write_bytes(b"".join(lines))
        text, fmt = M.read_doc(self.path)
        self.assertEqual(text, "café\nline2\n€\n")
        self.assertEqual(fmt, dict(encoding="cp1252", newline="\r\n", bom=False))
        M.write_doc(self.path, text.replace("line2", "new"), fmt)
        lines[1] = b"new\r\n"
        self.assertEqual(self.path.read_bytes().splitlines(True), lines)

    def test_round_trip(self):
        for encoding, bom, text in [
                ("latin-1", False, "\x81\x8d\x8f\x90\x9d"),
                ("utf-8", True, "café\n"),
                ("utf-16-le", True, "café\r\n"),
                ("utf-16-be", True, "café\r\n"),
                ("utf-8", False, "a\rb\r"),
                ("utf-8", False, "café\n"),
                ("utf-8", False, "")]:
            with self.subTest(encoding=encoding, text=text):
                raw = (("\ufeff" if bom else "") + text).encode(encoding)
                self.path.write_bytes(raw)
                normalized, fmt = M.read_doc(self.path)
                self.assertEqual(normalized, text.replace("\r\n", "\n").replace("\r", "\n"))
                self.assertEqual((fmt["encoding"], fmt["bom"]), (encoding, bom))
                M.write_doc(self.path, normalized, fmt)
                self.assertEqual(self.path.read_bytes(), raw)

    def test_mixed(self):
        # Mixed endings are normalized to the most frequent style on save.
        self.path.write_bytes(b"a\r\nb\nc\rd\r\n")
        M.write_doc(self.path, *M.read_doc(self.path))
        self.assertEqual(self.path.read_bytes(), b"a\r\nb\r\nc\r\nd\r\n")

    def test_replace_failure(self):
        self.path.write_bytes(b"original")
        with mock.patch.object(os, "replace", side_effect=OSError("failed")):
            with self.assertRaises(OSError):
                M.write_doc(self.path, "new", M.DEFAULT_FMT)
        self.assertEqual(self.path.read_bytes(), b"original")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_windows_replace_retry(self):
        replace = os.replace
        attempts = [PermissionError(), PermissionError()]

        def busy(src, dest):
            if attempts:
                raise attempts.pop()
            replace(src, dest)

        with mock.patch.object(M.sys, "platform", "win32"), mock.patch.object(os, "replace", busy), \
                mock.patch.object(M.time, "sleep") as sleep:
            M.write_doc(self.path, "new", M.DEFAULT_FMT)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(self.path.read_bytes(), b"new")

    def test_encode_failure(self):
        self.path.write_bytes(b"caf\xe9")
        text, fmt = M.read_doc(self.path)
        with mock.patch.object(tempfile, "mkstemp") as create:
            with self.assertRaises(UnicodeEncodeError):
                M.write_doc(self.path, text + "😀", fmt)
            create.assert_not_called()
        self.assertEqual(self.path.read_bytes(), b"caf\xe9")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def save_as_doc(self):
        doc = M.ReadingDoc()
        doc.win = mock.Mock(docs=[doc], folder_visible=False, settings={"mark_changes": False})
        doc.path = str(self.path)
        doc.win.ask_save_name.return_value = str(self.path.with_name("copy.md"))
        doc.ready = doc.dirty = True
        doc.loading = doc.load_failed = False
        doc.text = mock.Mock(return_value="recovered")
        doc.after_save = mock.Mock()
        doc.fmt = M.DEFAULT_FMT.copy()
        return doc

    def test_save_as_after_failed_load(self):
        doc = self.save_as_doc()
        self.path.write_bytes(b"original")
        doc.load_failed = True
        doc.failed_text = "# Cannot open file\n\nerror"
        for text in ("", "# Cannot open file\n\nerror\n", "   "):
            doc.text.return_value = text
            doc.save(save_as=True)
        doc.win.ask_save_name.assert_not_called()
        self.assertEqual(doc.win.message.call_count, 3)
        doc.text.return_value = "recovered"
        dest = doc.win.ask_save_name.return_value
        doc.win.ask_save_name.side_effect = [doc.path, dest]
        doc.save(save_as=True)
        self.assertTrue(doc.load_failed)
        doc.save(save_as=True)
        self.assertFalse(doc.load_failed)
        self.assertEqual(doc.path, dest)
        self.assertEqual(Path(dest).read_text(), "recovered")
        self.assertEqual(self.path.read_bytes(), b"original")

    def test_save_as_session_and_positions(self):
        doc = self.save_as_doc()
        old = doc.path
        self.path.write_text("original")
        w = M.ReadingWindow()
        w.ask_save_name = doc.win.ask_save_name
        w.schedule_history = w.highlight_section = mock.Mock()
        doc.win = w
        w.doc, w.docs = doc, [doc]
        w.settings = {"restore_tabs": True, "mark_changes": False}
        w.ordered_docs = lambda: w.docs
        w.comment_store = M.CommentStore(str(self.path.with_name("comments.json")))
        history = w.history_store = M.ReadingHistory(self.path.with_name("reading.json"))
        history.remember(old, 10, 0.5)
        history.toggle(old, 10, "original")
        doc.save(save_as=True)
        doc.reading_ready = True
        doc.record_scroll(2, 0.1)
        w.save_session()
        restored = M.ReadingHistory(history.path)
        self.assertEqual(restored.tabs, [doc.path])
        self.assertEqual(restored.active, doc.path)
        self.assertEqual(restored.recent[0], doc.path)
        self.assertEqual(restored.positions, {old: [10, 0.5], doc.path: [2, 0.1]})
        self.assertEqual(restored.bookmarks, {old: {10: "original"}})

    def test_save_as_recovered_text_with_error_heading(self):
        doc = self.save_as_doc()
        self.path.write_bytes(b"original")
        doc.load_failed = True
        doc.failed_text = "# Cannot open file\n\nerror"
        doc.text.return_value = "# Cannot open file\n\nerror\n\nmy recovered notes"
        doc.save(save_as=True)
        self.assertEqual(Path(doc.path).read_text(), doc.text.return_value)
        self.assertEqual(self.path.read_bytes(), b"original")

    def test_save_as_not_ready(self):
        doc = self.save_as_doc()
        doc.ready, doc.loading = True, True
        doc.save(save_as=True)
        doc.ready, doc.loading = False, False
        doc.save()   # Ctrl+S on a large file still in preview mode: nothing to save
        doc.win.ask_save_name.assert_not_called()
        doc.text.assert_not_called()

    def test_save_as_large_preview(self):
        doc = self.save_as_doc()
        doc.ready, doc.dirty, doc.text_cache = False, False, "large text"
        doc.save(save_as=True)
        doc.text.assert_not_called()
        self.assertEqual(Path(doc.path).read_text(), "large text")

    def test_same_source_unreadable(self):
        with mock.patch.object(os.path, "samefile", side_effect=PermissionError()):
            self.assertFalse(M.same_source(str(self.path), str(self.path.with_name("other.md"))))
            self.assertTrue(M.same_source(str(self.path), str(self.path)))

    def test_save_as_encoding_cancel(self):
        doc = self.save_as_doc()
        doc.fmt["encoding"] = "cp1252"
        doc.text.return_value = "😀"
        doc.win.ask.return_value = False
        doc.save(save_as=True)
        doc.win.ask.assert_called_once()
        self.assertEqual(doc.path, str(self.path))
        self.assertEqual(doc.fmt["encoding"], "cp1252")
        self.assertFalse(Path(doc.win.ask_save_name.return_value).exists())
        doc.after_save.assert_not_called()

    def test_encoding_prompt(self):
        self.path.write_bytes(b"caf\xe9\r\n")
        text, fmt = M.read_doc(self.path)
        doc = mock.Mock(path=self.path, fmt=fmt)
        doc.win.ask.side_effect = [False, True]
        self.assertFalse(M.save_doc(doc, text + "😀"))
        self.assertEqual(self.path.read_bytes(), b"caf\xe9\r\n")
        self.assertEqual(doc.fmt["encoding"], "cp1252")
        self.assertTrue(M.save_doc(doc, text + "😀"))
        self.assertEqual(self.path.read_bytes(), "café\r\n😀".encode())
        self.assertEqual(doc.fmt, dict(M.DEFAULT_FMT, newline="\r\n"))

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_modes(self):
        old = os.umask(0o027)
        try:
            M.write_doc(self.path, "new", M.DEFAULT_FMT)
        finally:
            os.umask(old)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        self.path.chmod(0o604)
        M.write_doc(self.path, "changed", M.DEFAULT_FMT)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o604)

    def test_link(self):
        self.path.write_bytes(b"old")
        link = self.path.with_name("link.md")
        link.symlink_to(self.path.name)
        M.write_doc(link, "new", M.DEFAULT_FMT)
        self.assertTrue(link.is_symlink())
        self.assertEqual(self.path.read_bytes(), b"new")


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
        self.assertEqual(kinds(M.scan_tree("[^1]: a footnote renders at the end\n")[0]), [])

    def test_python_markdown_quirks(self):
        # "---" over "---" is a setext heading (that processor runs before the rule one)
        self.assertEqual(kinds(M.scan_tree("p\n\n---\n---\n\nq\n")[0]), [(0, "p"), (2, "h"), (5, "p")])
        # a list under a numbered item, indented less than 4
        tree = M.scan_tree("2. must not:\n   * a\n   * b\n\n3. x\n")[0]
        self.assertEqual([kinds(li[2]) for li in tree[0][2]], [[(0, "p"), (1, "ul")], [(4, "p")]])
        # an item right after an indented paragraph of the one before
        tree = M.scan_tree("*   a\n\n    more\n*   b\n")[0]
        self.assertEqual(len(tree[0][2]), 2)
        self.assertEqual(kinds(tree[0][2][0][2]), [(0, "p"), (2, "p")])
        # a fence line with no closing fence is paragraph text and does not cut the paragraph
        self.assertEqual(kinds(M.scan_tree("x\n~~~\n\ny\n")[0]), [(0, "p"), (3, "p")])
        # a nested list indented by 4 is still a nested list
        tree = M.scan_tree("- a\n    - nested\n- b\n")[0]
        self.assertEqual(kinds(tree[0][2][0][2]), [(0, "p"), (1, "ul")])

    def test_bad_fence_opener_is_text(self):
        self.assertEqual(kinds(M.scan_tree("```a`b\nx\n```\n")[0])[0], (0, "p"))
        self.assertEqual(kinds(M.scan_tree("~~~:\nx\n~~~\n")[0]), [(0, "code")])   # any words may follow, as on GitHub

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
                # <img ... /> also arrives here (via handle_startendtag); void tags never raised depth
                if tag not in ("hr", "br", "img"):
                    self.depth -= 1
        t = Top()
        t.feed(body)
        self.assertEqual(len(M.scan_tree(text)[0]), t.n)


class FrontMatter(unittest.TestCase):
    DOC = "---\ntitle: \"Hi: there\"\ntags:\n  - a\n  - b\n# a comment\n---\n\n# Heading\n\ntext\n"

    def test_table_and_tree(self):
        self.assertEqual(M.front_matter(self.DOC), ([["title", "Hi: there"], ["tags", "- a\n- b"]], 7))
        body = M.render_body(self.DOC)
        self.assertTrue(body.startswith('<table class="front-matter">'))
        self.assertNotIn("<hr", body)
        self.assertIn('<h1 id="heading">Heading</h1>', body)
        self.assertEqual(kinds(M.scan_tree(self.DOC)[0]), [(0, "table"), (8, "h"), (10, "p")])

    def test_not_front_matter(self):
        for doc in ("---\n\ntext\n\n---\n", "---\nSome para\n---\n", "a\n---\nb: c\n---\n",
                    "---\ntitle: never closed\n", "--- \n- item: x\n---\n"):
            self.assertIsNone(M.front_matter(doc), doc)
            self.assertNotIn("front-matter", M.render_body(doc))

    def test_only_at_document_start(self):
        doc = "---\ntitle: x\n---\n\npara\n"
        self.assertNotIn("front-matter", M.render_body(doc, False))
        self.assertEqual(kinds(M.scan_tree(doc, False)[0])[0], (0, "hr"))
        self.assertEqual(kinds(M.scan_tree("---\r\ntitle: x\r\n---\r\n# H\r\n")[0]), [(0, "table"), (3, "h")])

    def test_block_text(self):
        rows = M.front_matter("---\na: >\n  one\n  two\nb: |-\n  x\n    y\n---\n")[0]
        self.assertEqual(rows, [["a", "one two"], ["b", "x\n  y"]])

    def test_escaped(self):
        self.assertNotIn("<b>", M.render_body("---\ntitle: <b>x</b>\n---\n"))


class GitHubExtras(unittest.TestCase):
    def test_strikethrough(self):
        body = M.render_body("a ~~b c~~ d `~~e~~` ~~~f~~~\n")
        self.assertIn("a <del>b c</del> d <code>~~e~~</code>", body)
        self.assertNotIn("<del>f", body)

    def test_bare_links(self):
        body = M.render_body("See https://x.org/a_b_c. (https://y.org/p(1)) [https://a.com](https://b.com) "
                             "<https://c.com> `https://d.com` <a href=\"https://e.com\">e</a> README.md\n")
        self.assertIn('<a href="https://x.org/a_b_c">https://x.org/a_b_c</a>.', body)
        self.assertIn('(<a href="https://y.org/p(1)">https://y.org/p(1)</a>)', body)
        self.assertIn('<a href="https://b.com">https://a.com</a>', body)
        self.assertIn("<code>https://d.com</code>", body)
        self.assertIn('<a href="https://e.com">e</a>', body)
        self.assertEqual(body.count("<a "), 5)

    def test_task_lists(self):
        body = M.render_body("- [ ] todo\n- [x] done\n- [y] text\n")
        self.assertIn('<li class="task-item"><input type="checkbox" class="task" disabled> todo</li>', body)
        self.assertIn("disabled checked> done", body)
        self.assertIn("<li>[y] text</li>", body)
        tree = M.scan_tree("- [x] done one\n\n- [ ] two\n")[0]
        self.assertEqual(tree[0][2][0][2][0][3], "done one")

    def test_footnotes(self):
        doc = "Text here[^n] more.\n\n[^n]: The note\n    continued\n\n    second para\n\nAfter\n"
        body = M.render_body(doc)
        self.assertIn('class="footnote-ref" href="#fn:n">1</a>', body)
        self.assertIn('<div class="footnote">', body)
        tree = M.scan_tree(doc)[0]
        self.assertEqual(kinds(tree), [(0, "p"), (7, "p")])
        self.assertEqual(tree[0][3], "text")   # "here" is glued to the number in the preview
        self.assertEqual(M.doc_refs("[^n]: note\n[a]: http://a\n"), "[a]: http://a")


class Math(unittest.TestCase):
    def test_inline_and_display(self):
        body = M.render_body("E $e^{i\\pi}_1$ and $`a_b`$.\n\n$$\nx_1 * y_2\n$$\n\n```math\na < b\n```\n")
        self.assertIn('E <span class="math-inline">e^{i\\pi}_1</span> and <span class="math-inline">a_b</span>.', body)
        self.assertIn('<p><span class="math-display">x_1 * y_2</span></p>', body)
        self.assertIn('<div class="math-block">a &lt; b</div>', body)
        self.assertNotIn("<em>", body)

    def test_not_math(self):
        for src, want in [("costs $5 and $10\n", "costs $5 and $10"), ("a $ b $ c\n", "a $ b $ c"),
                          ("US$5\n", "US$5"), ("\\$x$\n", "&#36;x$"), ("`$x$`\n", "<code>$x$</code>"),
                          ("    $a_b$\n", "$a_b$\n</code>"), ("[l](http://x/$a$b)\n", 'href="http://x/$a$b"'),
                          ('<span title="$a$">t</span>\n', 'title="$a$"'), ("$a\n\nb$\n", "<p>$a</p>"),
                          ("say '$ns'\nlater x$.\n", "'$ns'")]:
            body = M.render_body(src)
            self.assertIn(want, body, src)
            self.assertNotIn("math-", body, src)

    def test_scroll_keys(self):
        self.assertEqual(M.block_key("The value $x^2$ is big"), "the value")
        tree, _ = M.scan_tree("Para $x$\n\n```math\na\n```\n")
        self.assertEqual([b[1] for b in tree], ["p", "code"])

    def test_katex_bundle(self):
        js = M.lib_js("katex")
        self.assertIsNotNone(js, "src/vendor/katex missing")
        self.assertIn("data:font/woff2;base64,", js)
        self.assertNotIn("url(fonts/", js)
        self.assertIsNone(M.lib_js("nope"))


class Mermaid(unittest.TestCase):
    def test_block(self):
        body = M.render_body("Text\n\n```mermaid\ngraph TD\n  A-->B & C<D\n```\n\n~~~ Mermaid\npie\n~~~\n")
        self.assertIn('<div class="mermaid-block">graph TD\n  A--&gt;B &amp; C&lt;D</div>', body)
        self.assertIn('<div class="mermaid-block">pie</div>', body)
        self.assertNotIn("codehilite", body)

    def test_not_mermaid(self):
        for src in ("```text\nmermaid\n```\n", "a `mermaid` b\n", "    ```mermaid\n    x\n    ```\n"):
            self.assertNotIn("mermaid-block", M.render_body(src), src)

    def test_scroll_keys(self):
        tree, _ = M.scan_tree("Para\n\n```mermaid\ngraph TD\n```\n\nEnd\n")
        self.assertEqual([b[1] for b in tree], ["p", "code", "p"])

    def test_bundle(self):
        js = M.lib_js("mermaid")
        self.assertIsNotNone(js, "src/vendor/mermaid missing")
        self.assertIn("mdMermaid()", js)
        self.assertNotIn("new Function(", js)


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


class LargeUpdates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old_dir, M.RENDER_CACHE_DIR = M.RENDER_CACHE_DIR, os.path.join(self.tmp, "chunks")
        M._render_mem.clear()

    def tearDown(self):
        M.RENDER_CACHE_DIR = self.old_dir
        M._render_mem.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def doc(self):
        parts = []
        for i in range(12):
            use = "See [the docs][docs], [Foo\n bar] and [x][]. " if i in (2, 9) else ""
            parts.append(f"# Part {i}\n\n{use}" + "\n\n".join(f"para {i}.{j} words" for j in range(30)))
        return "\n\n".join(parts) + "\n\n[docs]: http://a\n[foo bar]: http://b\n[x]: http://x\n"

    @staticmethod
    def apply(old, plan):
        ops, final, starts, total, refs = plan
        page = list(old)
        for at, dele, idx in ops:
            page[at:at + dele] = [final[k] for k in idx]
        return page

    def test_definition_change_renders_only_its_users(self):
        text = self.doc()
        old, refs = M.split_chunks(text, 400), M.doc_refs(text)
        new = text.replace("[docs]: http://a", "[docs]: http://changed")
        plan = M.large_update_plan(old, refs, new, 400)
        ops, final, starts, total, refs2 = plan
        self.assertEqual(self.apply(old, plan), final)
        self.assertEqual("\n".join(final), new)
        users = M.ref_users(final, {"docs"})
        self.assertEqual(len(users), 3)   # two chunks that link to it + the one holding the definition
        redone = sorted(k for _, _, idx in ops for k in idx)
        self.assertEqual(sorted(set(users) | {len(final) - 1}), redone)   # users + the edited chunk
        self.assertLess(len(redone), len(final) // 3)
        self.assertIn("http://changed", refs2)

    def test_label_matching(self):
        chunks = ["a [Foo\n  Bar] b", "[FOO BAR][]", "[t][foo bar]", "[foo] bar", "foo bar"]
        self.assertEqual(M.ref_users(chunks, {"foo bar"}), [0, 1, 2])
        self.assertEqual(M.ref_map("[A  b]: u1\n[a B]: u2"), {"a b": "[a B]: u2"})

    def test_no_change_is_none(self):
        text = self.doc()
        self.assertIsNone(M.large_update_plan(M.split_chunks(text, 400), M.doc_refs(text), text, 400))

    def test_fuzz_untouched_chunks_render_the_same(self):
        rnd = random.Random(5)
        words = ["[a]", "[b][]", "[t][c]", "text", "", "", "# h", "- li"]
        defs = ["[a]: http://a", "[b]: http://b", "[c]: http://c", "[a]: http://a2", "[c]: http://c 'T'"]
        for _ in range(150):
            lines = [rnd.choice(words + defs) for _ in range(rnd.randint(5, 120))]
            text = "\n".join(lines)
            old, refs = M.split_chunks(text, 40), M.doc_refs(text)
            new = lines[:]
            for _ in range(rnd.randint(1, 3)):
                k = rnd.randint(0, len(new))
                if rnd.random() < 0.6:
                    new[k:k] = [rnd.choice(words + defs)]
                else:
                    del new[k:k + rnd.randint(1, 4)]
            new = "\n".join(new)
            plan = M.large_update_plan(old, refs, new, 40)
            if plan is None:
                self.assertEqual(M.doc_refs(new), refs)
                continue
            ops, final, starts, total, refs2 = plan
            self.assertEqual(self.apply(old, plan), final)
            redone = {k for _, _, idx in ops for k in idx}
            for k, chunk in enumerate(final):
                if k not in redone:   # what is on the page must be what a fresh render gives
                    self.assertEqual(M.render_body(chunk + "\n\n" + refs if refs else chunk),
                                     M.render_body(chunk + "\n\n" + refs2 if refs2 else chunk))

    def test_render_cache(self):
        a = M.render_chunk("# Hi *there*\n\n[l][x]", "[x]: http://x", 5)
        self.assertEqual(a[2], 5)
        self.assertIn('href="http://x"', a[0])
        self.assertEqual(len(os.listdir(M.RENDER_CACHE_DIR)), 1)
        M._render_mem.clear()
        b = M.render_chunk("# Hi *there*\n\n[l][x]", "[x]: http://x", 9)
        self.assertEqual(b[:2], a[:2])
        self.assertEqual(b[2], 9)
        M.RENDER_CACHE_BYTES, old = 0, M.RENDER_CACHE_BYTES
        try:
            M._prune_render_cache()
        finally:
            M.RENDER_CACHE_BYTES = old
        self.assertEqual(os.listdir(M.RENDER_CACHE_DIR), [])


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

    def test_emphasis_across_lines(self):
        s = self.spans("Some **bold\ntext** and *it\nalic* `co\nde`\n\n- a *x\n- b* y\n\n> q **b\n> c**\n\nend **x\n\ny** z\n")
        self.assertIn(("md-bold", "**bold\ntext**"), s)
        self.assertIn(("md-italic", "*it\nalic*"), s)
        self.assertIn(("md-code", "`co\nde`"), s)
        self.assertIn(("md-bold", "**b\n> c**"), s)
        self.assertNotIn("*x\n- b*", [t for _, t in s])         # list items are separate paragraphs
        self.assertNotIn("**x\n\ny**", [t for _, t in s])      # a blank line ends a paragraph

    def test_list_continuation_is_not_code(self):
        s = self.spans("- item\n\n    still the item\n")
        self.assertNotIn("md-fence", [t for t, _ in s])

    def test_window_matches_full_colouring(self):
        rnd = random.Random(3)
        pieces = ["# h", "para *it* **b**", "```py", "```", "> q", "- l", "    ind", "", "", "x | y", "|---|"]
        for _ in range(300):
            text = "\n".join(rnd.choice(pieces) for _ in range(rnd.randint(1, 80)))
            fences, ends = M.FenceMap().update(text)
            self.assertEqual(sorted(M.window_spans(text, 0, fences, ends)), sorted(M.md_spans(text)))
            # a window in the middle colours fenced code it starts inside of
            a = rnd.randint(0, len(text))
            for tag, x, y in M.window_spans(text[a:], a, fences, ends):
                self.assertTrue(a <= x <= y <= len(text))


class FindAndUndo(unittest.TestCase):
    def test_js_regex(self):
        self.assertEqual(M.js_regex(r"(?P<w>[a-z]+) (?P=w)", True), (r"(?<w>[a-z]+) \k<w>", "m"))
        self.assertEqual(M.js_regex(r"\Aa\Z", False), (r"(?<![\s\S])a(?![\s\S])", "mi"))
        self.assertEqual(M.js_regex(r"(?s)a.b(?#note)", True), ("a.b", "ms"))
        self.assertEqual(M.js_regex(r"[]a]\A", True)[0], r"[\]a](?<![\s\S])")
        self.assertEqual(M.js_regex(r"[\Z]", True)[0], r"[\Z]")
        self.assertEqual(M.js_regex("(?x) a\\ b  # comment\n [ #] \\# (?P<n>x)", True), ("a b[ #]#(?<n>x)", "m"))
        self.assertEqual(M.js_regex(r"(?xi)[]a b]+", True), (r"[\]a b]+", "mi"))

    def test_verbose_strip_matches_python(self):
        import re
        pats = ["(?x) foo \\  bar  # c", "(?x)\n [ #]+ \\# x # c\n (\\d+)\n", "(?x)[]a b]+ | z"]
        for pat in pats:
            plain = M.strip_verbose(pat[4:])
            for sample in ["foo bar", "foo  bar", " ##  # x12", "]a b z"]:
                self.assertEqual([m.group() for m in re.finditer(pat, sample)],
                                 [m.group() for m in re.finditer(plain, sample)], (pat, sample))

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


class FolderScan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def files(self, *paths):
        for name in paths:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def test_visible_files_and_folders_first(self):
        self.files("a.TXT", "B.markdown", "ab.md", ".hidden.md", "x.png", "empty/no.pdf",
                   "node_modules/b.md", ".git/c.md", ".folder/a.md", "z/deep/a.md", "Y/b.txt")
        self.assertEqual(M.scan_folder(self.root), ([("Y", True), ("z", True), ("a.TXT", False),
                                                    ("ab.md", False), ("B.markdown", False)], False))

    def test_filter_includes_ancestors(self):
        self.files("notes/sub/Travel.md", "other/sub/list.md", "travel.txt", "logs/a.md")
        self.assertEqual(M.scan_folder(self.root, "TRAV"), ([("notes", True), ("travel.txt", False)], False))
        self.assertEqual(M.scan_folder(self.root, "logs"), ([("logs", True)], False))

    def test_cap(self):
        self.files("a.md", "b.txt", "c.md")
        rows, capped = M.scan_folder(self.root, limit=2)
        self.assertTrue(capped)
        self.assertEqual(len(rows), 2)
        self.assertFalse(M.scan_folder(self.root, limit=3)[1])

    def test_stamps_of_every_folder_looked_into(self):
        self.files("a.md", "empty/deep/no.pdf", ".git/c.md")
        for folder in (self.root, self.root / "empty", self.root / "empty/deep"):
            os.utime(folder, (1000, 1000))
        stamps = {}
        M.scan_folder(str(self.root), stamps=stamps)
        self.assertEqual({os.path.relpath(p, self.root) for p in stamps}, {".", "empty", os.path.join("empty", "deep")})
        self.assertEqual(stamps[str(self.root)], M.folder_stamp(str(self.root)))
        self.assertIsNone(M.folder_stamp(str(self.root / "gone")))
        os.utime(self.root)   # changed just now: the next change might get the same time, so never trust this one
        M.scan_folder(str(self.root), stamps=stamps)
        self.assertNotEqual(stamps[str(self.root)], M.folder_stamp(str(self.root)))

    def test_find_note(self):
        self.files("a/Plan.md", "a/b/plan.md", "a/b/Other.md", "x/b/Other.md", ".git/hidden.md", "node_modules/pkg.md")
        root = str(self.root)
        self.assertEqual(M.find_note("PLAN.md", root), str(self.root / "a/Plan.md"))   # the nearest one
        self.assertEqual(M.find_note("../x/b/other.md", root), str(self.root / "x/b/Other.md"))
        self.assertEqual(M.find_note("b/Other.md", root), str(self.root / "a/b/Other.md"))
        for missing in ("hidden.md", "pkg.md", "nope.md", "", ".."):
            self.assertIsNone(M.find_note(missing, root), missing)
        self.assertIsNone(M.find_note("Other.md", root, limit=2))

    def test_symlink_loop(self):
        self.files("sub/no.png", "ok.md")
        try:
            (self.root / "sub/loop").symlink_to(self.root, target_is_directory=True)
            (self.root / "alias.md").symlink_to(self.root / "ok.md")
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertEqual(M.scan_folder(self.root), ([("ok.md", False)], False))


class WikiLinks(unittest.TestCase):
    def links(self, text):
        return re.findall(r'<a href="([^"]*)">(.*?)</a>', M.render_body(text))

    def test_links_to_other_files(self):
        self.assertEqual(self.links("[[Note]], [[a/My Note#Some Heading|see it]]: [[b.md#x]] [[pic.png]]"), [
            ("Note.md?wiki", "Note"), ("a/My%20Note.md?wiki#some-heading", "see it"),
            ("b.md?wiki#x", "b.md &gt; x"), ("pic.png", "pic.png")])
        self.assertEqual(self.links("| a |\n|---|\n| [[N\\|label]] |"), [("N.md?wiki", "label")])
        self.assertEqual(self.links("[[#Here|x]]"), [("#here", "x")])
        self.assertEqual(self.links("[[/top/N]] [[javascript:alert(1)]]"),
                         [("top/N.md?wiki", "/top/N"), ("javascript%3Aalert%281%29.md?wiki", "javascript:alert(1)")])

    def test_things_that_are_not_links(self):
        for text in ("`[[Note]]`", "```\n[[bin]]\n```", "if [[ -f x ]]; then", "[[1]]", "x[[i]]", "![[pic.png]]",
                     "\\[[Note]]", "[[]]", "[[a\nb]]", "[[1, 2]]", "[[1-3]]", "[[:space:]]",
                     'x <img alt="[[x]]" src="a.png"> y'):
            self.assertEqual(self.links(text), [], text)
        self.assertEqual(self.links("[[1]](https://x.y)"), [("https://x.y", "[1]")])
        self.assertEqual(self.links("[see [[Note]] now](https://x.y)"), [("https://x.y", "see [[Note]] now")])
        self.assertIn('href="[[u]]" title="[[t]]"', M.render_body('[x](<[[u]]> "[[t]]")'))
        self.assertEqual(len(self.links("(see [[Note]]) " * 3)), 3)
        self.assertEqual(self.links("[a] [[Note]] [b](u)"), [("Note.md?wiki", "Note"), ("u", "b")])
        self.assertEqual(self.links("[[2026-12-24]]"), [("2026-12-24.md?wiki", "2026-12-24")])
        self.assertIn('class="footnote-ref"', M.render_body("a [[^1]]\n\n[^1]: note"))
        self.assertEqual(self.links("see [[ref]]\n\n[ref]: https://x.y"), [])   # not Ref.md: the name is taken

    def test_exports_have_plain_links(self):
        self.assertIn('<a href="N.md#part">', M.export_html("[[N#Part]] and `?wiki`"))
        self.assertIn('<a href="N.md">', M.export_html("[[N]]"))
        self.assertIn('"https://x.y/p?wiki#a"', M.export_html("[p](https://x.y/p?wiki#a)"))

    def test_scroll_sync_key(self):
        self.assertEqual(M.block_key("See [[folder/Note#Part|the note]] now"), "see the note")


class ChangeMarks(unittest.TestCase):
    OLD = "# T\n\none\n\ntwo\n\nthree\n"

    def ranges(self, new, old=OLD, **kw):
        return M.change_ranges(M.track_changes(M.track_changes(None, old), new, **kw))

    def test_ranges(self):
        self.assertEqual(M.change_ranges(M.track_changes(None, self.OLD)), [])   # first time: nothing to compare with
        self.assertEqual(self.ranges(self.OLD), [])
        self.assertEqual(self.ranges("# T\n\none\n\nTWO\n\nthree\n"), [[4, 5]])
        self.assertEqual(self.ranges("# T\n\none\n\nnew\n\nnew too\n\ntwo\n\nthree\n"), [[4, 7]])   # one change
        self.assertEqual(self.ranges("# T\n\none\n\nthree\n"), [[4, 4]])
        self.assertEqual(self.ranges("# T\n\none\n\ntwo\n"), [[-1, -1]])
        self.assertEqual(self.ranges(""), [])

    def test_white_space_is_no_change(self):
        self.assertEqual(self.ranges("# T\n\n\none  \n\ntwo\n\nthree"), [])

    def test_marks_follow_edits(self):
        first = M.track_changes(M.track_changes(None, self.OLD), "# T\n\none\n\nTWO\n\n")
        self.assertEqual(M.change_ranges(first), [[4, 5]])
        own = M.track_changes(first, "mine\n\n# T\n\none\n\nTWO\n", False)
        self.assertEqual(M.change_ranges(own), [[6, 7]])
        again = M.track_changes(own, "mine\n\n# T\n\nONE\n\nx\n\nTWO\n")
        self.assertEqual(M.change_ranges(again), [[4, 9]])

    def test_removed_at_the_end_stays_marked(self):
        cut = M.track_changes(M.track_changes(None, self.OLD), "# T\n\none\n\ntwo\n")
        self.assertEqual(M.change_ranges(M.track_changes(cut, "x\n\n# T\n\none\n\ntwo\n", False)), [[-1, -1]])

    def test_long_texts_take_bounded_time(self):
        old = "\n".join("w%d" % (i * i % 97) for i in range(60000))
        new = "\n".join("w%d" % (i * 7 % 97) for i in range(60000))
        sections = ["\n".join("## S %d\n\n%s %d" % (i, word, i) for i in range(20000)) for word in ("old", "new")]
        lists = ["\n".join("- [ ] x\n%s %d" % (word, i) for i in range(20000)) for word in ("old", "new")]
        for a, b in ((old, new), sections, lists):
            began = time.monotonic()
            self.assertTrue(self.ranges(b, a))
            self.assertLess(time.monotonic() - began, 4)
        self.assertEqual(self.ranges(sections[1], sections[0])[:2], [[2, 3], [5, 6]])   # not the headings

    def test_line_steps_rebuild_the_new_text(self):
        rnd = random.Random(4)
        for size, words in ((8, 4), (300, 30), (900, 2000), (900, 5)):
            for _ in range(12):
                old = [str(rnd.randrange(words)) for _ in range(rnd.randrange(size))]
                new = list(old)
                for _ in range(rnd.randrange(12)):
                    at = rnd.randrange(len(new) + 1)
                    new[at:at + rnd.randrange(size // 4 + 1)] = [str(rnd.randrange(words)) for _ in range(rnd.randrange(4))]
                a = c = 0
                for tag, i, j, k, m in M.line_steps(old, new):
                    self.assertEqual((i, k), (a, c))   # no gaps
                    self.assertEqual(old[i:j] == new[k:m] and i < j, tag == "equal", (tag, old[i:j], new[k:m]))
                    a, c = j, m
                self.assertEqual((a, c), (len(old), len(new)))

    def test_footnotes_and_link_definitions(self):
        old = "Text[^n] [l].\n\n[^n]: old\n    more\n\n[l]: https://a.b\n\n```\n[x]: y\n```\n"
        for a, b, want in (("old", "new", [[-2, "n"]]), ("more", "MORE", [[-2, "n"]]), ("a.b", "a.c", []), ("y", "z", [[8, 9]])):
            new = old.replace(a, b)
            self.assertEqual(M.change_ranges(M.track_changes(M.track_changes(None, old), new), new), want, b)

    def test_store_keeps_hashes_only_and_drops_old_files(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(M, "cache_home", return_value=tmp), \
                mock.patch.object(M, "SEEN_FILES", 2):
            self.assertIsNone(M.load_seen("/x/a.md"))
            for i, name in enumerate(("/x/a.md", "/x/b.md", "/x/c.md")):
                M.save_seen(name, M.track_changes(None, "secret words\n\n" + name))
                os.utime(M.seen_file(name), (i + 1, i + 1)) if i < 2 else None
            self.assertIsNone(M.load_seen("/x/a.md"))
            stored = Path(M.seen_file("/x/c.md")).read_text()
            self.assertNotIn("secret", stored)
            again = M.track_changes(M.load_seen("/x/c.md"), "secret words\n\nnew\n\n/x/c.md")
            self.assertEqual(M.change_ranges(again), [[2, 3]])
            Path(M.seen_file("/x/c.md")).write_bytes(b"\xff\xfe")
            self.assertIsNone(M.load_seen("/x/c.md"))


class Settings(unittest.TestCase):
    def test_defaults_and_bad_values(self):
        self.assertEqual(M.clean_settings(None), M.DEFAULT_SETTINGS)
        s = M.clean_settings({"wrap": "no", "editor_size": 3, "preview_width": "huge", "editor_font": 5, "junk": 1})
        self.assertEqual(s, M.DEFAULT_SETTINGS)

    def test_folder_settings(self):
        folder = os.path.abspath("notes ")
        s = M.clean_settings({"last_folder": folder, "recent_folders": [None, "relative", folder],
                              "folder_width": 312})
        self.assertEqual(s["last_folder"], folder)
        self.assertEqual(s["recent_folders"], [folder])
        self.assertEqual(s["folder_width"], 312)
        self.assertEqual(M.clean_settings({"folder_width": -1, "recent_folders": "bad",
                                           "last_folder": "relative"}), M.DEFAULT_SETTINGS)

    def test_valid_values_kept(self):
        raw = {"wrap": False, "editor_size": 14, "preview_width": "wide", "editor_font": " Fira Code ",
               "open_in_edit": True, "scroll_sync": False, "check_updates": False}
        s = M.clean_settings(raw)
        self.assertEqual(s["editor_font"], "Fira Code")
        self.assertEqual({k: s[k] for k in raw if k != "editor_font"}, {k: v for k, v in raw.items() if k != "editor_font"})

    def test_round_trip_and_broken_file(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "sub", "settings.json")
            self.assertEqual(M.load_settings(p), M.DEFAULT_SETTINGS)
            M.save_settings(dict(M.DEFAULT_SETTINGS, preview_width="full"), p)
            self.assertEqual(M.load_settings(p)["preview_width"], "full")
            open(p, "w").write("{not json")
            self.assertEqual(M.load_settings(p), M.DEFAULT_SETTINGS)
        finally:
            shutil.rmtree(d)

    def test_page_width(self):
        self.assertTrue(M.render("x").startswith("<!doctype html><html><head>"))
        self.assertIn('data-width="wide"', M.render("x", width="wide"))
        self.assertIn('data-theme="dark" data-width="full"', M.render_shell("t", "dark", "full"))
        self.assertIn("removeAttribute", M.width_js("normal"))


class Shortcuts(unittest.TestCase):
    def test_mac_keys(self):
        linux = dict(r for _, rows in M.shortcut_sections() for r in rows)
        mac = dict((a, k) for _, rows in M.shortcut_sections(mac=True) for k, a in rows)
        self.assertEqual(linux["Ctrl+S"], "Save")
        self.assertEqual(mac["Save"], "Cmd+S")
        self.assertEqual(mac["Find and replace"], "Cmd+Option+F")
        self.assertEqual(mac["Back through followed links"], "Cmd+[")
        self.assertTrue(mac["Most recently used tab (hold Ctrl, tap Tab)"].startswith("Ctrl+Tab"))

    def test_readme_lists_the_same_keys(self):
        readme = open(os.path.join(os.path.dirname(SRC), "..", "README.md"), encoding="utf-8").read()
        for _, rows in M.SHORTCUTS:
            for aid, keys, _, _ in rows:
                first = keys[0] if aid else keys.split(" / ")[0].split(" ...")[0]
                if not first.startswith("Mouse"):
                    self.assertTrue("`%s`" % first in readme, first + " missing from the README")

    def test_defaults_are_valid_and_distinct(self):
        for mac in (False, True):
            seen = {}
            for aid in M.ACTIONS:
                for k in M.default_keys(aid, mac):
                    self.assertEqual(M.norm_key(k), k)
                    self.assertIsNone(M.check_new_key(k, mac), k)
                    self.assertNotIn(k, seen, "%s used by %s and %s" % (k, seen.get(k), aid))
                    seen[k] = aid
            self.assertEqual(len(M.key_bindings({}, mac)), len(seen))

    def test_norm_key(self):
        n = M.norm_key
        self.assertEqual(n("ctrl+shift+t"), "Ctrl+Shift+T")
        self.assertEqual(n("Shift+Ctrl+PageDown"), "Ctrl+Shift+PgDown")
        self.assertEqual(n("Ctrl++"), "Ctrl++")
        self.assertEqual(n("cmd+["), "Ctrl+[")
        self.assertEqual(n("Ctrl+Backtab"), "Ctrl+Shift+Tab")
        for bad in ("", "Ctrl+", "Hyper+K", "Ctrl+Nope", None, 5, "x" * 50):
            self.assertIsNone(n(bad), bad)

    def test_labels(self):
        self.assertEqual(M.key_label("Ctrl+Alt+F", True), "Cmd+Option+F")
        self.assertEqual(M.key_label("Ctrl++", True), "Cmd++")
        self.assertEqual(M.key_label("Meta+Tab", True), "Ctrl+Tab")
        self.assertEqual(M.keys_text([]), "None")
        self.assertEqual(M.with_key("Back", {}, "back", also="mouse back button"), "Back (Alt+Left or mouse back button)")
        s = {"shortcuts": {"back": []}}
        self.assertEqual(M.with_key("Back", s, "back", also="mouse"), "Back (mouse)")
        self.assertEqual(M.with_key("Save", s, "save"), "Save (Ctrl+S)")
        self.assertIn("Ctrl+=", M.zoom_tip({}))
        self.assertIn("Cmd+0", M.zoom_tip({}, True))

    def test_check_new_key(self):
        c = M.check_new_key
        self.assertIsNone(c("Ctrl+K"))
        self.assertIsNone(c("F5"))
        self.assertIsNone(c("Shift+F5"))
        self.assertIn("Ctrl or Alt", c("K"))
        self.assertIn("Ctrl or Alt", c("Shift+K"))
        self.assertIn("Cmd", c("K", True))
        self.assertIn("undo", c("Ctrl+Z"))
        self.assertIn("paste", c("Ctrl+V"))
        self.assertIn("tab", c("Alt+3"))
        self.assertIsNone(c("Alt+3", True))     # macOS jumps with Cmd+1..9
        self.assertIn("tab", c("Ctrl+3", True))
        self.assertIsNotNone(c(None))

    def test_save_as_respects_existing_override(self):
        self.assertEqual(M.key_bindings({})["Ctrl+Shift+S"], "save_as")
        settings = M.clean_settings({"shortcuts": {"replace": ["Ctrl+Shift+S"]}})
        self.assertEqual(M.action_keys(settings, "save_as"), [])
        self.assertEqual(M.key_bindings(settings)["Ctrl+Shift+S"], "replace")

    def test_folder_keys_respect_existing_overrides(self):
        settings = M.clean_settings({"shortcuts": {"replace": ["Ctrl+Shift+F"], "bookmark": ["Ctrl+B"]}})
        self.assertEqual(M.action_keys(settings, "open_folder"), [])
        self.assertEqual(M.action_keys(settings, "sidebar"), [])
        bindings = M.key_bindings(settings)
        self.assertEqual(bindings["Ctrl+Shift+F"], "replace")
        self.assertEqual(bindings["Ctrl+B"], "bookmark")

    def test_assign_and_settings(self):
        s = M.clean_settings({})
        new, lost = M.assign_key(s, "replace", ["Ctrl+Shift+J"])
        self.assertEqual((new, lost), ({"replace": ["Ctrl+Shift+J"]}, []))
        s["shortcuts"] = new
        self.assertEqual(M.key_bindings(s)["Ctrl+Shift+J"], "replace")
        self.assertNotIn("Ctrl+H", M.key_bindings(s))
        new, lost = M.assign_key(s, "find", ["Ctrl+Shift+J"])   # taken from replace
        self.assertEqual(lost, ["replace"])
        self.assertEqual(new, {"find": ["Ctrl+Shift+J"], "replace": []})
        new, _ = M.assign_key({"shortcuts": new}, "find", ["Ctrl+F"])   # back to its default: not stored
        self.assertEqual(new, {"replace": []})
        new, _ = M.assign_key({}, "zoom_in", ["Ctrl+K"])
        self.assertEqual(new, {"zoom_in": ["Ctrl+K"]})
        rows = dict((r[2], r) for _, rs in M.shortcut_rows(False, {"shortcuts": new}) for r in rs)
        self.assertEqual(rows["Zoom in (also Ctrl+scroll)"][1:], ("Ctrl+K", "Zoom in (also Ctrl+scroll)", True))
        self.assertFalse(rows["Save"][3])
        # what a hand-edited settings.json may contain
        s = M.clean_settings({"shortcuts": {"save": ["ctrl+k", "bad key", "Ctrl+K"], "nope": ["Ctrl+J"], "open": "Ctrl+O",
                                            "quit": []}})
        self.assertEqual(s["shortcuts"], {"save": ["Ctrl+K"], "quit": []})
        self.assertEqual(M.clean_settings({"shortcuts": 3})["shortcuts"], {})
        self.assertIsNot(M.clean_settings({})["shortcuts"], M.DEFAULT_SETTINGS["shortcuts"])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "settings.json")
            M.save_settings(dict(M.DEFAULT_SETTINGS, shortcuts={"save": ["Ctrl+K"]}), p)
            self.assertEqual(M.load_settings(p)["shortcuts"], {"save": ["Ctrl+K"]})
        # a key given twice in the file: the first action (table order) keeps it
        self.assertEqual(M.key_bindings({"shortcuts": {"open": ["Ctrl+N"]}})["Ctrl+N"], "new")


class PageSafety(unittest.TestCase):
    """Scripts inside a document must not run, and links may only open other apps when clicked (see the GUI tests
    for the real pages)."""

    HOSTILE = ("# T\n\n<script>document.title='x'</script>\n\n<img src=x onerror=\"document.title='y'\">\n\n"
               "[js](javascript:alert(1))\n")

    def nonces(self, html):
        import re
        csp = re.search(r"<meta http-equiv='Content-Security-Policy' content=\"([^\"]+)\">", html)
        self.assertTrue(csp, "page has a Content-Security-Policy")
        policy = csp.group(1)
        self.assertIn("object-src 'none'", policy)
        self.assertIn("base-uri 'none'", policy)
        self.assertIn("connect-src 'none'", policy)
        self.assertNotIn("unsafe", policy)
        allowed = re.search(r"script-src 'nonce-([\w-]+)'", policy).group(1)
        tags = re.findall(r"<script nonce='([\w-]+)'>", html)
        self.assertLess(html.index("Content-Security-Policy"), html.index("<script"), "policy comes before any script")
        return allowed, tags

    def test_render_has_policy_and_nonce(self):
        html = M.render(self.HOSTILE, "t")
        allowed, tags = self.nonces(html)
        self.assertEqual(tags, [allowed], "only our own script carries the nonce")
        self.assertNotIn("<script>document.title='x'</script>", html, "the document's script is only data in the page")
        self.assertIn("\\u003cscript>document.title='x'\\u003c/script>", html, "the script stays (blocked by the policy)")
        self.assertGreaterEqual(len(allowed), 20)
        self.assertNotEqual(allowed, self.nonces(M.render(self.HOSTILE, "t"))[0], "a new nonce for every page")

    def test_shell_has_policy_and_nonce(self):
        allowed, tags = self.nonces(M.render_shell("t", "auto"))
        self.assertEqual(tags, [allowed])

    def test_link_action(self):
        cases = [
            (("https", "", ""), "web"), (("HTTP", "", ""), "web"), (("mailto", "", ""), "web"),
            (("file", "/home/u/notes.md", ""), "md"), (("file", "/home/u/a.MARKDOWN", ""), "md"),
            (("file", "/home/u/notes.md", "localhost"), "md"),
            (("file", "//server/share/notes.md", "server"), "ask"),   # network share
            (("file", "/home/u/run.sh", ""), "ask"), (("file", "C:/Users/u/setup.exe", ""), "ask"),
            (("file", "/home/u/", ""), "ask"),
            (("steam", "", ""), "ask"), (("ms-settings", "", ""), "ask"), (("tel", "", ""), "ask"),
            (("javascript", "", ""), "block"), (("data", "", ""), "block"), (("about", "", ""), "block"),
            (("blob", "", ""), "block"), (("", "", ""), "block"),
        ]
        for args, want in cases:
            self.assertEqual(M.link_action(*args), want, args)

    def test_network_share(self):
        self.assertTrue(M.network_share("file", "server"))
        self.assertTrue(M.network_share("FILE", "10.0.0.5"))
        self.assertFalse(M.network_share("file", ""))
        self.assertFalse(M.network_share("file", "localhost"))
        self.assertFalse(M.network_share("https", "server"))

    def test_link_question(self):
        title, text = M.link_question("file:///home/u/run.sh")
        self.assertIn("file", title)
        self.assertIn("/home/u/run.sh", text)
        title, text = M.link_question("steam://run/1")
        self.assertIn("steam://run/1", text)


class CommandLine(unittest.TestCase):
    def run_cli(self, *args):
        import subprocess
        import sys
        return subprocess.run([sys.executable, SRC, *args], capture_output=True, text=True, timeout=60)

    def test_help(self):
        for flag in ("--help", "-h"):
            r = self.run_cli(flag)
            self.assertEqual(r.returncode, 0)
            self.assertTrue(r.stdout.startswith("Usage: mdview"))
            self.assertIn("--convert", r.stdout)
        self.assertIn("--force", self.run_cli("--convert", "--help").stdout)

    def test_unknown_option(self):
        r = self.run_cli("--bogus")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unknown option --bogus", r.stderr)

    def test_bad_options(self):
        self.assertEqual(M.bad_options(["a.md", "--qt", "--smoke-test", "--edit", "-e", "--new-window", "-n", "-psn_0_123", "-", "--nope"]), ["--nope"])

    def test_usage_lists_every_option(self):
        for opt in ("--version", "--qt", "--edit", "--new-window", "--convert", "--export-docx", "--set-repo", "--unset-repo", "--smoke-test"):
            self.assertIn(opt, M.USAGE)


@unittest.skipIf(sys.platform == "win32", "Unix sockets")
class SingleWindow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "w.sock")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def serve(self, server, count, busy=False):
        jobs = []

        def loop():
            for _ in range(count):
                conn, _ = server.accept()
                with conn:
                    reply, job = M.answer_launch(conn.recv(65536), busy)
                    conn.sendall(reply)
                    jobs.append(job)
        t = threading.Thread(target=loop, daemon=True)
        t.start()
        return t, jobs

    def test_message(self):
        with unittest.mock.patch.dict(os.environ, {"DESKTOP_STARTUP_ID": "x_TIME5", "XDG_ACTIVATION_TOKEN": ""}):
            msg = M.launch_message(["a b.md", "/x/é\udcff.md"])
        self.assertEqual(msg.count(b"\n"), 1)
        self.assertEqual(M.read_launch(msg), ([os.path.abspath("a b.md"), "/x/é\udcff.md"], "x_TIME5", True))
        for bad in (b"", b"[]", b"x", b'{"files": ["rel.md"], "token": "", "open": true}',
                    b'{"files": "/a", "token": "", "open": true}', b'{"files": [], "token": 1, "open": true}'):
            self.assertIsNone(M.read_launch(bad))
            self.assertEqual(M.answer_launch(bad, False), (b"error\n", None))

    def test_first_listens_and_later_launches_reach_it(self):
        reply, server = M.join_instance(self.path, M.launch_message(["/a.md"]))
        self.assertIsNone(reply)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        t, jobs = self.serve(server, 2)
        self.assertEqual(M.join_instance(self.path, M.launch_message(["/b.md"])), ("ok", None))
        self.assertEqual(M.join_instance(self.path, M.launch_message(["/c.md"], False)), ("ok", None))
        t.join(5)
        self.assertEqual(jobs[0][0], ["/b.md"])
        self.assertIsNone(jobs[1])   # only asked if a window is there
        server.close()

    def test_busy_and_stuck_windows_are_left_alone(self):
        _, server = M.join_instance(self.path, M.launch_message([]))
        t, jobs = self.serve(server, 1, busy=True)
        self.assertEqual(M.join_instance(self.path, M.launch_message(["/b.md"])), ("busy", None))
        t.join(5)
        self.assertEqual(jobs, [None])
        self.assertEqual(M.join_instance(self.path, M.launch_message(["/b.md"]), wait=0.2), ("", None))
        server.close()

    def test_socket_left_by_a_dead_window(self):
        M.join_instance(self.path, M.launch_message([]))[1].close()
        self.assertTrue(os.path.exists(self.path))
        reply, server = M.join_instance(self.path, M.launch_message([]))
        self.assertIsNone(reply)
        server.close()

    def test_name_depends_on_settings_folder_and_display(self):
        name = M.instance_name("gtk")
        self.assertNotEqual(name, M.instance_name("qt"))
        with unittest.mock.patch.dict(os.environ, {"DISPLAY": ":123"}):
            self.assertNotEqual(name, M.instance_name("gtk"))


class SelfUpdate(unittest.TestCase):
    def setUp(self):
        import hashlib
        self.tmp = tempfile.mkdtemp()
        self.real_cache = M.cache_home
        M.cache_home = lambda: self.tmp
        self.data = b"fake installer " * 1000
        self.src = os.path.join(self.tmp, "src.deb")
        open(self.src, "wb").write(self.data)
        self.rel = {"version": "99.0.0", "download": "file://" + self.src, "name": "mdview_99.0.0_all.deb",
                    "size": len(self.data), "sha256": hashlib.sha256(self.data).hexdigest(), "page": "", "notes": ""}

    def tearDown(self):
        M.cache_home = self.real_cache
        shutil.rmtree(self.tmp)

    def test_parse_release_asset_details(self):
        data = {"tag_name": "v2.0.0", "assets": [
            {"name": "mdview_2.0.0_all.deb", "browser_download_url": "https://x/a.deb", "size": 10,
             "digest": "sha256:" + "AB" * 32},
            {"name": "mdview-2.0.0-windows-setup.exe", "browser_download_url": "https://x/a.exe", "size": 20}]}
        rel = M.parse_release(data, "linux")
        self.assertEqual((rel["name"], rel["size"], rel["sha256"]), ("mdview_2.0.0_all.deb", 10, "ab" * 32))
        rel = M.parse_release(data, "windows")
        self.assertEqual((rel["download"], rel["sha256"]), ("https://x/a.exe", None))
        self.assertIsNone(M.parse_release(data, "macos")["download"])

    def test_can_install(self):
        self.assertTrue(M.can_install(self.rel, "deb"))
        self.assertFalse(M.can_install(self.rel, "exe"))
        self.assertFalse(M.can_install(dict(self.rel, download=None), "deb"))
        self.assertIsNone(M.update_kind())   # running from the repo, not the installed .deb

    def test_download_and_verify(self):
        seen = []
        path = M.download_release(self.rel, lambda d, t: seen.append((d, t)))
        self.assertEqual(open(path, "rb").read(), self.data)
        self.assertEqual(seen[-1], (len(self.data), len(self.data)))
        self.assertFalse(os.path.exists(path + ".part"))
        with self.assertRaises(ValueError):
            M.download_release(dict(self.rel, sha256="0" * 64))
        with self.assertRaises(ValueError):
            M.download_release(dict(self.rel, size=5))
        with self.assertRaises(OSError):
            M.download_release(self.rel, cancelled=lambda: True)

    def test_install_command(self):
        self.assertEqual(M.install_command("/a/b.deb", "deb")[:3], ["pkexec", "apt-get", "install"])
        self.assertEqual(M.install_command("/a/b.deb", "deb")[-1], "/a/b.deb")
        cmd = M.install_command("C:/x/setup.exe", "exe")
        self.assertEqual(cmd[0], "C:/x/setup.exe")
        self.assertIn("/SILENT", cmd)
        self.assertIn("/relaunch=1", cmd)

    def test_reopen(self):
        p = os.path.join(self.tmp, "reopen.json")
        M.save_reopen([self.src, "/no/such/file.md"], 1, p)
        self.assertEqual(M.take_reopen(p), ([self.src], 0))
        self.assertEqual(M.take_reopen(p), ([], 0))   # used once
        M.save_reopen([self.src], 0, p)
        real = M.time.time
        M.time.time = lambda: real() + M.REOPEN_FOR + 5
        try:
            self.assertEqual(M.take_reopen(p), ([], 0))   # too old
        finally:
            M.time.time = real


class DocxAssertions:
    def validate_docx(self, data):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.parts = {name: archive.read(name) for name in archive.namelist()}
        xml = {name: ET.fromstring(content) for name, content in self.parts.items()
               if name.endswith((".xml", ".rels"))}
        types = xml.pop("[Content_Types].xml")
        defaults = {t.get("Extension") for t in types if t.get("Extension")}
        overrides = {t.get("PartName")[1:] for t in types if t.get("PartName")}
        self.assertLessEqual(overrides, self.parts.keys())
        for name in self.parts.keys() - {"[Content_Types].xml"} - overrides:
            self.assertIn(name.rsplit(".", 1)[-1], defaults)
        relationships = {}
        for name, root in xml.items():
            if not name.endswith(".rels"):
                continue
            folder, filename = name.split("_rels/")
            ids = relationships[folder + filename[:-5]] = set()
            for rel in root:
                self.assertNotIn(rel.attrib["Id"], ids)
                ids.add(rel.attrib["Id"])
                if rel.get("TargetMode") != "External":
                    self.assertIn(posixpath.normpath(posixpath.join(folder, rel.attrib["Target"])), self.parts)
        orders = {
            "rPr": "rStyle rFonts b i strike color sz u shd vertAlign",
            "pPr": "pStyle keepNext numPr pBdr shd spacing ind jc outlineLvl",
            "sectPr": "pgSz pgMar",
        }
        for name, root in xml.items():
            for el in root.iter():
                for key, value in el.attrib.items():
                    if key.startswith(M.R):
                        self.assertIn(value, relationships.get(name, set()))
            for tag, order in orders.items():
                for props in root.iter(M.W+tag):
                    indices = [order.split().index(child.tag[len(M.W):]) for child in props]
                    self.assertEqual(indices, sorted(indices), tag)

        def values(tag, attr="id"):
            return [el.attrib[M.W+attr] for root in xml.values() for el in root.iter(M.W+tag)]

        for tag in ("footnote", "bookmarkStart", "bookmarkEnd"):
            ids = values(tag)
            self.assertEqual(len(ids), len(set(ids)), tag)
        self.assertCountEqual(values("bookmarkStart"), values("bookmarkEnd"))
        self.assertLessEqual(set(values("footnoteReference")), set(values("footnote")))
        self.assertLessEqual(set(values("numId", "val")), set(values("num", "numId")))
        self.assertLessEqual(set(values("abstractNumId", "val")), set(values("abstractNum", "abstractNumId")))
        for tag in ("pStyle", "rStyle", "basedOn"):
            self.assertLessEqual(set(values(tag, "val")), set(values("style", "styleId")))
        bookmarks = values("bookmarkStart", "name")
        for root in xml.values():
            for link in root.iter(M.W+"hyperlink"):
                if M.W+"anchor" in link.attrib:
                    self.assertIn(link.get(M.W+"anchor"), bookmarks)
            for field in root.iter(M.W+"fldSimple"):
                self.assertIn(field.get(M.W+"instr").split()[1], bookmarks)
        self.rels = xml["word/_rels/document.xml.rels"]
        return xml["word/document.xml"]


class ExportDocx(DocxAssertions, unittest.TestCase):
    office = shutil.which("soffice") or shutil.which("libreoffice")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def export(self, text):
        return self.validate_docx(M.export_docx(text, "A & B\x07", self.folder))

    def test_footnotes(self):
        doc = self.export("# Title\n\nFirst[^b] again[^b] last[^a]\n\n[^a]: A\n[^b]: **B** [link](https://example.org)")
        notes = ET.fromstring(self.parts["word/footnotes.xml"])
        self.assertEqual([el.get(M.W+"id") for el in doc.iter(M.W+"footnoteReference")], ["1", "2"])
        self.assertEqual(len(list(doc.iter(M.W+"fldSimple"))), 1)
        self.assertEqual([el.get(M.W+"type") for el in notes[:2]], ["separator", "continuationSeparator"])
        self.assertEqual(len(list(notes.iter(M.W+"footnoteRef"))), 2)
        self.assertIn("B", "".join(notes.find(f"./{M.W}footnote[@{M.W}id='1']").itertext()))
        self.assertTrue(any(r.get("Type").endswith("/footnotes") for r in self.rels))
        self.assertIn(b"wordprocessingml.footnotes+xml", self.parts["[Content_Types].xml"])
        self.assertNotIn("Notes", "".join(doc.itertext()))

    def test_equations(self):
        doc = self.export(r"""$\mathbf{x}_{i}^{2} \to \infty \pm \alpha \times \beta \cdot \pi \le \ge \ne \approx$

$$\left(\frac{\sqrt[3]{y}}{\sqrt{x}}\right) \text{a b}$$

$$\sum_{i=1}^n i + \int_0^1 x + \prod_{k=1}^n k$$

$$\begin{pmatrix}a&b\\c&d\end{pmatrix} \rightarrow \begin{bmatrix}1&2\\3&4\end{bmatrix}$$""")
        for tag, count in dict(oMath=4, oMathPara=3, sSubSup=1, f=1, rad=2, nary=3, m=2, mr=4,
                               sty=1, nor=1, d=3).items():
            self.assertEqual(len(list(doc.iter("{"+M.WORD_MATH+"}"+tag))), count, tag)
        self.assertIn("→∞±α×β⋅π≤≥≠≈", "".join(doc.itertext()))

    def test_everyday_word_equations(self):
        formulas = [
            r"\int_0^\infty e^{-x}\,dx = 1",
            r"x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}",
            r"\lim_{x \to 0} \frac{\sin x}{x} = 1",
            r"\left( \frac{a}{b} \right)^2",
            r"\mathbb{R}^n",
            r"\hat{x} + \bar{y} + \vec{v}",
            r"f(x) = \begin{cases} 1 & x > 0 \\ 0 & \text{otherwise} \end{cases}",
            r"a \quad b \qquad c \; d",
            r"\sum_{k=0}^{n} \binom{n}{k} = 2^n",
            r"\log_2 n, \ln x, \exp(x), \max_i a_i",
            r"\mathrm{d}x",
            r"x_1, \dots, x_n",
            r"\begin{bmatrix} a & b \\ c & d \end{bmatrix}",
            r"\{1,2\}",
            r"|x| \leq \|y\|",
            r"\mathcal{O}(n \log n)",
            r"\overline{AB}",
            r"\operatorname{tr}(A)",
            r"\sigma^2 = \frac{1}{N}\sum_{i=1}^N (x_i - \mu)^2",
            r"P(A \mid B) = \frac{P(B \mid A)P(A)}{P(B)}",
        ]
        ns = {"m": M.WORD_MATH}
        for source in formulas:
            with self.subTest(source=source):
                self.assertTrue(M.WordMath(source).sequence())
                self.assertIsNotNone(M.word_equation(source, True))
        doc = self.export("\n\n".join("$$" + source + "$$" for source in formulas))
        equations = doc.findall(".//m:oMath", ns)
        self.assertEqual(len(equations), 20)

        def check(index, path, value=None):
            node = equations[index].find(".//" + path, ns)
            self.assertIsNotNone(node, formulas[index])
            if value is not None:
                self.assertEqual(node.get("{" + M.WORD_MATH + "}val"), value)

        check(0, "m:nary/m:naryPr/m:chr", "∫")
        check(2, "m:func/m:fName/m:limLow/m:lim")
        check(4, "m:sSup/m:e/m:r/m:rPr/m:scr", "double-struck")
        check(5, "m:acc/m:accPr/m:chr", "\u0302")
        check(6, "m:d/m:dPr/m:begChr", "{")
        check(6, "m:d/m:dPr/m:endChr", "")
        check(6, "m:d/m:e/m:m/m:mr")
        check(8, "m:nary/m:e/m:d/m:e/m:f/m:fPr/m:type", "noBar")
        check(9, "m:func/m:fName/m:limLow/m:e/m:r/m:rPr/m:nor")
        check(18, "m:nary/m:e/m:sSup/m:e/m:d")

    def test_more_word_equations(self):
        for source in [
            r"a\,b\:c\;d\!e\ f",
            r"\cos x+\tan y+\min_i x_i+\sup_x f+\inf_x g+\det A+\gcd(a,b)",
            r"\prod_{j=1}^n j",
            r"\tilde x+\dot y+\ddot z+\underline{AB}",
            r"\mathbb{NZCQ} \mathcal{AB} \mathbf{Ab} \mathit{Ab} \mathsf{Ab} \mathtt{Ab}",
            r"\vert x\vert \dots \cdots \ldots \vdots \ddots",
            r"\dfrac{x}{y}+\tfrac{a}{b}",
            r"\begin{pmatrix}a\\b\end{pmatrix}\begin{vmatrix}a&b\\c&d\end{vmatrix}\begin{matrix}x&y\end{matrix}",
            r"\leq \geq \neq \sim \simeq \propto \perp \parallel \cdot \circ \ast \star \oplus \otimes \setminus \emptyset",
            r"f'(x) + g^{\prime} \langle a \rangle \lfloor x \rfloor \lceil y \rceil",
            r"\left. x^2 \right|_0^1 + \left\{ x \middle| x>0 \right\}",
        ]:
            with self.subTest(source=source):
                self.assertIsNotNone(M.word_equation(source, False))
        for source in (r"\sin(\unknown{x})", r"\mathbb{\unknown}", r"\begin{unknown}x\end{unknown}"):
            self.assertIsNone(M.word_equation(source, False))

    def test_math_fallback(self):
        doc = self.export(r"$x^2$ and $\unknown{a}+b$" + "\n\n" + r"$$\frac{1}$$")
        self.assertIn(r"\unknown{a}+b", "".join(doc.itertext()))
        self.assertIn(r"\frac{1}", "".join(doc.itertext()))
        self.assertEqual(len(list(doc.iter("{"+M.WORD_MATH+"}oMath"))), 1)
        for value in ("{"*2000, "x_", r"\left(x", r"\begin{pmatrix}x&y\\a\end{pmatrix}"):
            self.assertIsNone(M.word_equation(value, False))

    @unittest.skipUnless(importlib.util.find_spec("pygments"), "Pygments unavailable")
    def test_code_colors(self):
        doc = self.export("~~~python\ndef f():\n\n    return 42  # test\n~~~")
        self.assertEqual(["".join(p.itertext()) for p in doc.iter(M.W+"p")],
                         ["def f():", "", "    return 42  # test"])
        self.assertLessEqual({"CF222E", "0550AE", "59636E"}, {c.get(M.W+"val") for c in doc.iter(M.W+"color")})
        self.assertIn(b"Courier New", self.parts["word/styles.xml"])
        self.assertIn(b"F2F3F5", self.parts["word/styles.xml"])

    def test_package(self):
        doc = self.export("# Main\n\n###### Sub\n\nA\x01B & C")
        self.assertTrue({"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml",
                         "word/numbering.xml", "word/_rels/document.xml.rels", "docProps/core.xml"} <= self.parts.keys())
        self.assertEqual("".join(ET.fromstring(self.parts["docProps/core.xml"]).itertext()), "A & B")
        self.assertIn("AB & C", "".join(doc.itertext()))
        self.assertEqual([p.get(M.W+"val") for p in doc.iter(M.W+"pStyle")], ["Heading1", "Heading6", "Normal"])
        styles = ET.fromstring(self.parts["word/styles.xml"])
        self.assertEqual([p.get(M.W+"val") for p in styles.iter(M.W+"outlineLvl")], list("012345"))

    def test_lists(self):
        doc = self.export("3. third\n    - nested\n        1. deeper\n\nBreak\n\n1. first\n\n- [x] done\n- [ ] left")
        self.assertEqual([p.get(M.W+"val") for p in doc.iter(M.W+"ilvl")], list("012000"))
        ids = [p.get(M.W+"val") for p in doc.iter(M.W+"numId")]
        self.assertNotEqual(ids[0], ids[3])
        nums = ET.fromstring(self.parts["word/numbering.xml"])
        self.assertEqual([p.get(M.W+"val") for p in nums.iter(M.W+"startOverride")], ["3", "1", "1"])
        self.assertIn("☑ done☐ left", "".join(doc.itertext()))

    def test_table_and_code(self):
        doc = self.export("| A | B |\n|:---|---:|\n|1|2|\n\n```\n  <code>\n```")
        self.assertEqual(["".join(c.itertext()) for c in doc.iter(M.W+"tc")], ["A", "B", "1", "2"])
        self.assertEqual([p.get(M.W+"val") for p in doc.iter(M.W+"jc")], ["left", "right"]*2)
        self.assertEqual(len(list(doc.iter(M.W+"tblHeader"))), 1)
        self.assertIn("  <code>", [t.text for t in doc.iter(M.W+"t")])

    def test_links(self):
        doc = self.export('[jump](#a-title) [site](https://example.org/?a=1&b=2) [bad](javascript:bad) '
                          '[local](a.md)\n\n# A title\n\n<script>hidden</script>')
        links = list(doc.iter(M.W+"hyperlink"))
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0].get(M.W+"anchor"), next(doc.iter(M.W+"bookmarkStart")).get(M.W+"name"))
        self.assertEqual([(r.get("Id"), r.get("Target")) for r in self.rels if r.get("TargetMode") == "External"],
                         [(links[1].get(M.R+"id"), "https://example.org/?a=1&b=2")])
        self.assertNotIn("hidden", "".join(doc.itertext()))
        self.assertIn("bad local", "".join(doc.itertext()))

    def test_images(self):
        png = M.base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        (self.folder/"pic.png").write_bytes(png)
        doc = self.export("![A & B](pic.png) ![missing](none.png)")
        rel = next(r for r in self.rels if r.get("Type").endswith("/image"))
        self.assertEqual(self.parts["word/" + rel.get("Target")], png)
        self.assertEqual(next(doc.iter(M.A+"blip")).get(M.R+"embed"), rel.get("Id"))
        self.assertEqual(next(doc.iter(M.WP+"docPr")).get("descr"), "A & B")
        self.assertIn(b'image/png', self.parts["[Content_Types].xml"])
        self.assertIn("[missing]", "".join(doc.itertext()))
        with mock.patch.object(os.path, "isfile", side_effect=AssertionError):
            for src in ("//server/pic", r"\\server\pic", "%5C%5Cserver/pic", "file:///pic", "https://example.org/pic"):
                self.assertIsNone(M.word_image(self.folder, src))

    def test_front_matter_and_raw_html(self):
        doc = self.export("---\ntitle: Example\n---\n\n<pre>ok<script>bad</script></pre>\n\n"
                          "<style>bad</style>\n\n<iframe>bad</iframe>\n\n<custom>visible</custom>")
        cells = list(doc.iter(M.W+"tc"))
        self.assertEqual(["".join(cell.itertext()) for cell in cells], ["title", "Example"])
        self.assertIsNone(cells[1].find(".//"+M.W+"b"))
        self.assertNotIn("bad", "".join(doc.itertext()))
        self.assertIn("visible", "".join(doc.itertext()))

    def test_paper(self):
        for name in ("en_US", "fr_CA", "es_MX", "en_PH", "en_US.UTF-8", "English_United States",
                     "English_Philippines", "Spanish_Mexico"):
            self.assertTrue(M.letter_paper(name), name)
        for name in ("en_GB", "English_United Kingdom", "de_DE", ""):
            self.assertFalse(M.letter_paper(name), name)

    def test_notes_alert_math(self):
        doc = self.export("> [!NOTE]\n> Here\n\n$x^2$[^a]\n\n[^a]: details\n\n```mermaid\ngraph LR\n```")
        for part in ("Note", "Here", "x2", "Mermaid diagram", "graph LR"):
            self.assertIn(part, "".join(doc.itertext()))
        self.assertIn("Quote", [p.get(M.W+"val") for p in doc.iter(M.W+"pStyle")])

    def test_cached_and_cli(self):
        src = self.folder/"test.md"
        src.write_text("original")
        doc = mock.Mock(path=str(src), load_failed=False, ready=False, text_cache="cached")
        doc.title.return_value = "test"
        win = mock.Mock(settings=M.DEFAULT_SETTINGS)
        dest = M.docx_name(doc)
        M.write_docx_export(win, doc, dest)
        self.assertIn("cached", "".join(self.validate_docx(Path(dest).read_bytes()).itertext()))
        M.write_docx_export(win, doc, src)
        win.message.assert_called_once()
        with mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(M.export_docx_cli([str(src)]), 1)
            self.assertEqual(M.export_docx_cli([str(src), "-o", str(src), "--force"]), 1)
        self.assertEqual(src.read_text(), "original")
        self.assertEqual(M.export_docx_cli([str(src), "--force"]), 0)
        self.assertIn("original", "".join(self.validate_docx(Path(dest).read_bytes()).itertext()))

    def test_large(self):
        text = ("Hello world "*40 + "\n\n") * 4400
        start = time.monotonic()
        data = M.export_docx(text, "Big", self.folder)
        self.assertLess(time.monotonic() - start, 12)
        self.validate_docx(data)
        self.assertEqual(self.parts["word/document.xml"].count(b"Hello world"), 4400*40)

    def test_combined_document(self):
        (self.folder/"dot.png").write_bytes(M.base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
        self.export(r"""# Sample

[Jump](#sample) **bold** *italic* ~~deleted~~ and `code` $x_i^2$[^note] again[^note]

$$\sum_{i=1}^n \frac{\alpha_i}{\sqrt[3]{x}} \to \infty$$

$$\begin{pmatrix}1&2\\3&4\end{pmatrix}$$

$\unsupported{x}$

~~~python
def square(x):
    return x ** 2
~~~

> Quote

1. Item

- [x] Done

| A | B |
|---|---:|
| a | b |

~~~mermaid
graph LR
~~~

---

![dot](dot.png)

[^note]: [Source](https://example.org) ![dot](dot.png) $\beta$
""")
        self.assertIn("word/_rels/footnotes.xml.rels", self.parts)

    @unittest.skipUnless(office, "LibreOffice unavailable")
    def test_libreoffice(self):
        src = self.folder/"sample.docx"
        src.write_bytes(M.export_docx("# First heading\n\n1. item\n\n## Second heading", "Test", self.folder))
        self.validate_docx(src.read_bytes())
        profile = (self.folder/"profile").as_uri()
        result = subprocess.run([self.office, "-env:UserInstallation=" + profile, "--headless", "--convert-to",
                                 "txt", "--outdir", str(self.folder), str(src)], capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        txt = src.with_suffix(".txt").read_bytes()
        self.assertIn(b"First heading", txt)
        self.assertIn(b"Second heading", txt)


class AlertsAndExport(unittest.TestCase):
    def test_alerts(self):
        for name in ("Note", "Tip", "Important", "Warning", "Caution"):
            text = f"> [!{name}]  \n> **body**\n>\n> more"
            body = M.render_body(text)
            self.assertIn(f'<blockquote class="markdown-alert markdown-alert-{name.lower()}">', body)
            self.assertRegex(body, f'<p class="markdown-alert-title">.+ {name}</p>')
            self.assertIn("<p><strong>body</strong></p>\n<p>more</p>", body)
            self.assertEqual(M.scan_tree(text)[0][0][2], [[0, "p", 0, name.lower()],
                                                        [1, "p", 0, "body"], [3, "p", 0, "more"]])
        self.assertIn("Tip</p>\n<ul>", M.render_body("> [!TIP]\n> - item"))
        for text in ("> [!NOTE] same line", "> before\n> [!NOTE]", ">\n> [!NOTE]", "> [!other]", "```\n> [!TIP]\n```"):
            self.assertNotIn("markdown-alert", M.render_body(text))

    def test_separate_quotes(self):
        text = "> plain\n\n> [!TIP]\n> one\n\n> [!NOTE]\n> two\n\n> plain"
        self.assertEqual(M.render_body(text).count("<blockquote"), 4)
        self.assertEqual([b[0] for b in M.scan_tree(text)[0]], [0, 2, 5, 8])

    def test_pdf_name(self):
        from types import SimpleNamespace
        self.assertEqual(M.pdf_name(SimpleNamespace(path="dir/a.b.md")), "dir/a.b.pdf")
        self.assertEqual(os.path.basename(M.pdf_name(SimpleNamespace(path=None, untitled="New"))), "New.pdf")

    def test_print_keys(self):
        self.assertEqual(M.default_keys("print"), ["Ctrl+P"])
        self.assertEqual(M.default_keys("export_pdf"), ["Ctrl+Shift+P"])

    def test_print_styles(self):
        css = M.render("# Paper", theme="dark", width="wide").split("@media print {")[1].split("</style>")[0]
        for rule in ('[data-theme="dark"]', '--bg:#ffffff', 'mark.mdfind.cur', 'break-inside: avoid',
                     'break-after: avoid', '.mermaid-block', 'max-width:none', '.btn-copy'):
            self.assertIn(rule, css)

    def test_standalone(self):
        text = "# Title\n\n![pic](img/p.png) $x^2$\n\n```mermaid\ngraph TD\nA-->B\n```"
        page = M.export_html(text, "<a&b>", "dark", "wide")
        for part in ('data-theme="dark"', 'data-width="wide"', "<title>&lt;a&amp;b&gt;</title>",
                     f"<style>{M.CSS}</style>", 'src="img/p.png"', 'x^2', 'graph TD', "script-src 'none'",
                     f"<article>{M.render_body(text)}</article>"):
            self.assertIn(part, page)
        for part in ("<script", "nonce-", "data-line="):
            self.assertNotIn(part, page)

    def test_dropped_files(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "file #1.MD"
            p.touch()
            other = p.with_suffix(".txt")
            other.touch()
            self.assertEqual(list(M.dropped_paths([p.as_uri(), other.as_uri(), "file://host/share/a.md",
                                                   "https://example.org/a.md", "file:///missing.md"])), [str(p)])


class ReadingNavigation(unittest.TestCase):
    def test_outline_matches_rendered_headings(self):
        text = ("---\ntitle: Test\n# Hidden\n---\n\n# **Hello** & World\n\n"
                "```md\n# Hidden\n```\n\nHello & World\n---\n\n> ### Nested\n")
        rows = M.document_headings(text)
        self.assertEqual(rows, [(1, "Hello & World", "hello--world", 5),
                                (2, "Hello & World", "hello--world-1", 11),
                                (3, "Nested", "nested", 14)])
        for _, _, slug, _ in rows:
            self.assertIn(f'id="{slug}"', M.render_body(text))

    def test_recent_positions_and_session(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "history.json")
            h = M.ReadingHistory(path)
            files = [os.path.join(folder, f"{i}.md") for i in range(201)]
            for i, name in enumerate(files):
                Path(name).touch()
                h.opened(name)
                h.remember(name, i + 0.5, 0.2)
            self.assertEqual(h.recent, files[:-11:-1])
            self.assertEqual(len(h.positions), 200)
            self.assertNotIn(files[0], h.positions)
            h.opened(files[-2])
            self.assertEqual(h.recent[:2], [files[-2], files[-1]])
            h.tabs, h.active = files[-3:], files[-1]
            os.unlink(files[-1])
            h.save()
            restored = M.ReadingHistory(path)
            self.assertNotIn(files[-1], restored.recent)
            self.assertNotIn(files[-1], restored.positions)
            self.assertEqual(restored.tabs, files[-3:-1])
            self.assertIsNone(restored.active)
            self.assertEqual(restored.opened(files[1]), [1.5, 0.2])
            self.assertIsNone(restored.opened(files[0]))


class ReadingExtras(DocxAssertions, unittest.TestCase):
    def test_bookmarks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reading.json"
            path.write_text('{"positions": {}}')
            h = M.ReadingHistory(path)
            self.assertEqual(h.bookmarks, {})
            for i in range(101):
                h.toggle("/a", i, str(i))
            h.toggle("/b", 1, "other")
            saved = M.ReadingHistory(path)
            self.assertEqual(saved.bookmarks["/a"], {i: str(i) for i in range(1, 101)})
            saved.toggle("/a", 1, "")
            self.assertNotIn(1, M.ReadingHistory(path).bookmarks["/a"])
            self.assertEqual(saved.bookmarks["/b"], {1: "other"})
        source = "a" * 60 + "\n\n# First\n\nBody\n\n## Second"
        headings = M.document_headings(source)
        self.assertEqual(M.bookmark_label(source, headings, 0), "a" * 40)
        self.assertEqual(M.bookmark_label(source, headings, 4), "First")
        self.assertEqual(M.bookmark_label(source, headings, 6), "Second")

    def test_front_visibility(self):
        src = "---\ntitle: SecretValue\n---\n# Visible"
        for show in (True, False):
            body = M.render_body(src, show_front=show)
            tree, count = M.scan_tree(src, show_front=show)
            self.assertEqual(count, 4)
            self.assertEqual(M.heading_rows(body, tree)[0][3], 3)
            self.assertEqual("SecretValue" in body, show)
            self.assertEqual("SecretValue" in M.export_html(src, show_front=show), show)
            doc = self.validate_docx(M.export_docx(src, "Test", ".", show))
            self.assertEqual("SecretValue" in "".join(doc.itertext()), show)

    def test_global_notes(self):
        src = "Early[^b]\n\n" + ("word " * 1000 + "\n\n") * 201 + "Late[^a] again[^b]\n\n[^a]: One\n\n[^b]: Two"
        self.assertGreater(len(src), M.LARGE_CHARS)
        chunks = M.split_chunks(src)
        self.assertGreater(len(chunks), 2)
        render = M.chunk_renderer(chunks, "", True)
        bodies = [render(i, i)[0] for i in range(len(chunks))]
        self.assertIn('href="#fn:b">2</a>', bodies[0])
        self.assertIn('href="#fn:a">1</a>', bodies[-1])
        self.assertIn('id="fnref2:b"', bodies[-1])
        self.assertEqual("".join(bodies).count('class="footnote"'), 1)
        self.assertIn('class="footnote"', bodies[-1])
        plan = M.large_update_plan(chunks, "", src.replace("Two", "New"))
        last = len(chunks) - 1
        self.assertEqual(plan[0], [(last, 1, [last])])
        edited = chunks.copy()
        edited[2] = edited[2].replace("word", "edit", 1)
        plan = M.large_update_plan(chunks, "", "\n".join(edited))
        self.assertEqual(plan[0], [(2, 1, [2])])

    def test_note_chunks_match_small_file(self):
        chunks = ["---\ntitle: Secret[^a]\n---\n\n[^a]: *First*\n    continued\n\n    second paragraph\n\nEarly[^b]\n",
                  "```\n[^fake]: ignored\n[^b]\n```\n\nLiteral `[^a]` and [^missing]\n",
                  "Late[^a] again[^b]\n\n[^b]: Second"]
        for show in (True, False):
            render = M.chunk_renderer(chunks, "", show)
            parts = [render(i, i) for i in range(3)]
            self.assertEqual("\n".join(p[0] for p in parts), M.render_body("\n".join(chunks), show_front=show))
            self.assertEqual(parts[0][1], M.scan_tree(chunks[0], show_front=show)[0])

    def test_link_in_moved_note(self):
        chunks = ["[^n]: Visit [site][url]\n", "[url]: https://old.example\n", "End[^n]"]
        src = "\n".join(chunks)
        ops, final, starts, _, refs = M.large_update_plan(chunks, M.doc_refs(src), src.replace("old", "new"))
        self.assertEqual(ops, [(2, 1, [2]), (1, 1, [1])])
        self.assertIn('href="https://new.example"', M.chunk_renderer(final, refs, True)(2, starts[2])[0])

    def test_note_dependencies(self):
        chunks = ["Intro\n\n[^a]: Alpha\n", "Middle[^a]\n", "More[^a]\n", "Unrelated\n", "End"]
        def check(first, indexes):
            changed = [first] + chunks[1:]
            ops, final, starts, _, refs = M.large_update_plan(chunks, "", "\n".join(changed))
            self.assertEqual(sorted(k for _, _, ks in ops for k in ks), indexes)
            render = M.chunk_renderer(final, refs, True)
            self.assertEqual("\n".join(render(i, line)[0] for i, line in enumerate(starts)),
                             M.render_body("\n".join(changed)))

        render = M.chunk_renderer(chunks, "", True)
        for i in range(len(chunks)):
            render(i, i)
        check(chunks[0].replace("Alpha", "New"), [4])   # the text of a note is drawn with the last piece
        check(chunks[0].replace("Intro", "Intro[^a]"), [0, 1, 2, 4])
        check("New[^b]\n\n[^b]: Beta\n\n" + chunks[0].replace("Intro", "Start"), [0, 1, 2, 4])


if __name__ == "__main__":
    unittest.main()
