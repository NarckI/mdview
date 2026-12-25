"""Small fixes of 1.41: pipes in wiki links, footnotes in footnotes, scroll sync of odd documents, the pipe on Windows."""
import importlib.machinery
import importlib.util
import os
import unittest

SRC = os.environ.get("MDVIEW_SRC") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_small", SRC)
M = importlib.util.module_from_spec(importlib.util.spec_from_loader("mdview_small", loader))
loader.exec_module(M)


class WikiPipes(unittest.TestCase):
    def test_a_pipe_in_code_or_math_is_part_of_the_heading(self):
        for link, href, shown in (("[[#`a|b`]]", "ab", "<code>a|b</code>"), ("[[#`a|b`|text]]", "ab", "text"),
                                  ("[[#run `a|b` now]]", "run-ab-now", "run <code>a|b</code> now"),
                                  ("[[#a $x|y$ b|text]]", "a-xy-b", "text")):
            for doc in (link, "| t |\n|---|\n| %s |" % link):
                self.assertIn('<a href="#%s">%s</a>' % (href, shown), M.render_body(doc), doc)
        self.assertIn('<h1 id="ab">', M.render_body("# `a|b`"))


if __name__ == "__main__":
    unittest.main()
