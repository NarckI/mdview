"""Checks shared by the GTK and Qt window suites: the mark on a background tab whose file changed on disk."""
import os
from pathlib import Path
from unittest.mock import patch

NOTE = "Changed on disk since you last looked at it"


def news_checks(w, folder, check, insert, tab, popup):
    """tab(d): what the tab says (label, tooltip, name for screen readers); popup(): the text of the Ctrl+Tab list."""
    folder = Path(folder, "tab-news")
    folder.mkdir()
    stamps = {}

    def write(name, text):
        path = folder / name
        path.write_text(text)
        stamps[name] = stamps.get(name, path.stat().st_mtime) + 5
        os.utime(path, (stamps[name], stamps[name]))
        return str(path)

    def rewrite(text, name="plan.md"):
        write(name, text)
        w.poll()

    def marked(d):
        """True or False; None if the parts of the tab don't agree."""
        label, tip, name = tab(d)
        says = {label.startswith("○ "), NOTE in tip, NOTE in name}
        return says.pop() if len(says) == 1 else None

    before = w.doc
    d = w.open_path(write("plan.md", "# Plan\n\none\n"))
    other = w.open_path(write("other.md", "# Other\n"))
    check(marked(d) is False and marked(other) is False, "news: freshly opened tabs have no mark")
    rewrite("# Plan\n\none\n")
    check(marked(d) is False, "news: a file saved again without a change isn't news")
    rewrite("# Plan\n\ntwo\n")
    check(marked(d) is True and d.text() == "# Plan\n\ntwo\n" and marked(other) is False and w.doc is other,
          "news: a background tab whose file changed gets the mark")
    w.poll()
    rewrite("# Plan\n\ntwo\n")
    check(marked(d) is True, "news: the mark stays until the tab is looked at")
    w.mru_step(1)
    row = next((line for line in popup().split("\n") if "plan.md" in line), "")
    check("○" in row and "○" not in popup().replace(row, "") and marked(d) is True, "news: the Ctrl+Tab list has the mark, too")
    w.mru_commit()
    check(w.doc is d and marked(d) is False, "news: Ctrl+Tab to the tab clears it")

    rewrite("# Plan\n\nthree\n")
    check(d.text() == "# Plan\n\nthree\n" and marked(d) is False, "news: the selected tab gets no mark")
    w.select(other)
    check(marked(d) is False, "news: what was on screen is no news after leaving the tab")

    routes = {"a click": lambda: w.select(d), "opening the file": lambda: w.open_path(d.path),
              "another launch": lambda: w.open_launch([d.path], "")}
    for n, (how, go) in enumerate(routes.items()):
        rewrite("# Plan\n\nroute %d\n" % n)
        was = marked(d)
        with patch.object(w, "come_forward"):   # keep the test window where it is
            go()
        check(was is True and w.doc is d and marked(d) is False, "news: %s clears the mark" % how)
        w.select(other)

    text = d.text()
    rewrite("")
    rewrite(text)
    check(d.text() == text and marked(d) is False, "news: the same text after a moment without text isn't news")
    rewrite("")
    rewrite("# Plan\n\nnew after nothing\n")
    check(marked(d) is True, "news: another text after a moment without text is news")
    w.select(d)
    rewrite("")
    w.select(other)
    rewrite("# Plan\n\nnew after nothing\n")
    check(marked(d) is False, "news: also when the empty file was on screen")
    text = d.text()
    os.unlink(d.path)
    os.mkdir(d.path)   # there, but not a file that can be read
    stamps["plan.md"] += 5
    os.utime(d.path, (stamps["plan.md"],) * 2)
    w.poll()
    check(d.load_failed and marked(d) is False, "news: a file that can't be read isn't news")
    os.rmdir(d.path)
    rewrite(text)
    check(not d.load_failed and marked(d) is False, "news: the same text after a failed load isn't news")

    insert(d)
    rewrite("# Plan\n\nwith edits here\n")
    label = tab(d)[0]
    check(d.dirty and label.startswith("⚠ ") and "○" not in label and NOTE not in tab(d)[1], "news: the warning about unsaved edits wins")
    w.select(d)
    w.actions["reload"]()
    check(marked(d) is False and "⚠" not in tab(d)[0], "news: Reload in the selected tab leaves no mark")
    insert(d)
    w.actions["save"]()
    w.select(other)
    w.poll()
    check(not d.dirty and marked(d) is False, "news: your own save isn't news")
    stamps["plan.md"] = os.path.getmtime(d.path)

    w.set_setting("mark_changes", False)
    rewrite("# Plan\n\nwithout change marks\n")
    check(marked(d) is True, "news: works without Mark what changed")
    w.set_setting("mark_changes", True)
    check(marked(d) is True, "news: that preference leaves the mark alone")
    link = write("linked.md", "# Linked\n")
    d.navigate(link)
    w.poll()
    check(d.path == link and marked(d) is False, "news: another document in the tab starts clean")
    rewrite("# Linked\n\nchanged\n", "linked.md")
    was = marked(d)
    w.close_doc(d)
    d = w.reopen_closed()
    check(was is True and d.path == link and marked(d) is False, "news: a tab that is opened again starts clean")

    big = "".join("Paragraph %d of a large file.\n\n" % n for n in range(36000))
    d = w.open_path(write("big.md", big))
    w.select(other)
    rewrite(big + "More\n", "big.md")
    check(d.large and marked(d) is True, "news: a large file that changed gets the mark")
    w.select(d)
    check(marked(d) is False, "news: and loses it when it is selected")
    for d in [d for d in w.docs if d.path and Path(d.path).parent == folder]:
        w.close_doc(d)
    w.select(before)


