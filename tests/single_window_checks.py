"""Checks shared by the GTK and Qt window suites: real second launches of mdview hand their files to this window."""
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch


def single_window_checks(w, M, src, ui, folder, check, until):
    # The suites may move the cache folder in-process, so tell the launches where this window's socket is.
    env = dict(os.environ, MDVIEW_UI=ui, XDG_RUNTIME_DIR=os.path.dirname(M.instance_path(ui)))
    env.pop("MDVIEW_QT_NO_EXEC", None)

    def launch(*args, **extra):
        return subprocess.Popen([sys.executable, src, *args], cwd=folder, env=dict(env, **extra),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def finished(procs):
        done = until(lambda: all(p.poll() is not None for p in procs), 20)
        for p in procs:
            if p.poll() is None:   # it opened its own window
                p.kill()
                p.wait()
        return done and all(p.returncode == 0 for p in procs)

    def tabs():
        return [os.path.basename(d.path or "") for d in w.docs]

    before, count = w.doc, len(w.docs)
    names = ["launch one.md", "launch-é.md", "launch3.md", "launch4.md"]
    for n in names:
        Path(folder, n).write_text("# " + n)
    check(finished([launch(n) for n in names]) and until(lambda: set(names) <= set(tabs()), 5)
          and len(w.docs) == count + 4, "files launched at the same moment open as tabs in the open window")
    check(finished([launch(names[0], names[1])]) and until(lambda: w.doc.title() == names[1], 5)
          and len(w.docs) == count + 4, "launching open files selects their tabs")
    with patch.object(w, "come_forward") as forward:
        check(finished([launch()]) and until(lambda: forward.called, 5) and len(w.docs) == count + 4,
              "launching without a file only brings the window forward")
    check(finished([launch("launch-new.md")]) and until(lambda: "launch-new.md" in tabs(), 5)
          and not Path(folder, "launch-new.md").exists(), "launching a file that doesn't exist yet opens a new tab")

    w.select(before)
    own = {"--edit": launch("--edit", names[2]), "-n": launch("-n", names[2]),
           "a restart": launch(names[2], MDVIEW_RESTARTED="1")}
    until(lambda: w.doc is not before or any(p.poll() is not None for p in own.values()), 4)
    for what, p in own.items():
        check(p.poll() is None and w.doc is before, what + " keeps its own window")
        p.kill()
        p.wait()

    for d in [d for d in w.docs if os.path.basename(d.path or "").startswith("launch")]:
        w.close_doc(d)
    w.select(before)
