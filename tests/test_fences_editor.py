"""The editor's colours for code blocks in lists, and the map of code blocks it keeps while one types."""
import importlib.machinery
import importlib.util
import os
import random
import time
import unittest
from unittest.mock import patch

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_fences_editor", SRC)
_spec = importlib.util.spec_from_loader("mdview_fences_editor", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)

F = "```"
PIECES = ["# h", "para *it* **b**", "text", F, F, F + "js", F + 'js title="a.js"', "~~~", "~~~~ x", "  " + F + "js", "  " + F, "   " + F,
          "    " + F + "py", "    " + F, "- l", "- " + F + "js", "1. n", "1. " + F, "1) p", "  - in *x*", "  1) q", "- - " + F, "      " + F,
          "  # no heading", "  - no list", "    ind", "        deep", "> q", "> " + F, "x | y", "|---|", "- - -", "---", "\t" + F, "\ttab", "é𝄞",
          "`" * 4, "", "", "", "", "", "  "]


def random_text(rnd, most):
    return "\n".join(rnd.choice(PIECES) for _ in range(rnd.randint(1, most)))


class Colours(unittest.TestCase):
    def spans(self, text):
        return [(tag, text[a:b]) for tag, a, b in M.md_spans(text)]

    def test_block_in_a_list(self):
        code = f"{F}js\n  # not a heading\n  - not *a* list\n\n    **deep**\n  {F}"
        self.assertEqual(self.spans(f"- item\n\n  {code}\n\n- *next*\n"),
                         [("md-marker", "-"), ("md-fence", code), ("md-marker", "-"), ("md-italic", "*next*")])

    def test_words_after_the_language(self):
        for info in ('js title="a.js"', "rust,ignore", "python {1,3}", "c++ x=1"):
            code = f"{F}{info}\n# x\n{F}"
            self.assertEqual(self.spans(f"a\n\n{code}\nb *c*"), [("md-fence", code), ("md-italic", "*c*")], info)

    def test_block_on_the_line_of_the_marker(self):
        code = f"{F}js\n  a *b* c\n  {F}"
        self.assertEqual(self.spans(f"text\n- {code}\n- b"), [("md-marker", "-"), ("md-fence", code), ("md-marker", "-")])
        code = f"~~~\n     # x\n     ~~~"
        self.assertEqual(self.spans(f"- 1. {code}"), [("md-marker", "-"), ("md-marker", "1."), ("md-fence", code)])

    def test_the_list_goes_on_after_a_block(self):
        block = f"  {F}\n  x\n  {F}\n"
        self.assertEqual(self.spans(f"- a\n\n{block}\n    more *b*\n"),
                         [("md-marker", "-"), ("md-fence", block.strip()), ("md-italic", "*b*")])
        # but after a block that is in no list, indented lines are code
        self.assertIn(("md-fence", "    more *b*"), self.spans(f"- a\n\n{block.replace('  ', '')}\n    more *b*\n"))

    def test_block_that_its_item_ends(self):
        self.assertEqual(self.spans(f"- a\n  {F}js\n  # x\n\n# end\n"),
                         [("md-marker", "-"), ("md-fence", f"{F}js\n  # x"), ("md-h", "# end")])

    def test_unclosed_fence_is_text(self):
        self.assertIn(("md-h", "# b"), self.spans(f"a\n\n{F}js\n# b\n"))

    def test_long_row_of_backticks(self):
        start = time.perf_counter()
        M.md_spans("`" * 20000 + "\n" + "`" * 20000 + "x")
        self.assertLess(time.perf_counter() - start, 2)
        self.assertEqual(self.spans("a `b`` c` *d*"), [("md-code", "`b`` c`"), ("md-italic", "*d*")])

    def test_window_equals_the_same_part_of_the_whole(self):
        rnd, inside, in_list = random.Random(11), 0, 0
        for _ in range(600):
            text = random_text(rnd, 60)
            whole = M.md_spans(text)
            fences, ends = M.FenceMap().update(text)
            # A window can start at any line of a block, or where every list and paragraph has ended. (Elsewhere it
            # can't know the list or paragraph it starts in; that is why it starts far above the visible lines.)
            starts = [(m, k) for k, (fs, fe, _) in enumerate(fences) for m in [fs] + [x + 1 for x in range(fs, fe) if text[x] == "\n"]]
            starts += [(m.end(), None) for m in M.FRESH_RE.finditer(text) if not M.MARKER_RE.match(text[m.end():]) and not any(a < m.end() <= b for a, b, _ in fences)]
            for ws, k in starts:
                want = []
                for tag, a, b in whole:
                    if b > ws and not (k is not None and a < ws and tag != "md-fence"):
                        want.append((tag, max(a, ws), b))
                self.assertEqual(M.window_spans(text[ws:], ws, fences, ends), want, (text, ws))
                inside += k is not None and ws > fences[k][0]
                in_list += k is not None and ws > fences[k][0] and fences[k][2]
        self.assertGreater(inside, 1000)
        self.assertGreater(in_list, 200)

    def test_window_that_ends_in_a_block(self):
        text = f"- a\n\n  {F}js\n  x\n  y\n  {F}\n\n- b"
        end = text.index("  y")
        fences, ends = M.FenceMap().update(text)
        self.assertEqual(M.window_spans(text[:end], 0, fences, ends),
                         [("md-marker", 0, 1), ("md-fence", text.index(F), end)])


