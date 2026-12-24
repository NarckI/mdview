"""Checks of the search in the text of a folder, shared by the GTK and Qt window suites."""
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

CURRENT = """var m = document.querySelector('mark.mdfind.cur'); if (!m) return null;
var r = m.getBoundingClientRect(), b = m.closest('p,li,td,pre,h1,h2') || m.parentNode;
return [b.textContent.trim().slice(0, 40), r.top >= 0 && r.bottom <= innerHeight, document.querySelectorAll('mark.mdfind').length]"""


def labels_of(ui):
    return [label.strip() for label in ui.rows()]


def number_of(ui, start):
    return next(n for n, label in enumerate(ui.rows()) if label.strip().startswith(start))


def finished(w):
    return w.search is not None and not w.search.cancelled and w.search.done and not w.search.found and "Searching" not in ui_note(w)


def ui_note(w):
    label = w.search_label
    return label.text() if hasattr(label, "text") else label.get_text()


def seek(w, until, text):
    w.set_search_text(text)
    return until(lambda: finished(w) and w.search.query == text)


def make_folder(folder):
    root = Path(folder, "searched")
    (root / "notes" / "deep").mkdir(parents=True)
    long = "\n\n".join("Paragraph %d with words." % i for i in range(120))
    (root / "notes" / "long.md").write_text("# Long\n\n" + long.replace("Paragraph 60 with", "Paragraph 60 with a needle and")
                                            .replace("Paragraph 100 with", "Paragraph 100 with a NEEDLE and") + "\n")
    (root / "notes" / "deep" / "one.txt").write_text("nothing\n\nStraße\n")
    (root / "top.md").write_text("[link](needle.html)\n\n<details><summary>More</summary>\n\nhidden needle\n\n</details>\n\n"
                                 + "text\n\n" * 80 + "| a | b |\n|---|---|\n| 1 | needle in a cell |\n\n#Needle#\n")
    return root


