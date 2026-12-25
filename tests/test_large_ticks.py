"""Unit tests for ticks in large files: the pieces after an edit or a tick are what a fresh render gives, a tick renders
nothing again, and a box in a footnote (drawn with the last piece) knows its line."""
import importlib.machinery
import importlib.util
import json
import os
import random
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_large_ticks", SRC)
_spec = importlib.util.spec_from_loader("mdview_large_ticks", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)
F = "```"
BOX = re.compile(r'( data-mdtask=")(\d+)(" disabled)( checked)?')
TICK = re.compile(r"(?m)^([ >\t]*(?:[-*+]|\d+\.)[ \t]+\[)([ xX])(?=\][ \t])")


def setUpModule():
    cache = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(cache.cleanup)
    M.RENDER_CACHE_DIR = os.path.join(cache.name, "chunks")


class Page:
    """The pieces of a large text as the page has them, kept up to date as update_large and apply_large do."""

    def __init__(self, text, size=60, front=True):
        self.size, self.front = size, front
        self.chunks, self.refs = M.split_chunks(text, size), M.doc_refs(text)
        self.starts, line = [], 0
        for chunk in self.chunks:
            self.starts.append(line)
            line += chunk.count("\n") + 1
        self.text, self.total = text, line
        render = M.chunk_renderer(self.chunks, self.refs, front)
        self.items = [render(k, start) for k, start in enumerate(self.starts)]

    def edit(self, text):
        """Returns how many pieces were rendered by Markdown."""
        plan = M.large_update_plan(self.chunks, self.refs, text, self.size)
        if plan is None:
            return 0
        ops, self.chunks, self.starts, self.total, self.refs = plan
        self.text = text
        with patch.object(M, "render_body", wraps=M.render_body) as body:
            render = M.chunk_renderer(self.chunks, self.refs, self.front)
            for at, count, indexes in ops:
                self.items[at:at + count] = [render(k, self.starts[k]) for k in indexes]
            return body.call_count

    def fresh(self):
        """All pieces, without any cache."""
        with patch.object(M, "_render_mem", {}), patch.object(M, "RENDER_CACHE_DIR", os.devnull + "/none"):
            render = M.chunk_renderer(self.chunks, self.refs, self.front)
            return [render(k, start) for k, start in enumerate(self.starts)]

    def html(self):
        """The whole page, each box with its line in the document."""
        def line(m, start):
            n = int(m[2]) + start
            return m[1] + str(n if n < self.total else M.note_line(self.chunks, n - self.total - 1)) + m[3] + (m[4] or "")
        return "\n".join(BOX.sub(lambda m: line(m, start), item[0]) for item, start in zip(self.items, self.starts))


class Doc(M.ReadingDoc):
    """A large tab without a window."""
    load_failed, large, path, ready, reading_ready = False, True, None, True, False

    def __init__(self, page):
        self.page, self.value, self.sent = page, page.text, []

    chunks = property(lambda self: self.page.chunks)

    def text(self):
        return self.value

    def ensure_buffer(self):
        pass

    def undo_depth(self):
        return 0

    def js(self, code):
        self.sent.append(code)

    def replace_char(self, text, at, char):
        self.value = text[:at] + char + text[at + 1:]


