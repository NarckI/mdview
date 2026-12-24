"""Unit tests of the preview page (see also page_checks.py, which the GUI suites run)."""
import importlib.machinery
import importlib.util
import os
import unittest
import urllib.parse

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_page_audit", SRC)
M = importlib.util.module_from_spec(importlib.util.spec_from_loader("mdview_page_audit", loader))
loader.exec_module(M)


class PageSize(unittest.TestCase):
    def test_data_url_size(self):
        for html in ("", "<p class=\"a\">a b-c_d.e~f</p>\n", "段落 é 😀", M.render("# Hi\n\n段落")):
            self.assertEqual(M.data_url_size(html), len(urllib.parse.quote(html, safe="")))


if __name__ == "__main__":
    unittest.main()
