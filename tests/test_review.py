"""Found by the review of 1.41: these fail until the bugs are fixed."""
import json
import os
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_big_edit import Doc, M, setUpModule   # noqa: E402, F401


class Review(unittest.TestCase):
    def setUp(self):
        for p in (patch.object(M, "CHUNK_CHARS", 120), patch.dict(M._render_mem, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def wait(self, d, done, seconds=20):
        end = time.monotonic() + seconds
        while not done():
            self.assertLess(time.monotonic(), end)
            d.step() or time.sleep(.001)

    def test_a_file_that_goes_on_growing_is_shown(self):
        """Another program writes more often than a render takes: the preview has to follow all the same."""
        d = Doc("# Log\n\n" + "words\n\n" * 5000)
        d.large, d.reading_ready, shown = False, True, []
        d.win.adopt_comments = lambda d: None
        d.js = lambda code: shown.append(code) if "mdSet(a," in code else None
        d.live_preview()
        for n in range(6):   # each time: the file is loaded again, and then the render of the text before it is ready
            d.value += "line %d\n\n" % n
            d.reload_changes(d.value)
            d.live_preview()
            self.wait(d, lambda: d.todo)
            d.step()
        self.assertTrue(shown, "six renders were ready, and the page got none")

    def test_a_comment_while_a_large_file_is_still_loading(self):
        """The page has the edit already, so its lines are those of the edited text."""
        d = Doc("# Start\n\n" + "".join("## Part %d\n\nCheck this again.\n\nOwn words %d.\n\n" % (k, k) for k in range(60)))
        d.comment_key, d.win.stored_comments = "key", lambda key: []
        d.first_render(d.value)
        d.shell_ready = True
        while len(d.chunks) < 6:
            d.step()
        d.value = d.value.replace("# Start\n\n", "# Start\n\n" + "New.\n\n" * 6, 1)
        d.update_large()
        self.wait(d, lambda: "New.\n" in "\n".join(d.chunks))
        self.assertTrue(d.streaming)
        got, line = [], d.value.split("\n").index("## Part 3") + 2
        d.put_draft = d.next_draft = d.show_comments = lambda *a: None
        d.win.change_comments = lambda key, change, doc: got.append(change[1]) or True
        d.on_comment(json.dumps({"op": "add", "line": line, "end": line + 1, "quote": "Check this again.", "note": "n", "nth": 0}))
        d.comments = got
        d.settle()
        self.assertEqual(M.relocate_comments(got, d.value)[0].line, line)

    def test_a_tick_that_is_undone_before_it_was_rendered(self):
        """Also in 1.40: the page keeps the tick, and refuses clicks on that box from then on."""
        d = Doc("- [ ] one\n\n" + "words\n\n" * 60)
        d.open()
        d.settle()
        said, js = [], d.js
        d.js = lambda code: (said.append(code), js(code))
        key, text = M.text_key(d.value), d.value
        d.ensure_buffer = lambda: None
        d.undo_depth = lambda: 0
        d.replace_char = lambda text, at, char: setattr(d, "value", text[:at] + char + text[at + 1:])
        d.tick(key, 0, True, 1)
        self.assertIn("- [x] one", d.value)
        d.value = text   # Ctrl+Z in the editor
        d.update_large()
        d.settle()
        self.assertIn("mdTaskKey('%s',1)" % key, "".join(said))


if __name__ == "__main__":
    unittest.main()
