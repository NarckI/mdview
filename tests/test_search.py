"""Searching the text of the files in a folder: the part without a window."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from test_mdview import M


class SearchText(unittest.TestCase):
    def lines(self, text, query, limit=None):
        return [(r.line, r.text, r.match) for r in M.search_text(text, query, limit)[1]]

    def test_lines_and_counts(self):
        text = "One fish\ntwo\n\n  red FISH, blue fish\nend fish"
        self.assertEqual(M.search_text(text, "fish")[0], 4)
        self.assertEqual(self.lines(text, "fish"), [(0, "One fish", "fish"), (3, "red FISH, blue fish", "FISH"), (4, "end fish", "fish")])
        self.assertEqual(M.search_text(text, "cat"), (0, [], False))
        self.assertEqual(M.search_text("", "cat"), (0, [], False))
        self.assertEqual(M.search_text(text, ""), (0, [], False))

    def test_limit_says_if_there_is_more(self):
        count, rows, more = M.search_text("a x\nb x\nc x x\n", "x", 2)
        self.assertEqual((count, [r.line for r in rows], more), (4, [0, 1], True))
        self.assertFalse(M.search_text("a x\nb x\n", "x", 2)[2])

    def test_places_with_letters_that_grow(self):
        self.assertEqual(self.lines("ß İ first\nDie Straße hier\nßß", "STRASSE"), [(1, "Die Straße hier", "Straße")])
        self.assertEqual(self.lines("İİ ok Word", "word"), [(0, "İİ ok Word", "Word")])
        self.assertEqual(self.lines("ab ß", "s"), [(0, "ab ß", "ß")])
        self.assertEqual(self.lines("ﬃ x", "fi"), [(0, "ﬃ x", "ﬃ")])
        self.assertEqual(self.lines("😀😀 Fuß 😀 end", "END"), [(0, "😀😀 Fuß 😀 end", "end")])

    def test_every_place_agrees_with_a_slow_search(self):
        text = "\n".join(["aSs ßs", "ss", "", "İi i̇", "Maß\tund MASSE", "x"] * 3)
        for query in ("ss", "s", "İ", "i", "masse", "ß"):
            want = [i for i, line in enumerate(text.split("\n")) if query.casefold() in line.casefold()]
            rows = M.search_text(text, query)[1]
            self.assertEqual([r.line for r in rows], want, query)
            for r in rows:
                self.assertIn(query.casefold(), r.match.casefold())
                self.assertIn(r.match, text.split("\n")[r.line])

    def test_long_lines_are_cut_around_the_match(self):
        row = M.search_text("word " * 100 + "needle " + "tail " * 100, "needle")[1][0]
        self.assertTrue(row.text.startswith("…word word word needle tail"), row.text)
        self.assertTrue(row.text.endswith("…") and len(row.text) < 210)
        self.assertEqual(self.lines("\t\ta\t b\u2028\u202ec\x01 needle\n", "needle")[0][1], "a b c needle")
        self.assertIn("n" * 300, M.search_text("n" * 300, "n" * 300)[1][0].text)

    def test_one_huge_line_is_quick(self):
        text = "ß" + "word " * 400_000
        began = time.monotonic()
        self.assertEqual(len(M.search_text(text, "word")[1]), 1)
        self.assertLess(time.monotonic() - began, 5)


class FindAgain(unittest.TestCase):
    def again(self, before, after, number=0, query="fish"):
        row = M.find_again(after, query, M.search_text(before, query)[1][number])
        return row and row.line

    def test_same_moved_changed_and_gone(self):
        before = "a\none fish\nb\ntwo fish"
        self.assertEqual(self.again(before, before, 1), 3)
        self.assertEqual(self.again(before, "new\n" + before, 0), 2)
        self.assertEqual(self.again(before, "x fish\ny fish\n" + before, 0), 3)   # not a neighbour that also has it
        self.assertEqual(self.again(before, "a\none big fish\nb\ntwo fish", 0), 1)
        self.assertEqual(self.again(before, "a\nb\ntwo fish", 0), 2)
        self.assertEqual(self.again(before, "fish", 1), 0)
        self.assertIsNone(self.again(before, "a\nb", 0))
        self.assertIsNone(self.again(before, "", 1))


class SearchFolder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)

    def write(self, name, data="needle\n"):
        path = Path(self.root, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return str(path)

    def search(self, query="needle", texts=None):
        job = M.FolderSearch(self.root, query, texts)
        return job, [(os.path.relpath(f.path, self.root).replace(os.sep, "/"), f.count) for f in job.results()]

    def test_files_and_order_of_the_sidebar(self):
        for name in ("b.md", "A.TXT", "z/deep/one.markdown", "z/a.md", "Y/b.txt", ".x.md", ".git/c.md", "node_modules/d.md",
                     "code.py", "z/.hidden/e.md"):
            self.write(name)
        os.symlink(os.path.join(self.root, "b.md"), os.path.join(self.root, "link.md"))
        os.symlink(self.root, os.path.join(self.root, "loop"))
        job, found = self.search()
        self.assertEqual(found, [("Y/b.txt", 1), ("z/deep/one.markdown", 1), ("z/a.md", 1), ("A.TXT", 1), ("b.md", 1)])
        self.assertEqual((job.files, job.matched, job.matches, job.stopped), (5, 5, 5, ""))

    def test_encodings(self):
        self.write("utf16.md", "\ufeffStraße needle".encode("utf-16-le"))
        self.write("latin.md", "caf\xe9 needle\r\nx\r\n".encode("latin-1"))
        self.write("bom.md", b"\xef\xbb\xbfneedle")
        self.assertEqual(self.search()[1], [("bom.md", 1), ("latin.md", 1), ("utf16.md", 1)])
        self.assertEqual(self.search("CAFÉ")[1], [("latin.md", 1)])

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads everything")
    def test_skipped_files(self):
        self.write("binary.md", b"needle\0\1\2")
        self.write("broken.md", b"\xff\xfeneedle and an odd end")
        self.write("large.md", "needle " * 30)
        os.chmod(self.write("secret.md"), 0)
        self.write("sub/a.md")
        os.chmod(self.write("shut/a.md"), 0o600)
        os.chmod(os.path.join(self.root, "shut"), 0)
        self.addCleanup(os.chmod, os.path.join(self.root, "shut"), 0o700)
        with patch.object(M, "SEARCH_BYTES", 100):
            job, found = self.search()
        self.assertEqual((found, job.skipped), ([("sub/a.md", 1)], 4))
        self.assertEqual(job.status(True), "1 match in 1 file (4 files skipped)")

    def test_limits_are_said(self):
        for i in range(6):
            self.write("%d.md" % i, "needle\n" * 5)
        with patch.object(M, "SEARCH_FILE_LINES", 2):
            job, found = self.search()
            item = next(M.FolderSearch(self.root, "needle").results())
        self.assertEqual((len(found), job.matches, job.lines, job.stopped), (6, 30, 12, ""))
        self.assertEqual([r[0] for r in job.rows(item)], ["0.md (5)", "    1: needle", "    2: needle", "    Only the first 2 lines are listed"])
        with patch.object(M, "SEARCH_LINES", 12):
            job, found = self.search()
        self.assertEqual((job.lines, found[-1], job.stopped), (12, ("2.md", 5), "Stopped at 12 lines"))
        with patch.object(M, "SEARCH_FILES", 4):
            job, found = self.search()
        self.assertEqual((len(found), job.stopped), (4, "Stopped after 4 files"))

    def test_unsaved_text_and_a_file_that_goes_away(self):
        path = self.write("open.md", "old\n")
        self.write("other.md")
        texts = {os.path.normcase(path): "a new needle\nneedle"}
        self.assertEqual(self.search(texts=texts)[1], [("open.md", 2), ("other.md", 1)])
        self.assertEqual(self.search("old", texts)[1], [])
        job = M.FolderSearch(self.root, "needle")
        results = job.results()
        paths = job.paths()
        with patch.object(job, "paths", lambda: paths):
            for name in ("open.md", "other.md"):
                os.unlink(os.path.join(self.root, name))
            self.assertEqual(list(results), [])

    def test_missing_folder(self):
        job = M.FolderSearch(os.path.join(self.root, "gone"), "needle")
        self.assertEqual(list(job.results()), [])
        self.assertEqual((job.stopped, job.status(True)), ("This folder can't be read", "No matches"))

    def test_cancel(self):
        for i in range(20):
            self.write("%02d.md" % i)
        job = M.FolderSearch(self.root, "needle")
        results = job.results()
        next(results)
        job.cancelled = True
        self.assertEqual(list(results), [])
        self.assertLess(job.files, 3)

    def test_thread(self):
        self.write("sub/a.md")
        job = M.FolderSearch(self.root, "needle")
        job.start()
        end = time.monotonic() + 10
        while not job.done and time.monotonic() < end:
            time.sleep(0.01)
        self.assertTrue(job.done)
        self.assertEqual([r[:2] for r in job.rows(job.found[0])],
                         [("a.md (1) · sub", os.path.join("sub", "a.md")), ("    1: needle", "needle")])
        with patch.object(M, "decode_doc", side_effect=ValueError("odd")), patch.object(M, "log_error") as log:
            job = M.FolderSearch(self.root, "needle")
            job.start()
            while not job.done and time.monotonic() < end:
                time.sleep(0.01)
        self.assertEqual(job.stopped, "The search failed")
        self.assertTrue(log.called)


class SearchKey(unittest.TestCase):
    def test_default_keys_are_free(self):
        for mac in (False, True):
            keys = [k for aid in M.ACTIONS for k in M.default_keys(aid, mac)]
            self.assertEqual(len(keys), len(set(keys)))
            for key in M.default_keys("search_folder", mac):
                self.assertIsNone(M.check_new_key(key, mac))
        taken = M.clean_settings({"shortcuts": {"replace": ["Ctrl+Shift+G"]}})
        self.assertEqual(M.action_keys(taken, "search_folder"), [])


if __name__ == "__main__":
    unittest.main()
