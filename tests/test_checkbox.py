"""Unit tests for the task boxes of the preview: which line of the text each one belongs to."""
import importlib.machinery
import importlib.util
import os
import re
import tempfile
import time
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_checkbox", SRC)
_spec = importlib.util.spec_from_loader("mdview_checkbox", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)
F = "```"


def setUpModule():
    cache = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(cache.cleanup)
    M.RENDER_CACHE_DIR = os.path.join(cache.name, "chunks")


def page(text, **how):
    return M.render_body(text, tasks=text.count("\n") + 1, **how)


def boxes(body):
    """[(line or None, ticked, the words after it)]"""
    return [(int(line) if line else None, bool(on), words.strip()) for line, on, words in re.findall(
        r'<input type="checkbox" class="task"(?: data-mdtask="(\d+)")? disabled( checked)?>([^<]*)', body)]


class Lines(unittest.TestCase):
    def check(self, text, **how):
        """Every line with "=" is a box that can be ticked, and no other; the page is the same as without lines."""
        body = page(text, **how)
        lines = text.split("\n")
        want = {n for n, line in enumerate(lines) if "=" in line}
        found = boxes(body)
        self.assertEqual({n for n, _, _ in found if n is not None}, want)
        for n, on, words in found:
            if n is not None:
                self.assertEqual(words.split()[0], re.search(r"= ?(\w+)", lines[n]).group(0))
                at = M.task_mark(text, n)
                self.assertEqual((text[at - 1], text[at] != " ", text[at + 1]), ("[", on, "]"))
        plain = re.sub(r' data-mdtask="\d+"', "", body)
        self.assertEqual(plain, M.render_body(text, **how))
        return body

    def test_markers(self):
        self.check("- [ ] =a\n- [x] =b\n- [X] =c\n\n* [ ] =d\n+ [x] =e\n\n1. [ ] =f\n2. [x] =g\n\n3) [ ] =h\n\n-\t[ ] =i\n-   [ ]  =j")

    def test_not_tasks(self):
        self.check("[ ] a\n\n- [ ]\n- [] b\n- [y] c\n- [ ]d\n- e [ ] f\n- \\[ ] g\n- [x](http://h) i\n\ntext\n\n    - [ ] code\n")

    def test_nested(self):
        self.check("- [ ] =a\n  - [x] =b\n    1. [ ] =c\n  - d\n    - [ ] =e\n\n    more\n\n  - [ ] =f\n- - [ ] =g\n- 1. [x] =h")
        self.check("- [ ] =a\n\n  text\n  - [ ] =b\n\n- [x] =c\n\n      - [ ] code\n")

    def test_quotes_and_alerts(self):
        self.check("> - [ ] =a\n>   - [x] =b\n>\n> text\n\n> [!NOTE]\n> - [ ] =c\n>\n> > 1. [ ] =d\n\n- > - [ ] =e")
        self.check(f"> - [ ] =a\n>\n> {F}\n> - [ ] code\n> {F}\n> - [ ] =b")

    def test_code_comments_and_html(self):
        self.check(f"{F}py\n- [ ] a\n{F}\n- [ ] =b\n  {F}js x=1\n  - [ ] c\n  {F}\n- [ ] =d\n\n<!--\n- [ ] e\n-->\n\n"
                   "<div>\n- [ ] f\n</div>\n\n<pre>\n- [x] g\n</pre>\n\n- [ ] =h\n".replace("x=1", "x"))
        body = self.check("<ul><li>[ ] raw</li></ul>\n\n- [ ] =a\n\n<ul>\n<li>[x] raw</li>\n</ul>\n\n- [ ] =b\n")
        self.assertEqual([n for n, _, _ in boxes(body)], [None, 2, None, 8])

    def test_math(self):
        self.check(f"{F}math\nx\ny\nz\n{F}\n\n$$\na\n- [ ] b\n$$\n\n- [ ] =a $x$\n- $$\n  a\n  b\n  $$\n- [ ] =b\n\n{F}mermaid\ngraph\nA\n{F}\n\n- [ ] =c")

    def test_front_matter(self):
        text = "---\ntitle: x\nlist:\n  - [ ] a\n---\n- [ ] =b\n"
        self.check(text)
        self.check(text, show_front=False)

    def test_footnotes(self):
        self.check("- [ ] =a[^1]\n\n[^1]: note\n\n    - [ ] =b\n\n- [ ] =c\n")

    def test_odd_characters(self):
        self.check("- [ ] =a \U00100000\n- \U00100001[ ] b\n- [ ] =c \x0c\x85\u2028 d\n- [ ] =d \U0001f600\n")
        self.assertIn("\U00100001[ ] b", page("- \U00100001[ ] b"))

    def test_a_document_cannot_name_a_line(self):
        for raw in ('<input type="checkbox" class="task" data-mdtask="1">', "<input data-MdTask=1 type=checkbox>",
                    '<div data-mdtask="1">\n\ntext\n\n</div>', "<input data-md\\task=1>", f"{F}html\n<i data-mdtask=1>\n{F}"):
            body = page(raw + "\n\n- [ ] =a `data-mdtask`\n")
            self.assertEqual(len(re.findall("data-mdtask", body, re.I)), 1, body)
            self.assertIn("<code>data&#45;mdtask</code>", body)
        self.assertNotIn("data-mdtask", M.render_body('<i data-mdtask="1">\n\n- [ ] a', tasks=0))

    def test_exports_stay_as_they_were(self):
        text = "- [ ] a\n- [x] b\n"
        want = ('<ul>\n<li class="task-item"><input type="checkbox" class="task" disabled> a</li>\n'
                '<li class="task-item"><input type="checkbox" class="task" disabled checked> b</li>\n</ul>')
        self.assertEqual(M.render_body(text), want)
        self.assertIn(want, M.export_html(text))

    def test_pieces_of_a_large_text(self):
        text = "\n\n".join("para %d\n\n- [ ] =t%d[^1]" % (n, n) for n in range(6)) + "\n\n[^1]: note\n\n    - [x] note\n\nend"
        chunks, line, seen = M.split_chunks(text, 20), 0, []
        item = M.chunk_renderer(chunks, M.doc_refs(text), True)
        for k, chunk in enumerate(chunks):
            seen += [(None if n is None else n + line, words) for n, _, words in boxes(item(k, line)[0])]
            line += chunk.count("\n") + 1
        lines = text.split("\n")
        self.assertGreater(len(chunks), 4)
        self.assertEqual([lines[n] for n, _ in seen if n < len(lines)], ["- [ ] =t%d[^1]" % n for n in range(6)])
        note, words = seen[-1]   # drawn with the last piece: the lines after the text (see note_line)
        self.assertEqual((words, lines[M.note_line(chunks, note - len(lines) - 1)]), ("note", "    - [x] note"))


