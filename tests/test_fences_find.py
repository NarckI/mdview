"""find_fences: what counts as a fenced code block. The table of cases comes from comparing it with markdown-it (the
parser of the Android app) on 100,000 random documents and 2,600 real files."""
import importlib.machinery
import importlib.util
import os
import re
import time
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_fences_find", SRC)
_spec = importlib.util.spec_from_loader("mdview_fences_find", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)

F = "```"

# (what it shows, text, [(first line, last line, closed, info, code)])
CASES = [
    # fences
    ("three spaces are fine, four are not", f"   {F}\n   x\n   {F}\n\n    {F}\n    y\n    {F}", [(0, 2, True, "", "x")]),
    ("words after the language", f'{F}js title="a.js"\nx\n{F}', [(0, 2, True, 'js title="a.js"', "x")]),
    ("``` with a backtick after it is a code span", f"{F}x`\ny\n{F}", []),
    ("~~~ may have one", "~~~a`b\ny\n~~~", [(0, 2, True, "a`b", "y")]),
    ("a shorter or another fence doesn't close it", f"`{F}\n{F}\n~~~~\n``{F}", [(0, 3, True, "", f"{F}\n~~~~")]),
    ("nor one with words, or indented by four", f"{F}\n{F}js\n    {F}\n{F} ", [(0, 3, True, "", f"{F}js\n    {F}")]),
    ("never closed: text, and later blocks are still found", f"{F}`\na\n\n~~~\nx\n~~~", [(3, 5, True, "", "x")]),
    ("code loses the indentation of its fence, no more", f"  {F}\n x\n    y\n  {F}", [(0, 3, True, "", "x\n  y")]),
    # in list items
    ("in an item", f"- a\n  {F}js\n  x\n\n  y\n  {F}\n- b", [(1, 5, True, "js", "x\n\ny")]),
    ("on the line of the marker", f"- {F}\n  x\n  {F}\n1. - {F}\n     y\n     {F}",
     [(0, 2, True, "", "x"), (3, 5, True, "", "y")]),
    ("the item ends without a closing fence", f"- {F}\n  x\n\ntext\n- b", [(0, 1, False, "", "x")]),
    ("a closing fence left of the item closes it here", f"1. {F}\n   x\n{F}\nafter", [(0, 2, True, "", "x")]),
    ("a line of code left of the item", f"- a\n  {F}\n  x\n# y\n  {F}\n  b", [(1, 4, True, "", "x\n# y")]),
    ("but not the next item, or after an empty line", f"- {F}\n  x\n- b\n  {F}\n  y\n  {F}\n\n- {F}\n  x\nb\n\n  {F}\n  z\n  {F}",
     [(0, 1, False, "", "x"), (3, 5, True, "", "y"), (7, 8, False, "", "x"), (11, 13, True, "", "z")]),
    ("four spaces from the text of the item are code", f"- a\n\n      {F}\n      x", []),
    ("five spaces after the marker are code too", f"-     {F}\n- b", []),
    ("text that goes on to the left keeps the item open", f"- a\nb\n  {F}\n  x", [(2, 3, False, "", "x")]),
    ("a heading ends the list", f"- a\n# h\n  {F}\n  x", []),
    ("a rule too", f"- a\n***\n  {F}\n  x", []),
    ("and a quote", f"- a\n> q\n  {F}\n  x", []),
    ("so does text after an empty line", f"- a\n\nb\n  {F}\n  x", []),
    ("- - - is a rule", f"- - -\n  {F}\n  x", []),
    ("with tabs as well", f"-\t---\n    {F}\n    x", []),
    # what can follow a paragraph
    ("2. right after text is text", f"a\n2. {F}\n   x", []),
    ("1. and - are items there", f"a\n1. {F}\n   x\n\na\n- {F}\n  y", [(1, 2, False, "", "x"), (5, 6, False, "", "y")]),
    ("an empty item isn't", f"a\n*\n  {F}\n  x", []),
    ("after a heading anything goes", f"# h\n2. {F}\n   x\n\na\n===\n2. {F}\n   y", [(1, 2, False, "", "x"), (6, 7, False, "", "y")]),
    ("an item with a heading has no paragraph to go on from", f"- # h\n  2. {F}\n     x", [(1, 2, False, "", "x")]),
    ("an item that starts with two empty lines is over", f"-\n\n  {F}\n  x", []),
    ("with one it isn't", f"-\n  {F}\n  x", [(1, 2, False, "", "x")]),
    # tabs, footnotes
    ("a tab after the marker", f"-\ta\n\n\t{F}\n\tx\n\t{F}", [(2, 4, True, "", "x")]),
    ("in a footnote", f"a[^1]\n\n[^1]: note\n\n    {F}js\n    x\n    {F}\n\n    {F}\n    y\n    {F}\n\n{F}\nz\n{F}",
     [(4, 6, True, "js", "x"), (8, 10, True, "", "y"), (12, 14, True, "", "z")]),
    ("a footnote ends at text that isn't indented", f"[^1]: note\n\nb\n\n    {F}\n    x\n    {F}", []),
]

