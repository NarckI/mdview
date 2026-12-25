"""Found when the parts of 1.40 were reviewed together."""
import importlib.machinery
import importlib.util
import os
import unittest

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_review", SRC)
_spec = importlib.util.spec_from_loader("mdview_review", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)


class Review(unittest.TestCase):
    def test_text_after_an_indented_tag_that_is_never_closed(self):
        """1.39.0 showed these as text (by luck, not always). Now all that follows is part of it, and the page is empty from there."""
        for start in (" <?php", "  <?php echo 1;", "Start:\n   <?php", " <![CDATA[ a", " <!DOCTYPE html"):
            with self.subTest(start):
                body = M.render_body("Words\n\n%s\n\n# Next\n\nmore **words**\n" % start)
                self.assertIn('<h1 id="next">Next</h1>', body)
                self.assertIn("<strong>words</strong>", body)

    def test_slide_of_a_heading_in_the_last_line(self):
        """A footnote that starts with a heading, in the last line of a file without a line break at its end."""
        text = "# A\n\nSee[^n]\n\n# B\n\n# C\n\n[^n]: ## Deep"
        self.assertEqual(M.SlideDeck(text + "\n").find("deep"), 0)
        self.assertEqual(M.SlideDeck(text).find("deep"), 0)


if __name__ == "__main__":
    unittest.main()
