"""Small fixes of 1.41: pipes in wiki links, footnotes in footnotes, scroll sync of odd documents, the pipe on Windows."""
import importlib.machinery
import importlib.util
import os
import time
import unittest
from unittest.mock import Mock, patch

SRC = os.environ.get("MDVIEW_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_small", SRC)
M = importlib.util.module_from_spec(importlib.util.spec_from_loader("mdview_small", loader))
loader.exec_module(M)


class WikiPipes(unittest.TestCase):
    def test_a_pipe_in_code_or_math_is_part_of_the_heading(self):
        for link, href, shown in (("[[#`a|b`]]", "ab", "<code>a|b</code>"), ("[[#`a|b`|text]]", "ab", "text"),
                                  ("[[#run `a|b` now]]", "run-ab-now", "run <code>a|b</code> now"),
                                  ("[[#a $x|y$ b|text]]", "a-xy-b", "text")):
            for doc in (link, "| t |\n|---|\n| %s |" % link):
                self.assertIn('<a href="#%s">%s</a>' % (href, shown), M.render_body(doc), doc)
        self.assertIn('<h1 id="ab">', M.render_body("# `a|b`"))


class InnerNotes(unittest.TestCase):
    """Headings in a footnote that is defined inside another one."""
    TEXT = ("# A1\n\nx[^a] y[^d]\n\n[^a]: Note[^b]\n\n    [^b]: Inner[^c]\n\n        ## I1\n\n        [^c]: Last\n\n            ## I2\n\n"
            "    ## N1\n\n[^d]: D[^e]\n\n    # D1\n\n    [^e]: E\n\n        ## E1\n\n# A2\n")

    def places(self, text):
        """[title], each checked: its line has it, and it occurs once in the text."""
        lines, rows = text.split("\n"), M.document_headings(text)
        for row in rows:
            self.assertEqual([k for k, line in enumerate(lines) if row[1] in line], [row[3]], (row, text))
        return [row[1] for row in rows]

    def test_lines(self):
        self.assertEqual(sorted(self.places(self.TEXT)), ["A1", "A2", "D1", "E1", "I1", "I2", "N1"])
        self.assertEqual(self.places("# A1\n\nx[^a]\n\n[^a]: [^b]: # I1\n"), ["A1", "I1"])
        self.assertEqual(self.places("# A1\n\nx[^a]\n\n[^a]: Note\n\n    ```\n    [^b]: # no\n    ```\n\n    # N1\n"), ["A1", "N1"])

    def test_the_definition_that_is_shown(self):
        inner, top = "[^a]: A\n\n    [^b]: ## I1\n\n", "[^b]: ## T1\n\n"
        self.assertEqual(self.places("x[^a] y[^b]\n\n" + inner + top), ["I1"])
        self.assertEqual(self.places("x[^a] y[^b]\n\n" + top + inner), ["T1"])

    def test_large_file(self):
        part = "# P%03d.\n\n" + "words\n\n" * 9 + "x[^%d]\n\n[^%d]: Note[^i%d]\n\n    ## N%03d.\n\n    [^i%d]: Inner\n\n        ## I%03d.\n\n"
        text = "".join(part % ((k,) * 7) for k in range(40))
        chunks, starts = M.split_chunks(text, 1000), [0]
        self.assertGreater(len(chunks), 5)
        for chunk in chunks:
            starts.append(starts[-1] + chunk.count("\n") + 1)
        render, rows = M.chunk_renderer(chunks, "", True), []
        for k, chunk in enumerate(chunks):
            rows += [(*row[:3], row[3] if isinstance(row[3], str) else row[3] + starts[k])
                     for row in M.heading_rows(*render(k, starts[k])[:2], chunk, not k)]
        lines = text.split("\n")
        rows = M.place_notes(rows, chunks, starts)
        self.assertEqual(len(rows), 120)
        for row in rows:
            self.assertIn(row[1], lines[row[3]])

    def test_slides(self):
        """A link finds the slide, and the headings have the ids of the preview there: inner footnotes come last."""
        text = ("# One\n\n## Same\n\n---\n\n# Two\n\nx[^a] y[^d]\n\n[^a]: Note[^b]\n\n    [^b]: Inner\n\n        ## Same\n\n"
                "[^d]: D\n\n    ## Same\n")
        deck = M.SlideDeck(text)
        rows = {row[3]: row[2] for row in M.document_headings(text)}
        self.assertEqual(rows, {0: "one", 2: "same", 6: "two", 18: "same-1", 14: "same-2"})
        self.assertEqual([deck.find(x) for x in ("one", "same", "two", "same-1", "same-2")], [0, 0, 1, 1, 1])
        html = "".join(piece[0] if isinstance(piece, tuple) else piece for piece in deck.render(1))
        self.assertEqual(M.re.findall(r'<h\d id="([^"]*)"', html), ["two", "same-1", "same-2"])