class RandomEdits(unittest.TestCase):
    WORDS = ["alpha", "`b [ ] c`", "*em*", "[one][ref]", "[ref]", "[x]", "[ ]", "[^1]", "[^2]", "[^3]", "<!-- c -->", "$a$",
             "<b>t</b>", "[[Note]]", "http://e.example/a", "| p", "caf\u00e9 \U0001f600"]

    def setUp(self):
        self.random, self.number = random.Random(7), 0

    def words(self, note=False):
        self.number += 1
        words = [x for x in self.WORDS if not (note and "^" in x)]   # a small file counts those in notes and comments otherwise
        return " ".join(["w%d" % self.number] + [self.random.choice(words) for _ in range(self.random.randint(0, 3))])

    def box(self):
        return self.random.choice(["[ ]", "[ ]", "[x]", "[X]"])

    def block(self):
        box, words = self.box, self.words
        return self.random.choice([
            lambda: "- %s %s\n- %s %s\n  - %s %s" % (box(), words(), box(), words(), box(), words()),
            lambda: "1. %s %s\n\n   %s\n   > - %s %s" % (box(), words(), words(), box(), words()),
            lambda: "> - %s %s\n> - %s %s" % (box(), words(), box(), words()),
            lambda: F + "python\n- %s code\n%s\n" % (box(), words()) + F,
            lambda: "- a\n\n  %s\n  - %s code\n  %s\n\n  - %s %s" % (F, box(), F, box(), words()),
            lambda: "- %s head %s\n  ---\n- %s # %s" % (box(), words(), box(), words()),
            lambda: "<div>\n- %s raw\n</div>" % box(),
            lambda: "<!-- %s\n- %s hidden\n-->" % (words(1), box()),
            lambda: "[^%d]: %s\n\n    - %s %s\n    - %s %s" % (self.random.randint(1, 4), words(1), box(), words(1), box(), words(1)),
            lambda: "[ref]: http://ref.example/%d" % self.random.randint(1, 3),
            words, words])()

    def part(self):
        """Always text between two blocks: lists next to each other are one list in a small file."""
        return self.block() + "\n\n" + self.words()

    def edit(self, parts):
        """Change a list of parts, most often only a tick."""
        what, at = self.random.random(), self.random.randrange(1, len(parts))
        if what < .6:
            for _ in range(self.random.choice([1, 1, 3])):
                at = self.random.randrange(1, len(parts))
                ticks = list(TICK.finditer(parts[at]))
                if ticks:
                    m = self.random.choice(ticks)
                    parts[at] = parts[at][:m.start(2)] + (" " if m[2] != " " else "x") + parts[at][m.end(2):]
        elif what < .75:
            parts[at:at] = [self.part()]
        elif what < .85:
            parts.append(parts.pop(at))
        elif what < .92:
            del parts[at]
        else:
            parts[at] = "\n" + parts[at]

    def plain(self, body):
        """Without the empty lines between pieces, and the numbers in the ids of footnote links: Python-Markdown doesn't
        count those in the order of the text when they are in lists."""
        return re.sub(r"\bfnref\d*:", "fnref:", re.sub("\n+", "\n", body)).strip()

    def test_same_as_a_fresh_render_and_as_a_small_file(self):
        boxes = in_notes = spared = 0
        for n in range(40):
            parts = ["---\ntitle: a\n- [ ] no\n---" if n % 3 == 0 else "# Title"] + [self.part() for _ in range(12)]
            page = Page("\n\n".join(parts), self.random.choice([30, 90, 250]), n % 2 == 0)
            for _ in range(6):
                self.edit(parts)
                text = "\n\n".join(parts)
                spared += not page.edit(text)
                self.assertEqual("\n".join(page.chunks), text)
                fresh = page.fresh()
                self.assertEqual(json.dumps([x[:2] for x in page.items]), json.dumps([x[:2] for x in fresh]), text)
                whole = M.render_body(text, show_front=page.front, tasks=page.total)
                self.assertEqual(*(self.plain(x) for x in (page.html(), whole)), text)
                for _, line, _, on in BOX.findall(page.html()):
                    at = M.task_mark(text, int(line))
                    self.assertEqual(text[at] != " ", bool(on))
                    boxes += 1
                in_notes += sum(int(m[2]) + start >= page.total for item, start in zip(page.items, page.starts)
                                for m in BOX.finditer(item[0]))
        self.assertGreater(boxes, 2500)
        self.assertGreater(in_notes, 200)
        self.assertGreater(spared, 50)


