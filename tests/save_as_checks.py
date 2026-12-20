"""Save As checks shared by the GTK and Qt window suites."""
from pathlib import Path
from unittest.mock import patch


def save_as_checks(w, folder, check, insert):
    def save_as(path):
        with patch.object(w, "ask_save_name", return_value=str(path) if path else None):
            w.actions["save_as"]()

    d = w.doc
    old = d.path
    original = Path(old).read_bytes()
    insert(d)
    text = d.text()
    save_as(None)
    check(d.path == old and d.dirty and d.text() == text, "Save As cancellation preserves edits and path")
    with patch.object(w, "message") as message:
        save_as(Path(folder, "missing", "copy.md"))
        check(message.called and d.path == old and d.dirty and d.text() == text, "Save As failure keeps old path")

    copy = Path(folder, "copy-legacy.md")
    save_as(copy)
    check(copy.read_bytes() == text.replace("\n", "\r\n").encode("cp1252") and Path(old).read_bytes() == original
          and w.doc is d and d.path == str(copy) and not d.dirty and d.mtime == copy.stat().st_mtime
          and w.history_store.recent[0] == str(copy), "Save As switches tabs in place and preserves file format")

    blank = w.new_blank()
    insert(blank)
    with patch.object(w, "message") as message:
        save_as(copy)
        check(message.called and "already open" in message.call_args.args[0] and not blank.path and blank.dirty
              and copy.read_bytes() == text.replace("\n", "\r\n").encode("cp1252"), "Save As refuses open target")
    new = Path(folder, "first-save.md")
    save_as(new)
    check(blank.path == str(new) and not blank.dirty and new.read_text() == blank.text(), "Save As names untitled tab")
    w.close_doc(blank)
    w.select(d)
