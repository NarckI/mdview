"""Checks shared by the GTK and Qt window suites: a file another program rewrites while it has unsaved edits."""
import os
from pathlib import Path
from unittest.mock import patch


def disk_change_checks(w, folder, check, insert, tab_text):
    def rewrite(text):
        path.write_text(text)
        stamp[0] += 5
        os.utime(path, (stamp[0], stamp[0]))

    before = w.doc
    path = Path(folder, "agent-plan.md")
    path.write_text("# Plan\n\nfirst\n")
    stamp = [path.stat().st_mtime]
    w.open_path(str(path))
    d = w.doc

    insert(d)
    mine = d.text()
    with patch.object(w, "ask", return_value=False) as ask:
        w.actions["save"]()
        check(not ask.called and not d.dirty and path.read_text() == mine, "a normal save doesn't ask")
    stamp[0] = path.stat().st_mtime

    insert(d)
    mine = d.text()
    rewrite("# Plan\n\nfrom the agent\n")
    w.poll()
    check(d.dirty and d.text() == mine and "⚠" in tab_text(d), "tab warns that a file with unsaved edits changed on disk")
    with patch.object(w, "ask", return_value=False) as ask:
        w.actions["save"]()
        check(ask.called and "press Ctrl+R" in ask.call_args.args[1] and ask.call_args.args[4]   # Cancel is the default
              and path.read_text() == "# Plan\n\nfrom the agent\n" and d.dirty and d.text() == mine,
              "save asks before replacing a newer file; Cancel keeps both versions")
    w.actions["reload"]()
    check(d.text() == "# Plan\n\nfrom the agent\n" and not d.dirty and "⚠" not in tab_text(d),
          "Reload takes the version on disk and clears the warning")

    insert(d)
    mine = d.text()
    rewrite("# Plan\n\nagain\n")
    with patch.object(w, "ask", return_value=True) as ask:
        w.actions["save"]()
        check(ask.called and path.read_text() == mine and not d.dirty and "⚠" not in tab_text(d),
              "Save Anyway writes the edits")
    stamp[0] = path.stat().st_mtime

    rewrite("# Plan\n\nlast\n")
    with patch.object(w, "ask", return_value=True) as ask:   # before the next poll
        w.actions["save"]()
        check(not ask.called and path.read_text() == "# Plan\n\nlast\n" and d.text() == "# Plan\n\nlast\n",
              "saving without edits loads a newer file instead of replacing it")

    w.close_doc(d)
    w.select(before)