class SyncTree(unittest.TestCase):
    """What scan_tree says must be what the page has, or the preview scrolls to the wrong block (found with random documents)."""
    def kinds(self, text):
        def walk(nodes):
            return [(line, kind, walk(kids)) if kids else (line, kind) for line, kind, kids, _ in nodes]
        return walk(M.scan_tree(text)[0])

    def item(self, *kids, kind="ul"):
        return [(0, kind, [(0, "li", list(kids))])]

    def test_line_under_the_text_of_an_item(self):
        text = "- a\n  ===\n\n  b"
        self.assertNotIn("<h1", M.render_body(text))
        self.assertEqual(self.kinds(text), self.item((0, "p"), (3, "p")))
        self.assertEqual(self.kinds("- a\n\n    b\n    ==="), self.item((0, "p"), (2, "h")))

    def test_text_of_a_task(self):
        for text in ("- [x] 1. a\n\n    b", "- [ ] # a\n\n    b", "- [ ] > a\n\n    b"):
            self.assertRegex(M.render_body(text), r"(?s)checked>|disabled>")
            self.assertEqual(self.kinds(text), self.item((0, "p"), (2, "p")), text)
        self.assertEqual(self.kinds("- [x] * a\n    * b"), self.item((0, "p"), (1, "ul", [(1, "li", [(1, "p")])])))

    def test_tags_and_comments_alone(self):
        self.assertEqual(self.kinds("- <!-- c -->\n\n    b"), self.item((2, "p")))
        self.assertEqual(self.kinds("> <!-- c -->\n>\n> b"), [(0, "quote", [(2, "p")])])
        self.assertEqual(self.kinds("> <div>\n>\n> a\n>\n> </div>\n>\n> b"), [(0, "quote", [(0, "html"), (2, "p"), (6, "p")])])
        self.assertEqual(self.kinds("> <br>\n>\n> <!-- c --> b"), [(0, "quote", [(0, "p"), (2, "p")])])

    def test_footnote_at_the_start_of_an_item(self):
        text = "- [^b]: x\n\n        code"
        self.assertRegex(M.render_body(text), r"<code> *code")
        self.assertEqual(self.kinds(text), self.item((2, "code")))

    def test_many_comments(self):
        began = time.process_time()
        M.scan_tree("> " + "<!-- a -->" * 20000 + "x")
        self.assertLess(time.process_time() - began, 5)


class PipeOwner(unittest.TestCase):
    """The pipe of the open window on Windows. Only the decision: the calls of Windows itself are tried by tests/ci/pipe_owner.py."""
    def foreign(self, handle=5, users=lambda handle: ("S-1-5-21-1", "S-1-5-21-1"), windows=True):
        with patch.object(M, "log_error"):
            return M.foreign_server(handle, windows, users)

    def test_only_the_users_own_pipe_will_do(self):
        self.assertIs(self.foreign(), False)
        for users in (("S-1-5-21-2", "S-1-5-21-1"), ("S-1-5-32-544", "S-1-5-21-1"), ("", ""), (None, None)):
            self.assertIs(self.foreign(users=lambda handle: users), True, users)

    def test_unknown_is_foreign(self):
        for problem in (OSError("denied"), AttributeError("WinDLL"), ValueError()):
            self.assertIs(self.foreign(users=Mock(side_effect=problem)), True)
        never = Mock(side_effect=AssertionError)
        for handle in (0, -1):
            self.assertIs(self.foreign(handle, never), True)
        never.assert_not_called()
        if os.name != "nt":
            self.assertIs(self.foreign(7, M.pipe_users), True)   # no such functions here

    def test_other_systems(self):
        self.assertIs(self.foreign(users=Mock(side_effect=AssertionError), windows=False), False)


if __name__ == "__main__":
    unittest.main()
