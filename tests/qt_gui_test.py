"""Drive the Qt version of mdview (the one used on Windows and macOS) and check rendering, the live
preview, colouring, save/undo/reload, find and replace, the JS bridge (preview find, scroll sync,
copy buttons), links and back/forward, themes, large files and UTF-16 offsets.

    QT_QPA_PLATFORM=offscreen python3 tests/qt_gui_test.py [src/mdview]

Needs PySide6 (pip install PySide6 markdown pygments). Files are written to a temporary folder.
On machines whose GPU crashes headless Chromium, add QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import time

SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
TMP = tempfile.mkdtemp(prefix="mdview-qt-test-")
os.environ.update(XDG_CONFIG_HOME=os.path.join(TMP, "cfg"), APPDATA=os.path.join(TMP, "cfg"),
                  XDG_CACHE_HOME=os.path.join(TMP, "cache"),   # keep fake installers out of the real cache
                  MDVIEW_NO_UPDATE_CHECK="1", MDVIEW_QT_NO_EXEC="1")
loader = importlib.machinery.SourceFileLoader("mdview_app", SRC)
spec = importlib.util.spec_from_loader("mdview_app", loader)
M = importlib.util.module_from_spec(spec)
loader.exec_module(M)
M.cache_home = lambda: os.path.join(TMP, "cache")
M.RENDER_CACHE_DIR = os.path.join(TMP, "cache")   # rendered chunks stay out of the real cache
if sys.platform == "darwin":
    M.CONFIG = os.path.join(TMP, "cfg", "mdview", "theme")
    M.ZOOM_FILE = os.path.join(TMP, "cfg", "mdview", "zoom")
    M.SETTINGS_FILE = os.path.join(TMP, "cfg", "mdview", "settings.json")

from PySide6.QtCore import QEvent, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication, QTextCursor  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton  # noqa: E402

D = os.path.join(TMP, "docs")
os.makedirs(D)
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


def pump(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        QApplication.processEvents()
        # Without exec() Qt never does this by itself: closed tabs would stay, each with a web process of 100 MB
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        time.sleep(0.01)


def until(fn, sec=15):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if fn():
            return True
        pump(0.05)
    return False


def js(d, code):
    box = []
    d.page.runJavaScript("JSON.stringify((function(){" + code + "})())", 0, lambda v: box.append(v))
    until(lambda: box, 10)
    try:
        return json.loads(box[0]) if box and box[0] else None
    except (TypeError, ValueError):
        return None


def write(name, text):
    p = os.path.join(D, name)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return p


A = write("a.md", "# Title A\n\nSome *para* text with `code`.\n\n[to b](b.md)\n\n```python\nprint('hi')\n```\n")
B = write("b.md", "# Title B\n\nback page\n")

w = M.run_qt(["mdview", A], True)
d = w.doc
check(until(lambda: js(d, "var h=document.querySelector('h1');return h&&h.textContent") == "Title A"), "renders the file")
check(w.windowTitle() == "a.md - mdview", "window title")

def new_reading_test(w):
    from reading_change_checks import change_checks, same_file_link_checks, wiki_checks, folder_watch_checks

    def insert_top(d, text):
        cursor = QTextCursor(d.editor.document())
        cursor.insertText(text)

    change_checks(w, M, D, check, until, js, insert_top)
    same_file_link_checks(w, D, check, until, js, insert_top)
    wiki_checks(w, D, check, until, js)
    folder_watch_checks(w, D, check, lambda node: node.setExpanded(False))
    from tabs_checks import find_after_link_checks, restart_checks, same_setting_checks

    def pick_again(value):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox
        combo = next(c for c in w.prefs.findChildren(QComboBox) if c.currentData() == value)
        combo.showPopup()
        until(lambda: combo.view().isVisible())
        QTest.keyClick(combo.view(), Qt.Key.Key_Return)
        pump(0.2)
        w.prefs.close()
        until(lambda: w.prefs is None)
    same_setting_checks(w, M, check, pick_again)
    restart_checks(w, M, D, check, M.run_qt)
    find_after_link_checks(w, D, check, until, js, w.find_entry.setText)


def page_race_test(w):
    from audit_gtk_checks import page_race_checks, tab_checks

    def insert(d, text):
        QTextCursor(d.editor.document()).insertText(text)

    page_race_checks(w, M, D, check, until, js, insert, lambda d: d.editor.undo())
    tab_checks(w, M, D, check, until, js, insert, lambda d: d.editor.undo())


def clipboard():
    return QGuiApplication.clipboard().text()


def comments_test(w):
    from types import SimpleNamespace
    from comment_checks import comment_checks
    from comment_wiring_checks import (comment_wiring_checks, comment_export_checks, comment_hostile_checks,
                                       comment_visible_checks, comment_key_checks)
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest

    def insert(d, text):
        QTextCursor(d.editor.document()).insertText(text)

    def close_window(other):
        for d in other.docs:
            d.editor.document().setModified(False)
        other.close()

    def press(k):
        *mods, name = k.split("+")
        target = QApplication.focusWidget()
        mask = Qt.KeyboardModifier.NoModifier
        for m in mods:
            mask |= {"Ctrl": Qt.KeyboardModifier.ControlModifier, "Shift": Qt.KeyboardModifier.ShiftModifier}[m]
        if len(name) == 1 and not mods:
            QTest.keyClicks(target, name)
        else:
            QTest.keyClick(target, Qt.Key(QKeySequence(name)[0].key()), mask)
        pump(0.05)

    ui = SimpleNamespace(insert=insert, undo=lambda d: d.editor.undo(), clipboard=clipboard, close_window=close_window)
    comment_checks(w, D, check, until, js)
    comment_wiring_checks(w, M, D, check, until, js, ui)
    comment_export_checks(w, M, D, check, until, js)
    comment_hostile_checks(w, M, D, check, until, js, ui)
    comment_visible_checks(w, M, D, check, until, js, lambda d, z: d.view.setZoomFactor(z))
    w.activateWindow()
    pump(0.1)
    comment_key_checks(w, M, D, check, until, js, press, w.findbar.isVisible, clipboard)


def leftovers_test(w):
    from leftovers_checks import leftovers_checks
    leftovers_checks(w, M, D, check, until, js, lambda d, text: QTextCursor(d.editor.document()).insertText(text))


def checkbox_test(w):
    from checkbox_checks import checkbox_checks
    from large_tick_checks import large_tick_checks
    from leftovers_checks import covered_box_checks
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    names = {"Tab": Qt.Key.Key_Tab, " ": Qt.Key.Key_Space, "Z": Qt.Key.Key_Z}

    def key(d, k):
        *mods, name = k.split("+")
        mask = Qt.KeyboardModifier.NoModifier
        for m in mods:
            mask |= {"Ctrl": Qt.KeyboardModifier.ControlModifier, "Shift": Qt.KeyboardModifier.ShiftModifier}[m]
        QTest.keyClick(d.view.focusProxy(), names[name], mask)
        pump(0.05)

    def click(d, x, y):
        QTest.mouseClick(d.view.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(round(x), round(y)))
        pump(0.02)

    w.activateWindow()
    checkbox_checks(w, M, D, check, until, js, click, key, lambda d, text: QTextCursor(d.editor.document()).insertText(text),
                    lambda d: d.editor.undo())
    covered_box_checks(w, M, D, check, until, js, click)
    from small_checks import pseudo_box_checks
    pseudo_box_checks(w, M, D, check, until, js, click)
    large_tick_checks(w, M, D, check, until, js, click, key, lambda d, text: QTextCursor(d.editor.document()).insertText(text),
                      lambda d: d.editor.undo())


def slideshow_test(w):
    from types import SimpleNamespace
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest
    from slideshow_checks import slideshow_checks

    def key(show, name):
        combination = QKeySequence(name)[0]
        QTest.keyClick(show.ui.view.focusProxy(), combination.key(), combination.keyboardModifiers())
        pump(0.01)

    def click(show, x, y):
        QTest.mouseClick(show.ui.view.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(round(x), round(y)))
        pump(0.02)

    def parents(call):
        from PySide6.QtWidgets import QMessageBox
        from unittest.mock import patch
        seen = []
        with patch.object(QMessageBox, "exec", lambda box: seen.append(box.parent()) or 0):
            call()
        return seen

    slideshow_checks(w, M, D, check, until, js, SimpleNamespace(
        key=key, click=click, full=lambda show: show.ui.isFullScreen(), parents=parents,
        edit=lambda d, text: QTextCursor(d.editor.document()).insertText(text),
        crash=lambda show: os.kill(show.ui.page.renderProcessPid(), 9)))
    from small_checks import wide_diagram_checks
    wide_diagram_checks(w, M, D, check, until, js, key)


def finish():
    print("\n%d failure(s)" % len(fails))
    for d in w.docs:
        d.editor.document().setModified(False)
    w.close()
    sys.exit(1 if fails else 0)


def big_edit_test(w):
    from PySide6.QtCore import QTimer
    from big_edit_checks import big_edit_checks

    def insert(d, at, text):
        c = QTextCursor(d.editor.document())
        c.setPosition(at)
        c.insertText(text)
    big_edit_checks(w, M, D, check, until, js, insert, lambda d: d.editor.undo(), lambda fn: QTimer.singleShot(10, fn))


# Without MDVIEW_QT_PART everything runs in one window. run_all.py runs the parts at the same time:
# 2 = new_reading_test, comments_test, page_race_test, checkbox_test, leftovers_test, slideshow_test and big_edit_test, 1 = the rest.
PART = os.environ.get("MDVIEW_QT_PART")
if PART == "2":
    new_reading_test(w)
    comments_test(w)
    page_race_test(w)
    checkbox_test(w)
    leftovers_test(w)
    slideshow_test(w)
    big_edit_test(w)
    finish()


def keyboard_checks(w):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QAccessible
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget, QAbstractButton, QComboBox, QLineEdit, QSpinBox, QFileDialog

    key = Qt.Key
    ctrl = Qt.KeyboardModifier.ControlModifier
    shifted = ctrl | Qt.KeyboardModifier.ShiftModifier

    def press(k, mods=Qt.KeyboardModifier.NoModifier, target=None):
        QTest.keyClick(target or QApplication.focusWidget() or w, k, mods)
        pump(0.025)

    def name(widget):
        return QAccessible.queryAccessibleInterface(widget).text(QAccessible.Text.Name).strip()

    def traverse(root, title):
        controls = {c for c in root.findChildren(QWidget) if c.isVisible() and c.isEnabled()
                    and (c.focusPolicy() & Qt.FocusPolicy.TabFocus or
                         isinstance(c, (QAbstractButton, QComboBox, QLineEdit, QSpinBox)))
                    and not (isinstance(c, QLineEdit) and isinstance(c.parent(), (QComboBox, QSpinBox)))}
        seen = set()
        for _ in range(len(controls) + 5):
            c = QApplication.focusWidget()
            if c in seen or not c or not root.isAncestorOf(c):
                break
            seen.add(c)
            QTest.keyClick(c, key.Key_Tab)
        missing = [type(c).__name__ + "/" + name(c) for c in controls - seen]
        unnamed = [type(c).__name__ for c in seen if not name(c)]
        check(seen and not missing and not unnamed, f"{title} Tab and names, missing {missing}, unnamed {unnamed}")

    def activate():
        w.activateWindow()
        pump(0.08)

    activate()
    w.set_setting("editor_size", 12)  # enable custom font controls
    w.set_action_keys("save", ["Ctrl+Alt+S"])  # enable a reset button
    for k, mods, attr in [(key.Key_Comma, ctrl, "prefs"), (key.Key_F1, Qt.KeyboardModifier.NoModifier, "keys_win")]:
        press(k, mods)
        dlg = getattr(w, attr, None)
        check(dlg and dlg.isVisible(), attr + " opened by shortcut")
        if dlg:
            traverse(dlg, attr)
            press(key.Key_Escape)
            check(until(lambda: getattr(w, attr) is None, 1), attr + " Escape")
        activate()
    w.set_setting("editor_size", 0)
    w.set_action_keys("save", ["Ctrl+S"])
    press(key.Key_O, shifted)
    check(w.outline.hasFocus() and name(w.outline), "outline keyboard focus and name")
    press(key.Key_Tab)
    check(not w.outline.hasFocus(), "Tab leaves outline")
    press(key.Key_O, shifted)
    check(not w.outline.isVisible(), "outline shortcut closes")
    previous = w.doc
    target = os.path.join(D, "sidebar-keyboard.md")
    with open(target, "w") as f:
        f.write("# Keyboard target")
    other = w.open_path(target)
    w.select(previous)
    w.open_folder(D)
    press(key.Key_B, ctrl)
    check(not w.folder_panel.isVisible(), "folder shortcut closes")
    press(key.Key_B, ctrl)
    check(w.folder_tree.hasFocus() and name(w.folder_tree), "folder shortcut focuses tree")
    w.select_tree_row(w.folder_nodes[target])
    press(key.Key_Return)
    check(w.doc is other, "Enter selects existing folder file")
    w.select(previous)
    w.close_doc(other)
    w.folder_btn.click()
    for k in [key.Key_F, key.Key_H]:
        press(k, ctrl)
        check(w.find_entry.hasFocus(), "find shortcut focuses input")
        traverse(w.findbar, "find/replace")
        press(key.Key_F, ctrl)
        press(key.Key_Tab)
        press(key.Key_Escape)
        check(not w.findbar.isVisible(), "Escape closes find")
    press(key.Key_E, ctrl)
    press(key.Key_D, shifted)

    def menu(label):
        activate()
        press(key.Key_F10)
        for _ in w.menu.actions():
            active = w.menu.activeAction()
            if active and active.text().startswith(label):
                break
            press(key.Key_Down, target=w.menu)
        check(w.menu.isVisible() and active and active.text().startswith(label), "keyboard menu " + label)

    for label, sub in [("Recent", w.recent_menu), ("Bookmarks", w.bookmark_menu)]:
        menu(label)
        press(key.Key_Right, target=w.menu)
        visited = set()
        for _ in sub.actions():
            if sub.activeAction():
                visited.add(sub.activeAction().text())
            press(key.Key_Down, target=sub)
        check(sub.isVisible() and len(visited) == len(sub.actions()) and all(visited), label + " arrow traversal and names")
        press(key.Key_Escape, target=sub)
        press(key.Key_Escape, target=w.menu)
        check(not sub.isVisible() and not w.menu.isVisible(), label + " Escape")
    menu("About")
    press(key.Key_Return, target=w.menu)
    traverse(w.about_box, "about")
    press(key.Key_Escape)
    check(not QApplication.activeModalWidget(), "about Escape")
    activate()
    press(key.Key_D, shifted)
    w.on_release({"version": "99.0.0", "notes": "", "page": "", "download": None})
    pump(0.1)
    # Reach the update button from the toolbar, then cancel the modal with Escape.
    w.new_btn.setFocus()
    for _ in range(12):
        if w.update_btn.hasFocus():
            break
        press(key.Key_Tab)
    check(w.update_btn.hasFocus() and name(w.update_btn), "Tab reaches update")

    def modal(k, mods, title):
        seen = []
        def cancel():
            dlg = QApplication.activeModalWidget()
            if dlg:
                seen.append(dlg.windowTitle())
                if not isinstance(dlg, QFileDialog):
                    traverse(dlg, title)
                QTest.keyClick(dlg, key.Key_Escape)
                if dlg.isVisible():
                    dlg.reject()
                    seen.clear()
        QTimer.singleShot(160, cancel)
        press(k, mods)
        check(seen and title in seen[0] and not QApplication.activeModalWidget(), title + " keyboard open and Escape")
        activate()
    if w.update_btn.hasFocus():
        modal(key.Key_Space, Qt.KeyboardModifier.NoModifier, "Update")
    w.update_act.setVisible(False)
    w.release = None
    for k, title in [(key.Key_E, "HTML"), (key.Key_W, "Word"), (key.Key_P, "PDF")]:
        modal(k, shifted, title)


keyboard_checks(w)

# ---- editor, colouring, live preview ----
w.edit_btn.setChecked(True)
check(d.editing() and d.text().startswith("# Title A"), "edit shows the text")
check(until(lambda: d.hl_lines.get(0)), "editor colouring applied")
check(any(n == "md-h" for _, _, n in d.hl_lines.get(0, [])), "heading coloured as md-h")
c = d.editor.textCursor()
c.movePosition(QTextCursor.MoveOperation.End)
c.insertText("\n## Added here\n")
d.editor.setTextCursor(c)
check(until(lambda: js(d, "var h=document.querySelector('h2');return h&&h.textContent") == "Added here"), "live preview updates")
check(d.dirty and w.tabs.tabText(0).startswith("● ") is False or w.windowTitle().startswith("● "), "dirty mark shown")
d.save()
check(open(A, encoding="utf-8").read().endswith("## Added here\n") and not d.dirty, "save writes the file")
check(not w.windowTitle().startswith("●"), "dirty mark cleared after save")

# ---- reload from disk is one undo step ----
before = d.text()
time.sleep(0.05)
with open(A, "a", encoding="utf-8") as f:
    f.write("\nexternal line\n")
os.utime(A, None)
check(until(lambda: "external line" in d.text(), 5), "auto-reload on outside change")
check(not d.dirty, "reload leaves the doc clean")
d.editor.document().undo()
check(d.text() == before and d.dirty, "undo brings back the text before the reload")
d.editor.document().redo()
check(not d.dirty, "redo returns to the clean state")

# ---- find & replace in the editor ----
w.open_find()
w.find_entry.setText("para")
check(until(lambda: w.count_lbl.text() == "1 found"), "editor find counts matches: %r" % w.count_lbl.text())
check(d.cur_span is not None and len(d.editor.extraSelections()) == 2, "match + current match highlighted")
w.replace_entry.setText("PARA")
w.replace_all()
check("*PARA*" in d.text() and until(lambda: w.count_lbl.text() in ("Replaced 1", "No results")), "replace all")
d.editor.document().undo()
check("*para*" in d.text(), "replace all is one undo step")
w.regex_chk.setChecked(True)
w.find_entry.setText("(")
check(until(lambda: w.count_lbl.text() == "Invalid regex"), "bad regex reported")
w.edit_btn.setChecked(False)
w.find_entry.setText("(?x) Some \\  \\* ? par  # comment")
check(until(lambda: w.count_lbl.text().startswith("1 of")), "verbose regex in the preview: %r" % w.count_lbl.text())
w.edit_btn.setChecked(True)
w.regex_chk.setChecked(False)
w.close_find()

# ---- preview find through the JS bridge ----
w.edit_btn.setChecked(False)
w.open_find()
w.find_entry.setText("title")
check(until(lambda: w.count_lbl.text().startswith("1 of")), "preview find reports via bridge: %r" % w.count_lbl.text())
check(js(d, "return document.querySelectorAll('mark.mdfind').length") >= 1, "preview marks matches")
w.close_find()
check(until(lambda: js(d, "return document.querySelectorAll('mark.mdfind').length") == 0), "closing find clears marks")

# ---- copy button ----
QGuiApplication.clipboard().setText("")
js(d, "document.querySelector('.btn-copy').click(); return 1")
check(until(lambda: QGuiApplication.clipboard().text().strip() == "print('hi')"), "copy button copies code")

# ---- links, back and forward ----
js(d, "document.querySelector('a[href=\"b.md\"]').click(); return 1")
check(until(lambda: d.path == B), "clicking a .md link opens it in the tab")
check(until(lambda: js(d, "var h=document.querySelector('h1');return h&&h.textContent") == "Title B"), "linked page rendered")
check(w.back_btn.isEnabled(), "back enabled")
w.nav(True)
check(until(lambda: d.path == A) and w.fwd_btn.isEnabled(), "back returns to a.md")
d.on_navigate(QUrl.fromLocalFile(B), True, True)
check(until(lambda: len(w.docs) == 2 and w.doc.path == B), "Ctrl+click opens a new tab")
check(not w.tabs.tabBar().isHidden(), "tab bar shows with two tabs")
w.close_current()
check(len(w.docs) == 1 and w.doc is d, "closing a tab goes back to the previous one")

# ---- Ctrl+Tab (most recently used order), Ctrl+scroll, mouse back button ----
from PySide6.QtCore import QPoint, QPointF, Qt   # noqa: E402
from PySide6.QtGui import QMouseEvent, QWheelEvent  # noqa: E402
from PySide6.QtCore import QMimeData
from PySide6.QtGui import QDragEnterEvent, QDropEvent
mime = QMimeData()
mime.setUrls([QUrl.fromLocalFile(B)])
args = (Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
for target in (d.view, d.editor.viewport()):
    w.select(d)
    enter = QDragEnterEvent(QPoint(5, 5), *args)
    QApplication.sendEvent(target, enter)
    drop = QDropEvent(QPointF(5, 5), *args)
    QApplication.sendEvent(target, drop)
    check(enter.isAccepted() and drop.isAccepted() and len(w.docs) == 2 and w.doc.path == B and d.path == A,
          "drop opens or selects a tab without navigating")
w.mru_step(1)
check(w.switching and w.switcher.isVisible(), "Ctrl+Tab shows the switcher")
w.mru_commit()
check(w.doc is d and not w.switcher.isVisible(), "releasing Ctrl switches to the previous tab")
w.close_doc(w.docs[-1])
z0 = w.zoom
ev = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, 120), Qt.MouseButton.NoButton,
                 Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.NoScrollPhase, False)
QApplication.sendEvent(d.editor.viewport(), ev)   # where real wheel events arrive
check(w.zoom > z0, "Ctrl+scroll over the editor zooms")
w.zoom_by(0)
check(d.proxy is not None, "preview input widget watched")
if d.proxy is not None:
    QApplication.sendEvent(d.proxy, QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(0, 0), QPoint(0, -120),
                                                Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier,
                                                Qt.ScrollPhase.NoScrollPhase, False))
    check(w.zoom < 1.0, "Ctrl+scroll over the preview zooms")
w.zoom_by(0)
d.back.append(B)
w.update_nav()
QApplication.sendEvent(d.editor, QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(5, 5), QPointF(5, 5),
                                             Qt.MouseButton.BackButton, Qt.MouseButton.BackButton,
                                             Qt.KeyboardModifier.NoModifier))
check(until(lambda: d.path == B), "mouse back button goes back")
w.nav(False)
check(until(lambda: d.path == A), "forward again")

# ---- theme and zoom ----
w.theme = "light"
w.cycle_theme()   # -> dark
check(until(lambda: js(d, "return document.documentElement.getAttribute('data-theme')") == "dark"), "theme switch reaches the page")
check(w.is_dark() and w.theme_btn.text().endswith("Dark"), "dark theme button")
w.cycle_theme()   # -> auto
z = w.zoom
w.zoom_by(1)
check(w.zoom > z and abs(d.view.zoomFactor() - w.zoom) < 1e-6, "zoom in")
w.zoom_by(0)
check(w.zoom == 1.0, "zoom reset")

# ---- scroll sync ----
LONG = write("long.md", "\n\n".join("## Section %d\n\n%s" % (i, "word " * 60) for i in range(200)))
dl = w.open_path(LONG)
w.edit_btn.setChecked(True)
w.resize(1100, 800)
pump(1.5)
until(lambda: js(dl, "return document.body.scrollHeight") or 0 > 3000)
js(dl, "window.scrollTo(0, document.body.scrollHeight/2); return 1")
check(until(lambda: dl.editor.verticalScrollBar().value() > 0, 5), "preview scroll moves the editor")
line = dl.top_line()
check(320 < line < 480, "editor follows to about the middle (line %.0f of ~800)" % line)

# ---- UTF-16 offsets, no-break spaces ----
E = write("emoji.md", "😀😀 find me here\n")
de = w.open_path(E)
w.edit_btn.setChecked(True)
w.open_find()
w.find_entry.setText("me")
check(until(lambda: de.editor.textCursor().selectedText() == "me"), "find selects the right text after emoji")
w.close_find()
c = de.editor.textCursor()
c.movePosition(QTextCursor.MoveOperation.End)
c.insertText("x")
de.save()
check(open(E, encoding="utf-8").read() == "😀😀 find me here\nx", "save keeps no-break spaces and emoji")

# ---- undo history survives closing the tab (Ctrl+Shift+T) ----
saved_text = de.text()
w.close_doc(de)
check(de not in w.docs and w.closed_paths[-1] == E, "closed emoji.md")
de = w.reopen_closed()
check(de is not None and de.path == E and de.editor.document().isUndoAvailable(), "reopened with its undo history")
de.editor.document().undo()
check(not de.text().endswith("x") and de.dirty, "undo works in the reopened tab")
de.editor.document().redo()
check(de.text() == saved_text and not de.dirty, "redo, clean again")

# ---- large file ----
BIG = write("big.md", "See [the ref][r]\n\n" + "\n\n".join("## Part %d\n\n%s" % (i, "lorem ipsum " * 80) for i in range(1300))
            + "\n\n## The end\n\n[r]: http://one.example\n")
check(os.path.getsize(BIG) > M.LARGE_CHARS, "big file is over the large-file limit")
db = w.open_path(BIG)
check(db.large and not db.ready, "large file mode")
check(until(lambda: not db.streaming, 60), "large file rendered in chunks")
check(js(db, "var h=document.querySelectorAll('h2');return h[h.length-1].textContent") == "The end", "last chunk on the page")
w.edit_btn.setChecked(True)
check(db.ready and db.text().endswith("[r]: http://one.example\n"), "editor gets the large text when Edit is on")
check(js(db, "return !!document.querySelector('a[href=\"http://one.example\"]')"), "reference link resolves across chunks")
calls, real_render = [], M.render_chunk
M.render_chunk = lambda *a: calls.append(1) or real_render(*a)
c = db.editor.document().find("one.example")
c.insertText("two.example")
check(until(lambda: js(db, "return !!document.querySelector('a[href=\"http://two.example\"]')"), 20),
      "changing the definition updates the link in the first chunk")
M.render_chunk = real_render
check(len(calls) == 2, "only the chunks using the definition were rendered again (%d of %d)" % (len(calls), len(db.chunks)))
c = db.editor.textCursor()
c.movePosition(QTextCursor.MoveOperation.End)
c.insertText("\n## Really the end\n")
check(until(lambda: js(db, "var h=document.querySelectorAll('h2');return h[h.length-1].textContent") == "Really the end", 20),
      "large file live preview")
db.editor.document().setModified(False)

# ---- new blank document ----
dn = w.new_blank()
check(dn.editing() and dn.title().startswith("untitled"), "new blank doc opens in edit mode")

# ---- menu: preferences, shortcuts, about, check for updates ----
check(any(x.text() == "Open from GitHub…" for x in w.menu.actions()) and {"open_folder", "save", "save_as", "export", "export_docx", "print", "export_pdf"} <= w.menu_keys.keys(), "menu has its items")
buttons = [b for b in w.findbar.findChildren(QPushButton) if b.text() in ("▲", "▼", "✕")]
buttons += [w.back_btn, w.fwd_btn, w.update_btn]
buttons += [b for b in w.findChildren(QToolButton) if b.text() == "☰"]
check(len(buttons) == 7 and all(b.accessibleName() and b.toolTip() for b in buttons),
      "glyph buttons have accessible names and tooltips")
w.show_preferences()
pump(0.2)
check(w.prefs is not None and w.prefs.isVisible(), "preferences window opens")
dp = w.doc
w.set_setting("preview_width", "full")
check(until(lambda: js(dp, "return document.documentElement.getAttribute('data-width')") == "full"), "preview width applied live")
check(M.load_settings()["preview_width"] == "full", "setting saved")
w.set_setting("wrap", False)
check(dp.editor.lineWrapMode() == dp.editor.LineWrapMode.NoWrap, "wrap off")
w.set_setting("editor_size", 17)
check(abs(dp.editor.font().pointSizeF() - 17 * w.zoom) < 0.1, "editor size applied")
w.prefs_theme.setCurrentIndex(M.THEMES.index("dark"))
check(w.theme == "dark" and M.load_theme() == "dark", "theme set from preferences")
w.cycle_theme()
check(w.prefs_theme.currentData() == "auto", "cycling the theme updates the preferences box")
w.prefs.close()
pump(0.2)
check(w.prefs is None, "preferences window closes")
w.set_setting("open_in_edit", True)
OE = write("open-in-edit.md", "# hi\n")
w.open_path(OE)
check(w.doc.path == os.path.realpath(OE) and w.doc.editing(), "open in edit mode")
w.set_setting("open_in_edit", False)
# ---- keyboard shortcuts: change, clash, refuse, remove, reset ----
from PySide6.QtCore import Qt  # noqa: E402
MAC = sys.platform == "darwin"
from PySide6.QtGui import QKeyEvent  # noqa: E402
w.show_shortcuts()
pump(0.1)
check(any(t.startswith(("Ctrl+Shift+T", "Cmd+Shift+T")) for t in w.keys_text), "shortcuts window lists the keys")
check(len(w.key_objs) == len(M.key_bindings({}, MAC)), "one QShortcut per default key")
w.start_capture("replace")
kb = w.keys_buttons["replace"]
check(kb.capturing and kb.text() == "Press a shortcut...", "clicking a shortcut listens for a key")


def send(widget, key, mods=Qt.KeyboardModifier.NoModifier, text=""):
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, mods, text))


send(kb, Qt.Key.Key_Shift, Qt.KeyboardModifier.ShiftModifier)
check(kb.capturing, "a modifier on its own keeps listening")
send(kb, Qt.Key.Key_J, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier, "J")
check(w.settings["shortcuts"] == {"replace": ["Ctrl+Shift+J"]} and M.load_settings()["shortcuts"] == {"replace": ["Ctrl+Shift+J"]},
      "key press captured and saved")
check(w.keys_buttons["replace"].text() == M.key_label("Ctrl+Shift+J", MAC), "window shows the new key")
seqs = [sc.key().toString() for sc in w.key_objs]
check("Ctrl+Shift+J" in seqs and "Ctrl+H" not in seqs, "QShortcuts remade with the new key")
w.start_capture("save")
send(w.keys_buttons["save"], Qt.Key.Key_Question, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier, "?")
check(M.action_keys(w.settings, "save", MAC) == ["Ctrl+?"] and M.action_keys(w.settings, "shortcuts", MAC)[0] == "Ctrl+/",
      "Ctrl+Shift+/ is stored as Ctrl+? and taken from Keyboard shortcuts")
check("Taken from" in w.keys_status.text(), "the window says where the key came from")
w.start_capture("open")
b = w.keys_buttons["open"]
send(b, Qt.Key.Key_K, text="k")
check(b.capturing and "doesn't get in the way" in w.keys_status.text(), "a plain letter is refused, still listening")
send(b, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier, "z")
check(b.capturing and "undo" in w.keys_status.text(), "a reserved key is refused")
send(b, Qt.Key.Key_Escape)
check(not b.capturing and b.text() == M.key_label("Ctrl+O", MAC), "Esc cancels")
check(w.keys_win is not None and w.keys_win.isVisible(), "Esc while listening doesn't close the window")
w.start_capture("quit")
send(w.keys_buttons["quit"], Qt.Key.Key_Backspace)
check(w.settings["shortcuts"].get("quit") == [] and w.keys_buttons["quit"].text() == "None", "Backspace removes a shortcut")
w.start_capture("shortcuts")
send(w.keys_buttons["shortcuts"], Qt.Key.Key_F2)
check(w.menu_keys["shortcuts"].text() == "Keyboard Shortcuts\tF2", "menu shows the new key")
w.start_capture("edit")
send(w.keys_buttons["edit"], Qt.Key.Key_E, Qt.KeyboardModifier.AltModifier, "e")
check(w.edit_btn.toolTip().endswith("(%s)" % M.key_label("Alt+E", MAC)), "tooltip shows the new key (" + w.edit_btn.toolTip() + ")")
w.set_action_keys("edit", M.default_keys("edit", MAC))
check("edit" not in w.settings["shortcuts"], "back to the default is not stored")
fired = []
w.actions["edit"] = lambda: fired.append("edit")
w.key_objs[[sc.key().toString() for sc in w.key_objs].index("Ctrl+E")].activated.emit()
check(fired == ["edit"], "a QShortcut runs its action")
w.reset_shortcuts()
check(w.settings["shortcuts"] == {} and M.load_settings()["shortcuts"] == {}, "Reset All")
check(w.keys_buttons["replace"].text() == M.key_label(M.default_keys("replace", MAC)[0], MAC), "window shows the defaults again")
w.actions["edit"] = lambda: w.edit_btn.toggle()
w.keys_win.close()
pump(0.1)
w.show_about()
check(M.VERSION in w.about_box.text() and "Qt " in w.about_box.informativeText(), "about box shows version and libraries")
w.about_box.close()
msgs = []
w.info = lambda t, s="": msgs.append(t)
w.on_release({"version": M.VERSION, "notes": "", "page": "", "download": None}, True)
check(msgs == ["mdview is up to date"], "check for updates: up to date")
for k, v in M.DEFAULT_SETTINGS.items():
    w.set_setting(k, v)

# ---- mermaid: drawn on demand, a broken diagram keeps its source, theme change redraws ----
mm = write("mermaid.md", "# Mermaid\n\n```mermaid\ngraph TD\n  Start --> Finish\n```\n\n```mermaid\ngraph TD\n  A -->\n```\n")
w.open_path(mm)
dm = w.doc
check(until(lambda: js(dm, "return document.querySelectorAll('.mermaid-block svg').length") == 1, 30),
      "mermaid: diagram drawn (library loaded through the bridge)")
check(until(lambda: js(dm, "return document.querySelectorAll('.mermaid-error .mermaid-msg').length") == 1, 10),
      "mermaid: broken diagram shows its source and the error")
old_theme = w.theme
w.set_theme("dark" if old_theme != "dark" else "light")
check(until(lambda: js(dm, "return MDMM.theme") == ("dark" if old_theme != "dark" else "default"), 15)
      and until(lambda: js(dm, "return document.querySelectorAll('.mermaid-block svg').length") == 1, 15),
      "mermaid: theme change redraws")
w.set_theme(old_theme)
dm.editor.document().setModified(False)

# ---- page safety: the document's scripts don't run; links only open other apps when clicked ----
from PySide6.QtGui import QDesktopServices  # noqa: E402
HOSTILE = """# Safe page