class Typing(unittest.TestCase):
    """FenceMap scans only around an edit. It must say the same as a scan of the whole text."""
    def same(self, kept, text, note=None):
        fresh = M.FenceMap()
        fresh.update(text)
        kept.update(text)
        self.assertEqual((kept.ranges, kept.loose), (fresh.ranges, fresh.loose), (note, text))

    def test_the_map_is_find_fences(self):
        rnd = random.Random(5)
        for _ in range(500):
            text = random_text(rnd, 60)
            lines, got = text.split("\n"), []
            for a, b, listed in M.FenceMap().update(text)[0]:
                got.append((text.count("\n", 0, a), text.count("\n", 0, b), listed))
                self.assertEqual(text[a:b], "\n".join(lines[got[-1][0]:got[-1][1] + 1]))
            self.assertEqual(got, [(f.start, f.end, f.level > 0) for f in M.find_fences(text)])

    def test_random_edits(self):
        rnd = random.Random(7)
        for round_ in range(60):
            text, kept = random_text(rnd, 200), M.FenceMap()
            kept.update(text)
            for _ in range(40):
                a = rnd.randint(0, len(text))
                b = min(len(text), a + rnd.choice([0, 0, 1, 1, 3, 40]))
                new = rnd.choice(["", "x", "`", "~", "\n", " ", "\n\n", F, "\n" + F + "\n", "- ", ")", "\n" + random_text(rnd, 8) + "\n"])
                was, text = text, text[:a] + new + text[b:]
                self.same(kept, text, was)

    def test_typing_a_block(self):
        around = "# h\n\npara\n\n" + f"- a\n\n  {F}js\n  x\n  {F}\n\n- b\n\nend\n\n" * 40
        kept, half = M.FenceMap(), around.index("end", 700) + 5
        for typed in (f"{F}js\nlet a\n{F}\n\n", f"- a\n  {F}js x\n  b\n  {F}\n", f"{F}\nnever closed\n\n", f"~~~\n{F}\n~~~\n"):
            for k in list(range(len(typed) + 1)) + list(range(len(typed), -1, -1)):
                self.same(kept, around[:half] + typed[:k] + around[half:])

    def test_a_key_scans_little(self):
        text = f"# h\n\n- a\n\n  {F}js\n  x\n  {F}\n\n- b\n\npara para\n\n" * 4000
        kept, scanned, find = M.FenceMap(), [], M.find_fences
        kept.update(text)
        for at in (0, len(text) // 2, len(text) // 2 + 20, len(text) - 1):
            text = text[:at] + "y" + text[at:]
            with patch.object(M, "find_fences", lambda t: scanned.append(len(t)) or find(t)):
                kept.update(text)
        self.assertGreater(len(scanned), 3)
        self.assertLess(sum(scanned), 30000)

    def test_hostile_text_is_quick(self):
        n = 60000
        for name, text in {
                "one long list": f"- a\n  {F}\n  x\n  {F}\n" * (n // 20), "openers": f"a\n\n{F}js\n\n" * (n // 11), "marks": "`" * n,
                "a mark at the end": "`" * n + "x`", "spaces": "\n" + " " * n + "x", "shorter and shorter": "\n\n".join("`" * k for k in range(600, 3, -1)),
                "bare fences": f"{F}\n\nx\n\n" * (n // 8), "blank lines": "\n" * n, "markers": "- " * (n // 2) + F}.items():
            kept, half = M.FenceMap(), len(text) // 2
            start = time.perf_counter()
            kept.update(text)
            for new in ("x", F, "\n\n" + F + "\n\n"):
                self.same(kept, text[:half] + new + text[half:])
            self.assertLess(time.perf_counter() - start, 5, name)


if __name__ == "__main__":
    unittest.main()
