"""Checks of files and settings shared by the GTK and Qt window suites."""
import io
import os
import zipfile
from pathlib import Path
from unittest.mock import patch


def files_checks(M, w, folder, check, insert, save_dialog):
    """insert(doc) types something; save_dialog(path) patches the toolkit's file dialog to answer path."""
    path = Path(folder, "read-only.md")
    path.write_text("old\n")
    d = w.open_path(str(path))
    path.chmod(0o444)
    insert(d)
    with patch.object(w, "message") as message:
        w.actions["save"]()
    said = message.call_args.args[0] if message.called else ""
    check(path.read_text() == "old\n" and d.dirty and "read-only" in said and str(path) in said,
          "a read-only file isn't replaced, and the message says why: " + said)
    path.chmod(0o644)
    w.actions["save"]()
    check(path.read_text() == d.text() != "old\n" and not d.dirty, "it is saved once it can be written")

    # another window changed a shortcut; this one doesn't know
    before = dict(w.settings)
    M.save_settings(dict(M.load_settings(), shortcuts={"save": ["F2"]}))
    w.set_setting("editor_size", 20)
    w.set_setting("editor_size", 0)
    w.set_setting("wrap", not before["wrap"])
    w.set_setting("wrap", before["wrap"])
    saved = M.load_settings()
    check(saved["editor_size"] == 0 and saved["wrap"] == before["wrap"] and saved["shortcuts"] == {"save": ["F2"]},
          "settings go back to their defaults and keep what another window changed")
    w.reset_shortcuts()
    check(M.load_settings()["shortcuts"] == {}, "resetting the shortcuts also resets another window's")

    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   "<w:body><w:p><w:r><w:t>converted</w:t></w:r></w:p></w:body></w:document>")
    source, taken = Path(folder, "convert.docx"), Path(folder, "taken.md")
    source.write_bytes(data.getvalue())
    taken.write_text("mine")
    with patch.object(w, "message") as message, save_dialog(os.path.join(folder, "taken")):
        opened = w.convert_and_open(str(source))
    check(opened is None and taken.read_text() == "mine" and message.called,
          "converting doesn't replace a file whose name only fits after .md is added")
    with save_dialog(os.path.join(folder, "free")):
        opened = w.convert_and_open(str(source))
    check(opened is not None and Path(folder, "free.md").read_text() == "converted\n", "converting to a free name works")
    w.close_doc(opened)
    w.close_doc(d)