class Ticks(unittest.TestCase):
    TEXT = ("- [ ] one\n- [x] two [^n]\n\nWords to fill the first piece of it.\n\n" + F + "\n- [ ] code\n" + F
            + "\n\n[^n]: Note\n\n    - [ ] in note\n    - [x] done\n\nEnd of the text.\n\n- [ ] last")

    def check(self, page, old, new, renders):
        text = page.text.replace(old, new, 1)
        self.assertNotEqual(text, page.text)
        self.assertEqual(page.edit(text), renders)
        self.assertEqual([x[0] for x in page.items], [x[0] for x in page.fresh()])

    def test_a_tick_renders_nothing(self):
        page = Page(self.TEXT, 40)
        self.assertGreater(len(page.chunks), 2)
        for old, new in (("[ ] one", "[x] one"), ("[x] two", "[ ] two"), ("[x] one", "[X] one"), ("[ ] in note", "[x] in note"),
                         ("[ ] last", "[x] last"), ("[X] one", "[ ] one")):
            self.check(page, old, new, 0)
        M._render_mem.clear()   # from disk
        self.check(page, "[x] last", "[ ] last", 0)

    def test_what_is_not_a_box_is_rendered(self):
        page = Page(self.TEXT, 40)
        self.check(page, "[ ] code", "[x] code", 1)
        self.check(page, "[x] code", "[ ] code", 0)   # known
        self.check(page, "[ ] code", "[x] code", 0)

    def test_x_can_be_a_link(self):
        for label in ("[x]", "[ x ]", "[X]"):
            for where in ("%s: http://x.example", "> %s: http://x.example"):
                page = Page("- [ ] one\n\ntext text text\n\n- [ ] two\n\n" + where % label, 10)
                self.check(page, "[ ] one", "[x] one", 0 if ">" in where else 1)   # only this piece has the one in the quote
                M._render_mem.clear()
                shutil.rmtree(M.RENDER_CACHE_DIR)
                doc = Doc(page)
                doc.large = False
                doc.win = type("Win", (), {"settings": {"show_front": True}})
                doc.repo = None
                before = doc.page_body(page.text)
                doc.tick_text = page.text.replace("[ ] two", "[x] two")
                doc.tick_body(page.text, 4, True)
                self.assertIn("- [ ] two", page.text.split("\n"))
                self.assertEqual(doc.page_body(doc.tick_text), M.render_body(doc.tick_text, tasks=doc.tick_text.count("\n") + 1))
                self.assertNotEqual(before, doc.page_body(doc.tick_text))

    def test_text_after_a_broken_comment(self):
        """Python-Markdown 3.7 lost its place there and drew some of the text twice."""
        self.assertEqual(M.render_body("<i>a\n<!-- b\n</i>\nd > e\n"), "<p><i>a\n&lt;!-- b\n</i>\nd &gt; e</p>")

    def test_a_box_drawn_twice_has_no_line(self):
        marked, marks = M.mark_tasks("- [ ] a\n- [ ] b", 2, True)
        a, b = marks
        body = M.task_boxes("<li>%s[ ] a</li><li>%s[ ] b</li><p>%s[ ] b</p>" % (a, b, b), marks)
        self.assertEqual(BOX.findall(body), [(' data-mdtask="', "0", '" disabled', "")])
        self.assertNotRegex(body, M.TASK_MARK_RE)

    def test_speed(self):
        for text in ("- " * 200000 + "[ ]", "> " * 200000, "- [ ] a\n" * 150000, "-" + " " * 300000 + "x [ ] ", "[ " * 200000):
            began = os.times().user
            M.TICK_LABEL_RE.search(text)
            M.changed_ticks(text, *(M.split_ticks(x)[1] for x in (text, text.replace("[ ]", "[x]"))))
            self.assertLess(os.times().user - began, 3, text[:20])