def search_checks(w, M, folder, check, until, js, ui):
    """ui: rows() = the labels in the list, activate(number), insert(doc, text) at the top, look() at the disk now,
    refresh() = the button."""
    root = make_folder(folder)
    was_open, last, before = w.folder_visible, w.settings["last_folder"], list(w.docs)
    long, top = str(root / "notes" / "long.md"), str(root / "top.md")
    w.open_folder(str(root))
    w.expand_branch(w.folder_nodes[str(root / "notes")])
    w.select_tree_row(w.folder_nodes[top])
    state = w.tree_state()[:2]

    w.toggle_folder()
    w.actions["search_folder"]()
    check(w.folder_visible and w.search_on and not ui.rows(), "Search in Folder opens the sidebar on Text")
    w.expand_branch(w.folder_nodes[str(root / "notes")])
    w.select_tree_row(w.folder_nodes[top])
    w.set_search_text("n")
    check(until(lambda: ui_note(w) == "Type at least 2 characters") and w.search is None, "one letter doesn't search")
    check(seek(w, until, "needle"), "the search ends")
    labels = labels_of(ui)
    check(labels[:3] == ["long.md (2) · notes", "123: …60 with a needle and words.", "203: …100 with a NEEDLE and words."]
          and labels[3] == "top.md (4)" and len(labels) == 8, "results are grouped by file, with line numbers: %s" % labels)
    check(ui_note(w) == "6 matches in 2 files", "the number of matches is shown: " + ui_note(w))

    ui.activate(number_of(ui, "203:"))
    d = w.doc
    check(d.path == long and until(lambda: (js(d, CURRENT) or [""])[0].startswith("Paragraph 100")),
          "a click opens the file with that match current: %s" % js(d, CURRENT))
    check((js(d, CURRENT) or [0] * 3)[1:] == [True, 2], "it is on the screen, and all matches are marked: %s" % js(d, CURRENT))
    count = len(w.docs)
    ui.activate(number_of(ui, "123:"))
    check(until(lambda: (js(d, CURRENT) or [""])[0].startswith("Paragraph 60")) and w.doc is d and len(w.docs) == count,
          "another line of an open file goes there in the same tab")
    ui.activate(number_of(ui, "long.md"))
    check(until(lambda: (js(d, CURRENT) or [""])[0].startswith("Paragraph 60")), "the file's own row goes to its first match")

    ui.activate(number_of(ui, "171:"))
    t = w.doc
    check(t.path == top and until(lambda: js(t, CURRENT) == ["needle in a cell", True, 3]), "a match in a table: %s" % js(t, CURRENT))
    ui.activate(number_of(ui, "5:"))
    check(until(lambda: (js(t, CURRENT) or [""])[0].endswith("hidden needle") and js(t, CURRENT)[1:] == [True, 3]), "a match in a closed <details> opens it: %s" % js(t, CURRENT))
    js(t, "window.scrollTo(0, 5000); return 1")
    ui.activate(number_of(ui, "1:"))
    check(until(lambda: js(t, "return [scrollY < 50, !!document.querySelector('mark.mdfind.cur')]") == [True, False]),
          "a match the page doesn't show only goes to its line: %s" % js(t, "return [scrollY, MDF.cur]"))
    w.close_find()
    check(until(lambda: js(t, "return document.querySelectorAll('mark.mdfind').length") == 0), "closing the find bar removes the marks")

    # the tree of names is as it was, and watching the folder leaves the results alone
    (root / "added.md").write_text("needle")
    ui.look()
    check(str(root / "added.md") in w.folder_nodes and labels_of(ui) == labels, "watching the folder keeps the results")
    w.set_search(False)
    check(set(state[0]) <= set(w.tree_state()[0]) and w.tree_state()[1] == top, "Names shows the tree as it was: %s" % (w.tree_state(),))
    w.toggle_folder()
    w.set_search(True)
    w.toggle_folder()
    check(w.search_on and labels_of(ui) == labels, "hiding and showing the sidebar keeps the results")

    # lines that moved since the search
    text = Path(long).read_text()
    Path(long).write_text("needle first\n\nnew\n\n" + text)
    os.utime(long, (time.time() + 5,) * 2)
    ui.activate(number_of(ui, "203:"))
    check(until(lambda: js(d, CURRENT) == ["Paragraph 100 with a NEEDLE and words.", True, 3]), "a line that moved is found again: %s" % js(d, CURRENT))
    os.unlink(top)
    w.close_doc(t)
    with patch.object(w, "message") as message:
        ui.activate(number_of(ui, "5:"))
    check(message.called and "top.md" in message.call_args.args[0] and all(x.path != top for x in w.docs), "a deleted file gives a message")

    # the editor, and text that isn't saved
    w.select(d)
    w.set_editing(True)
    ui.activate(number_of(ui, "123:"))
    check(ui.selected(d) == "needle" and w.caret_line(d) == 126, "in the editor the match is selected: %r, line %d" % (ui.selected(d), w.caret_line(d)))
    until(lambda: False, 0.6)
    check(abs(d.top_line() - 126) < 40, "and stays in view when the preview follows: %s" % d.top_line())
    ui.insert(d, "unsaved word\n\n")
    check(seek(w, until, "unsaved word") and labels_of(ui) == ["long.md (1) · notes", "1: unsaved word"], "unsaved text is searched")
    w.set_editing(False)
    check(seek(w, until, "strasse") and labels_of(ui)[1:] == ["3: Straße"], "STRASSE finds Straße")
    ui.activate(number_of(ui, "3:"))
    s = w.doc
    check(until(lambda: js(s, CURRENT) == ["Straße", True, 1]), "and marks it: %s" % js(s, CURRENT))

    # closed before the page was there: no marks without a find bar
    w.close_doc(s)
    ui.activate(number_of(ui, "3:"))
    s = w.doc
    w.close_find()
    check(until(lambda: s.reading_ready) and js(s, "return document.querySelectorAll('mark.mdfind').length") == 0, "a find bar closed meanwhile stays closed")
    (root / "notes" / "deep" / "two.md").write_text("Strasse")
    ui.refresh()
    check(until(lambda: len(ui.rows()) == 4), "Refresh searches again")

    # a large file is laid out in pieces: the place is reached after the last one
    size = 1_300_000
    paragraphs = ["Line %d of a large file, %s" % (i, "word " * 20) for i in range(size // 125)]
    paragraphs[-300] += "rare"
    (root / "large.md").write_text("\n\n".join(paragraphs))
    check(seek(w, until, "word rare"), "the large file is searched")
    ui.activate(len(ui.rows()) - 1)
    big = w.doc
    want = "Line %d " % (len(paragraphs) - 300)
    check(big.large and until(lambda: not big.streaming and (js(big, CURRENT) or [""])[0].startswith(want) and js(big, CURRENT)[1], 60),
          "a match in a large file is shown once it is loaded: %s" % js(big, CURRENT))

    # typing again gives up the old search; so do another folder and closing the window
    w.set_search_text("paragraph")
    w.search_wait(None); w.search_step()
    old = w.search
    check(seek(w, until, "needle first") and old.cancelled and len(ui.rows()) == 2, "a new search replaces the old one")
    w.search_typed(0)
    until(lambda: w.search is not None and not w.search.cancelled)
    old = w.search
    w.open_folder(str(root / "notes"))
    check(old.cancelled and not w.search_on and not ui.rows() and w.search is None and w.search_box() == "", "another folder ends the search")

    # GitHub: only names
    w.repo_tree = SimpleNamespace(repo="demo/book", rows=lambda path, query: [("README.md", False)])
    w.set_search(True)
    w.show_folder(True)
    with patch.object(w, "message") as message:
        w.actions["search_folder"]()
    check(message.called and not w.search_on and not ui.enabled(w.text_btn), "a GitHub repository only has names")
    w.repo_tree = None
    w.open_folder(str(root))
    check(ui.enabled(w.text_btn), "a folder has text again")

    w.close_find()
    for x in [x for x in w.docs if x not in before]:
        ui.clean(x)
        w.close_doc(x)
    if last:
        w.open_folder(last)
    if w.folder_visible != was_open:
        w.toggle_folder()


def search_key_checks(w, folder, check, until, press, focused, name):
    """press(widget, "Esc" and so on) sends a real key; focused(widget)."""
    root = Path(folder, "search-keys")
    root.mkdir()
    (root / "a.md").write_text("first\n\nneedle one\n\nneedle two\n")
    was_open, last, before = w.folder_visible, w.settings["last_folder"], w.doc
    w.open_folder(str(root))
    press(w.folder_tree, "Ctrl+Shift+G")
    check(w.search_on and until(lambda: focused(w.search_entry)), "the shortcut goes to the search box")
    check(all(name(x) for x in (w.search_entry, w.search_list, w.names_btn, w.text_btn)), "the search has accessible names")
    w.set_search_text("needle")
    press(w.search_entry, "Return")
    check(w.search is not None and not w.search.cancelled, "Return doesn't wait for the timer")
    until(lambda: finished(w))
    press(w.search_entry, "Down")
    check(until(lambda: focused(w.search_list)) and w.current_result() == 1, "Down goes to the first line found: %d" % w.current_result())
    press(w.search_list, "Down")
    press(w.search_list, "Return")
    d = w.doc
    check(d.path == str(root / "a.md") and w.current_result() == 2, "Enter opens the line")
    until(lambda: d.reading_ready)
    until(lambda: False, 0.3)
    check(focused(w.search_list), "the list keeps the focus")
    press(w.search_list, "Esc")
    check(until(lambda: focused(w.search_entry)) and w.search_box() == "needle", "Esc goes from the list to the box")
    press(w.search_entry, "Esc")
    check(until(lambda: w.search_box() == "" and w.search is None) and w.search_on, "Esc clears the text")
    press(w.search_entry, "Esc")
    check(not w.search_on and until(lambda: focused(w.folder_filter)), "Esc again goes back to the names")
    w.close_find()
    w.close_doc(d)
    w.select(before)
    if last:
        w.open_folder(last)
    if w.folder_visible != was_open:
        w.toggle_folder()


def search_scroll_checks(w, M, folder, check, until, js, find, editor_lines):
    """What a result does to the pages after it. find(text): type in the Find box. editor_lines(doc): (first, last) line
    on the screen in the editor."""
    root, before = Path(folder, "search-scroll"), list(w.docs)
    root.mkdir()
    fill = lambda name, n: "".join("%s %d.\n\n" % (name, i) for i in range(n))
    path = root / "a.md"
    path.write_text("# T\n\nThe needle on top.\n\n" + fill("Up", 60) + "[link](needle.html)\n\n- [ ] box\n\n" + fill("Down", 60)
                    + "last needle\n\n" + fill("End", 60))
    other = root / "b.md"
    other.write_text("# B\n\n" + fill("Up", 100) + "needle\n\n" + fill("Down", 100))
    w.open_folder(str(root))
    w.set_search(True)
    check(seek(w, until, "needle"), "scroll: the search ends")
    number = next(n for n, row in enumerate(w.search_rows) if row and row[1].line == 124)
    place = lambda d: js(d, "return [Math.round(scrollY), MDF.marks.length]")
    shows = lambda d: until(lambda: js(d, "return MDT.key") == M.text_key(d.current_text()) and not d.preview_busy(), 5)

    def still(d, was, what):
        end = time.monotonic() + 0.5
        moved = until(lambda: abs(place(d)[0] - was) > 2 or time.monotonic() > end, 2) and abs(place(d)[0] - was) > 2
        check(not moved and place(d)[1] == 2, "%s doesn't scroll to another match: %s, now %s" % (what, was, place(d)))

    w.open_result(number)
    d = w.doc
    check(until(lambda: d.reading_ready and place(d)[0] > 500 and shows(d)), "a match in an address goes to its line: %s" % place(d))
    was = place(d)[0]
    d.tick(M.text_key(d.current_text()), 126, True, d.tick_last + 1)
    check(until(lambda: d.dirty) and shows(d), "a box below it is ticked")
    still(d, was, "a tick after that")
    w.save()
    path.write_text(path.read_text().replace("Up 3.", "Up three."))
    os.utime(path, (time.time() + 5,) * 2)
    w.poll()
    check("three" in d.current_text() and shows(d), "the file is loaded again")
    still(d, was, "loading it again")

    e = w.open_path(str(other))
    until(lambda: e.reading_ready and place(e)[1] == 1)
    still_at = place(e)
    check(still_at == [0, 1], "another file opens at its top while Find is open: %s" % still_at)
    w.close_doc(e)

    e = w.open_path(str(other))
    until(lambda: e.reading_ready and place(e)[1] == 1)
    w.set_find("needle")   # as if the page were still loading: the user looks for something else
    e.pending_place, e.reading_ready = [202, 0.5, M.preview_query("needle")], False
    find("Down 7.")
    check(until(lambda: e.pending_place is None or not e.pending_place[2:]), "typing in Find drops the match a page waits for")
    e.pending_place = [202, 0.5, M.preview_query("Down 7.")]
    w.find_again(e)
    check(bool(e.pending_place[2:]), "the same search again keeps it")
    e.pending_place, e.reading_ready = None, True
    w.close_find()
    w.close_doc(e)
    w.close_doc(d)

    w.set_setting("open_in_edit", True)
    w.open_result(number)
    d = w.doc
    on_screen = lambda: editor_lines(d)[0] <= 124 <= editor_lines(d)[1]
    check(until(lambda: d.reading_ready and on_screen(), 5), "opening in edit mode shows the line in the editor: %s" % (editor_lines(d),))
    w.set_setting("open_in_edit", False)
    w.set_editing(False)
    w.close_find()
    w.close_doc(d)
    w.set_search_text("")
    w.set_search(False)
    check(w.docs == before, "scroll: the tabs are as before")
