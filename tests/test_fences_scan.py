"""Code blocks in lists: the block tree, the pieces of large files, notes and definitions follow find_fences."""
import html.parser
import importlib.machinery
import importlib.util
import os
import random
import re
import tempfile
import time
import unittest
import unittest.mock

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_fences_scan", SRC)
_spec = importlib.util.spec_from_loader("mdview_fences_scan", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)
F = "```"


def setUpModule():
    cache = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(cache.cleanup)
    M.cache_home = lambda: cache.name
    M.RENDER_CACHE_DIR = os.path.join(cache.name, "chunks")


class Shape(html.parser.HTMLParser):
    """The blocks of rendered HTML as [kind, text, kids], as a browser nests them: a block ends the paragraph it is in."""
    BLOCKS = "p h1 h2 h3 h4 h5 h6 hr pre div blockquote ul ol table".split()
    INSIDE = ("", "ul", "ol", "li", "quote")

    def __init__(self, body):
        super().__init__()
        self.root = ["", "", []]
        self.open = [("", self.root)]
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        if ("class", "footnote") in attrs:   # the end of the document
            self.open = [("", ["", "", []])]
        if tag not in self.BLOCKS + ["li"]:
            return
        if self.open[-1][0] == "p":
            self.open.pop()
        if self.open[-1][1][0] not in self.INSIDE:   # a <pre> in its <div>
            self.open.append((tag, self.open[-1][1]))
            return
        kind = {"blockquote": "quote", "div": "code", "pre": "code"}.get(tag, "h" if re.fullmatch("h[1-6]", tag) else tag)
        node = [kind, "", []]
        self.open[-1][1][2].append(node)
        if tag != "hr":
            self.open.append((tag, node))

    def handle_endtag(self, tag):
        if tag in self.BLOCKS + ["li"] and tag in [t for t, _ in self.open]:
            while self.open.pop()[0] != tag:
                pass

    def handle_data(self, data):
        tag, node = self.open[-1]
        if not data.strip():
            return
        if node[0] in ("li", "quote", "") and not (node[2] and node[2][-1][0] == "p" and node[2][-1][1]
                                                   and node[2][-1][-1] == "bare"):
            node[2].append(["p", "", [], "bare"])   # text of a tight list item
        if node[0] in ("li", "quote", ""):
            node = node[2][-1]
        node[1] += data


def rendered(nodes):
    """[(kind, line, kids)] of Shape nodes. Every line of the documents below says its number: w12."""
    out = []
    for kind, text, kids, *_ in nodes:
        if kind == "p" and re.fullmatch(r"\s*(-|\d+\.)?\s*", text):   # empty, or a list marker shown as text
            continue
        kids = rendered(kids)
        n = re.search(r"w(\d+)", text)
        line = int(n.group(1)) - (kind == "code") * (1 + text[:n.start()].count("\n")) if n else kids[0][1] if kids else None
        out.append((kind, line, kids))
    return out


def scanned(nodes):
    return [(kind, line, scanned(kids or [])) for line, kind, kids, _ in nodes]


def fits(html_nodes, tree):
    """The same kinds, nested the same, at the same lines (indented code has no fence before it)."""
    return len(html_nodes) == len(tree) and all(
        a[0] == b[0] and (a[1] in (None, b[1]) or a[0] == "code" and a[1] == b[1] - 1) and fits(a[2], b[2])
        for a, b in zip(html_nodes, tree))


