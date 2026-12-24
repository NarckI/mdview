"""Unit tests of the preview page (see also page_checks.py, which the GUI suites run)."""
import importlib.machinery
import importlib.util
import os
import time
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


class Unclosed(unittest.TestCase):
    def test_unclosed_tags_are_text(self):
        for name in ("title", "textarea", "script", "STYLE", "iframe", "plaintext", "select", "template"):
            self.assertIn("&lt;%s>" % name, M.render_body("Use the <%s> tag.\n\nMore.\n" % name))

    def test_closed_ones_and_code_stay(self):
        for html in ("<style>\na { color: red }\n</style>", '<select><option>a</option></select>',
                     '<iframe src="https://example.com/"></iframe>', "<!-- a <title> -->", "<script>'<style>'</script >"):
            self.assertIn(html, M.render_body("# T\n\n%s\n\nend\n" % html))
        self.assertIn("<code>&lt;title&gt;</code>", M.render_body("the `<title>`"))
        self.assertEqual(M.show_unclosed("<title>a</title><title>b"), "<title>a</title>&lt;title>b")

    def test_many_are_fast(self):
        began = time.monotonic()
        M.show_unclosed("<title><select>" * 50000 + "</select>")
        self.assertLess(time.monotonic() - began, 5)


if __name__ == "__main__":
    unittest.main()
