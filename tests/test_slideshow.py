"""The slides of a document: where they start and what each one is made of. Run: python3 -m unittest discover tests"""
import importlib.machinery
import importlib.util
import os
import re
import types
import unittest
from unittest.mock import patch

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_slides", SRC)
spec = importlib.util.spec_from_loader("mdview_slides", loader)
M = importlib.util.module_from_spec(spec)
loader.exec_module(M)


def slides(text):
    """The first line of text of each slide."""
    lines = text.split("\n")
    return [lines[s.first] for s in M.slide_spans(text)]


def shown(deck, n):
    return "".join(html for html, _ in deck.render(n))


class SlideSpans(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(slides("# A\n\ntext\n\n---\n\nB\n\n***\nC\n\n## D\n\n_ _ _\n\nE"), ["# A", "B", "C", "E"])

    def test_headings(self):
        self.assertEqual(slides("intro\n\n# A\n\n### a\n\n## B\ntext\n\nC\n===\n\nD\n---\n\n#### d\n"), ["intro", "# A", "## B", "C", "D"])
        self.assertEqual(slides("  # A\n\n # B\n"), ["  # A", " # B"])

    def test_one(self):
        self.assertEqual(slides("just text\n\n### small\n"), ["just text"])

    def test_none(self):
        for text in ("", "\n\n", "---\ntitle: x\n---\n", "<!-- a -->\n", "[a]: http://x\n\n---\n\n[^b]: note\n", "***\n", "---\n\n---\n"):
            self.assertEqual(slides(text), [], text)

    def test_empty_slides_go(self):
        self.assertEqual(slides("---\n\nA\n\n---\n\n---\n\n<!-- x -->\n\n---\n\n<style>p{}</style>\n\n---\n\nB\n\n---\n"), ["A", "B"])

    def test_front_matter(self):
        text = "---\ntitle: x\n---\n\n# A\n\n# B\n"
        self.assertEqual(slides(text), ["# A", "# B"])
        self.assertEqual(slides(text + "\n---\n\nC"), ["# A", "C"])

    def test_rules_that_do_not_count(self):
        for inner in ("```\n---\n```", "~~~\n# x\n---\n~~~", "- a\n\n    ---\n\n- b", "1. a\n\n   ---\n\n2. b", "> a\n>\n> ---\n>\n> # b",
                      "<div>\n\n---\n\n</div>", "<!--\n\n---\n\n-->", "    ---", "Text\n---", "| a |\n|---|\n| b |",
                      "$$ a\n=\nb $$", "$$\na\n---\nb\n$$", "[^1]: a\n\n    ---\n\nb[^1]"):
            text = "first\n\n%s\n\nlast\n\n***\n\nend" % inner
            self.assertEqual(slides(text), ["first", "end"], inner)
            if not inner.startswith("Text"):   # nor as headings
                self.assertEqual(slides("first\n\n%s\n\nlast" % inner), ["first"], inner)

    def test_every_line_with_text_is_on_a_slide(self):
        text = "a\n\n---\nb\n***\nc\n\n# d\n\n---\n\n- e\n---\n> f"
        lines = text.split("\n")
        spans = M.slide_spans(text)
        found = {lines[k] for s in spans for k in range(s.first, s.end)}
        self.assertLessEqual({"a", "b", "c", "# d", "- e", "> f"}, found)


class Deck(unittest.TestCase):
    def test_references(self):
        deck = M.SlideDeck("[one][R] and [r]\n\n---\n\n[two][r]\n\n---\n\n[x]\n\n[r]: http://r.example\n[x y]: http://xy.example\n")
        self.assertEqual(shown(deck, 0).count('href="http://r.example"'), 2)
        self.assertIn('href="http://r.example"', shown(deck, 1))
        self.assertNotIn("href", shown(deck, 2))

    def test_footnotes(self):
        deck = M.SlideDeck("a[^b] `[^a]`\n\n---\n\nc[^a]\n\n---\n\nd\n\n[^a]: Note A\n[^b]: Note B, see[^a]\n\n    more of it\n\n---\n\n[^c]: unused\n")
        first, second, third = (shown(deck, n) for n in range(3))
        self.assertEqual(len(deck), 3)
        self.assertLess(first.index("Note B"), first.index("Note A"))   # in the order of their use
        self.assertIn("more of it", first)
        self.assertIn("Note A", second)
        self.assertNotIn("Note B", second)
        self.assertRegex(second, r'class="footnote-ref"[^>]*>1<')
        self.assertNotIn("Note", third)

    def test_heading_ids_and_links(self):
        text = "# Same\n\n---\n\n# Same\n\n## Same\n\n---\n\n> # Quoted\n\n<h2>Raw</h2>\n\n# After\n\n---\n\n<a name='spot'></a>Text\n"
        deck = M.SlideDeck(text)
        ids = [re.findall(r'<h\d id="([^"]*)"', shown(deck, n)) for n in range(len(deck))]
        self.assertEqual(ids, [["same"], ["same-1", "same-2"], ["quoted", "raw", "after"], []])
        self.assertEqual([deck.find(x) for x in ("same", "same-2", "Quoted", "after", "spot", "gone", "")], [0, 1, 2, 2, 3, None, None])

    def test_ids_are_those_of_the_preview(self):
        text = "\n\n---\n\n".join("## A\n\n## B %d\n\n## A 1\n" % (k % 3) for k in range(6))
        deck = M.SlideDeck(text)
        ids = [x for n in range(len(deck)) for x in re.findall(r'<h2 id="([^"]*)"', shown(deck, n))]
        self.assertEqual(ids, re.findall(r'<h2 id="([^"]*)"', M.render_body(text)))
        self.assertEqual(len(ids), len(set(ids)))

    def test_raw_headings_with_an_id(self):
        text = '# T\n\n<h2 id="raw">Raw</h2>\n\n## A\n\n<h2>Plain</h2>\n\n<h2 class="x">No id</h2>\n\n## B\n\n## A\n\n## C\n'
        deck = M.SlideDeck(text)
        starts = [text.split("\n")[s.first] for s in deck.slides]
        self.assertEqual([starts[deck.find(x)] for x in ("t", "raw", "a", "b", "a-1", "c")], ["# T", "# T", "## A", "## B", "## A", "## C"])
        self.assertEqual([re.findall(r'^<h2 id="([^"]*)"', shown(deck, n), re.M)[-1] for n in (2, 3, 4)], ["b", "a-1", "c"])

    def test_headings_in_footnotes(self):
        """They are on the slides that use the footnote, also through another one, wherever it is defined."""
        text = ("# Note\n\n[^a]: See[^c]\n\n    ## Inner\n\n`[^b]`\n\n---\n\n# Two\n\nx[^a]\n\n---\n\n# Three\n\ny[^b] z[^a]\n\n"
                "[^c]: C\n\n    ## Note\n\n    <a name='spot'></a>\n\n    <h3>Raw</h3>\n\n[^b]: B\n\n    ## Bee\n\n[^u]: unused\n\n    ## Lost\n\n"
                "---\n\n# Four\n")
        deck = M.SlideDeck(text)
        rows = M.document_headings(text)
        for deck in (deck, M.SlideDeck(text, rows)):
            for anchor, places in (("note", [0, 0, 0, 0]), ("inner", [1, 1, 2, 1]), ("note-1", [1, 1, 2, 1]), ("spot", [1, 1, 2, 1]),
                                   ("raw", [1, 1, 2, 1]), ("bee", [2, 2, 2, 2]), ("lost", [None] * 4), ("four", [3, 3, 3, 3])):
                self.assertEqual([deck.find(anchor, now) for now in range(4)], places, anchor)
            ids = [re.findall(r'<h\d id="([^"]*)"', shown(deck, n)) for n in range(4)]
            self.assertEqual(ids, [["note"], ["two", "inner", "note-1", "raw"], ["three", "bee", "inner", "note-1", "raw"], ["four"]])

    def test_footnotes_in_a_circle(self):
        deck = M.SlideDeck("# A\n\n---\n\nx[^1]\n\n[^1]: a[^2]\n[^2]: b[^1]\n\n    ## N\n\n[^3]: c[^3]\n\n    ## M\n")
        self.assertEqual([deck.find("n"), deck.find("m")], [1, None])

    def test_place(self):
        deck = M.SlideDeck("# A\n\ntext\n\n---\n\n# B\n\n---\n\n---\n\n# C\n")
        self.assertEqual([deck.at_line(k) for k in (0, 3, 4, 6, 7, 8, 10, 12, 99)], [0, 0, 1, 1, 1, 1, 2, 2, 2])
        self.assertEqual([s.first for s in deck.slides], [0, 6, 12])

    def test_boxes_cannot_be_ticked(self):
        html = shown(M.SlideDeck("- [x] a\n- [ ] b\n"), 0)
        self.assertEqual(html.count(" disabled"), 2)
        self.assertNotIn("data-mdtask", html)

    def test_styles_count_for_all(self):
        deck = M.SlideDeck("<style>p { color: red }</style>\n\nA\n\n---\n\nB\n")
        self.assertIn("color: red", shown(deck, 1))

    def test_front_matter_is_not_read_twice(self):
        deck = M.SlideDeck("A\n\n---\n\n---\nkey: value\n\n***\n\nB\n")
        self.assertIn("key: value", "".join(shown(deck, n) for n in range(len(deck))))

    def test_long_slide_in_pieces(self):
        body = "\n\n".join("### H\n\npara %d [r] - [ ] x" % k for k in range(300))
        text = "# Top\n\n%s\n\n- [ ] box\n\nnote[^n]\n\n# Next\n\n[r]: http://r.example\n[^n]: The note\n" % body
        deck = M.SlideDeck(text)
        deck.chunk = 2000
        with patch.object(M, "RENDER_CACHE_DIR", os.devnull):
            pieces = list(deck.render(0))
        whole = "".join(html for html, _ in pieces)
        self.assertGreater(len(pieces), 3)
        self.assertEqual([last for _, last in pieces], [False] * (len(pieces) - 1) + [True])
        self.assertEqual([int(x) for x in re.findall(r"para (\d+)", whole)], list(range(300)))
        self.assertEqual(whole.count("http://r.example"), 300)
        self.assertEqual(whole.count("The note"), 1)
        self.assertNotIn("data-mdtask", whole)
        ids = re.findall(r'<h\d id="([^"]*)"', whole)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[:3] + ids[-1:], ["top", "h", "h-1", "h-299"])


class Keys(unittest.TestCase):
    def test_older_custom_key_wins(self):
        settings = M.clean_settings({"shortcuts": {"theme": ["F5"]}})
        self.assertEqual(M.action_keys(settings, "slideshow"), [])
        self.assertEqual(M.key_bindings(settings)["F5"], "theme")
        self.assertEqual(M.key_bindings(M.clean_settings({}))["F5"], "slideshow")

    def test_messages_of_the_page(self):
        """Whatever a page sends, only a valid slide is shown."""
        show = types.SimpleNamespace(closed=False, at=0, went=[], anchors=[])
        show.go, show.go_to = lambda *a: show.went.append(a), show.anchors.append
        for data in ("", "[]", "3", "null", "{}", '{"op":"go","n":"1"}', '{"op":"go","n":true}', '{"op":"to","id":4}', '{"op":"to"}'):
            M.Slideshow.on_message(show, data)
        self.assertEqual((show.went, show.anchors), ([], []))
        M.Slideshow.on_message(show, '{"op":"go","n":1,"end":true}')
        M.Slideshow.on_message(show, '{"op":"to","id":"x"}')
        self.assertEqual((show.went, show.anchors), ([(1, "end")], ["x"]))


if __name__ == "__main__":
    unittest.main()
