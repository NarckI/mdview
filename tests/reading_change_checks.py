"""Checks shared by the GTK and Qt window suites: marks on what changed, [[Note]] links and a sidebar that follows the disk."""
import os
from pathlib import Path
from unittest.mock import patch

PLAN = "# Plan\n\nIntro.\n\n- one\n- two\n\n| step | state |\n|---|---|\n| a | todo |\n| b | todo |\n\nBetween.\n\nOld note.\n\n" \
       + "".join("Paragraph %d.\n\n" % i for i in range(60)) + "Last one.\n"
MARKED = "return [...document.querySelectorAll('.mdnew')].map(e => e.textContent.trim().replace(/\\s+/g, ' '))"
CUT = "return [...document.querySelectorAll('.mdcut,.mdcut-end')].map(e => e.textContent.trim())"
BAR = "var b = document.querySelector('.md-changes'); return b ? b.firstChild.textContent : ''"


def change_checks(w, M, folder, check, until, js, insert_top):
    def rewrite(text):
        path.write_text(text)
        stamp[0] += 5
        os.utime(path, (stamp[0], stamp[0]))

    def shows(want, query=MARKED):
        ok = until(lambda: js(w.doc, query) == want, 10)
        if not ok:
            print("     got", js(w.doc, query), "want", want)
        return ok

    before = w.doc
    path = Path(folder, "changing plan.md")
    path.write_text(PLAN)
    stamp = [path.stat().st_mtime]
    w.open_path(str(path))
    d = w.doc
    check(until(lambda: d.reading_ready) and shows([]) and js(d, BAR) == "", "a file opened for the first time has no marks")

    second = PLAN.replace("- two", "- TWO").replace("| b | todo |", "| b | done |").replace("Old note.\n\n", "") \
        .replace("Paragraph 50.", "Paragraph fifty.")
    rewrite(second)
    w.poll()
    check(shows(["TWO", "b done", "Paragraph fifty."]) and shows(["Paragraph 0."], CUT) and js(d, BAR) == "4 changes",
          "a rewrite marks the changed list item, table row and paragraph, and where text was removed")

    w.actions["next_change"]()
    check(until(lambda: js(d, BAR) == "1 of 4 changes"), "next change starts at the first one")
    w.actions["prev_change"]()
    check(until(lambda: js(d, BAR) == "4 of 4 changes")
          and until(lambda: js(d, "var r = document.querySelectorAll('.mdnew')[2].getBoundingClientRect();"
                                  "return r.top >= 0 && r.bottom <= innerHeight")), "previous change wraps round and scrolls there")

    insert_top(d, "My own line.\n\n")
    check(until(lambda: "My own line." in (js(d, "return document.querySelector('article').textContent") or ""))
          and shows(["TWO", "b done", "Paragraph fifty."]), "typing moves the marks and isn't marked itself")
    w.actions["save"]()
    stamp[0] = path.stat().st_mtime
    third = path.read_text().replace("Last one.", "The end.")
    rewrite(third)
    w.poll()
    check(shows(["TWO", "b done", "Paragraph fifty.", "The end."]), "a second rewrite adds to the marks")

    d.js("document.querySelector('article h1').id = 'mdchanges'")
    js(d, "document.querySelector('.md-changes button:last-child').click(); return 1")
    check(shows([]) and shows([], CUT) and until(lambda: js(d, BAR) == ""), "the bar's button hides the marks")

    insert_top(d, "Not saved.\n\n")
    w.actions["reload"]()
    check(until(lambda: "Not saved." not in js(d, "return document.querySelector('article').textContent")) and shows([]),
          "edits dropped by Reload aren't news")
    path.write_text("")
    os.utime(path, (stamp[0] + 5,) * 2)
    w.poll()
    stamp[0] += 5
    rewrite(third.replace("Paragraph 7.", "Paragraph seven."))
    w.poll()
    check(shows(["Paragraph seven."]), "a file caught while it is being written doesn't mark everything")

    insert_top(d, "Not saved either.\n\n")
    with patch.object(w, "confirm_discard", return_value=True):
        w.close_doc(d)
    third = path.read_text()
    w.open_path(str(path))
    d = w.doc
    check(until(lambda: d.reading_ready) and shows([]), "changes seen before a close without saving aren't news again")
    w.close_doc(d)
    rewrite(third.replace("Intro.", "New intro."))
    w.open_path(str(path))
    d = w.doc
    check(shows(["New intro."]), "changes made while the file was closed are marked when it's opened again")
    w.close_doc(d)
    w.open_path(str(path))
    d = w.doc
    check(until(lambda: d.reading_ready) and shows([]), "and only once")
    seen = Path(M.cache_home(), "seen")
    check(any(seen.iterdir()) and not any(b"intro" in f.read_bytes() for f in seen.iterdir()), "no document text is stored")

    w.set_setting("mark_changes", False)
    rewrite("# Other\n\ntext\n")
    w.poll()
    check(until(lambda: "Other" in (js(d, "return document.querySelector('article').textContent") or ""))
          and shows([]) and not seen.exists(), "the preference turns marks off and forgets what was read")
    w.set_setting("mark_changes", True)

    big = "\n".join("## Section %d\n\nText %d is here to make this file a large one, with enough words in every line.\n" % (i, i)
                    for i in range(13000))
    rewrite(big)
    w.poll()
    check(d.large and until(lambda: d.reading_ready and not d.streaming, 60), "the file grew into a large one")
    w.actions["hide_changes"]()
    rewrite(big.replace("Text 9000 is", "Text 9000 was"))
    w.poll()
    check(until(lambda: len(js(d, MARKED) or []) == 1, 20) and js(d, MARKED)[0].startswith("Text 9000 was"),
          "a change in a large file is marked")
    w.close_doc(d)
    w.select(before)