class Notes(unittest.TestCase):
    TEXT = ("Text[^b] and[^a].\n\n[^a]: First\n\n    - [ ] a one\n    - [ ] a two\n\nA paragraph in between.\n\n"
            "[^b]: Second\n    1. [x] b one\n\n" + F + "\n[^a]: First\n" + F + "\n\n[^c]: old\n\n    - [ ] c old\n\n"
            "[^c]: new\n\n    - [ ] c new\n\n- [ ] last\n\nend")

    def lines(self, page):
        """{text of a box in the footnotes: the line it belongs to}"""
        out = {}
        for item, start in zip(page.items, page.starts):
            for m in re.finditer(r'data-mdtask="(\d+)" disabled(?: checked)?> ([^<\n]*)', item[0]):
                if int(m[1]) + start >= page.total:
                    out[m[2].strip()] = M.note_line(page.chunks, int(m[1]) + start - page.total - 1)
        return out

    def check(self, page):
        lines = page.text.split("\n")
        found = self.lines(page)
        for words, line in found.items():
            self.assertTrue(lines[line].endswith("] " + words), (words, line))
        return found

    def test_lines(self):
        page = Page(self.TEXT, 30)
        self.assertEqual(set(self.check(page)), {"a one", "a two", "b one", "c new"})   # of two definitions the last one counts

    def test_after_edits(self):
        page = Page(self.TEXT, 30)
        first = self.lines(page)
        last = page.items[-1]
        page.edit("New\n\n" + page.text)   # above: only their lines change
        self.assertIs(page.items[-1], last)
        self.assertEqual(self.check(page), {words: line + 2 for words, line in first.items()})
        a = page.text.split("\n\n[^a]: First\n\n")[1].split("\n\nA para")[0]
        page.edit(page.text.replace("[^a]: First\n\n" + a + "\n\n", "") + "\n\n[^a]: First\n\n" + a)   # moved to the end
        self.assertEqual(len(self.check(page)), 4)
        page.edit("Early[^z].\n\n[^z]: z\n\n" + page.text)   # new numbers
        self.assertEqual(len(self.check(page)), 4)
        page.edit(page.text.replace("[^b]: Second\n", "[^b]: Second\n    longer\n"))
        self.assertEqual(len(self.check(page)), 4)
        self.assertEqual([x[0] for x in page.items], [x[0] for x in page.fresh()])

    def test_only_the_last_piece_changes(self):
        page = Page(self.TEXT, 30)
        plan = M.large_update_plan(page.chunks, page.refs, self.TEXT.replace("[ ] a one", "[x] a one"), 30)
        last = len(page.chunks) - 1
        self.assertEqual(plan[0], [(last, 1, [last])])

    def test_outside(self):
        chunks = M.split_chunks(self.TEXT, 30)
        size = M.note_plan(chunks)[-1].tail.count("\n") + 1
        self.assertIsNone(M.note_line(chunks, -1))
        self.assertIsNone(M.note_line(chunks, size))
        self.assertIsNone(M.note_line([], 0))
        lines, tail = self.TEXT.split("\n"), M.note_plan(chunks)[-1].tail.split("\n")
        for n, words in enumerate(tail):
            line = M.note_line(chunks, n)
            self.assertEqual(words, "" if line is None else lines[line])

    def test_tick(self):
        page = Page(self.TEXT, 30)
        doc = Doc(page)
        line = next(int(m[1]) + page.starts[-1] for m in re.finditer(r'data-mdtask="(\d+)" disabled> a two', page.items[-1][0]))
        key = M.text_key(page.text)
        self.assertGreaterEqual(line, page.total)
        for wrong in (line + 1, page.total, 10 ** 9, line - 2):   # nothing there
            doc.tick(key, wrong, True, 1)
            self.assertEqual(doc.value, page.text)
        self.assertEqual(doc.sent, ["mdTaskBack(1)"] * 4)
        doc.tick(key, line, False, 2)   # it is open already
        doc.tick("0", line, True, 3)    # another text
        self.assertEqual(doc.value, page.text)
        doc.tick(key, line, True, 4)
        once = page.text.replace("[ ] a two", "[x] a two")
        self.assertEqual(doc.value, once)
        doc.tick(key, line, False, 5)   # before the page knows about the first one
        self.assertEqual(doc.value, page.text)
        doc.tick(key, line - 1, True, 6)
        self.assertEqual(doc.value, page.text.replace("[ ] a one", "[x] a one"))
        doc.value = "New line\n\n" + doc.value   # an edit the page doesn't have yet
        doc.tick(key, line, True, 7)
        self.assertNotIn("[x] a two", doc.value)
        page.edit(doc.value)
        doc.tick(M.text_key(doc.value), line + 2, True, 8)
        self.assertIn("[x] a two", doc.value)

    def test_headings_in_notes(self):
        """The outline after a tick and after an edit in a footnote, whose own piece isn't rendered again."""
        text = ("# A\n\na[^n]\n\n[^n]: Note\n\n    ## N1\n\n    - [ ] box\n\n# B\n\nWords to fill a piece.\n\n# C\n\n- [ ] c\n\nend")
        page = Page(text, 20)
        doc = Doc(page)
        doc.win = type("Win", (), {"doc": None})
        parts = [M.heading_rows(*item[:2], chunk, not start) for item, chunk, start in zip(page.items, page.chunks, page.starts)]
        for old, new, count in (("[ ] box", "[x] box", 1), ("## N1", "## N2", 1), ("Note\n", "Note\n    more\n", 2), ("[ ] c", "[x] c", 1)):
            text = text.replace(old, new)
            ops, *_ = M.large_update_plan(page.chunks, page.refs, text, 20)
            self.assertEqual(sum(len(new) for _, _, new in ops), count)
            page.edit(text)
            for at, size, new in ops:
                parts[at:at + size] = [M.heading_rows(*page.items[k][:2], page.chunks[k], not k) for k in new]
            doc.heading_parts = parts
            doc.chunk_headings(page.starts)
            self.assertEqual(doc.headings, M.document_headings(text))
            self.assertEqual(len(doc.headings), 4)

    def test_a_file_with_many_pieces(self):
        """An edit must not look for the footnotes of every piece again (5 s for 12 MB)."""
        chunks = ["Text %d[^%d]\n\n[^%d]: Note %d\n" % (n, n, n, n) for n in range(100)]
        M.large_update_plan(chunks, "", "\n".join(chunks) + "\nmore")
        before = M.scan_notes.cache_info().misses
        M.large_update_plan(chunks, "", "\n".join(chunks) + "\nother")
        self.assertLess(M.scan_notes.cache_info().misses - before, 3)


if __name__ == "__main__":
    unittest.main()