def find_after_link_checks(w, folder, check, until, js, find):
    """find(text): type in the Find box. The count belongs to the document on screen, also after following a link."""
    folder = Path(folder, "find-link")
    folder.mkdir()
    before = w.doc
    first, second = folder / "one.md", folder / "two.md"
    first.write_text("needle needle needle\n\n[two](two.md)\n")
    second.write_text("# Two\n\nneedle here and a needle there\n\n" + "filler\n\n" * 200 + "## Last\n\nend\n")
    count = getattr(w.count_lbl, "get_text", None) or w.count_lbl.text   # GTK or Qt
    marks = lambda d: js(d, "return document.querySelectorAll('mark.mdfind').length")
    d = w.open_path(str(first))
    until(lambda: d.reading_ready)
    w.set_editing(False)
    w.open_find()
    find("needle")
    check(until(lambda: count() == "1 of 3", 5), "find counts the matches in the page")
    d.navigate(str(second))
    check(until(lambda: count() == "1 of 2", 5) and marks(d) == 2, "after following a link the count and marks are for the new page")
    d.go(True)
    check(until(lambda: count() == "1 of 3", 5), "and after going back")
    w.set_editing(True)
    check(until(lambda: count() == "3 found", 5), "find counts the matches in the editor")
    d.navigate(str(second))
    check(until(lambda: count() == "2 found", 5), "after following a link the count is for the new text")
    w.set_editing(False)
    d.go(True)
    until(lambda: count() == "1 of 3", 5)
    d.navigate(str(second), "last")
    check(until(lambda: count() == "1 of 2", 5) and until(lambda: (js(d, "return scrollY") or 0) > 500, 5),
          "a link to a heading still goes there while find is open")
    w.close_find()
    w.close_doc(d)
    w.select(before)


def restart_checks(w, M, folder, check, start=None):
    """An update restarts mdview: its tabs come back with the same one selected. start(args) opens the new window (Qt)."""
    folder = Path(folder, "restart-tabs")
    folder.mkdir()
    before = w.doc
    docs = []
    for name in ("a.md", "b.md", "c.md"):
        (folder / name).write_text("# %s\n" % name)
        docs.append(w.open_path(str(folder / name)))
    w.select(docs[1])
    with patch.object(M.os, "execv") as execv, patch.object(w, "confirm_all", lambda: True), patch.dict(os.environ):
        type(w).restart_into(w, "new-mdview")   # the suites put their own in the window
        args = execv.call_args.args[1]
        paths = [a for a in args[2:] if a != "--qt"]
        index = os.environ.get("MDVIEW_ACTIVE")
        check(args[1] == "new-mdview" and index and paths[int(index)] == docs[1].path, "a restart says which tab was selected")
        w.select(docs[2])
        w.select_restarted()
        check("MDVIEW_ACTIVE" not in os.environ, "that is used once")
        if start:
            os.environ["MDVIEW_ACTIVE"] = "1"
            other = start(["mdview"] + [d.path for d in docs])
            check([d.path for d in other.docs] == [d.path for d in docs] and other.doc.path == docs[1].path,
                  "the new window selects that tab, not the last one")
            other.close()
    for d in docs:
        w.close_doc(d)
    w.select(before)


def same_setting_checks(w, M, check, pick_again):
    """Another window stored something else, and the user chooses here what this window has already.
    pick_again(value): open the list in Preferences that shows this value and choose it again."""
    def stored(**values):
        M.save_settings(dict(M.load_settings(), **values))

    here = dict(w.settings)
    stored(wrap=not here["wrap"], shortcuts={"save": ["F2"]})
    w.set_setting("wrap", here["wrap"])
    now = M.load_settings()
    check(now["wrap"] == here["wrap"] and now["shortcuts"] == {"save": ["F2"]},
          "a setting this window has already is stored again if another window changed it, and nothing else")
    with patch.object(M, "save_settings") as save:
        w.set_setting("wrap", here["wrap"])
    check(not save.called, "without such a change nothing is written")
    stored(shortcuts=here["shortcuts"], preview_width="full")
    w.show_preferences()
    check(M.load_settings()["preview_width"] == "full", "opening Preferences stores nothing")
    pick_again(here["preview_width"])
    check(M.load_settings() == M.clean_settings(here), "choosing the same preview width again stores it")