def same_file_link_checks(w, folder, check, until, js, insert_top):
    """[[This file#Heading]]: once emptied the editor (Qt) or hid that the file on disk was newer."""
    before = w.doc
    path = Path(folder, "self.md")
    path.write_text("# Self\n\n[[self#Part]]\n\n" + "text\n\n" * 80 + "## Part\n\nend\n")
    stamp = path.stat().st_mtime
    w.open_path(str(path))
    d = w.doc
    until(lambda: d.reading_ready)

    def rewrite(add, n):
        path.write_text(path.read_text() + add)
        os.utime(path, (stamp + n, stamp + n))

    def follow():
        js(d, "scrollTo(0, 0); document.querySelector('article a').click(); return 1")
        return until(lambda: js(d, "return document.getElementById('part').getBoundingClientRect().top < innerHeight") is True)

    rewrite("\nby the agent\n", 5)
    w.poll()   # the reload is an undo step
    until(lambda: "by the agent" in js(d, "return document.querySelector('article').textContent"))
    check(follow() and d.text() == path.read_text() and w.doc is d, "a link into the same file only scrolls")
    insert_top(d, "mine\n\n")
    until(lambda: not d.preview_busy())
    rewrite("\nagain\n", 10)
    w.poll()
    disk = path.read_text()
    with patch.object(w, "confirm_discard", return_value=True), patch.object(w, "ask", return_value=False) as ask:
        check(follow() and d.text().startswith("mine") and d.disk_newer, "with unsaved edits, too")
        w.actions["save"]()
        check(ask.called and path.read_text() == disk, "and Save still asks before replacing the newer file")
        w.close_doc(d)
    w.select(before)


def wiki_checks(w, folder, check, until, js):
    before = w.doc
    vault = Path(folder, "vault")
    (vault / "deep" / "er").mkdir(parents=True)
    (vault / ".obsidian").mkdir()
    (vault / "Start.md").write_text("# Start\n\n[[Next note]] [[far away#Some Part|there]] [[missing]] `[[code]]`\n")
    (vault / "Next note.md").write_text("# Next\n\n[[Start]]\n")
    (vault / "deep" / "er" / "Far Away.md").write_text("# Far\n\n" + "text\n\n" * 80 + "## Some Part\n\n[[start]]\n")

    def click(n):
        js(w.doc, "document.querySelectorAll('article a')[%d].click(); return 1" % n)

    def at(name):
        return until(lambda: w.doc.path and os.path.basename(w.doc.path) == name and w.doc.reading_ready
                     and js(w.doc, "return document.querySelectorAll('article a').length"))

    w.open_path(str(vault / "Start.md"))
    d = w.doc
    check(at("Start.md") and js(d, "return document.querySelectorAll('article a').length") == 3, "[[links]] outside code are links")
    click(0)
    check(at("Next note.md") and w.doc is d, "[[Note]] opens the file next to this one")
    click(0)
    at("Start.md")
    click(1)
    check(at("Far Away.md") and until(lambda: js(d, "return document.getElementById('some-part').getBoundingClientRect().top < innerHeight")
                                      is True), "[[Note#Heading|label]] finds a note in another folder and goes to the heading")
    click(0)
    check(at("Start.md"), "and a note further up in the vault")
    with patch.object(w, "message") as message:
        click(2)
        check(until(lambda: message.called) and "missing" in message.call_args.args[0] and d.path.endswith("Start.md"),
              "a link to a note that doesn't exist says so and stays here")
    w.close_doc(d)
    w.select(before)


def folder_watch_checks(w, folder, check, fold):
    def look():
        w.folder_check = 0
        w.poll()

    root = Path(folder, "watched")
    (root / "notes").mkdir(parents=True)
    (root / "notes" / "a.md").write_text("a")
    (root / "top.md").write_text("top")
    was_open, last = w.folder_visible, w.settings["last_folder"]
    w.open_folder(str(root))
    w.expand_branch(w.folder_nodes[str(root / "notes")])
    w.select_tree_row(w.folder_nodes[str(root / "top.md")])

    (root / "empty" / "sub").mkdir(parents=True)
    look()
    check(str(root / "empty") not in w.folder_nodes, "the sidebar leaves out a new folder without documents")
    (root / "empty" / "sub" / "plan.md").write_text("plan")
    (root / "notes" / "b.md").write_text("b")
    look()
    opened, selected, _ = w.tree_state()
    check(str(root / "empty") in w.folder_nodes and str(root / "notes" / "b.md") in w.folder_nodes,
          "files another program adds appear in the sidebar")
    check(opened == [str(root / "notes")] and selected == str(root / "top.md"), "open branches and the selected row stay")
    (root / "notes" / "a.md").unlink()
    look()
    check(str(root / "notes" / "a.md") not in w.folder_nodes, "a deleted file disappears from the sidebar")
    previous = w.doc
    d = w.open_path(str(root / "notes" / "b.md"))
    fold(w.folder_nodes[str(root / "notes")])
    (root / "new.md").write_text("new")
    look()
    check(str(root / "new.md") in w.folder_nodes and w.tree_state()[0] == [], "a branch the user closed stays closed")
    w.close_doc(d)
    w.select(previous)
    nodes = w.folder_nodes
    (root / "x.tmp").write_text("")
    look()
    check(w.folder_nodes is nodes, "other files don't rebuild the tree")
    if last:
        w.open_folder(last)
    if not was_open and w.folder_visible:
        w.toggle_folder()
