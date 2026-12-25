"""Typing in large files: after any series of edits, also while the file is still being shown for the first time, the page is
what a fresh render gives. The page here is a list that does what the scripts for the real one say."""
import collections
import importlib.machinery
import importlib.util
import json
import os
import random
import re
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

SRC = os.environ.get("MDVIEW_TEST_SRC") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_big_edit", SRC)
_spec = importlib.util.spec_from_loader("mdview_big_edit", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)

SEEDS = [int(n) for n in os.environ.get("MDVIEW_TEST_SEEDS", "0,120").split(",")]
F = "```"
PIECES = ["# Heading", "## Two words", "para *it* **b** `c`", "Text with [a link][one] and a note[^n1].", "Again [one] and [^n2].",
          "- item", "- [ ] task", "- [x] done", "  more of it", "1. first", "2. second", "   - [ ] inner", F, F + "python", "  " + F + "js",
          "  " + F, "let a = 1;", "    code", "> quote", "| a | b |\n|---|---|\n| 1 | 2 |", "[one]: https://example.com/1", "[one]: https://example.com/2",
          "[^n1]: First note", "[^n2]: Second *note*", "    more of the note", "<div>raw</div>", "<!-- a\n\ncomment -->", "$$\nx^2\n$$", "---",
          "", "", "", "", "", "", "", "", ""]


def setUpModule():
    cache = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(cache.cleanup)
    M.RENDER_CACHE_DIR = os.path.join(cache.name, "chunks")


def random_text(rnd, lines):
    return "\n".join(rnd.choice(PIECES) for _ in range(lines))


