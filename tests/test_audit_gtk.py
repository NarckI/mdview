"""Regression tests from the audit of the Linux window: undo history and files with NUL characters."""
import importlib.machinery
import importlib.util
import os
import tempfile
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_audit_gtk", SRC)
spec = importlib.util.spec_from_loader("mdview_audit_gtk", loader)
M = importlib.util.module_from_spec(spec)
loader.exec_module(M)


class LongUndo(unittest.TestCase):
    def fill(self, h, n):
        for i in range(n):
            h.record("ins", i, "ab", 10 * i)

    def test_undoing_what_is_left_is_not_the_saved_text(self):
        for add in (self.fill, lambda h, n: [h.push([("ins", 0, "x")]) for _ in range(n)]):
            h = M.UndoStack()
            add(h, h.MAX_GROUPS + 1)
            while h.pop_undo():
                pass
            self.assertFalse(h.is_clean(), "the first step can't be undone any more, so the text still has it")

    def test_saved_state_is_found_again(self):
        h = M.UndoStack()
        self.fill(h, h.MAX_GROUPS + 1)
        h.mark_clean()
        h.record("ins", 0, "zz", 1e9)
        self.assertFalse(h.is_clean())
        h.pop_undo()
        self.assertTrue(h.is_clean())
        h = M.UndoStack()
        self.fill(h, h.MAX_GROUPS)
        while h.pop_undo():
            pass
        self.assertTrue(h.is_clean())


class NulCharacters(unittest.TestCase):
    def test_round_trip(self):
        for data in (b"a\0b\n", "\u2400 and \0\r\n".encode(), "x\0y\n".encode("utf-16-le"),
                     M.codecs.BOM_UTF16_LE + "x\0y\n".encode("utf-16-le"), b"\xe9 \0 caf\xe9\r\n"):
            text, fmt = M.decode_doc(data)
            self.assertNotIn("\0", text)
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "n.md")
                M.write_doc(path, text, fmt)
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), data)

    def test_other_files_are_as_before(self):
        self.assertEqual(M.decode_doc("\u2400\n".encode()), ("\u2400\n", M.DEFAULT_FMT))


if __name__ == "__main__":
    unittest.main()
