"""Regression tests from the audit of the Markdown core (2026-12-24)."""
import importlib.machinery
import importlib.util
import os
import re
import signal
import tempfile
import time
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_audit_render", SRC)
_spec = importlib.util.spec_from_loader("mdview_audit_render", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)


def setUpModule():
    cache = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(cache.cleanup)
    M.cache_home = lambda: cache.name
    M.RENDER_CACHE_DIR = os.path.join(cache.name, "chunks")


def in_chunks(text, size):
    """The HTML of a text rendered like a large file, and its chunks."""
    chunks = M.split_chunks(text, size)
    item = M.chunk_renderer(chunks, M.doc_refs(text), True)
    out, line = [], 0
    for k, chunk in enumerate(chunks):
        out.append(item(k, line)[0])
        line += chunk.count("\n") + 1
    return "\n".join(out), chunks


class Freezes(unittest.TestCase):
    """Each of these took seconds to minutes of processor time, in the main thread."""
    def quick(self, call, *args):
        start = time.process_time()
        call(*args)
        self.assertLess(time.process_time() - start, 3)

    @unittest.skipUnless(hasattr(signal, "SIGALRM"), "needs signals")
    def test_comments_never_closed(self):
        """Python-Markdown 3.7 never came back from these."""
        class Stuck(BaseException):
            pass

        def stop(*_):
            raise Stuck
        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, stop))
        for text, want in (("Use `<!--` to open\n\nand `<!--` again, end", 2), ("a\n\n<!-- one\n\nb\n\n<!-- two, end", 2),
                           ("    <!-- code\n\nx\n\n    <!-- end", 2), ("<!-- closed -->\n\n`<!--` and `<!--` end", 2),
                           ("a </ b\n\nc </ d\n\ne </ end", 0)):
            signal.alarm(10)
            try:
                body = M.render_body(text)
            except Stuck:
                self.fail("stuck: %r" % text)
            finally:
                signal.alarm(0)
            self.assertEqual(body.count("&lt;!--"), want, body)
            self.assertEqual(body.count("end"), 1, body)

    def test_scan_after_an_open_comment(self):
        kinds = [node[1] for node in M.scan_tree("a\n\n<!-- one\n\n# b")[0]]
        self.assertEqual(kinds, ["p", "p", "h"])
        self.assertEqual([node[1] for node in M.scan_tree("<!-- a\n\n# b -->\n\n# c")[0]], ["h"])

    def test_dollars(self):
        self.quick(M.math_extract, "$a " * 5000)
        self.quick(M.math_extract, "$`x " * 5000)

    def test_unclosed_html(self):
        self.quick(M.scan_tree, "\n\n".join("<p>para %d\nmore\nmore <b>x</b>" % k for k in range(2500)))

    def test_long_word(self):
        self.quick(M.block_key, "a" * 60000)
        self.assertEqual(M.block_key("one two[^n] three"), "one")
        self.assertEqual(M.block_key("one a_b[^n]"), "one a")

    def test_long_line_colours(self):
        self.quick(M.md_spans, '{"_id": 1, "path": "src/*.py"}, ' * 4000)
        self.assertIn(("md-bold", 0, 7), M.md_spans("**a\nb**"))


class Code(unittest.TestCase):
    """Code is shown as it was written."""
    def test_heading_links(self):
        for doc in ("```\n[[#Head|x]] [[#Foo]]\n```", "`[[#Head|x]] [[#Foo]]`", "    [[#Head|x]] [[#Foo]]"):
            self.assertIn("[[#Head|x]] [[#Foo]]", M.render_body(doc), doc)

    def test_escaped_dollar(self):
        self.assertIn("echo \\$HOME", M.render_body("    echo \\$HOME"))
        self.assertIn("echo \\$HOME", M.render_body("<pre>\necho \\$HOME\n</pre>"))
        self.assertIn("costs &#36;5", M.render_body("costs \\$5"))
        self.assertIn('alt="a &#36; b"', M.render_body("![a \\$ b](u)"))