class Doc(M.ReadingDoc):
    """A tab without a window: `value` is the editor's text, `page` has the sections and `todo` what threads handed over."""
    load_failed, large, path, ready, streaming = False, True, None, True, False

    def __init__(self, text, width=300):
        self.win = types.SimpleNamespace(settings={"show_front": True, "mark_changes": True, "preview_width": "normal"}, doc=None, docs=[self],
                                         find_again=lambda d: None, stored_comments=lambda key: [], page_theme=lambda: "light")
        self.render_gen, self.value, self.width, self.waiting = 0, text, width, False
        self.page, self.todo, self.total = [], collections.deque(), 0
        self.comments, self.comment_text, self.shell_ready = [], text, False

    def text(self):
        return self.value

    def hand_over(self, fn):
        self.todo.append(fn)

    def stop_preview_timer(self):
        self.waiting = False

    def preview_busy(self):
        return self.waiting

    def sync_from_editor(self):
        pass

    def live_preview(self):
        self.waiting = False
        self.show_text(self.value)

    def open(self):
        self.first_render(self.value)
        self.loaded()

    def loaded(self):
        self.shell_ready = True
        self.flush_chunks()

    def js(self, code):
        for m in re.finditer(r"(mdSplices?)\(", code):
            args = self.args(code, m.end())
            if m[1] == "mdSplice":
                at, count, items, starts, self.total, _ = args
                ops = [[at, count, items]]
            else:
                ops, starts, self.total, _ = args
            for at, count, items in ops:
                assert at + count <= len(self.page), "an edit of sections that aren't there"
                self.page[at:at + count] = [list(item) for item in items]
            for section, start in zip(self.page, starts or ()):
                section[2] = start
            break   # what is in quotes further on isn't a call

    @staticmethod
    def args(code, pos):
        """The JSON values from here to the closing parenthesis."""
        out, decode = [], json.JSONDecoder().raw_decode
        while code[pos - 1] != ")":
            if code[pos] == "'":   # the empty message
                end = code.index("'", pos + 1)
                out.append(code[pos + 1:end])
                pos = end + 2
                continue
            value, pos = decode(code, pos)
            out.append(value)
            pos += 1
        return out

    def step(self):
        """One thing that a thread handed over. False if there was nothing."""
        if self.todo:
            self.todo.popleft()()
            return True
        return False

    def settle(self, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.waiting:
                self.update_large() if self.large else self.live_preview()
            if not self.step():
                if not (self.updating_preview or self.streaming or self.waiting or self.todo):
                    return
                time.sleep(.001)
        raise AssertionError("the preview never gets ready")


class LargeFiles(unittest.TestCase):
    def setUp(self):
        for p in (patch.object(M, "CHUNK_CHARS", 120), patch.dict(M._render_mem, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def check(self, d, note):
        self.assertEqual("\n".join(d.chunks), d.value, note)
        self.assertEqual(d.planned, d.chunks, note)
        with patch.object(M, "_render_mem", {}), patch.object(M, "RENDER_CACHE_DIR", os.devnull + "/none"):
            render, line, fresh, rows = M.chunk_renderer(d.chunks, M.doc_refs(d.value), True), 0, [], []
            for k, chunk in enumerate(d.chunks):
                fresh.append(json.loads(json.dumps(render(k, line))))
                line += chunk.count("\n") + 1
        self.assertEqual(d.page, fresh, note)
        self.assertEqual((d.total, d.refs), (line, M.doc_refs(d.value)), note)
        parts = [M.heading_rows(item[0], item[1], chunk, not k) for k, (item, chunk) in enumerate(zip(fresh, d.chunks))]
        for (_, _, start), part in zip(fresh, parts):
            rows += [(*row[:3], row[3] if isinstance(row[3], str) else start + row[3]) for row in part]
        starts = [item[2] for item in fresh]
        self.assertEqual(list(d.headings), M.place_notes(rows, d.chunks, starts), note)

    def test_random_edits_while_it_is_shown_and_after(self):
        during = 0
        for seed in range(*SEEDS):
            rnd = random.Random(seed)
            d = Doc(random_text(rnd, rnd.randint(20, 120)))
            d.first_render(d.value)
            history = [d.value]
            for n in range(12):
                if n == rnd.randint(0, 2):
                    d.loaded()
                for _ in range(rnd.randint(0, 6)):
                    d.step() or time.sleep(.0005)
                during += d.streaming and d.shell_ready and bool(d.chunks)
                a = rnd.randint(0, len(d.value))
                b = min(len(d.value), a + rnd.choice([0, 0, 0, 1, 5, 60, 400]))
                new = rnd.choice(["x", "\n", "\n\n", F, "\n" + F + "\n", " ", "", "[one]", "[^n1]", "\n\n" + random_text(rnd, rnd.randint(1, 30)) + "\n\n"])
                d.value = rnd.choice(history) if rnd.random() < .15 else d.value[:a] + new + d.value[b:]   # or undone
                history.append(d.value)
                d.waiting = True
                if rnd.random() < .7:
                    d.update_large()   # the timer
            d.loaded()
            d.settle()
            self.check(d, seed)
        self.assertGreater(during, 60)

    def test_an_edit_shows_while_the_rest_is_still_to_come(self):
        text = "\n\n".join("Paragraph %d of a long text, with enough words to make a piece of its own, or nearly." % n for n in range(60))
        go, render = threading.Semaphore(4), M.render_chunk

        def slow(*args, **more):
            go.acquire()
            return render(*args, **more)
        d = Doc(text)
        with patch.object(M, "render_chunk", slow):
            try:
                d.open()
                self.wait(d, lambda: len(d.page) == 4)
                d.value = text.replace("Paragraph 1 ", "Changed paragraph 1 ")
                d.update_large()
                time.sleep(.05)
                go.release(2)   # one may be for the piece that was next
                self.wait(d, lambda: any("Changed paragraph 1 " in item[0] for item in d.page))
                self.assertTrue(d.streaming)
                self.assertLess(len(d.page), 7)
            finally:
                go.release(1000)
        d.settle()
        self.check(d, "")

    def wait(self, d, done):
        end = time.monotonic() + 10
        while not done() and time.monotonic() < end:
            d.step() or time.sleep(.001)
        self.assertTrue(done())

    def test_an_edit_that_removes_all_that_was_to_come(self):
        text = "\n\n".join("Paragraph %d of a long text, with enough words to make a piece of its own, or nearly." % n for n in range(60))
        d = Doc(text)
        d.open()
        self.wait(d, lambda: len(d.page) >= 3)
        d.value = d.chunks[0] + "\n" + d.chunks[1]
        d.update_large()
        d.settle()
        self.assertTrue(d.reading_ready)
        self.check(d, "")

    def test_only_what_an_edit_touched_is_rendered(self):
        text = "\n\n".join("Paragraph %d of a long text, with enough words to make a piece of its own, or nearly." % n for n in range(60))
        d = Doc(text)
        d.open()
        d.settle()
        with patch.object(M, "render_body", wraps=M.render_body) as body:
            d.value = text.replace("Paragraph 30 ", "Paragraph thirty ")
            d.update_large()
            d.settle()
            self.assertEqual(body.call_count, 1)

    def test_marks_do_not_go_back_to_an_older_text(self):
        text = "\n\n".join("Paragraph %d of a long text, with enough words to make a piece of its own, or nearly." % n for n in range(60))
        for large in (True, False):
            d = Doc(text if large else text * 5)
            d.large, text = large, d.value
            if large:
                d.open()
                d.settle()
            d.reading_ready = True
            d.changes, moved = M.track_changes(None, text), []
            d.value = text + "\n\nOne"
            d.update_large() if large else d.live_preview()      # it renders this
            d.value += "\n\nNews"                                # loaded again, or saved
            d.changes = M.track_changes(d.changes, d.value)
            d.comment_text = d.value
            self.assertEqual(len(d.changes.new), 2)
            line = d.value.count("\n")
            d.comments = [M.make_comment([], {"line": line, "end": line + 1, "quote": "News", "note": "n", "nth": 0}, d.value)]
            kept, seen = (d.changes, d.comments, d.comment_text), []

            def script(text, real=d.change_script):   # what is kept while the page gets each text
                seen.append((text == d.value, (d.changes, d.comments, d.comment_text)))
                return real(text)
            with patch.object(d, "change_script", script):
                d.waiting = True
                d.settle()
            # The page may show the older text first (else it never follows a file that is written to all the time)
            self.assertEqual([newest for newest, _ in seen], [False, True], large)
            self.assertTrue(all(a is b for _, now in seen for a, b in zip(kept, now)), large)
            self.assertEqual((len(d.changes.new), d.comments[0].line, d.comments[0].stale), (2, line, False), large)


class Footnotes(unittest.TestCase):
    def test_empty_lines_in_a_footnote(self):
        """Two of them are as one, in small files as in large ones."""
        for more in ("more *of* it", f"{F}js\n    x\n    {F}", "- a\n    - b", "one\n\n    two"):
            pages = []
            for gap in ("\n\n", "\n\n\n", "\n\n\n\n\n"):
                text = "A[^a] b.\n\n[^a]: Note" + gap + "    " + more + "\n\nEnd.\n"
                pages += [M.render_body(text), M.chunk_renderer([text], "", True)(0, 0)[0]]
            self.assertEqual(len(set(pages)), 1, pages)
            self.assertLess(pages[0].index("End."), pages[0].index("Note"))
            self.assertLess(pages[0].index("Note"), pages[0].index({"m": "more", "`": "x", "-": "<li>a", "o": "one"}[more[0]]))

    def test_what_is_not_indented_ends_it(self):
        body = M.render_body("A[^a] b.\n\n[^a]: Note\n\n\nText\n\n    code\n")
        self.assertLess(body.index("Text"), body.index("Note"))


class LivePreview(unittest.TestCase):
    """Files that aren't in chunks."""
    TEXT = "# A\n\n" + "Some words of a paragraph with *emphasis*.\n\n- [ ] task\n\n" * 700

    def doc(self):
        d = Doc(self.TEXT)
        d.large, d.reading_ready, d.shown = False, True, []
        d.js = d.shown.append
        return d

    def test_a_long_text_is_rendered_in_a_thread(self):
        d, threads, render = self.doc(), [], M.render_body
        with patch.object(M, "render_body", lambda *a, **k: threads.append(threading.current_thread()) or render(*a, **k)):
            d.live_preview()
            self.assertTrue(d.updating_preview)
            d.value = self.TEXT + "typed\n"
            d.live_preview()   # one at a time
            d.settle()
        self.assertEqual(len(threads), 2)
        self.assertNotIn(threading.main_thread(), threads)
        want = self.doc()
        want.value = d.value
        want.live_html(d.value)

        def page(code):
            return re.sub(r"MDN\.page=\d+|mdTaskKey\([^)]*\)", "", code)
        self.assertEqual(page(d.shown[-1]), page(want.shown[-1]))
        self.assertEqual((d.headings, d.body_memo), (want.headings, want.body_memo))
        self.assertTrue(d.value.endswith("typed\n") and "typed" in d.shown[-1] and "typed" not in d.shown[0])

    def test_a_short_text_at_once(self):
        d = self.doc()
        d.value = "# Short\n"
        d.live_preview()
        self.assertIn("Short", d.shown[-1])

    def test_another_page_came_first(self):
        d = self.doc()
        d.live_preview()
        d.live_html("# Other\n")
        n = len(d.shown)
        self.assertFalse(d.updating_preview)
        time.sleep(.5)
        while d.step():
            pass
        self.assertEqual(len(d.shown), n)

    def test_a_render_that_fails_does_not_end_the_preview(self):
        d = self.doc()
        with patch.object(M, "scan_tree", side_effect=ValueError), patch.object(threading, "excepthook"):
            d.live_preview()
            while not d.todo:
                time.sleep(.01)
        d.settle()
        self.assertEqual(len(d.shown), 1)


class Colours(unittest.TestCase):
    def test_lists_without_an_empty_line(self):
        """The map of code blocks after an edit is that of a scan of the whole text, and a list is scanned in parts."""
        items = ["- item", "- it", "* b", "+ c", "-  x", "- -x", "-\tq", "- " + F, "  " + F, "  " + F + "js", F, "~~~", "  ~~~", "    " + F, "  code", "text", "> q",
                 "1. n", "2) p", "  - in", "- - -", "* * *", "- - " + F, "", "-", "\ttab"]
        rnd = random.Random(3)
        for _ in range(150):
            text, kept = "\n".join(rnd.choice(items) for _ in range(rnd.randint(1, 150))), M.FenceMap()
            kept.update(text)
            for _ in range(30):
                a = rnd.randint(0, len(text))
                b = min(len(text), a + rnd.choice([0, 0, 1, 1, 3, 40]))
                was, text = text, text[:a] + rnd.choice(["", "x", "`", "\n", " ", F, "\n" + F + "\n", "- ", "\n- a\n"]) + text[b:]
                fresh = M.FenceMap()
                fresh.update(text)
                kept.update(text)
                self.assertEqual((kept.ranges, kept.loose), (fresh.ranges, fresh.loose), (was, text))

    def test_a_key_in_a_long_list_scans_little(self):
        text = f"- item\n  {F}js\n  let a;\n  {F}\n" * 15000
        kept, find, scanned = M.FenceMap(), M.find_fences, []
        kept.update(text)
        text = text[:len(text) // 2] + "x" + text[len(text) // 2:]
        with patch.object(M, "find_fences", lambda t: scanned.append(len(t)) or find(t)):
            self.assertIsNotNone(kept.update(text, M.FENCE_SCAN))
        self.assertLess(sum(scanned), 10000)

    def test_a_long_scan_is_left_to_a_thread(self):
        text = f"a\n\n{F}\nx\n{F}\n\n" * 20000
        kept = M.FenceMap()
        self.assertIsNone(kept.update(text, M.FENCE_SCAN))
        self.assertEqual((kept.text, kept.ranges), ("", []))
        d = Doc(text)
        d.fence_map, again = kept, []
        d.schedule_highlight = again.append
        self.assertIsNone(d.find_code(text))
        self.assertIsNone(d.find_code(text))   # it is at it
        while not d.step():
            time.sleep(.01)
        self.assertEqual(again, [0])
        self.assertEqual(len(d.find_code(text)[0]), 20000)

    def test_quick_colours_change_nothing(self):
        from pygments.formatters.html import HtmlFormatter
        text = f"{F}python\nclass A(object):\n    '''doc'''\n    x = 1  # c\n{F}\n\n{F}js\nlet a = 'b';\n{F}\n"
        M.render_body(text)
        quick = M.render_body(text)
        plain = next(c.cell_contents for c in HtmlFormatter._create_stylesheet.__closure__ if callable(c.cell_contents))
        with patch.object(HtmlFormatter, "_create_stylesheet", plain):
            self.assertEqual(quick, M.render_body(text))
        self.assertIn('<span class="k">class</span>', quick)

    def test_the_package_asks_for_what_measure_ahead_needs(self):   # CI had no python3-gi-cairo, and large files froze there
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "packaging", "DEBIAN", "control")) as f:
            self.assertIn("python3-gi-cairo", f.read())


if __name__ == "__main__":
    unittest.main()
