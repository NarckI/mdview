"""Unit tests for the marks on tabs."""
import importlib.machinery
import importlib.util
import os
import types
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_tabs", SRC)
spec = importlib.util.spec_from_loader("mdview_tabs", loader)
M = importlib.util.module_from_spec(spec)
loader.exec_module(M)


def opened(text="A", failed=False):
    d = M.ReadingDoc()
    d.path, d.dirty, d.load_failed = None, False, failed
    d.win = types.SimpleNamespace(settings={"mark_changes": False}, stored_comments=lambda key: [], comment_drafts={},
                                  comment_memory={}, doc=None)
    d.open_changes(text)
    return d


class News(unittest.TestCase):
    """Versions a tab gets from its file: news is what the user hasn't seen."""

    def versions(self, d, *texts):
        """None: the file couldn't be read, True: the user looks at the tab."""
        for text in texts:
            if text is True:
                d.look()
            else:
                d.load_failed = text is None
                d.new_version(text or "", False)
        return d.news

    def test_what_is_news(self):
        for texts, news in ((["A"], False), (["B"], True), (["B", "B"], True), (["B", True], False), (["B", "A"], False),
                            (["", "A"], False), (["", "B"], True), ([""], True), ([None, "A"], False), ([None, "B"], True),
                            ([None], False), (["B", None], True), (["B", None, "", "B"], True), (["B", True, "A"], True),
                            (["", True, "A"], False), (["", True, "B"], True), ([None, True, "A"], False),
                            (["B", None, True, "B"], True), (["", True, "B", True, ""], True), ([" \n", "\n"], True)):
            with self.subTest(texts=texts):
                self.assertIs(self.versions(opened(), *texts), news)

    def test_a_file_that_could_not_be_opened_is_news_once_it_can(self):
        self.assertTrue(self.versions(opened("# Cannot open file", failed=True), None, "A"))

    def test_another_document_starts_clean(self):
        d = opened()
        self.versions(d, "B")
        d.open_changes("C")
        self.assertFalse(d.news)
        self.assertTrue(self.versions(d, "A"))

    def test_mark_and_note(self):
        for newer, dirty, news, mark, note in ((0, 0, 0, "", ""), (0, 0, 1, "○ ", "looked"), (0, 1, 1, "● ", ""),
                                               (1, 1, 1, "⚠ ", "unsaved"), (0, 1, 0, "● ", "")):
            with self.subTest(newer=newer, dirty=dirty, news=news):
                d = opened()
                d.disk_newer, d.dirty, d.news = bool(newer), bool(dirty), bool(news)
                self.assertEqual(d.tab_mark(), mark)
                self.assertIn(note, d.disk_note())
                self.assertEqual(bool(d.disk_note()), bool(note))


if __name__ == "__main__":
    unittest.main()