def document(rnd, blocks):
    """A document of fences in lists and of what may surround them, with LF line ends."""
    lines = []

    def add(line):
        lines.append(line.replace("%", "w%d" % len(lines)))

    def fence(pad, closed=False):
        mark = rnd.choice([F, F, F, "~~~", "````"])
        info = rnd.choice(["", "", "js", "bash", 'js title="a.js"', "rust,ignore", "{.python}", "mermaid"])
        add(pad + mark + info)
        pad = " " * len(pad)
        add(pad + rnd.choice(["% code", "# % comment", "- % item"]))
        for _ in range(rnd.randint(0, 4)):
            add(pad + rnd.choice(["% code", "# % comment", "- % item", "", "| % | a |", "> % quote", "    % deep",
                                  "[^1]: % note", "[x]: http://%", "1. % one", "<div> %", "---", "<!-- %",
                                  "~~~" if mark != "~~~" else F]))
            if lines[-1] == pad:
                lines[-1] = ""
        if lines[-1] == "":
            add(pad + "% end")
        closed = closed or rnd.random() < .9
        if closed:
            add(pad + mark)
        return closed

    def gap(p=.5):
        if rnd.random() < p and lines and lines[-1]:
            lines.append("")

    def items(pad, level):
        number = rnd.random() < .4
        loose = rnd.random()
        for k in range(rnd.randint(1, 4)):
            marker = "%d. " % (k + 1) if number else "- "
            start, on = len(lines), True
            if rnd.random() < .1:
                on = fence(pad + marker)
            else:
                add(pad + marker + rnd.choice(["%", "% text", "**%** x", "[ ] %"]))
                if rnd.random() < .15:
                    add(pad + rnd.choice([" " * len(marker), ""]) + "% lazy")
            inner = pad + " " * len(marker)
            for _ in range(rnd.choice([0, 0, 1, 1, 2])):
                if not on:   # a new fence would close the last one
                    break
                gap(loose)
                on = fence(rnd.choice([inner, inner, pad + "    "]))
                if on and rnd.random() < .3:
                    gap(.7)
                    add(pad + "    % more")
            if on and level < 2 and rnd.random() < .3:
                gap(loose)
                items(pad + "    ", level + 1)
            # Python-Markdown nests "- a", "", "    - b", "- c" its own way
            gap(1 if "" in lines[start:] else loose)

    for _ in range(blocks):
        kind = rnd.choice(["p", "p", "h", "list", "list", "list", "fence", "table", "quote", "hr"])
        if kind == "p":
            add("% para")
            if rnd.random() < .3:
                add("% on")
        elif kind == "h":
            add("## % head")
        elif kind == "list":
            items("", 0)
        elif kind == "fence":
            fence(" " * rnd.choice([0, 0, 0, 1, 2, 3]), True)
        elif kind == "table":
            add("| % | b |")
            add("|---|---|")
            add("| % | 2 |")
        elif kind == "quote":
            add("> % quoted")
        else:
            add("---")
        lines.extend([""] * rnd.choice([1, 1, 1, 1, 2]) if kind != "list" or lines[-1] else [""])
    return "\n".join(lines)


def tree_differs(text):
    a, b = rendered(Shape(M.render_body(text)).root[2]), scanned(M.scan_tree(text)[0])
    return None if fits(a, b) else (a, b)


def whole_html(text):
    return M.render_body(text, tasks=text.count("\n") + 1)


def pieces_html(chunks, refs):
    """The pieces as one body, with the lines of the task boxes counted from the start of the text."""
    item = M.chunk_renderer(chunks, refs, True)
    out, line = [], 0
    for k, chunk in enumerate(chunks):
        out.append(re.sub(r'(?<= data-mdtask=")\d+', lambda m: str(int(m.group()) + line), item(k, line)[0]))
        line += chunk.count("\n") + 1
    return "\n".join(out)


def squeeze(body):
    return re.sub(r"\s*\n\s*", "\n", body).strip()


def edited(rnd, text):
    lines = text.split("\n")
    for _ in range(rnd.choice([1, 1, 1, 2, 3])):
        k = rnd.randint(0, len(lines))
        what = rnd.random()
        if what < .5:
            mark = rnd.choice([F, F, F + "js", "~~~", "````", "- " + F, "- z", "z"])
            lines[k:k] = [rnd.choice(["", "  ", "   ", "    "]) + mark if rnd.random() < .9 else ""]
        elif what < .8:
            del lines[k:k + rnd.choice([1, 1, 2, 9])]
        elif k < len(lines):
            lines[k] = rnd.choice(["  " + lines[k], lines[k].lstrip(), "- " + lines[k]])
    return "\n".join(lines)


def spilled(text):
    """An edit broke a fence, and the raw HTML or the definition that was in it is now one, or changed the definitions:
    other rules than those tested here."""
    lines = text.split("\n")
    for f in M.doc_fences(text):
        lines[f.start:f.end + 1] = [""] * (f.end + 1 - f.start)
    return text[:1] == " " or re.search(r"^ *(?:- +)?(<div|<!--|\[\^1\]:|\[x\]:)|[^\n]\[(y|\^2)\]: |\]: .*\n.*\S|\S\n\[.*\]:|"
                                        r"\[y\]: .*\n\n+( |- )|\^2\]: .*\n\n+( {1,3}\S|- )",
                                        "\n".join(lines), re.M)


def with_notes(rnd, text):
    """The document with a use of notes and links in some place, and definitions at the end."""
    lines = (text + "\n").split("\n")
    code = {n for f in M.doc_fences(text) for n in range(f.start, f.end + 1)}
    k = rnd.choice([n + 1 for n, ln in enumerate(lines) if not ln and n not in code])
    lines[k:k] = ["Uses [^1], [^2] and [x], [y].", ""]
    code = ["", "    " + F, "    [^1]: x", "", "    [x]: y", "    " + F] if rnd.random() < .3 else []
    return "\n".join(lines + ["", "Defines:", "", "[^2]: note", *code, "", "[y]: http://y", "", "End."])