# (text, lists around the block in the preview)
LEVELS = [
    (f"{F}\nx1\n{F}", 0),
    (f"- a\n  {F}\n  x1\n  {F}\n- b", 1),
    (f"- a\n\n  {F}\n  x1\n  {F}\n- b", 1),
    (f"1. a\n   {F}\n   x1\n   {F}\n2. b", 1),
    (f"# h\n- a\n\n  {F}\n  x1\n  {F}\n- b", 1),          # a heading or a rule needs no empty line before a list
    (f"***\n- a\n\n  {F}\n  x1\n  {F}\n- b", 1),
    (f"a\n===\n- a\n\n  {F}\n  x1\n  {F}\n- b", 1),
    (f"a\n- b\n  {F}\n  x1\n  {F}\n- c", 0),               # Python-Markdown: a list needs one after text
    (f"- a\n    - b\n\n        {F}\n        x1\n        {F}\n    - c\n- d", 2),
    (f"- a\n    - b\n\n    {F}\n    x1\n    {F}\n- c", 1),
    (f"- a\n    - b\n    {F}\n    x1\n    {F}\n- c", 2),    # right after the inner item it goes in there
    (f"- a\n  - b\n    {F}\n    x1\n    {F}\n  - c\n- d", 1),   # two spaces don't nest there
    (f"- - {F}\n    x1\n    {F}\n- b", 2),
    (f"- a\n\n  {F}\n  x0\n  {F}\n  {F}\n  x1\n  {F}\n- b", 1),   # two blocks, then an item
    (f"1. a\n\n    t\n    1) b\n       {F}\n       x1\n       {F}\n2. c", 1),
    (f"    code\n- b\n  {F}\n  x1\n  {F}\n- c", 1),
]


def found(text):
    lines = text.split("\n")
    return [(f.start, f.end, f.closed, f.info, "\n".join(M.fence_code(lines, f)).rstrip("\n")) for f in M.find_fences(text)]


class Find(unittest.TestCase):
    def test_cases(self):
        for what, text, expected in CASES:
            with self.subTest(what):
                self.assertEqual(found(text), expected)

    def test_tabs_are_four_columns(self):
        for what, text, _ in CASES:
            with self.subTest(what):
                tabs, spaces = M.find_fences(text), M.find_fences(text.expandtabs(4))
                self.assertEqual([f._replace(lead="") for f in tabs], [f._replace(lead="") for f in spaces])

    def test_lead_and_column(self):
        f, = M.find_fences(f"1.  - {F}js\n      x\n      {F}")
        self.assertEqual((f.lead, f.column), ("1.  - ", 6))


class Levels(unittest.TestCase):
    def test_block_is_where_the_level_says(self):
        for text, level in LEVELS:
            with self.subTest(text):
                self.assertEqual(M.find_fences(text)[-1].level, level)
                html = M.render_body(text)
                before = html[:html.index("x1")]
                self.assertEqual(len(re.findall("<[uo]l", before)) - len(re.findall("</[uo]l", before)), level)
                self.assertGreater(before.rfind("<pre>"), before.rfind("</pre>"))
                self.assertNotRegex(html, "wzxhzdk|&lt;div|" + F)

    def test_next_item_is_an_item(self):
        for text, _ in LEVELS:
            last = re.search(r"\n\s*(?:-|\d\.) (\w)$", text)
            if last:
                with self.subTest(text):
                    self.assertRegex(M.render_body(text), r"<li>\s*(<p>)?%s\b" % last.group(1))

    def test_text_after_the_list_is_outside(self):
        html = M.render_body(f"- a\n  {F}\n  x\n  {F}\nafter\n")
        self.assertIn("<p>after</p>", html[html.index("</ul>"):])


class Speed(unittest.TestCase):
    """Text made to be slow. Anything quadratic takes minutes here."""
    def test_linear(self):
        kinds = {
            "unclosed": lambda n: (f"a\n{F}js\n\n") * n,
            "shorter and shorter": lambda n: "\n\n".join("`" * k for k in range(n // 12, 3, -1)),
            "code left of the item": lambda n: f"- a\n  {F}\n  x\nfoo\n" * n,
            "openers and text": lambda n: f"- {F}\nfoo\n" * n,
            "empty lines": lambda n: f"- {F}\n\n\n\n\n" * n,
            "one long list": lambda n: f"- a\n  {F}\n  x\n" * n,
            "markers on a line": lambda n: "- " * 4 * n + F,
            "deep": lambda n: "\n".join("  " * (k % 300) + "- " + F for k in range(n // 4)),
            "a rule that isn't one": lambda n: "-" + " -" * n + f" a\n{F}\nx\n{F}",
        }
        for what, make in kinds.items():
            with self.subTest(what):
                text = make(20000)
                start = time.process_time()
                M.find_fences(text)
                self.assertLess(time.process_time() - start, 5)


if __name__ == "__main__":
    unittest.main()
