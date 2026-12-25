"""The lines of the headings in the outline and the slideshow, also after raw HTML, in footnotes and in large files.
Run: python3 -m unittest discover tests"""
import importlib.machinery
import importlib.util
import os
import time
import types
import unittest
from unittest.mock import patch

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_headings", SRC)
spec = importlib.util.spec_from_loader("mdview_headings", loader)
M = importlib.util.module_from_spec(spec)
loader.exec_module(M)


class Doc(M.ReadingDoc):
    """A tab with a large file, without a window."""
    def __init__(self, text):
        self.win, self.large, self.shell_ready, self.streaming = types.SimpleNamespace(doc=None), True, True, True
        self.chunks, self.heading_parts, self.heading_starts, self.stale, self.render_gen = [], [], [], False, 1
        chunks, self.refs, line = M.split_chunks(text), M.doc_refs(text), 0
        render, self.queue = M.chunk_renderer(chunks, self.refs, True), []
        for k, chunk in enumerate(chunks, 1):
            self.queue.append((chunk, render(k - 1, line), k, len(chunks), text.count("\n") + 1))
            line += chunk.count("\n") + 1
        self.flush_chunks()

    def edit(self, text):
        """What update_large does. Returns the chunks that are rendered again."""
        ops, final, starts, total, refs = M.large_update_plan(self.chunks, self.refs, text)
        render = M.chunk_renderer(final, refs, True)
        self.apply_large(1, [[at, count, [render(k, starts[k]) for k in new]] for at, count, new in ops], starts, total, final, refs)
        return [k for _, _, new in ops for k in new]

    def js(self, code):
        pass

    page_ready = catch_up_scroll = lambda self: None
    change_script = task_script = lambda self, text: ""
    preview_busy = lambda self: True


class HeadingRows(unittest.TestCase):
    def places(self, headings, text):
        """Each heading must be on the line that has its title, which occurs once in the text."""
        lines = text.split("\n")
        self.assertEqual([(row[1], row[3]) for row in headings],
                         [(row[1], next(k for k, line in enumerate(lines) if row[1] in line)) for row in headings])
        return [row[1] for row in headings]

    def test_raw_headings(self):
        for raw, more in (("<h2>R1</h2>", 1), ('<h2 id="x">R1</h2>', 1), ('<h2 class="c" id=x>R1</h2>', 1), ("<h2>R1</h2>\n# R2", 2),
                          ("<div>\n<h2>R1</h2>\n\n<h3>R2</h3>\n</div>", 2), ("<h1>R1</h1><h2>R2</h2>", 2), ("Text <h2>R1</h2> `<h2>no</h2>`", 1),
                          ("> <h2>R1</h2>\n> # R2", 2), ("- <h2>R1</h2>\n- # R2\n- <h3>R3</h3>", 3), ("|a|\n|-|\n|<h2>R1</h2>|", 1),
                          ("<h2 class='c'>no</h2>", 0), ("<H2>no</H2>", 0), ("<!-- <h2>no</h2> -->", 0), ("text <!-- <h2>no</h2> --> text", 0),
                          ("<div>\n<!-- <h2>no</h2>\n-->\n</div>", 0), ("```\n<h2>no</h2>\n```", 0), ("    <h2>no</h2>", 0),
                          ("<h4>never closed", 0), ("<details>\n<summary>s</summary>\n\n## no\n\n</details>", 0)):
            for front in ("", "---\na: <h2>no</h2>\n---\n\n"):
                text = "%s# A\n\n%s\n\n# B\n\ntext\n\n## C\n" % (front, raw)
                with self.subTest(text):
                    self.assertEqual(len(self.places(M.document_headings(text), text)), 3 + more)

    def test_footnotes(self):
        text = ("# A1\n\na[^b] c[^a b]\n\n```\n[^b]: # no\n```\n\n[^b]: Note\n\n    ## N1\n\n    - # N2\n\n    <h2>N3</h2>\n\n# A2\n\n"
                "[^a b]: # N4\n\n[^c]: unused\n\n    # N5\n\nN6\n==\n")
        headings = M.document_headings(text)
        self.assertEqual(self.places(headings, text), ["A1", "A2", "N6", "N1", "N2", "N3", "N4", "N5"])
        lines = text.split("\n")
        self.assertEqual([M.bookmark_label(text, headings, lines.index(x)) for x in ("# A2", "a[^b] c[^a b]", "==")], ["A2", "A1", "N6"])

    def test_section_that_is_read(self):
        """The outline marks no heading of a footnote while the text is read."""
        doc = Doc("# A1\n\na[^b]\n\n[^b]: Note\n\n    ## N1\n\n# A2\n\ntext\n")
        self.assertEqual([row[1] for row in doc.headings], ["A1", "A2", "N1"])
        self.assertEqual([M.bisect.bisect_right(doc.heading_lines, line) - 1 for line in (0, 3, 8, 10, 99)], [0, 0, 1, 1, 1])

    def test_large_file(self):
        part = "# P%03d.\n\n" + "words\n\n" * 5 + "<h2>R%03d.</h2>\n\n<div>\n\n<h3>S%03d.</h3>\n</div>\n\nx[^%d]\n\n[^%d]: Note\n\n    ## N%03d.\n\n"
        text = "".join(part % ((k,) * 6) for k in range(60)) + "end"
        with patch.object(M, "CHUNK_CHARS", 1000), patch.object(M, "RENDER_CACHE_DIR", os.devnull):
            doc = Doc(text)
            self.assertGreater(len(doc.chunks), 5)
            self.assertEqual(len(self.places(doc.headings, text)), 240)
            self.assertEqual(doc.headings, M.document_headings(text))
            for a, b, again in (("# P030.", "New\n\n<h2>T1</h2>\n\n# P030.", 1), ("<h2>R031.</h2>\n\n", "", 1), ("    ## N002.", "    text\n\n    ## N002.", 2),
                                ("# P000.", "---\na: <h2>no</h2>\n---\n\n# P000.", 1)):
                text = text.replace(a, b)
                with patch.object(M, "heading_rows", wraps=M.heading_rows) as rows:
                    done = doc.edit(text)
                self.assertLessEqual(len(done), again + 1)   # an edit can cut a chunk in two
                self.assertEqual(rows.call_count, len(done), "only what is rendered again is looked at again")
                self.assertEqual(len(self.places(doc.headings, text)), len(doc.headings))
                self.assertEqual(doc.headings, M.document_headings(text))
            deck = M.SlideDeck(text, list(doc.headings))
        lines = text.split("\n")
        self.assertEqual([lines[deck.slides[deck.find(x)].first] for x in ("p020", "r020", "s020", "n020", "p021")], ["# P020."] * 4 + ["# P021."])

    def test_hostile(self):
        for part in ("<h1 class=a>", "<h1>", "<!-- <h1>", "<h1 id=a ", "`<h1>`", "</h1><h2 id=x>", "<h1>a</h1>\n"):
            text, began = part * (400000 // len(part)), time.process_time()
            list(M.heading_tags(text))
            list(M.heading_lines([[0, "p", 0, ""]], text))
            self.assertLess(time.process_time() - began, 5, part)


if __name__ == "__main__":
    unittest.main()