def pieces_differ(rnd, text, size):
    """What is wrong with the pieces of a text and of a changed version of it, or None."""
    if spilled(text):
        return None
    old = M.split_chunks(text, size)
    if "\n".join(old) != text or squeeze(pieces_html(old, M.doc_refs(text))) != squeeze(whole_html(text)):
        return "split", text, old
    trees, line = [], 0
    for k, chunk in enumerate(old):
        trees += [(kind, at + line, key) for at, kind, _, key in M.scan_tree(chunk, not k)[0]]
        line += chunk.count("\n") + 1
    if trees != [(kind, at, key) for at, kind, _, key in M.scan_tree(text)[0]]:
        return "tree", text, old
    new = edited(rnd, text)
    if spilled(new):
        return None
    p, q, mid = M.chunk_diff(old, new, size)
    final = old[:p] + mid + old[len(old) - q:]
    if "\n".join(final) != new or squeeze(pieces_html(final, M.doc_refs(new))) != squeeze(whole_html(new)):
        return "edit", text, new, (p, q, len(old)), final
    return None


class Tree(unittest.TestCase):
    def shape(self, text):
        return scanned(M.scan_tree(text)[0])

    def test_code_is_a_kid_of_its_list_item(self):
        text = f"1. a\n   {F}bash\n   # x\n   {F}\n2. b\n\n   {F}js title=\"a.js\"\n   - y\n   {F}\n\n    c\n\n# d"
        self.assertEqual(self.shape(text),
                         [("ol", 0, [("li", 0, [("p", 0, []), ("code", 1, [])]),
                                     ("li", 4, [("p", 4, []), ("code", 6, []), ("p", 10, [])])]), ("h", 12, [])])
        self.assertEqual(self.shape(f"- {F}\n  # x\n  {F}\n- b"),
                         [("ul", 0, [("li", 0, [("code", 0, [])]), ("li", 3, [("p", 3, [])])])])
        self.assertEqual(self.shape(f"- a\n    - b\n\n      {F}\n      1. x\n      {F}\n    - c"),
                         [("ul", 0, [("li", 0, [("p", 0, []), ("ul", 1, [("li", 1, [("p", 1, []), ("code", 3, [])]),
                                                                        ("li", 6, [("p", 6, [])])])])])])

    def test_code_outside_lists(self):
        self.assertEqual(self.shape(f"a\n  {F}js title=x\n  # b\n\n  | c | d |\n  {F}\nd"),
                         [("p", 0, []), ("code", 1, []), ("p", 6, [])])
        self.assertEqual(self.shape(f"- a\n\n{F}\n# b\n{F}\n\n- c"),
                         [("ul", 0, [("li", 0, [("p", 0, [])])]), ("code", 2, []), ("ul", 6, [("li", 6, [("p", 6, [])])])])
        for lang in ("math", "mermaid"):
            self.assertEqual(self.shape(f"- a\n\n  {F}{lang}\n  x\n  {F}\n"),
                             [("ul", 0, [("li", 0, [("p", 0, []), ("code", 2, [])])])])
        self.assertEqual(self.shape(f"<div>\n\n{F}\n</div>\n{F}\n\n</div>\n\na"), [("html", 0, []), ("p", 8, [])])

    def test_lines_after_front_matter(self):
        doc = f"---\na: b\nc:\n  {F}\n---\n\n- d\n\n  {F}\n  # x\n  {F}\n"
        self.assertEqual(self.shape(doc), [("table", 0, []), ("ul", 6, [("li", 6, [("p", 6, []), ("code", 8, [])])])])

    def test_outline_has_no_comments_of_code(self):
        rows = M.document_headings(f"# A\n\n- b\n\n    {F}bash\n    # no\n    {F}\n\n## C\n")
        self.assertEqual([(title, line) for _, title, _, line in rows], [("A", 0), ("C", 8)])

    def test_random_documents(self):
        for seed in range(120):
            rnd = random.Random(seed)
            text = document(rnd, rnd.randint(1, 4))
            self.assertIsNone(tree_differs(text), f"seed {seed}:\n{text}")