class Links(unittest.TestCase):
    def test_heading_links(self):
        self.assertIn('<a href="#a-b">c</a>', M.render_body("[[#A b|c]]"))
        self.assertIn('<a href="#a">b</a>', M.render_body("| t |\n|---|\n| [[#A|b]] |"))
        self.assertIn('<a href="#a">b</a>', M.render_body("| t |\n|---|\n| [[#A\\|b]] |"))
        self.assertIn('href="#the-x-case"', M.render_body("[[#The $x$ case]]"))

    def test_code_and_math_in_the_heading(self):
        self.assertIn('href="Note.md?wiki#run-now"', M.render_body("[[Note#`run()` now]]"))
        self.assertIn('href="Note.md?wiki#the-x-case"', M.render_body("[[Note#The $x$ case]]"))
        self.assertIn('href="#run-now"', M.render_body("[[#`run()` now]]"))

    def test_heading_ids_are_unique(self):
        ids = re.findall(r'id="([^"]*)"', M.render_body("# foo\n\n# foo\n\n# foo-1\n\n# foo"))
        self.assertEqual(ids, ["foo", "foo-1", "foo-1-1", "foo-2"])


class Blocks(unittest.TestCase):
    def test_task_list_with_blank_lines(self):
        body = M.render_body("- [ ] a\n\n- [x] b\n")
        self.assertEqual(body.count('<li class="task-item">'), 2)
        self.assertEqual(body.count(" checked>"), 1)
        self.assertNotIn("[ ]", body)

    def test_code_span_of_three_backticks(self):
        text = "```x``` starts a line, $a$\n\n$b$ and more\n"
        self.assertEqual(M.render_body(text).count("math-inline"), 2)
        body, chunks = in_chunks("```x``` starts a line\n\n~~~\none\n\ntwo\n~~~\n", 5)
        self.assertIn("~~~\none\n\ntwo\n~~~", "".join(chunks))
        self.assertIn("one\n\ntwo", body)

    def test_stray_backtick(self):
        self.assertIn('<span class="math-inline">a^2</span>', M.render_body("Use the ` key\n\n$a^2$\n\nand ` again"))

    def test_token_in_the_file(self):
        self.assertIn("math-inline", M.render_body("$x$ \x1aM7\x1a"))


class PreviewSearch(unittest.TestCase):
    def test_same_matches_as_in_the_editor(self):
        """JavaScript's \\w, \\d and \\b only know English, so the pattern it gets must not contain them."""
        text = "The caf\u00e9 \u00c9tude na\u00efve_x 12 \u0663 a-b aaaa {,3}"
        for pattern in (r"\w+", r"\W+", r"\d+", r"\D+", r"\b\u00e9\w*", r"\Bt", r"[^\W\d]+", r"[\w-]+", "a{,3}", r"\ba{,}b?"):
            source, flags = M.js_regex(pattern, False)
            self.assertIsNone(re.search(r"\\[wWdDbB]|\{,", source), pattern)
            # what is left means the same in both languages
            self.assertEqual(M.find_spans(text, re.compile(source, re.I)),
                             M.find_spans(text, M.compile_query(pattern, True, False)), pattern)
        self.assertEqual(M.js_regex(r"(?a)\w", True)[0], r"\w")
        self.assertEqual(M.js_regex(r"\a", True)[0], r"\x07")
        self.assertRaises(ValueError, M.js_regex, r"\N{BULLET}", True)


class LargeFiles(unittest.TestCase):
    def test_html_and_comments_stay_whole(self):
        for part in ("<!-- hidden\n\nsecret\n\nmore -->", "<details>\n<summary>S</summary>\n\n# text\n\n</details>"):
            _, chunks = in_chunks("intro\n\n%s\n\nend" % part, 5)
            self.assertTrue(any(part in chunk for chunk in chunks), chunks)
            self.assertGreater(len(chunks), 1)

    def test_a_bracket_is_no_link_definition(self):
        text = "[\n\naside\n\nz]: http://a/1\n\n[b]: http://b\n"
        self.assertEqual(M.doc_refs(text), "[b]: http://b")
        self.assertEqual(in_chunks(text, 5)[0].count("aside"), 1)

    def test_footnotes_in_nested_lists(self):
        text = "- one\n    - nested[^a]\n\ntext\n\n\\`[^b]\\` text\n\n[^a]: A\n\n[^b]: B\n"
        body, chunks = in_chunks(text, 5)
        self.assertGreater(len(chunks), 2)
        self.assertEqual(body.count('class="footnote-ref"'), 2)
        self.assertNotIn("[^", body)
        body, _ = in_chunks("text\n\n    code [^a]\n\nmore\n\n[^a]: A\n", 5)
        self.assertNotIn("footnote-ref", body)


if __name__ == "__main__":
    unittest.main()