<script>document.title = 'PWNED-script';</script>

<img src="missing.png" onerror="document.title = 'PWNED-onerror'">

<meta http-equiv="refresh" content="0;url=https://example.invalid/refresh">

<a id="jslink" href="javascript:document.title='PWNED-js'">js link</a>

<a id="datalink" href="data:text/html,<script>document.title='x'</script>">data link</a>

<script>fetch('secret.txt').then(r => r.text()).then(t => { document.title = 'READ ' + t; });</script>

[web](https://example.invalid/web) [script](run.sh) [steam](steam://run/1) [other](other2.md)
[mail](mailto:someone@example.invalid)

```python
x = 1
```
"""
write("secret.txt", "SECRET")
write("run.sh", "echo hi\n")
P2 = write("other2.md", "# Other two\n")
PH = write("hostile.md", HOSTILE)
opened, asks, answer = [], [], [False]
real_open = QDesktopServices.openUrl
QDesktopServices.openUrl = staticmethod(lambda u: opened.append(u.toString()) or True)   # never start real apps
w.ask = lambda *a: asks.append(a) or answer[0]
w.open_path(PH)
dh = w.doc
check(until(lambda: js(dh, "var h=document.querySelector('h1');return h&&h.textContent") == "Safe page"), "safety: hostile page rendered")
pump(1.5)
title = js(dh, "return document.title")
check(title == "hostile.md", "safety: the document's script, onerror and fetch did not run (title %r)" % title)
check(js(dh, "return !!document.querySelector('.btn-copy')") is True, "safety: mdview's own script still runs")
check(opened == [] and asks == [], "safety: nothing opened without a click: %r" % opened)
click = lambda sel: js(dh, "document.querySelector('%s').click(); return 1" % sel)
click('a[href="https://example.invalid/web"]')
check(until(lambda: opened, 5) and opened == ["https://example.invalid/web"] and not asks, "safety: a clicked web link opens without asking")
click('a[href="run.sh"]')
check(until(lambda: asks, 5) and len(opened) == 1 and "run.sh" in asks[0][1], "safety: a local script link asks first; Cancel opens nothing")
answer[0] = True
click('a[href="steam://run/1"]')
check(until(lambda: len(opened) == 2, 5) and len(asks) == 2 and opened[1] == "steam://run/1", "safety: another app's link asks; Open hands it over")
click('a[href^="mailto:"]')
check(until(lambda: len(opened) == 3, 5) and len(asks) == 2 and opened[2] == "mailto:someone@example.invalid",
      "safety: a mailto: link opens without asking")
opened.pop()
click('#jslink'); click('#datalink'); pump(0.8)
check(len(opened) == 2 and len(asks) == 2 and js(dh, "return document.title") == "hostile.md"
      and js(dh, "return !!document.querySelector('#jslink')") is True, "safety: javascript: and data: links do nothing")
dh.live_preview(HOSTILE.replace("missing.png", "missing2.png")); pump(1.0)
check(js(dh, "return document.title") == "hostile.md", "safety: live preview doesn't run inline handlers either")
click('a[href="other2.md"]')
check(until(lambda: dh.path == P2, 5) and len(opened) == 2, "safety: a clicked .md link still opens in the tab")
QDesktopServices.openUrl = real_open
del w.ask

# network shares: file://server/... requests from the page are blocked (checked by treating every file URL as one)
import base64  # noqa: E402
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
for name in ("pic1.png", "pic2.png"):
    with open(os.path.join(D, name), "wb") as f:
        f.write(PNG)
IMG = "return (function(){var i=document.querySelector('img');return i&&i.complete?i.naturalWidth:-1})()"
check(getattr(QApplication.instance(), "share_guard", None) is not None, "share guard installed")
w.open_path(write("pic1.md", "# Pic\n\n![p](pic1.png)\n"))
check(until(lambda: js(w.doc, IMG) == 1), "a local image loads")
real_share = M.network_share
M.network_share = lambda scheme, host: (scheme or "").lower() == "file"
w.open_path(write("pic2.md", "# Pic\n\n![p](pic2.png)\n"))
check(until(lambda: js(w.doc, IMG) == 0), "an image the guard calls a share is not loaded")
M.network_share = real_share

# ---- Download and install: Windows hands over to the installer and quits; .deb installs with pkexec ----
import hashlib  # noqa: E402
blob = b"pretend installer " * 5000
fake = os.path.join(TMP, "fake-setup.exe")
open(fake, "wb").write(blob)
rel = {"version": "99.0.0", "download": QUrl.fromLocalFile(fake).toString(), "name": "mdview-99.0.0-windows-setup.exe",
       "size": len(blob), "sha256": hashlib.sha256(blob).hexdigest(), "page": "", "notes": ""}
real_kind, real_cmd = M.update_kind, M.install_command
M.update_kind = lambda: "exe"
M.REOPEN_FILE = os.path.join(TMP, "reopen.json")
ran, quits, msgs = [], [], []
M.install_command = lambda path, kind: ran.append((path, kind)) or [sys.executable, "-c", "pass"]
w.quit_for_update = lambda: quits.append(1)
w.message = lambda t: msgs.append(t)
for x in w.docs:
    x.editor.document().setModified(False)
check(M.can_install(rel), "an .exe release can be installed by this copy")
w.install_release(rel)
check(until(lambda: quits, 15), "installer started, mdview quits")
check(ran and open(ran[0][0], "rb").read() == blob and ran[0][1] == "exe", "the checked download is what runs")
files, _ = M.take_reopen()
check(files and all(os.path.isfile(f) for f in files), "open tabs saved for after the update (%d)" % len(files))
w.installing = None
w.install_release(dict(rel, sha256="0" * 64))
check(until(lambda: msgs, 15) and "damaged" in msgs[-1], "a damaged download is not run")
if sys.platform.startswith("linux"):
    real_update_file, dest = M.update_file, os.path.join(TMP, "full.exe")
    os.symlink("/dev/full", dest + ".part")
    M.update_file = lambda rel: dest
    n = len(msgs)
    w.install_release(rel)
    check(until(lambda: len(msgs) > n, 5) and "No space left" in msgs[-1] and w.installing is None,
          "a full disk while downloading is reported and the progress window closes")
    M.update_file = real_update_file
    if w.installing:
        w.installing.close()
        w.installing = None
M.update_kind = lambda: "deb"
asks, restarts = [], []
w.ask = lambda *a: asks.append(a) or True
w.restart_into = lambda src: restarts.append(src)
w.install_release(dict(rel, name="mdview_99.0.0_all.deb"))
check(until(lambda: asks, 15) and restarts == [M.DEB_PATH], ".deb under Qt: installed, restart offered")
M.update_kind, M.install_command = real_kind, real_cmd

# ---- document saves ----
p = os.path.join(D, "legacy.md")
with open(p, "wb") as f:
    f.write(b"caf\xe9\r\nline2\r\n")
w.open_path(p)
d = w.doc
c = d.editor.textCursor()
c.movePosition(QTextCursor.MoveOperation.Start)
c.movePosition(QTextCursor.MoveOperation.NextBlock)
c.select(QTextCursor.SelectionType.LineUnderCursor)
c.insertText("changed")
dest = M.export_name(d)
M.write_export(w, d, dest)
with open(dest, encoding="utf-8") as f:
    page = f.read()
check(dest.endswith("legacy.html") and "changed" in page and "<script" not in page and d.dirty,
      "HTML export includes unsaved edits and keeps the tab dirty")
from unittest.mock import patch
dest = M.docx_name(d)
with patch.object(w, "choose_export", return_value=dest):
    w.actions["export_docx"]()
with M.zipfile.ZipFile(dest) as archive:
    body = M.ET.fromstring(archive.read("word/document.xml"))
    check(dest.endswith("legacy.docx") and "changed" in "".join(body.itertext()) and d.dirty,
          "Word export includes unsaved edits and keeps the tab dirty")
d.save()
with open(p, "rb") as f:
    check(f.read() == b"caf\xe9\r\nchanged\r\n", "save preserves Windows-1252 and CRLF")

from save_as_checks import save_as_checks
save_as_checks(w, D, check, lambda d: d.editor.insertPlainText("more"))
from files_checks import files_checks, colour_checks
from unittest.mock import patch
from PySide6.QtWidgets import QFileDialog
files_checks(M, w, D, check, lambda d: d.editor.insertPlainText("more"),
             lambda path: patch.object(QFileDialog, "getSaveFileName", lambda *a: (path, "")))
colour_checks(M, w, D, check, lambda d: d.editor.appendPlainText("more"), until,
              lambda d, line, column: [n for a, b, n in d.hl_lines.get(line, []) if a <= column < b])
from single_window_checks import single_window_checks
single_window_checks(w, M, SRC, "qt", D, check, until)
from small_checks import foreign_window_checks
foreign_window_checks(w, M, SRC, D, check, until)
from stdin_checks import stdin_checks


def suggested(d):
    names = []
    with patch.object(QFileDialog, "getSaveFileName", lambda *a: names.append(a[2]) or ("", "")):
        w.ask_save_name(d)
    return names[0]


stdin_checks(w, M, SRC, "qt", D, check, until, js, lambda d, text: QTextCursor(d.editor.document()).insertText(text),
             lambda d: d.editor.undo(), suggested)
from disk_change_checks import disk_change_checks
disk_change_checks(w, D, check, lambda d: d.editor.insertPlainText("more"),
                   lambda d: w.tabs.tabText(w.tabs.indexOf(d.splitter)))
from tabs_checks import news_checks
news_checks(w, D, check, lambda d: d.editor.insertPlainText("more"),
            lambda d: (w.tabs.tabText(w.tabs.indexOf(d.splitter)), w.tabs.tabToolTip(w.tabs.indexOf(d.splitter)),
                       w.tabs.tabBar().accessibleTabName(w.tabs.indexOf(d.splitter))),
            lambda: w.switcher.text().replace("</tr>", "\n"))

# The path becomes writable again before the next poll. Never save the error page.
bad = os.path.join(D, "unreadable.md")
os.mkdir(bad)
d.load(bad)
os.rmdir(bad)
with open(bad, "wb") as f:
    f.write(b"original")
messages, old_message = [], w.message
w.message = messages.append
try:
    d.save()
finally:
    w.message = old_message
with open(bad, "rb") as f:
    check(messages and "won't save over it" in messages[0] and f.read() == b"original",
          "save refuses after a failed load")
d.load(bad)
check(not d.load_failed and d.mtime, "successful reload enables saving again")

def folder_test(w):
    root = os.path.join(D, "sidebar")
    sub = os.path.join(root, "Notes")
    os.makedirs(sub)
    path = os.path.join(sub, "One.txt")
    with open(path, "w") as f:
        f.write("one")
    w.open_argument(root)
    tree = w.folder_tree
    widgets = (tree, w.folder_filter, w.folder_btn, w.folder_refresh)
    check(w.folder_visible and M.load_settings()["last_folder"] == root, "directory argument and saved folder")
    check(sub in w.folder_nodes and path not in w.folder_nodes, "folder starts collapsed and lazy")
    w.expand_branch(w.folder_nodes[sub])
    check(path in w.folder_nodes, "expanding loads children")
    check(all(x.accessibleName() for x in widgets), "folder controls have accessible names")
    count = len(w.docs)
    tree.itemActivated.emit(w.folder_nodes[path], 0)
    doc = w.doc
    check(doc.path == path and len(w.docs) == count + 1, "tree opens a text tab")
    w.select(w.docs[0])
    w.select(doc)
    check(tree.currentItem() == w.folder_nodes[path], "tree follows active tab")
    tree.itemActivated.emit(w.folder_nodes[path], 0)
    check(w.doc is doc and len(w.docs) == count + 1, "tree reuses tab")
    w.folder_filter.setText("absent")
    check(until(lambda: sub not in w.folder_nodes), "folder filter hides unmatched branches")
    w.toggle_folder()
    w.toggle_folder()
    check(path in w.folder_nodes, "sidebar restores folder and reveals active file")
    added = os.path.join(root, "new.md")
    with open(added, "w") as f:
        f.write("# New")
    w.folder_refresh.click()
    check(added in w.folder_nodes, "refresh sees a new file")
    w.fill_recent()
    check(any(root in a.text() for a in w.recent_menu.actions()), "recent folder")
    w.toggle_folder()
    w.close_doc(doc)


def search_test(w):
    from types import SimpleNamespace
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest
    from search_checks import search_checks, search_key_checks, search_scroll_checks
    found = w.search_list

    def look():
        w.folder_check = 0
        w.poll()

    def press(widget, k):
        combination = QKeySequence(k)[0]
        QTest.keyClick(widget, combination.key(), combination.keyboardModifiers())
        pump(0.05)

    ui = SimpleNamespace(rows=lambda: [found.item(n).text() for n in range(found.count())], look=look,
                         selected=lambda d: d.editor.textCursor().selectedText(),
                         activate=lambda n: found.itemActivated.emit(found.item(n)),
                         insert=lambda d, text: QTextCursor(d.editor.document()).insertText(text),
                         enabled=lambda x: x.isEnabled(), refresh=lambda: w.folder_refresh.click(),
                         clean=lambda d: d.editor.document().setModified(False))
    search_checks(w, M, D, check, until, js, ui)

    def lines(d):
        bottom = d.editor.cursorForPosition(d.editor.viewport().rect().bottomLeft())
        return d.editor.firstVisibleBlock().blockNumber(), bottom.blockNumber()
    search_scroll_checks(w, M, D, check, until, js, w.find_entry.setText, lines)
    w.activateWindow()
    pump(0.1)
    search_key_checks(w, D, check, until, press, lambda x: x.hasFocus(), lambda x: x.accessibleName())


def reading_test(w):
    path = os.path.join(D, "reading.md")
    with open(path, "w") as f:
        f.write("# Start\n\n" + "before\n\n" * 80 + "## Middle\n\n" + "after\n\n" * 80)
    from reading_checks import front_checks
    front_checks(w, D, check, until, js)
    w.toggle_outline()
    d = w.open_path(path)
    w.set_editing(True)
    check(until(lambda: d.reading_ready and js(d, "return !!document.getElementById('middle')")), "outline page loaded")
    check(w.outline.count() == 2, "outline lists headings")
    w.outline.itemClicked.emit(w.outline.item(1))
    check(until(lambda: (js(d, "return scrollY") or 0) > 500 and w.section == 1), "outline click jumps and selects section")
    check(d.editor.textCursor().blockNumber() == 162, "outline moves editor caret")
    w.actions["bookmark"]()
    check(M.ReadingHistory().bookmarks[path] == {162: "Middle"}, "bookmark saved to disk")
    w.jump_heading(0)
    check(until(lambda: (js(d, "return scrollY") or 0) < 100), "returned to start")
    w.fill_bookmarks()
    w.bookmark_menu.actions()[1].trigger()
    check(until(lambda: w.caret_line(d) == 162 and (js(d, "return scrollY") or 0) > 500), "bookmark jumps")
    w.actions["bookmark"]()
    check(not M.ReadingHistory().bookmarks.get(path), "bookmark removed")
    w.fill_recent()
    check(w.recent_menu.actions()[0].text() == path, "recent menu newest first")
    w.recent_menu.actions()[-1].trigger()
    check(not w.history_store.recent, "clear recent")
    w.close_doc(d)
    d = w.open_path(path)
    check(until(lambda: d.reading_ready and (js(d, "return scrollY") or 0) > 500), "reading position restored")
    w.close_doc(d)
    d = w.open_path(path, "start")
    check(until(lambda: d.reading_ready and js(d, "return scrollY < 100 && !MD.restore") is True),
          "explicit anchor overrides saved position")
    w.set_editing(True)
    d.editor.appendPlainText("\n### Live")
    check(until(lambda: len(d.headings) == 3 and d.headings[-1][1] == "Live"), "outline updates after editing")
    d.save()
    second = os.path.join(D, "reading-second.md")
    with open(second, "w") as f:
        f.write("# Other")
    other = w.open_path(second)
    check(w.doc is other and w.doc.headings[0][1] == "Other", "outline follows tabs")
    w.select(d)
    w.set_setting("restore_tabs", True)
    w.save_session()
    w.close_doc(other)
    w.close_doc(d)
    w.history_store = M.ReadingHistory()
    check(w.history_store.tabs[-2:] == [path, second] and w.history_store.active == path, "session order and active file")
    check(w.restore_session() and w.doc.path == path, "session reopens active file")
    w.toggle_outline()
    w.close_doc(w.doc)
    w.close_doc(next(tab for tab in w.docs if tab.path == second))
    w.set_setting("restore_tabs", False)

from print_checks import print_checks
from unittest.mock import patch
from PySide6.QtPrintSupport import QPrintDialog
cancel = patch.object(QPrintDialog, "exec", return_value=0)
print_checks(w, D, check, until, js, cancel)
reading_test(w)
folder_test(w)
search_test(w)
if not PART:
    new_reading_test(w)
    comments_test(w)
    page_race_test(w)
    checkbox_test(w)
    leftovers_test(w)
    slideshow_test(w)
    big_edit_test(w)
from qt_checks import qt_checks
qt_checks(w, M, D, check, until, js, pump)
from github_checks import github_checks
github_checks(M, w, D, check, until, js, clipboard)
from page_checks import page_checks, page_frame_checks
page_checks(w, M, D, check, until, js, lambda d, text: d.live_preview(text))
page_frame_checks(w, D, check, until, js, clipboard)

finish()