class Marks(unittest.TestCase):
    def test_task_mark(self):
        text = "a\n> 1. [x] b\n- c\n"
        self.assertEqual([M.task_mark(text, n) for n in range(6)], [None, 8, None, None, None, None])

    def test_speed(self):
        for text in ("- " * 200000 + "[ ]", "> " * 200000, "- [ ] a\n" * 150000, "-" + " " * 300000 + "x [ ] "):
            start = time.process_time()
            M.mark_tasks(text, 10 ** 6, True)
            M.task_mark(text, text.count("\n"))
            self.assertLess(time.process_time() - start, 2, text[:20])


class Win:
    settings = {"show_front": True}
    doc = None

    def editing(self):
        return False


class Doc(M.ReadingDoc):
    """A tab without a window: a tick goes to `value`, a script for the page to `sent`."""
    load_failed = large = False
    path, ready, reading_ready = None, True, True

    def __init__(self, text):
        self.win, self.value, self.sent, self.steps = Win(), text, [], []
        self.win.docs, self.win.doc = [self], self

    def text(self):
        return self.value

    def js(self, code):
        self.sent.append(code)

    def ensure_buffer(self):
        pass

    def undo_depth(self):
        return len(self.steps)

    def live_preview(self):
        self.sent.append("render")

    def replace_char(self, text, at, char):
        assert text == self.value
        self.steps.append(text)
        self.value = text[:at] + char + text[at + 1:]

    def step_history(self, undo):
        self.value = self.steps.pop()

    def click(self, key, line, on, n):
        self.on_task(M.json.dumps({"op": "tick", "key": key, "line": line, "on": on, "n": n}))


class Ticks(unittest.TestCase):
    TEXT = "- [ ] a\n- [x] b\n\ntext\n"

    def test_several_from_one_page(self):
        d = Doc(self.TEXT)
        key = M.text_key(self.TEXT)
        d.click(key, 0, True, 1)
        d.click(key, 1, False, 2)
        self.assertEqual((d.value, d.sent), ("- [x] a\n- [ ] b\n\ntext\n", []))
        first = "- [x] a\n- [x] b\n\ntext\n"
        self.assertEqual(d.task_script(first), "mdTaskKey('%s',1);" % M.text_key(first))   # the page keeps the second one
        self.assertTrue(d.task_script(d.value).endswith(",2);"))
        d.on_task('{"op":"undo"}')
        d.on_task('{"op":"undo"}')
        d.on_task('{"op":"undo"}')
        self.assertEqual((d.value, len(d.steps)), (self.TEXT, 0))
        self.assertTrue(d.task_script(d.value).endswith(",2);"))   # not to be ticked again by the page

    def test_what_does_not_fit(self):
        key = M.text_key(self.TEXT)
        for text, args in ((self.TEXT, (key, 2, True)), (self.TEXT, (key, 0, False)), (self.TEXT, ("0", 0, True)),
                           (self.TEXT, (key, 99, True)), ("- [ ] new\n" + self.TEXT, (key, 0, True))):
            d = Doc(text)
            d.click(*args, 1)
            self.assertEqual((d.value, d.sent), (text, ["mdTaskBack(1)", "render"]), args)
        for data in ("", "[]", "1", "{}", '{"op":"tick"}', '{"op":"tick","key":"%s","line":true,"on":true,"n":1}' % key,
                     '{"op":"tick","key":"%s","line":-1,"on":true,"n":1}' % key, '{"op":"tick","key":[],"line":0,"on":1,"n":1}'):
            d = Doc(self.TEXT)
            d.on_task(data)
            self.assertEqual((d.value, d.sent), (self.TEXT, []))

    def test_read_only(self):
        for name in ("repo", "load_failed"):
            d = Doc(self.TEXT)
            setattr(d, name, True)
            d.click(M.text_key(self.TEXT), 0, True, 1)
            self.assertEqual((d.value, d.sent, d.task_script(d.value)), (self.TEXT, [], ""))
            self.assertNotIn("data-mdtask", d.page_body(self.TEXT))

    def test_page_after_a_tick_is_not_rendered_again(self):
        for text, again in ((self.TEXT, False), (self.TEXT + "\n[x]: http://x\n", True)):
            d = Doc(text)
            d.page_body(text)
            d.click(M.text_key(text), 0, True, 1)
            real, calls = M.render_body, []
            try:
                M.render_body = lambda *a, **k: calls.append(1) or real(*a, **k)
                body = d.page_body(d.value)
            finally:
                M.render_body = real
            self.assertEqual((body, bool(calls)), (page(d.value), again))


if __name__ == "__main__":
    unittest.main()