class Pieces(unittest.TestCase):
    def diff(self, old, new, size=1):
        """The pieces of a changed text; they are to look like the whole."""
        chunks = M.split_chunks(old, size)
        p, q, mid = M.chunk_diff(chunks, new, size)
        final = chunks[:p] + mid + chunks[len(chunks) - q:]
        self.assertEqual("\n".join(final), new)
        self.assertEqual(squeeze(pieces_html(final, M.doc_refs(new))), squeeze(whole_html(new)))
        return p, q, len(chunks)

    def test_no_cut_in_code(self):
        text = f"a\n\n  {F}js x=1\n  b\n\nc\n  {F}\n\nd\n\n1. e\n\n   {F}\n   f\n\n   <div>\n\n   {F}\n\ng\n\nh"
        self.assertEqual(M.split_chunks(text, 1), [f"a\n\n  {F}js x=1\n  b\n\nc\n  {F}\n",
                                                   f"d\n\n1. e\n\n   {F}\n   f\n\n   <div>\n\n   {F}\n", "g\n", "h"])

    def test_text_put_in_front_of_a_list(self):
        rest = "\n\n".join("para %d" % k for k in range(20))
        for start, new in (("2. b", "1. a\n\n"), ("2. b", "\n1. a\n\n"), ("- b", "- a\n\n"), ("    code", "- a\n\n"), ("> b", "> a\n\n")):
            p, q, n = self.diff(f"{start}\n\n{rest}", f"{new}{start}\n\n{rest}")
            self.assertEqual((p, q), (0, n - 1), start)     # the old first piece is made again, the others stay
        self.diff("2. b\n\n" + rest, "text\n\n2. b\n\n" + rest)

    def test_a_piece_that_starts_with_a_line_of_spaces(self):
        for spaces in ("    ", "\t", " "):
            text = f"para 1\n\n{spaces}\npara 2\n\npara 3"
            self.assertGreater(len(M.split_chunks(text, 1)), 1)
            self.diff("para 1", text)
            self.assertEqual(squeeze(whole_html(f"{spaces}\npara 2")), squeeze(whole_html("\npara 2")))

    def test_typing_a_fence(self):
        rest = "\n\n".join("para %d" % k for k in range(20))
        old = f"a\n\nb\n\n{rest}\n\n{F}\nc\n{F}\n\nd\n\ne"
        p, q, n = self.diff(old, old.replace("b", F, 1))     # opens: it now ends where the other one began
        self.assertEqual((p, q), (1, 2))
        old = f"a\n\n{F}js\nb\n\n{rest}\n\nc\n\nd"         # never closed: text
        p, q, n = self.diff(old, old.replace("\nc\n", f"\nc\n{F}\n"))
        self.assertEqual((p, q), (1, 1))
        self.diff(old.replace("\nc\n", f"\nc\n{F}\n"), old)
        p, q, n = self.diff(old, old.replace("para 9", "para nine"))   # the open one isn't looked at again
        self.assertEqual(n - p - q, 1)

    def test_typing_a_fence_in_a_list(self):
        old = f"a\n\n- b\n\n  c\n\nd\n\n{F}\ne\n{F}\n\nf\n\ng"
        p, q, n = self.diff(old, old.replace("  c", f"  {F}\n  c"))    # ends with its item
        self.assertGreaterEqual(q, 4)
        self.diff(old, old.replace("  c", f"  {F}\n  c\n  {F}"))
        self.diff(old, old.replace(f"{F}\ne\n{F}", f"  {F}\n  e\n  {F}"))
        text = f"z\n\n- a\n  {F}\n  x\n\nleft\n%s\nb\n\n{F}\ny\n{F}\n\nend"      # GitHub's rule bent, see _outdented_end
        for size in (1, 25):
            self.diff(text % "", text % f"  {F}\n", size)
            self.diff(text % f"  {F}\n", text % "", size)
        self.diff(f"z\n\n- a\n\nleft\n  {F}\n\nend", f"z\n\n- a\n  {F}\n  x\n\nleft\n  {F}\n\nend")
        p, q, n = self.diff("- a\n\nb\n\nc", "- a\n\n  b\n\nc")        # goes on with the list of the piece before
        self.assertEqual((p, q), (0, 1))
        p, q, n = self.diff("a\n\n" * 9 + "- b\n\nc\n\nd", "a\n\n" * 9 + f"- b\n\n  {F}\n  c\n\nd")
        self.assertGreaterEqual(p, 8)
        p, q, n = self.diff("a\n\nb\n\nc", "a\n\nb\nc")
        self.assertEqual((p, q), (1, 0))

    def test_random_documents(self):
        for seed in range(120):
            rnd = random.Random(seed)
            text = with_notes(rnd, document(rnd, rnd.randint(2, 4)))
            self.assertIsNone(pieces_differ(rnd, text, rnd.choice([1, 1, 40, 150])), f"seed {seed}")

    def test_speed(self):
        for text in (f"a\n{F}js\n\n" * 10000, f"- a\n  {F}\n  x\n\n" * 6000, f"    {F}\n\na\n\n" * 8000,
                     "\n\n".join("`" * k for k in range(450, 3, -1)), f"[^1]: a\n{F}\n[^1]\n{F}\n\n" * 5000,
                     f"<div>\n\n- a\n  {F}\n  <div>\n  {F}\n\n" * 3000):
            start = time.process_time()
            old = M.split_chunks(text, 20000)
            M.chunk_diff(old, text[:len(text) // 2] + "\n" + F + "\n" + text[len(text) // 2:], 20000)
            M.scan_tree(text)
            M.note_plan(old)
            M.definition_lines(text)
            M.doc_refs(text)
            self.assertLess(time.process_time() - start, 3, text[:20])


class Definitions(unittest.TestCase):
    CODE = f"- a\n\n  {F}js x=1\n  [^1]: no\n  [x]: http://no\n  [^1]\n  {F}\n\nb [^1] [x]\n\n[^1]: yes\n\n[x]: http://yes\n"

    def test_not_in_code(self):
        self.assertEqual(M.definition_lines(self.CODE), {10: "1", 12: ""})
        source, defs, marks = M.scan_notes(self.CODE, True)
        self.assertEqual((defs, marks), ([("1", "[^1]: yes")], ["1"]))
        self.assertIn("  [^1]: no", source)
        self.assertEqual(M.doc_refs(self.CODE), "[x]: http://yes")

    def test_large_text_in_pieces(self):
        """Only what an edit touched is looked at again, with the same result."""
        with unittest.mock.patch.object(M, "CHUNK_CHARS", 60):
            for seed in range(60):
                rnd = random.Random(seed)
                text = with_notes(rnd, document(rnd, 3))
                refs, chunks = M.doc_refs(text), M.split_chunks(text)
                for _ in range(3):
                    self.assertEqual(M.definition_lines(text), M._definition_lines(text, True), f"seed {seed}")
                    new = edited(rnd, text)
                    plan = M.large_update_plan(chunks, refs, new)
                    if plan:
                        text, (_, chunks, _, _, refs) = new, plan
                        self.assertEqual(refs, M.doc_refs(new), f"seed {seed}")

    def test_an_edit_does_not_scan_the_whole_text(self):
        text = f"text\n\n- a\n\n  {F}js\n  x\n  {F}\n\n[^1]: b\n\n[c]: d\n\n" * 12000
        chunks, refs = M.split_chunks(text), M.doc_refs(text)
        M.definition_lines(text)
        k = text.index("text", len(text) // 2)
        with unittest.mock.patch.object(M, "find_fences", wraps=M.find_fences) as find:
            for typed in ("z", "`", "``", F, F + "\nx", F + "\nx\n" + F, "[e]: f\n", "- z\n\n  " + F):
                new = text[:k] + typed + "\n\n" + text[k:]
                _, chunks, _, _, refs = M.large_update_plan(chunks, refs, new)
                M.definition_lines(new)
            self.assertLess(max(len(call.args[0]) for call in find.call_args_list), 4 * M.CHUNK_CHARS)

    def test_a_fence_ends_a_note(self):
        text = f"a [^1]\n\n[^1]: b\n{F}\n[^2]: c\n{F}\n"
        self.assertEqual(M.scan_notes(text, True)[1:], ([("1", "[^1]: b")], ["1"]))
        self.assertEqual(M.definition_lines(text), {2: "1"})

    def test_code_in_a_note(self):
        text = f"a [^1]\n\n[^1]: b\n\n    {F}\n    [^2]: c\n    {F}\n\nd\n"
        self.assertEqual(M.scan_notes(text, True)[1:], ([("1", f"[^1]: b\n\n    {F}\n    [^2]: c\n    {F}")], ["1"]))
        self.assertEqual(M.definition_lines(text), dict.fromkeys([2, 4, 5, 6], "1"))
        self.assertEqual(scanned(M.scan_tree(text)[0]), [("p", 0, []), ("p", 8, [])])

    def test_front_matter_is_not_a_fence(self):
        text = f"---\na: |\n  {F}\n---\n\n[x]: http://y\n\n{F}\n[z]: http://y\n{F}\n"
        self.assertEqual(M.definition_lines(text), {5: ""})


if __name__ == "__main__":
    unittest.main()
