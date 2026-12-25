"""Drive the real mdview window (GTK + WebKit) and check scroll sync, preview regex search,
undo across reloads and links, and large-file live preview.

    python3 tests/gui_test.py [src/mdview]

Needs an X11 display. Keyboard tests briefly map dialogs and menus. The remaining checks run offscreen. Files are written to a temporary folder."""
import importlib.util, importlib.machinery, json, os, sys, time, random, tempfile
TMP = tempfile.mkdtemp(prefix="mdview-gui-test-")
os.environ.update(GSETTINGS_BACKEND="memory", GIO_USE_VFS="local", XDG_DATA_HOME=os.path.join(TMP, "data"))
import gi
gi.require_version("Gtk", "3.0"); gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, GLib  # noqa: E402
from gi.repository import Gdk  # noqa: E402  (after Gtk, so it is Gdk 3)
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
os.environ["XDG_CONFIG_HOME"] = os.path.join(TMP, "cfg")   # zoom/theme files stay out of the real config
os.environ["XDG_CACHE_HOME"] = os.path.join(TMP, "cache")  # and rendered chunks out of the real cache
os.environ["MDVIEW_NO_UPDATE_CHECK"] = "1"   # no GitHub requests from tests
loader = importlib.machinery.SourceFileLoader("mdview_app", SRC)
spec = importlib.util.spec_from_loader("mdview_app", loader); M = importlib.util.module_from_spec(spec); loader.exec_module(M)
D = os.path.join(TMP, "docs"); os.makedirs(D, exist_ok=True)
fails = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg); (None if cond else fails.append(msg))
def pump(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        while Gtk.events_pending(): Gtk.main_iteration_do(False)
        time.sleep(0.01)
def until(fn, sec=10):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if fn(): return True
        pump(0.05)
    return False
def js(d, code):
    box = []
    def cb(view, res, _):
        try: box.append(view.run_javascript_finish(res).get_js_value().to_string())
        except Exception as e: box.append("ERR " + str(e))
    d.view.run_javascript("JSON.stringify((function(){" + code + "})())", None, cb, None)
    until(lambda: box, 10)
    v = box[0] if box else "null"
    try: return json.loads(v)
    except ValueError: return v
def text_of(d): return d.buffer.get_text(*d.buffer.get_bounds(), True)

NESTED = """# Title

Intro paragraph.

> A quote
>
> ## Heading in quote
>
> - list in quote
> - second

1. First item

   continued para in item (3 spaces)

2. Second item
    - nested a
    - nested b

<div class="note">
raw <b>html</b>

with a blank line
</div>

| a | b |
|---|---|
| 1 | 2 |

""" + "\n\n".join(f"Paragraph {i} foo fooo bar." for i in range(80)) + "\n\n## End\n\nlast\n"

def main_test(w):
    # ---------- 1. scroll sync on a document with nested blocks and raw HTML
    p1 = os.path.join(D, "nested.md"); open(p1, "w").write(NESTED)
    d = w.open_path(p1); w.edit_btn.set_active(True); pump(1.5)
    until(lambda: js(d, "return mdAnchors().length") not in (None, 0, "null"))
    n = js(d, "return mdAnchors().length")
    lines = js(d, "return mdAnchors().map(a=>a[0])")
    check(isinstance(n, int) and n > 80, f"anchors on nested doc: {n}")
    src = NESTED.split("\n")
    qh = src.index("> ## Heading in quote"); nb = src.index("    - nested b"); para = src.index("Paragraph 40 foo fooo bar.")
    check(qh in lines and nb in lines and para in lines, f"heading in quote (line {qh}), nested item ({nb}) and paragraph ({para}) are anchors")
    # scroll the editor so that 'Paragraph 40' is at the top: the preview should put that paragraph at the top
    buf = d.buffer; itl = buf.get_iter_at_line(para); itl = itl[1] if isinstance(itl, tuple) else itl
    y, h = d.editor.get_line_yrange(itl)
    d.editor_sw.get_vadjustment().set_value(y); pump(0.8)
    off = js(d, "var ps=[...document.querySelectorAll('p')].filter(p=>p.textContent.startsWith('Paragraph 40 ')); return ps[0].getBoundingClientRect().top")
    check(isinstance(off, (int, float)) and abs(off) < 30, f"editor->preview sync lands on the paragraph (offset {off}px)")
    # and the other way: scroll preview to the quote heading, the editor should follow to that line
    d.editor_sw.get_vadjustment().set_value(0); pump(0.6)
    js(d, "var h=[...document.querySelectorAll('h2')].find(e=>e.textContent==='Heading in quote'); window.scrollTo(0, h.getBoundingClientRect().top + scrollY); return 1")
    pump(0.8)
    top = d.top_line()
    check(abs(top - qh) < 1.5, f"preview->editor sync lands on the quote heading (line {top:.2f}, want {qh})")

    # ---------- 2. regex search in the preview
    w.edit_btn.set_active(False); pump(0.3)
    w.open_find(); w.regex_chk.set_active(True)
    w.find_entry.set_text(r"Paragraph (?P<n>\d)5 fo+"); pump(0.8)
    marks = js(d, "return document.querySelectorAll('mark.mdfind').length")
    check(marks == 7, f"regex marks in preview: {marks} (want 7: 15, 25 ... 75)")
    check(w.count_lbl.get_text().endswith("of 7"), f"count label: {w.count_lbl.get_text()!r}")
    cur1 = js(d, "return MDF.cur"); w.find_step(False); pump(0.3); cur2 = js(d, "return MDF.cur")
    check(cur2 == (cur1 + 1) % 7, f"F3 steps to the next match ({cur1} -> {cur2})")
    w.find_entry.set_text(r"(?i)PARAGRAPH 7\d\Z|^last$"); pump(0.6)
    check(w.count_lbl.get_text().endswith("of 1"), f"\\Z / (?i) / ^$ translated: {w.count_lbl.get_text()!r}")
    w.find_entry.set_text("(?x) Paragraph \\  7 \\d   # a comment\n  \\ fo+"); pump(0.6)
    check(w.count_lbl.get_text().endswith("of 10"), f"verbose regex works in the preview: {w.count_lbl.get_text()!r}")
    w.find_entry.set_text(r"(unclosed"); pump(0.4)
    check(w.count_lbl.get_text() == "Invalid regex", f"bad regex reported: {w.count_lbl.get_text()!r}")
    w.find_entry.set_text(r"fooo"); pump(0.5)
    before = js(d, "return document.querySelectorAll('mark.mdfind').length")
    w.close_find(); pump(0.3)
    after = js(d, "return document.querySelectorAll('mark.mdfind').length + '/' + document.querySelector('article').textContent.includes('Paragraph 3 foo fooo bar.')")
    check(before == 80 and after == "0/true", f"closing the find bar removes marks cleanly ({before} -> {after})")
    w.regex_chk.set_active(False)
    # plain text uses the same <mark> highlights, with regex characters taken literally
    w.open_find(); w.find_entry.set_text("fooo"); pump(0.6)
    n_plain = js(d, "return document.querySelectorAll('mark.mdfind').length")
    cur_bg = js(d, "var m=document.querySelector('mark.mdfind.cur'); return m ? getComputedStyle(m).backgroundColor : ''")
    check(n_plain == 80 and w.count_lbl.get_text().endswith("of 80") and cur_bg == "rgb(255, 122, 0)",
          f"plain search marks matches ({n_plain}, {w.count_lbl.get_text()!r}, current {cur_bg})")
    w.find_entry.set_text("fo+"); pump(0.5)
    check(w.count_lbl.get_text() == "No results", f"plain search is literal: {w.count_lbl.get_text()!r}")
    w.close_find(); pump(0.3)
    # editor: the current match gets its own colour (the selection is faint while the Find box has focus)
    w.edit_btn.set_active(True); pump(0.3)
    w.open_find(); w.find_entry.set_text("fooo"); pump(0.4)
    a, b = d.buffer.get_selection_bounds()
    check(a.has_tag(d.cur_tag) and d.buffer.get_text(a, b, True) == "fooo", "editor marks the current match")
    w.close_find(); pump(0.2)
    check(not d.buffer.get_start_iter().forward_to_tag_toggle(d.cur_tag), "closing find clears the current-match colour")

    # ---------- 3. reload from disk keeps undo
    w.edit_btn.set_active(True); pump(0.3)
    orig = text_of(d)
    open(p1, "w").write(NESTED.replace("Intro paragraph.", "Intro paragraph, changed on disk."))
    os.utime(p1, (time.time() + 5, time.time() + 5)); pump(1.6)   # poll() runs every second
    check("changed on disk" in text_of(d), "file change on disk reloaded into the editor")
    check(not d.dirty, "reloaded doc is clean")
    sy = js(d, "return document.querySelector('article').textContent.includes('changed on disk')")
    check(sy is True, "preview updated in place")
    w.history(False) if d.editor.has_focus() else d.step_history(True)
    check(text_of(d) == orig and d.dirty, "Ctrl+Z after reload brings back the previous text (and marks it unsaved)")
    d.step_history(False)
    check("changed on disk" in text_of(d) and not d.dirty, "Ctrl+Y returns to the disk version, clean again")

    # ---------- 4. undo history survives following a link and coming back
    p2 = os.path.join(D, "other.md"); open(p2, "w").write("# Other\n\nback\n")
    buf.insert(buf.get_end_iter(), "\ntyped before leaving\n"); pump(0.4)
    d.save(); pump(0.3)
    d.navigate(p2); pump(0.6)
    check(d.path == p2 and not d.hist.undo, "followed a link to other.md (fresh history)")
    d.go(True); pump(0.6)
    check(d.path == p1 and "typed before leaving" in text_of(d), "back to nested.md")
    d.step_history(True)
    check("typed before leaving" not in text_of(d), "undo still works after Back")
    d.step_history(False)
    check("typed before leaving" in text_of(d) and not d.dirty, "redo, clean again")

    # ---------- 4b. undo history survives closing the tab (Ctrl+Shift+T reopens it)
    from unittest.mock import Mock
    data = Mock()
    data.get_uris.return_value = [GLib.filename_to_uri(p2, None)]
    count = len(w.docs)
    check(not d.view.drag_dest_get_target_list(), "WebKit leaves file drops to the window")
    w.on_drop(w, None, 0, 0, data, 0, 0); pump(0.4)
    other = w.doc
    check(len(w.docs) == count + 1 and other.path == p2 and d.path == p1, "drop opens another tab")
    w.select(d)
    w.on_drop(w, None, 0, 0, data, 0, 0)
    check(w.doc is other and len(w.docs) == count + 1, "drop selects an existing tab")
    w.close_doc(d); pump(0.3)
    check(d not in w.docs and w.closed_paths[-1] == p1, "closed nested.md")
    d = w.reopen_closed(); pump(0.8)
    check(d is not None and d.path == p1 and d.hist.undo, "Ctrl+Shift+T reopened nested.md with its undo history")
    buf = d.buffer
    d.step_history(True)
    check("typed before leaving" not in text_of(d), "undo works in the reopened tab")
    d.step_history(False)
    w.close_doc(other); pump(0.2)

    # ---------- 5. large file: live preview, colouring and line-accurate sync while editing
    random.seed(3)
    parts = []
    for i in range(12000):
        k = i % 9
        if k == 0: parts.append(f"## Section {i}")
        elif k == 3: parts.append(f"> quoted {i} text\n> more")
        elif k == 5: parts.append(f"- item {i}\n- item {i}b")
        elif k == 7: parts.append(f"```\ncode {i} *not italic*\n```")
        else: parts.append(f"Para {i} with **bold** and a [link](x.md) " + "lorem ipsum dolor " * 6)
    big = "\n\n".join(parts) + "\n\n[x]: http://example.com\n"
    p3 = os.path.join(D, "big.md"); open(p3, "w").write(big)
    check(len(big) > M.LARGE_CHARS, f"big file is {len(big)//1024} KB")
    d3 = w.open_path(p3)
    check(until(lambda: not d3.streaming, 60), "large file streamed in")
    nsec = js(d3, "return document.querySelectorAll('section.mdchunk').length")
    check(nsec == len(d3.chunks) and nsec > 3, f"{nsec} chunk sections on the page")
    w.edit_btn.set_active(True); pump(1.0)
    an = js(d3, "return mdAnchors().length")
    check(isinstance(an, int) and an > 12000, f"large file has line anchors: {an}")
    # jump the editor to the middle and type there
    target = big.split("\n").index("## Section 4500")
    itl = d3.buffer.get_iter_at_line(target); itl = itl[1] if isinstance(itl, tuple) else itl
    for _ in range(2):   # GTK only estimates the height of lines it has not laid out yet: jump again
        y, h = d3.editor.get_line_yrange(itl); d3.editor_sw.get_vadjustment().set_value(y); pump(1.0)
    check(abs(d3.top_line() - target) < 1, f"editor is at line {d3.top_line():.1f}")
    off = js(d3, "var h=[...document.querySelectorAll('h2')].find(e=>e.textContent==='Section 4500'); return h.getBoundingClientRect().top")
    check(isinstance(off, (int, float)) and abs(off) < 40, f"large file: editor->preview sync on Section 4500 (offset {off}px)")
    tags = [t.get_property("name") for t in itl.get_tags()]
    check("md-h" in tags, f"large file: visible heading is coloured ({tags})")
    end_it = d3.buffer.get_iter_at_line(target); end_it = end_it[1] if isinstance(end_it, tuple) else end_it
    end_it.forward_to_line_end()
    gen0 = d3.render_gen
    d3.buffer.insert(end_it, " EDITED-LIVE")
    check(until(lambda: js(d3, "return document.querySelector('article').textContent.includes('Section 4500 EDITED-LIVE')") is True, 10),
          "large file: live preview shows the edit")
    check(d3.render_gen == gen0 + 1, "only one incremental render ran")
    check("\n".join(d3.chunks) == text_of(d3), "chunk state matches the editor text")
    nsec2 = js(d3, "return document.querySelectorAll('section.mdchunk').length")
    check(nsec2 == len(d3.chunks), f"sections still match chunks ({nsec2})")
    # an edit near the top shifts lines: sync must still land on Section 4500
    top_it = d3.buffer.get_start_iter(); d3.buffer.insert(top_it, "new line 1\n\nnew line 2\n\n")
    pump(1.5)
    target += 4
    itl = d3.buffer.get_iter_at_line(target); itl = itl[1] if isinstance(itl, tuple) else itl
    y, h = d3.editor.get_line_yrange(itl); d3.editor_sw.get_vadjustment().set_value(y + 1); pump(0.6)
    d3.editor_sw.get_vadjustment().set_value(y); pump(1.0)
    off = js(d3, "var h=[...document.querySelectorAll('h2')].find(e=>e.textContent.startsWith('Section 4500')); return h.getBoundingClientRect().top")
    check(isinstance(off, (int, float)) and abs(off) < 40, f"large file: sync after lines shifted (offset {off}px)")
    d3.buffer.insert(d3.buffer.get_start_iter(), "see [the ref][x]\n\n")
    check(until(lambda: js(d3, "return !!document.querySelector('a[href=\"http://example.com\"]')") is True, 10),
          "large file: reference link resolves against a definition in the last chunk")
    calls, real_render = [], M.render_chunk
    M.render_chunk = lambda *a: calls.append(1) or real_render(*a)
    endi = d3.buffer.get_end_iter(); starti = endi.copy(); starti.backward_line(); starti.backward_line()
    tail = d3.buffer.get_text(starti, endi, True)
    d3.buffer.delete(starti, endi); d3.buffer.insert(d3.buffer.get_end_iter(), tail.replace("example.com", "changed.example"))
    check(until(lambda: js(d3, "return !!document.querySelector('a[href=\"http://changed.example\"]')") is True, 15),
          "large file: changing the definition updates the link in the first chunk")
    M.render_chunk = real_render
    check(len(calls) == 2, f"only the chunks using the definition were rendered again ({len(calls)} of {len(d3.chunks)})")
    t0 = time.monotonic(); d3.save(); pump(0.2)
    check(time.monotonic() - t0 < 1.0, "large file: saving does not re-render everything")
    # reload of a large file from disk: undoable, preview updated
    disk = open(p3).read().replace("## Section 9", "## Section 9 FROM-DISK", 1)
    open(p3, "w").write(disk); os.utime(p3, (time.time() + 9, time.time() + 9))
    check(until(lambda: "FROM-DISK" in text_of(d3), 5), "large file reloaded from disk")
    check(until(lambda: js(d3, "return document.querySelector('article').textContent.includes('FROM-DISK')") is True, 10), "large preview updated from disk")
    d3.step_history(True)
    check("FROM-DISK" not in text_of(d3), "large file: Ctrl+Z undoes the reload")

def prefs_test(w):
    """Menu items: Preferences (applied live and saved), Keyboard Shortcuts, About, Check for Updates."""
    from gi.repository import Pango
    buttons = [b for row in w.findbar.get_children() for b in row.get_children()
               if isinstance(b, Gtk.Button) and b.get_label() in ("▲", "▼", "✕")]
    buttons += [w.back_btn, w.fwd_btn, w.update_btn, w.menu.get_attach_widget()]
    check(len(buttons) == 7 and all(b.get_accessible().get_name() and b.get_tooltip_text()
                                    for b in buttons), "glyph buttons have accessible names and tooltips")
    check(any(x.get_label() == "Open from GitHub…" for x in w.menu.get_children()) and {"open_folder", "save", "save_as", "export", "export_docx", "print", "export_pdf"} <= w.menu_keys.keys(), "menu has its items")
    w.show_preferences(); pump(0.2)
    check(w.prefs is not None and w.prefs.get_visible(), "preferences window opens")
    d = w.doc
    w.set_setting("preview_width", "wide")   # often while the first page still loads: it has to get it, too
    check(until(lambda: d.reading_ready), "page loaded")
    check(until(lambda: js(d, "return document.documentElement.getAttribute('data-width')") == "wide"), "preview width applied live")
    check(js(d, "return getComputedStyle(document.querySelector('article')).maxWidth") == "1200px", "wide preview is 1200px")
    check(M.load_settings()["preview_width"] == "wide", "setting saved to settings.json")
    w.set_setting("wrap", False)
    check(d.editor.get_wrap_mode() == Gtk.WrapMode.NONE, "wrap off")
    w.set_setting("editor_font", "DejaVu Sans Mono"); w.set_setting("editor_size", 15); pump(0.2)
    fd = d.editor.get_style_context().get_property("font", Gtk.StateFlags.NORMAL)
    check(fd.get_family() == "DejaVu Sans Mono" and abs(fd.get_size() / Pango.SCALE - 15 * w.zoom) < 0.6,
          f"editor font applied ({fd.get_family()} {fd.get_size() / Pango.SCALE})")
    w.prefs_theme.set_active_id("dark"); pump(0.1)
    check(w.theme == "dark" and M.load_theme() == "dark", "theme set from preferences")
    w.cycle_theme(); pump(0.1)
    check(w.prefs_theme.get_active_id() == "auto", "Ctrl+D keeps the preferences theme box in step")
    w.prefs.destroy(); pump(0.1)
    check(w.prefs is None, "preferences window closes")
    w.set_setting("open_in_edit", True)
    p = os.path.join(D, "open-in-edit.md"); open(p, "w").write("# hi\n")
    w.open_path(p); pump(0.2)
    check(w.doc.path == os.path.realpath(p) and w.edit_btn.get_active(), "open in edit mode")
    w.set_setting("open_in_edit", False)
    shortcuts_test(w)
    seen = []
    Gtk.AboutDialog.run = lambda self: seen.append((self.get_version(), self.get_comments())) or 0
    w.show_about()
    check(seen and seen[0][0] == M.VERSION and "WebKitGTK" in seen[0][1], "about dialog shows version and libraries")
    msgs = []
    w.info = lambda t, s="": msgs.append(t)
    real = M.fetch_release
    M.fetch_release = lambda timeout=15: {"version": M.VERSION, "notes": "", "page": "", "download": None}
    w.check_updates_now()
    check(until(lambda: msgs, 5) and msgs[0] == "mdview is up to date", "check for updates: up to date")
    M.fetch_release = real
    for k, v in M.DEFAULT_SETTINGS.items():
        w.set_setting(k, v)

def shortcuts_test(w):
    """Keyboard Shortcuts window: change, clash, refuse, remove, reset; keys reach the actions through on_key_press."""
    from types import SimpleNamespace
    C, S, A = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK, Gdk.ModifierType.MOD1_MASK

    def press(keyval, state=0):
        return w.on_key_press(w, SimpleNamespace(keyval=keyval, state=state, is_modifier=False, hardware_keycode=0, group=0))

    calls = []
    real = dict(w.actions)
    for aid in w.actions:
        w.actions[aid] = lambda aid=aid: calls.append(aid)
    for kv, st, want in ((Gdk.KEY_s, C, "save"), (Gdk.KEY_S, C, "save"), (Gdk.KEY_T, C | S, "reopen_tab"),
                         (Gdk.KEY_question, C | S, "shortcuts"), (Gdk.KEY_slash, C, "shortcuts"), (Gdk.KEY_F1, 0, "shortcuts"),
                         (Gdk.KEY_plus, C | S, "zoom_in"), (Gdk.KEY_KP_Add, C, "zoom_in"), (Gdk.KEY_equal, C, "zoom_in"),
                         (Gdk.KEY_KP_Subtract, C, "zoom_out"), (Gdk.KEY_F3, S, "find_prev"), (Gdk.KEY_Page_Down, C, "next_tab"),
                         (Gdk.KEY_Left, A, "back"), (Gdk.KEY_comma, C, "preferences")):
        calls.clear()
        handled = press(kv, st)
        check(handled and calls == [want], f"key {Gdk.keyval_name(kv)} (state {int(st)}) runs {want} ({calls})")
    calls.clear()
    check(not press(Gdk.KEY_k, C) and not calls, "an unbound key is left to the focused widget")
    check(not press(Gdk.KEY_s, 0) and not calls, "plain letters are never shortcuts")

    w.show_shortcuts(); pump(0.1)
    check(w.keys_buttons["reopen_tab"].get_label() == "Ctrl+Shift+T", "shortcuts window lists the keys")
    fixed = [c.get_text() for c in w.keys_grid.get_children() if isinstance(c, Gtk.Label)]
    check("Ctrl+Tab / Ctrl+Shift+Tab" in fixed, "fixed shortcuts are listed too")
    w.start_capture("replace")
    check(w.keys_buttons["replace"].get_label() == "Press a shortcut...", "clicking a shortcut listens for a key")
    w.capture_key("Ctrl+Shift+J")
    check(w.settings["shortcuts"] == {"replace": ["Ctrl+Shift+J"]} and M.load_settings()["shortcuts"] == {"replace": ["Ctrl+Shift+J"]},
          "new shortcut saved")
    check(w.keys_buttons["replace"].get_label() == "Ctrl+Shift+J", "window shows the new key")
    calls.clear(); press(Gdk.KEY_J, C | S); press(Gdk.KEY_h, C)
    check(calls == ["replace"], f"new key works at once and the old one is gone ({calls})")
    w.start_capture("find")
    w.capture_key("Ctrl+Shift+J")
    check(w.settings["shortcuts"] == {"find": ["Ctrl+Shift+J"], "replace": []} and "Taken from" in w.keys_status.get_text(),
          "a key in use moves to the new action, and the window says so")
    w.start_capture("save")
    w.capture_key("K")
    check(w.capturing == "save" and "Ctrl or Alt" in w.keys_status.get_text(), "a plain letter is refused, still listening")
    w.capture_key("Ctrl+Z")
    check(w.capturing == "save" and "undo" in w.keys_status.get_text(), "a reserved key is refused")
    w.capture_key(None)
    check(w.capturing is None and w.keys_buttons["save"].get_label() == "Ctrl+S", "Esc cancels")
    w.start_capture("quit")
    w.capture_key("")
    check(w.settings["shortcuts"].get("quit") == [] and w.keys_buttons["quit"].get_label() == "None", "Backspace removes a shortcut")
    w.start_capture("shortcuts")
    w.capture_key("Ctrl+K")
    check(w.menu_keys["shortcuts"].get_child().get_accel()[0] == Gdk.KEY_k, "menu shows the new key")
    w.start_capture("edit")
    w.capture_key("Alt+E")
    check(w.edit_btn.get_tooltip_text().endswith("(Alt+E)"), f"tooltip shows the new key ({w.edit_btn.get_tooltip_text()})")
    w.set_action_keys("edit", M.default_keys("edit"))
    check("edit" not in w.settings["shortcuts"], "back to the default is not stored")
    w.reset_shortcuts()
    check(w.settings["shortcuts"] == {} and M.load_settings()["shortcuts"] == {} and w.keys_buttons["find"].get_label() == "Ctrl+F",
          "Reset All")
    calls.clear(); press(Gdk.KEY_q, C)
    check(calls == ["quit"], "defaults work again after Reset All")
    w.actions.update(real)
    ev = SimpleNamespace(keyval=Gdk.KEY_Escape, state=0, is_modifier=False, hardware_keycode=0, group=0)
    w.on_shortcuts_key(w.keys_win, ev); pump(0.1)
    check(w.keys_win is None, "Esc closes the shortcuts window")


def update_test(w):
    """Download and install (Linux .deb): download a fake release, check it, run a stand-in for pkexec apt-get."""
    import hashlib
    data = b"pretend .deb " * 5000
    src = os.path.join(TMP, "fake.deb"); open(src, "wb").write(data)
    rel = {"version": "99.0.0", "download": "file://" + src, "name": "mdview_99.0.0_all.deb", "size": len(data),
           "sha256": hashlib.sha256(data).hexdigest(), "page": "", "notes": ""}
    real_kind, real_cmd = M.update_kind, M.install_command
    M.update_kind = lambda: "deb"
    asks, msgs, infos, restarts = [], [], [], []
    w.ask = lambda *a: asks.append(a) or True
    w.message = lambda t: msgs.append(t)
    w.info = lambda t, s="": infos.append((t, s))
    w.restart_into = lambda src: restarts.append(src)
    try:
        check(M.can_install(rel), "a .deb release can be installed by this copy")
        ran = []
        M.install_command = lambda path, kind: ran.append((path, kind)) or [sys.executable, "-c", "pass"]
        w.release = rel; w.sync_update_btn()
        w.install_release(rel)
        check(w.installing is not None, "progress window shown")
        check(until(lambda: asks, 15), "installed: asks to restart")
        check(ran and open(ran[0][0], "rb").read() == data and ran[0][1] == "deb", "the checked download was installed")
        check(restarts == [M.DEB_PATH], "restart runs the installed app")
        check(w.installing is None and not w.update_btn.get_visible(), "progress closed, update button hidden")
        M.install_command = lambda path, kind: [sys.executable, "-c", "import sys; sys.stderr.write('E: dpkg lock'); sys.exit(100)"]
        w.install_release(rel)
        check(until(lambda: msgs, 15) and "E: dpkg lock" in msgs[-1] and "sudo apt install" in msgs[-1],
              "a failed install shows apt's error and the manual command")
        M.install_command = lambda path, kind: [sys.executable, "-c", "import sys; sys.exit(126)"]
        w.install_release(rel)
        check(until(lambda: infos, 15) and "not installed" in infos[-1][0], "closing the password dialog is reported")
        n = len(msgs)
        w.install_release(dict(rel, sha256="0" * 64))
        check(until(lambda: len(msgs) > n, 15) and "damaged" in msgs[-1], "a damaged download is not installed")
    finally:
        M.update_kind, M.install_command = real_kind, real_cmd
        for k in ("ask", "message", "info", "restart_into"):
            w.__dict__.pop(k, None)

HOSTILE = """# Safe page

<script>document.title = 'PWNED-script';</script>

<img src="missing.png" onerror="document.title = 'PWNED-onerror'">

<meta http-equiv="refresh" content="0;url=https://example.invalid/refresh">

<a id="jslink" href="javascript:document.title='PWNED-js'">js link</a>

<iframe src="data:text/html,<script>top.location='https://example.invalid/frame'</script>"></iframe>

[web](https://example.invalid/web) [script](run.sh) [steam](steam://run/1) [other](other2.md)

```python
x = 1
```
"""

def doc_files_test(w):
    p = os.path.join(D, "legacy.md")
    with open(p, "wb") as f:
        f.write(b"caf\xe9\r\nline2\r\n")
    w.open_path(p)
    d = w.doc
    buf = d.buffer
    buf.delete(buf.get_iter_at_line(1), buf.get_iter_at_line(2))
    buf.insert(buf.get_end_iter(), "changed\n")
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
    save_as_checks(w, D, check, lambda d: d.buffer.insert(d.buffer.get_end_iter(), "more"))
    from files_checks import files_checks, colour_checks
    from unittest.mock import patch
    files_checks(M, w, D, check, lambda d: d.buffer.insert(d.buffer.get_end_iter(), "more"), lambda path: patch.multiple(
        Gtk.FileChooserDialog, run=lambda dlg: Gtk.ResponseType.OK, get_filename=lambda dlg: path, create=True))
    colour_checks(M, w, D, check, lambda d: d.buffer.insert(d.buffer.get_end_iter(), "more"), until, lambda d, line, column: [
        t.get_property("name") for t in d.buffer.get_iter_at_offset(
            sum(len(x) + 1 for x in d.text().split("\n")[:line]) + column).get_tags()])
    from single_window_checks import single_window_checks
    single_window_checks(w, M, SRC, "gtk", D, check, until)
    from stdin_checks import stdin_checks

    def suggested(d):
        names = []

        def run(dlg):
            until(dlg.get_current_folder)   # it opens the folder in the background
            names.append(os.path.join(dlg.get_current_folder() or "", dlg.get_current_name()))
            return Gtk.ResponseType.CANCEL
        with patch.object(Gtk.FileChooserDialog, "run", run, create=True):
            w.ask_save_name(d)
        return names[0]
    stdin_checks(w, M, SRC, "gtk", D, check, until, js, lambda d, text: d.buffer.insert(d.buffer.get_start_iter(), text),
                 lambda d: d.step_history(True), suggested)
    from disk_change_checks import disk_change_checks
    disk_change_checks(w, D, check, lambda d: d.buffer.insert(d.buffer.get_end_iter(), "more"),
                       lambda d: d.tab_label.get_text())
    from tabs_checks import news_checks
    news_checks(w, D, check, lambda d: d.buffer.insert(d.buffer.get_end_iter(), "more"),
                lambda d: (d.tab_label.get_text(), d.tab_box.get_tooltip_text(),
                           w.notebook.get_accessible().ref_accessible_child(w.notebook.page_num(d.paned)).get_name()),
                lambda: "\n".join(row.get_text() for row in w.switcher.get_children()))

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

    # Replacing a page that is still loading: WebKit sends a non-click navigation back to the first file,
    # which used to bounce between the two files forever.
    first, second = os.path.join(D, "race-a.md"), os.path.join(D, "race-b.md")
    open(first, "w").write("# A\n"); open(second, "w").write("# B\n")
    r = w.open_path(first)
    r.load(second)
    switches, old_navigate = [], r.navigate
    r.navigate = lambda *a: switches.append(a)
    pump(1.5)
    r.navigate = old_navigate
    check(not switches and r.path == second, "a load replacing a loading page doesn't bounce back: %d" % len(switches))
    w.close_doc(r)


def safety_test(w):
    """A document's own scripts don't run; links only open other apps when clicked, and non-web ones ask first."""
    p = os.path.join(D, "hostile.md"); open(p, "w").write(HOSTILE)
    p2 = os.path.join(D, "other2.md"); open(p2, "w").write("# Other two\n")
    open(os.path.join(D, "run.sh"), "w").write("echo hi\n")
    opened, asks, answer = [], [], [False]
    w.open_uri = lambda uri: opened.append(uri)
    w.ask = lambda *a: asks.append(a) or answer[0]
    from gi.repository import Gio
    real_launch = Gio.AppInfo.launch_default_for_uri   # never start real apps, even if a path bypasses open_uri
    Gio.AppInfo.launch_default_for_uri = staticmethod(lambda uri, ctx=None: opened.append(uri) or True)
    try:
        w.open_path(p); d = w.doc
        check(until(lambda: js(d, "var h=document.querySelector('h1');return h&&h.textContent") == "Safe page"),
              "safety: hostile page rendered")
        pump(1.5)   # time for the refresh, the onerror and the frame
        title = js(d, "return document.title")
        check(title == "hostile.md", "safety: the document's script, onerror and frame did not run (title %r)" % title)
        check(js(d, "return !!document.querySelector('.btn-copy')") is True, "safety: mdview's own script still runs")
        check(opened == [] and asks == [], "safety: nothing opened without a click (refresh, frame): %r" % opened)
        click = lambda sel: js(d, "document.querySelector('%s').click(); return 1" % sel)
        click('a[href="https://example.invalid/web"]')
        check(until(lambda: opened, 5) and opened == ["https://example.invalid/web"] and not asks,
              "safety: a clicked web link opens without asking")
        click('a[href="run.sh"]')
        check(until(lambda: asks, 5) and len(opened) == 1, "safety: a link to a local script asks first; Cancel opens nothing")
        check(asks and "run.sh" in asks[0][1], "safety: the question names the file")
        answer[0] = True
        click('a[href="steam://run/1"]')
        check(until(lambda: len(opened) == 2, 5) and len(asks) == 2 and opened[1] == "steam://run/1",
              "safety: another app's link asks; Open hands it over")
        click('#jslink'); pump(0.5)
        check(len(opened) == 2 and len(asks) == 2 and js(d, "return document.title") == "hostile.md",
              "safety: a javascript: link does nothing")
        d.buffer.set_text(HOSTILE.replace("missing.png", "missing2.png")); d.live_preview(); pump(1.0)
        check(js(d, "return document.title") == "hostile.md", "safety: live preview doesn't run inline handlers either")
        d.dirty = False
        click('a[href="other2.md"]')
        check(until(lambda: d.path == p2, 5) and len(opened) == 2, "safety: a clicked .md link still opens in the tab")
    finally:
        Gio.AppInfo.launch_default_for_uri = real_launch
        for k in ("open_uri", "ask"):
            w.__dict__.pop(k, None)

MATH = """# Math

Euler: $e^{i\\pi} + 1 = 0$ and costs $5 and $10.

$$
\\sum_{i=1}^{n} i = \\frac{n(n+1)}{2}
$$

```math
a_1 + b_2
```

Broken: $\\frac{1$ ok.
"""

def math_test(w):
    """Math renders with KaTeX (loaded on demand), also when live preview adds it, and bad TeX shows as text."""
    p = os.path.join(D, "math.md"); open(p, "w").write("# Math\n\nNo math yet.\n")
    w.open_path(p); d = w.doc
    check(until(lambda: js(d, "var h=document.querySelector('h1');return h&&h.textContent") == "Math"), "math: page loaded")
    check(js(d, "return !!window.katex") is False, "math: KaTeX not loaded for a page without math")
    d.buffer.set_text(MATH); d.live_preview()
    check(until(lambda: js(d, "return document.querySelectorAll('.katex').length") == 3, 10),
          "math: live preview renders inline, $$ and ```math with KaTeX (%r)" % js(d, "return document.querySelectorAll('.katex').length"))
    check(js(d, "return document.querySelectorAll('.katex-display').length") == 2, "math: two display formulas")
    check(js(d, "var e=document.querySelector('.katex-error');return e&&e.textContent") == "\\frac{1",
          "math: broken TeX shows its source (in red)")
    check("costs $5 and $10" in js(d, "return document.querySelector('article').textContent"), "math: dollar amounts stay text")
    w.open_path(p); open(p, "w").write(MATH); d.dirty = False
    d.reload(MATH)
    fonts = js(d, "var f=0;document.fonts.forEach(function(x){if(x.family.indexOf('KaTeX')>=0&&x.status==='loaded')f++});return f")
    check(isinstance(fonts, int) and fonts > 0, "math: KaTeX fonts load (%r)" % fonts)
    d.dirty = False

MERMAID = ("# Diagrams\n\n```mermaid\ngraph TD\n  Start --> Finish\n```\n\n"
           "```mermaid\ngraph TD\n  A -->\n```\n\nAfter Start.\n")

def mermaid_test(w):
    """Mermaid diagrams render (library loaded on demand), a broken one shows its source and the error,
    find skips the SVG's style and text, and a theme change redraws them."""
    p = os.path.join(D, "mermaid.md"); open(p, "w").write("# Mermaid\n\nNo diagram yet.\n")
    w.open_path(p); d = w.doc
    check(until(lambda: js(d, "var h=document.querySelector('h1');return h&&h.textContent") == "Mermaid"), "mermaid: page loaded")
    check(js(d, "return !!mdLib('mermaid') || typeof mdLib") == "function",
          "mermaid: library not loaded for a page without diagrams (its '# Mermaid' heading is window.mermaid)")
    d.buffer.set_text(MERMAID); d.live_preview()
    check(until(lambda: js(d, "return document.querySelectorAll('.mermaid-block svg').length") == 1, 20),
          "mermaid: live preview draws the diagram (%r)" % js(d, "return document.querySelectorAll('.mermaid-block svg').length"))
    check(until(lambda: js(d, "return document.querySelectorAll('.mermaid-error').length") == 1, 10),
          "mermaid: the broken diagram is marked as an error")
    err = js(d, "var e=document.querySelector('.mermaid-error');return e&&e.textContent") or ""
    check(err.startswith("graph TD\n  A -->") and js(d, "return !!document.querySelector('.mermaid-error .mermaid-msg')"),
          "mermaid: broken diagram keeps its source plus a message (%r)" % err[:80])
    check("Finish" in (js(d, "return document.querySelector('.mermaid-block svg').textContent") or ""), "mermaid: labels drawn")
    check(js(d, "return document.querySelectorAll('body > svg, body > div[id^=dmdmm]').length") == 0,
          "mermaid: no leftover render elements outside the article")
    h = js(d, "return document.querySelector('.mermaid-block').getBoundingClientRect().height")
    check(isinstance(h, (int, float)) and h > 40, "mermaid: diagram has a height (%r)" % h)
    js(d, "mdFind('Start', 'i', 100); return 1")
    n = js(d, "return document.querySelectorAll('mark.mdfind').length")
    inside = js(d, "return document.querySelectorAll('svg text mark, svg style mark').length")
    check(n >= 1 and inside == 0, "mermaid: find works and leaves SVG text/style alone (%r, %r)" % (n, inside))
    js(d, "mdFindClear(true); return 1")
    before = js(d, "return document.querySelector('.mermaid-block svg').outerHTML.length")
    d.buffer.set_text(MERMAID + "\nMore text.\n"); d.live_preview()
    check(until(lambda: "More text" in (js(d, "return document.querySelector('article').textContent") or "")),
          "mermaid: edit re-rendered")
    check(js(d, "return !!document.querySelector('.mermaid-block svg')"), "mermaid: cached SVG shown straight away after an edit")
    old = w.theme
    w.set_theme("dark" if old != "dark" else "light")
    check(until(lambda: js(d, "return MDMM.theme") == ("dark" if old != "dark" else "default"), 10),
          "mermaid: theme change redraws (%r)" % js(d, "return MDMM.theme"))
    check(until(lambda: js(d, "return document.querySelectorAll('.mermaid-block svg').length") == 1, 10),
          "mermaid: redrawn diagram present")
    w.set_theme(old)
    d.dirty = False

def new_reading_test(w):
    from reading_change_checks import change_checks, same_file_link_checks, wiki_checks, folder_watch_checks
    insert_top = lambda d, text: d.buffer.insert(d.buffer.get_start_iter(), text)
    change_checks(w, M, D, check, until, js, insert_top)
    same_file_link_checks(w, D, check, until, js, insert_top)
    wiki_checks(w, D, check, until, js)
    folder_watch_checks(w, D, check, lambda node: w.folder_tree.collapse_row(w.folder_tree.get_model().get_path(node)))
    from tabs_checks import find_after_link_checks, restart_checks, same_setting_checks

    def pick_again(value):
        found = []

        def look(widget):
            if isinstance(widget, Gtk.ComboBoxText) and widget.get_active_id() == value:
                found.append(widget)
            elif isinstance(widget, Gtk.Container):
                widget.forall(look)
        look(w.prefs)
        found[0].popup()
        pump(0.2)
        menu = found[0].get_popup_accessible().get_widget()
        menu.activate_item(menu.get_children()[found[0].get_active()], True)
        pump(0.2)
        w.prefs.destroy()
    same_setting_checks(w, M, check, pick_again)
    restart_checks(w, M, D, check)
    find_after_link_checks(w, D, check, until, js, w.find_entry.set_text)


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
    check(all(x.get_accessible().get_name() for x in widgets), "folder controls have accessible names")
    count = len(w.docs)
    tree.row_activated(tree.get_model().get_path(w.folder_nodes[path]), tree.get_column(0))
    doc = w.doc
    check(doc.path == path and len(w.docs) == count + 1, "tree opens a text tab")
    w.select(w.docs[0])
    w.select(doc)
    model, node = tree.get_selection().get_selected()
    check(node is not None and model[node][1] == path, "tree follows active tab")
    tree.row_activated(tree.get_model().get_path(w.folder_nodes[path]), tree.get_column(0))
    check(w.doc is doc and len(w.docs) == count + 1, "tree reuses tab")
    w.folder_filter.set_text("absent")
    check(until(lambda: sub not in w.folder_nodes), "folder filter hides unmatched branches")
    w.toggle_folder()
    w.toggle_folder()
    check(path in w.folder_nodes, "sidebar restores folder and reveals active file")
    added = os.path.join(root, "new.md")
    with open(added, "w") as f:
        f.write("# New")
    w.folder_refresh.clicked()
    check(added in w.folder_nodes, "refresh sees a new file")
    w.fill_recent()
    check(any(root in a.get_label() for a in w.recent_menu.get_children()), "recent folder")
    w.toggle_folder()
    w.close_doc(doc)


def search_test(w):
    from types import SimpleNamespace
    from search_checks import search_checks, search_scroll_checks
    found = w.search_list

    def selected(d):
        return d.buffer.get_text(*d.buffer.get_selection_bounds(), True) if d.buffer.get_has_selection() else ""

    def look():
        w.folder_check = 0
        w.poll()

    ui = SimpleNamespace(rows=lambda: [row[0] for row in found.get_model()], look=look, selected=selected,
                         activate=lambda n: found.row_activated(Gtk.TreePath([n]), found.get_column(0)),
                         insert=lambda d, text: d.buffer.insert(d.buffer.get_start_iter(), text),
                         enabled=lambda x: x.get_sensitive(), refresh=lambda: w.folder_refresh.clicked(),
                         clean=lambda d: setattr(d, "dirty", False))
    search_checks(w, M, D, check, until, js, ui)

    def lines(d):
        r = d.editor.get_visible_rect()
        return tuple(d.editor.get_line_at_y(y)[0].get_line() for y in (r.y, r.y + r.height))
    search_scroll_checks(w, M, D, check, until, js, w.find_entry.set_text, lines)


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
    check(len(w.outline.get_model()) == 2, "outline lists headings")
    w.outline.row_activated(Gtk.TreePath.new_from_indices([1]), w.outline.get_column(0))
    check(until(lambda: (js(d, "return scrollY") or 0) > 500 and w.section == 1), "outline click jumps and selects section")
    check(d.buffer.get_iter_at_mark(d.buffer.get_insert()).get_line() == 162, "outline moves editor caret")
    w.actions["bookmark"]()
    check(M.ReadingHistory().bookmarks[path] == {162: "Middle"}, "bookmark saved to disk")
    w.jump_heading(0)
    check(until(lambda: (js(d, "return scrollY") or 0) < 100), "returned to start")
    w.fill_bookmarks()
    w.bookmark_menu.get_children()[1].activate()
    check(until(lambda: w.caret_line(d) == 162 and (js(d, "return scrollY") or 0) > 500), "bookmark jumps")
    w.actions["bookmark"]()
    check(not M.ReadingHistory().bookmarks.get(path), "bookmark removed")
    w.fill_recent()
    check(w.recent_menu.get_children()[0].get_label() == path, "recent menu newest first")
    w.recent_menu.get_children()[-1].activate()
    check(not w.history_store.recent, "clear recent")
    w.close_doc(d)
    d = w.open_path(path)
    check(until(lambda: d.reading_ready and (js(d, "return scrollY") or 0) > 500), "reading position restored")
    w.close_doc(d)
    d = w.open_path(path, "start")
    check(until(lambda: d.reading_ready and js(d, "return scrollY < 100 && !MD.restore") is True),
          "explicit anchor overrides saved position")
    w.set_editing(True)
    d.buffer.insert(d.buffer.get_end_iter(), "\n### Live")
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


def press(widget, key, mods=0):
    # GTK drops a key event for a window that isn't on the screen yet, such as a panel that was just opened.
    # (Real keys go to the main window.) This made the folder check below fail in 13 of 32 CI runs.
    until(lambda: widget.get_window() and widget.get_window().is_viewable())
    event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
    event.window = widget.get_window()
    event.set_device(Gdk.Display.get_default().get_default_seat().get_keyboard())
    event.keyval = key
    event.state = mods
    event.hardware_keycode = Gdk.Keymap.get_for_display(widget.get_display()).get_entries_for_keyval(key)[1][0].keycode
    event.time = int(time.monotonic() * 1000) % (2**32)
    Gtk.main_do_event(event)
    event.type = Gdk.EventType.KEY_RELEASE
    Gtk.main_do_event(event)
    pump(0.01)


def keyboard_checks(w):
    from unittest.mock import patch
    ctrl = Gdk.ModifierType.CONTROL_MASK
    shifted = ctrl | Gdk.ModifierType.SHIFT_MASK

    def name(c):
        return (c.get_accessible().get_name() or "").strip()

    def controls(root):
        for c in root.get_children():
            if not c.get_mapped() or not c.is_sensitive():
                continue
            if isinstance(c, (Gtk.Button, Gtk.Entry, Gtk.ComboBox)) or c.get_can_focus():
                yield c
            if isinstance(c, Gtk.Container) and not isinstance(c, (Gtk.Button, Gtk.ComboBox)):
                yield from controls(c)

    def traverse(root, title):
        root.get_toplevel().present()  # no window manager to activate dialogs under Xvfb/Xephyr
        pump(0.18)
        win = root.get_toplevel()
        # Without a window manager (CI's Xvfb) a new dialog is not the active window and GTK
        # does not move focus inside it; present() makes it active.
        win.present()
        pump(0.1)
        expected = set(controls(root))
        seen, trail = set(), []
        for _ in range(len(expected) + 12):
            c = win.get_focus()
            trail.append(type(c).__name__ + "/" + name(c) if c else "None")
            # Without a window manager GTK draws its own title bar (with a focusable close
            # button) outside root, so skip stops outside root instead of ending the walk.
            if c and c.is_ancestor(root):
                if c in seen:
                    break
                seen.add(c)
            # The Tab key's own focus walk; synthetic key events are dropped by toplevels
            # without focus (CI's Xvfb has no window manager).
            win.child_focus(Gtk.DirectionType.TAB_FORWARD)
            pump(0.01)
        reached = seen | {c.get_ancestor(Gtk.ComboBox) for c in seen}
        missing = [type(c).__name__ + "/" + name(c) for c in expected - reached]
        unnamed = [type(c).__name__ for c in seen if not name(c)]
        check(seen and not missing and not unnamed, f"{title} Tab and names, missing {missing}, unnamed {unnamed}"
              + ("" if not missing else f", focus trail {trail}"))

    path = os.path.join(D, "keyboard.md")
    with open(path, "w") as f:
        f.write("# Keyboard\n\nExample")
    d = w.open_path(path)
    until(lambda: d.reading_ready)
    w.set_setting("editor_size", 12)
    w.set_action_keys("save", ["Ctrl+Alt+S"])
    for k, mods, attr in [(Gdk.KEY_comma, ctrl, "prefs"), (Gdk.KEY_F1, 0, "keys_win")]:
        press(w, k, mods)
        dlg = getattr(w, attr, None)
        check(dlg and dlg.get_visible(), attr + " opened by shortcut")
        if dlg:
            traverse(dlg, attr)
            press(dlg, Gdk.KEY_Escape)
            check(until(lambda: getattr(w, attr) is None, 1), attr + " Escape")
            if getattr(w, attr):
                dlg.destroy()
    w.set_setting("editor_size", 0)
    w.set_action_keys("save", ["Ctrl+S"])
    press(w, Gdk.KEY_O, shifted)
    check(w.get_focus() == w.outline and name(w.outline), "outline keyboard focus and name")
    press(w, Gdk.KEY_Tab)
    check(w.get_focus() != w.outline, "Tab leaves outline")
    press(w, Gdk.KEY_O, shifted)
    check(not w.outline_panel.get_visible(), "outline shortcut closes")
    previous = w.doc
    target = os.path.join(D, "sidebar-keyboard.md")
    with open(target, "w") as f:
        f.write("# Keyboard target")
    other = w.open_path(target)
    w.select(previous)
    w.open_folder(D)
    press(w, Gdk.KEY_b, ctrl)
    check(not w.folder_panel.get_visible(), "folder shortcut closes")
    press(w, Gdk.KEY_b, ctrl)
    check(w.get_focus() == w.folder_tree and name(w.folder_tree), "folder shortcut focuses tree")
    w.select_tree_row(w.folder_nodes[target])
    w.present()   # a list ignores Enter in an inactive window, and a closed dialog may still have the focus
    check(until(w.folder_tree.has_focus), "the window is active again")
    press(w.folder_tree, Gdk.KEY_Return)
    check(until(lambda: w.doc is other), "Enter selects existing folder file")
    w.select(previous)
    w.close_doc(other)
    w.folder_btn.clicked()
    for k in [Gdk.KEY_f, Gdk.KEY_h]:
        press(w, k, ctrl)
        check(w.get_focus() == w.find_entry, "find shortcut focuses input")
        traverse(w.findbar, "find/replace")
        press(w, Gdk.KEY_f, ctrl)
        press(w, Gdk.KEY_Tab)
        press(w, Gdk.KEY_Escape)
        check(not w.findbar.get_visible(), "Escape closes find")
    press(w, Gdk.KEY_E, ctrl)
    press(w, Gdk.KEY_D, shifted)

    def menu(label):
        # The end of the previous menu's grab still arrives after it closed; on a busy machine that closed the menu
        # opened now, and every key below then waited for it in vain.
        pump(0.25)
        press(w, Gdk.KEY_F10)
        for _ in range(2 * len(w.menu.get_children())):   # a key can get lost on a busy machine
            active = w.menu.get_selected_item()
            if active and name(active).startswith(label):
                break
            press(w.menu, Gdk.KEY_Down)
        check(w.menu.get_mapped() and active and name(active).startswith(label), "keyboard menu " + label)
        return active and name(active).startswith(label)

    for label, sub in [("Recent", w.recent_menu), ("Bookmarks", w.bookmark_menu)]:
        if menu(label):
            press(w.menu, Gdk.KEY_Right)
            visited = set()
            for _ in sub.get_children():
                if sub.get_selected_item():
                    visited.add(name(sub.get_selected_item()))
                press(sub, Gdk.KEY_Down)
            check(sub.get_mapped() and len(visited) == len(sub.get_children()) and all(visited),
                  label + " arrow traversal and names")
            press(sub, Gdk.KEY_Escape)
            if w.menu.get_mapped():
                press(w.menu, Gdk.KEY_Escape)
            check(not sub.get_mapped() and not w.menu.get_mapped(), label + " Escape")
        w.menu.popdown()

    def modal(widget, k, mods, kind, title):
        seen, over = [], []
        def cancel():
            dlg = next((x for x in Gtk.Window.list_toplevels() if isinstance(x, kind) and x.get_visible()), None)
            if dlg is None and not over:
                return True   # look again: on a busy machine it isn't open yet, and nobody else would close it
            if dlg and not over:
                try:
                    if kind != Gtk.FileChooserDialog:
                        traverse(dlg, title)
                    else:
                        check(title in dlg.get_title(), "export dialog title " + title)
                    dlg.connect("response", lambda _, r: seen.append(r))
                    press(dlg, Gdk.KEY_Escape)
                    check(bool(seen), title + " responds to Escape")
                finally:
                    if not seen:
                        dlg.response(Gtk.ResponseType.CANCEL)
            return False
        GLib.timeout_add(150, cancel)
        press(widget, k, mods)
        over.append(True)
        check(seen and seen[0] in (Gtk.ResponseType.CANCEL, Gtk.ResponseType.DELETE_EVENT, Gtk.ResponseType.CLOSE),
              title + " keyboard open and Escape")

    if menu("About"):
        modal(w.menu, Gdk.KEY_Return, 0, Gtk.AboutDialog, "About")
    with patch.object(M, "fetch_release", return_value={"version": "99.0.0", "notes": "", "download": None, "page": ""}):
        if menu("Check for Updates"):
            modal(w.menu, Gdk.KEY_Return, 0, Gtk.MessageDialog, "Update")
    w.release = None
    w.sync_update_btn()
    for k, title in [(Gdk.KEY_E, "HTML"), (Gdk.KEY_W, "Word"), (Gdk.KEY_P, "PDF")]:
        modal(w, k, shifted, Gtk.FileChooserDialog, title)
    w.close_doc(d)


def release_test(w):
    # a newer GitHub release shows the update button (when the repo itself has no newer code)
    w.repo_update = False
    w.on_release({"version": "99.0.0", "notes": "", "page": "https://example.invalid", "download": None})
    check(w.update_btn.get_visible() and w.update_btn.get_label() == "⬆ Update to 99.0.0", "GitHub release shows the update button")
    w.release = None
    w.on_release({"version": M.VERSION, "notes": "", "page": "", "download": None})
    w.sync_update_btn()
    check(not w.update_btn.get_visible(), "same version: no update button")


def print_test(w):
    from print_checks import print_checks
    from unittest.mock import patch
    from gi.repository import WebKit2
    cancel = patch.object(WebKit2.PrintOperation, "run_dialog", return_value=WebKit2.PrintOperationResponse.CANCEL)
    print_checks(w, D, check, until, js, cancel)


def github_test(w):
    from github_checks import github_checks
    github_checks(M, w, D, check, until, js, clipboard)


def clipboard():
    return Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text() or ""


def comments_test(w):
    from types import SimpleNamespace
    from comment_checks import comment_checks
    from comment_wiring_checks import comment_wiring_checks, comment_export_checks, comment_hostile_checks, comment_visible_checks

    def close_window(other):
        other.hide()   # not destroy: that ends Gtk.main
        for d in list(other.docs):
            d.dispose()
        other.docs = []

    ui = SimpleNamespace(insert=lambda d, text: d.buffer.insert(d.buffer.get_start_iter(), text),
                         undo=lambda d: d.step_history(True), clipboard=clipboard, close_window=close_window)
    comment_checks(w, D, check, until, js)
    comment_wiring_checks(w, M, D, check, until, js, ui)
    comment_export_checks(w, M, D, check, until, js)
    comment_hostile_checks(w, M, D, check, until, js, ui)
    comment_visible_checks(w, M, D, check, until, js, lambda d, z: d.view.set_zoom_level(z))


def page_race_test(w):
    from audit_gtk_checks import page_race_checks, tab_checks, gtk_page_checks

    def insert(d, text):
        d.buffer.insert(d.buffer.get_start_iter(), text)

    page_race_checks(w, M, D, check, until, js, insert, lambda d: d.step_history(True))
    tab_checks(w, M, D, check, until, js, insert, lambda d: d.step_history(True))
    gtk_page_checks(w, M, D, check, until, js, insert)


def comment_keys_test(w):
    from comment_wiring_checks import comment_key_checks
    names = {"Esc": "Escape", "Backspace": "BackSpace"}

    def key(k):
        *mods, name = k.split("+")
        mask = (("Ctrl" in mods) * Gdk.ModifierType.CONTROL_MASK) | (("Shift" in mods) * Gdk.ModifierType.SHIFT_MASK)
        name = names.get(name, name if "Shift" in mods or len(name) > 1 else name.lower())
        press(w, Gdk.keyval_from_name("space" if name == " " else name), mask)
        pump(0.03)

    w.present()
    comment_key_checks(w, M, D, check, until, js, key, w.findbar.get_visible, clipboard)


def leftovers_test(w):
    from leftovers_checks import leftovers_checks
    leftovers_checks(w, M, D, check, until, js, lambda d, text: d.buffer.insert(d.buffer.get_start_iter(), text))


def click_at(view, x, y):
    window = view.get_window()
    for kind in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
        event = Gdk.Event.new(kind)
        event.window = window
        event.set_device(Gdk.Display.get_default().get_default_seat().get_pointer())
        event.button.button, event.button.x, event.button.y = 1, x, y
        _, rx, ry = window.get_origin()
        event.button.x_root, event.button.y_root = rx + x, ry + y
        event.button.state = Gdk.ModifierType.BUTTON1_MASK if kind == Gdk.EventType.BUTTON_RELEASE else 0
        event.button.time = int(time.monotonic() * 1000) % (2**32)
        Gtk.main_do_event(event)
    pump(0.02)


def checkbox_test(w):
    from checkbox_checks import checkbox_checks
    from large_tick_checks import large_tick_checks
    from leftovers_checks import covered_box_checks
    names = {"Tab": "Tab", " ": "space"}

    def key(d, k):
        *mods, name = k.split("+")
        mask = (("Ctrl" in mods) * Gdk.ModifierType.CONTROL_MASK) | (("Shift" in mods) * Gdk.ModifierType.SHIFT_MASK)
        press(w, Gdk.keyval_from_name(names.get(name, name if "Shift" in mods else name.lower())), mask)
        pump(0.05)

    def click(d, x, y):
        click_at(d.view, x, y)

    w.present()
    checkbox_checks(w, M, D, check, until, js, click, key, lambda d, text: d.buffer.insert(d.buffer.get_start_iter(), text),
                    lambda d: d.step_history(True))
    covered_box_checks(w, M, D, check, until, js, click)
    from small_checks import pseudo_box_checks
    pseudo_box_checks(w, M, D, check, until, js, click)
    large_tick_checks(w, M, D, check, until, js, click, key, lambda d, text: d.buffer.insert(d.buffer.get_start_iter(), text),
                      lambda d: d.step_history(True))


def big_edit_test(w):
    from big_edit_checks import big_edit_checks
    big_edit_checks(w, M, D, check, until, js, lambda d, at, text: d.buffer.insert(d.buffer.get_iter_at_offset(at), text), lambda d: d.step_history(True),
                    lambda fn: GLib.timeout_add(10, lambda: fn() and False))


def search_keys_test(w):
    from search_checks import search_key_checks
    names = {"Esc": "Escape"}

    def key(widget, k):
        *mods, name = k.split("+")
        mask = (("Ctrl" in mods) * Gdk.ModifierType.CONTROL_MASK) | (("Shift" in mods) * Gdk.ModifierType.SHIFT_MASK)
        press(widget, Gdk.keyval_from_name(names.get(name, name)), mask)
        pump(0.03)

    w.present()
    search_key_checks(w, D, check, until, key, lambda x: w.get_focus() is x, lambda x: x.get_accessible().get_name())


def page_test(w):
    from page_checks import page_checks

    def live(d, text):
        d.buffer.set_text(text); d.live_preview()
    page_checks(w, M, D, check, until, js, live)
    p = os.path.join(D, "blank.md"); open(p, "w").write("# B\n\n<a href=\"https://ok.invalid/\" target=\"_blank\">x</a>\n")
    opened = []
    w.open_uri = opened.append
    w.open_path(p); until(lambda: w.doc.reading_ready)
    js(w.doc, "document.querySelector('article a').click(); return 1")
    check(until(lambda: opened, 5) and opened == ["https://ok.invalid/"], "page: a target=_blank link opens: %r" % opened)
    del w.open_uri
    for d in w.docs: d.dirty = False


def slideshow_test(w):
    from types import SimpleNamespace
    from unittest.mock import patch
    from slideshow_checks import slideshow_checks
    names = {"PgDown": "Page_Down", "PgUp": "Page_Up", "Esc": "Escape", "Backspace": "BackSpace", "Space": "space", "P": "p"}
    masks = {"Ctrl": Gdk.ModifierType.CONTROL_MASK, "Shift": Gdk.ModifierType.SHIFT_MASK, "Alt": Gdk.ModifierType.MOD1_MASK}
    asked = []

    def key(show, name):
        *mods, name = name.split("+")
        press(show.ui, Gdk.keyval_from_name(names.get(name, name)), Gdk.ModifierType(sum(int(masks[m]) for m in mods)))

    def full(show):   # all there is to see without a window manager
        return asked == [show.ui]

    def spy(real):
        def full_screen(win, *args):
            asked.append(win)
            win.set_opacity(0)   # in case this runs on somebody's desktop
            real(win, *args)
        return full_screen

    def parents(call):
        seen = []
        with patch.object(Gtk.MessageDialog, "run", lambda dlg: seen.append(dlg.get_transient_for()) or Gtk.ResponseType.CANCEL):
            call()
        return seen

    methods = ("fullscreen", "fullscreen_on_monitor")   # the second one if the main window is on the screen
    with patch.multiple(Gtk.Window, **{n: spy(getattr(Gtk.Window, n)) for n in methods}):
        slideshow_checks(w, M, D, check, until, js, SimpleNamespace(
            key=key, click=lambda show, x, y: click_at(show.ui.view, x, y), full=full, parents=parents,
            edit=lambda d, text: (d.buffer.place_cursor(d.buffer.get_start_iter()), d.buffer.insert_at_cursor(text)),
            crash=lambda show: show.ui.view.terminate_web_process()))
        from small_checks import wide_diagram_checks
        wide_diagram_checks(w, M, D, check, until, js, key)


# (part, section). Without MDVIEW_GTK_PART everything runs in one window, one after the other. run_all.py runs the
# parts at the same time, each in its own process. keyboard_checks, comment_keys_test, checkbox_test and search_keys_test
# need the focus and doc_files_test opens real windows that would take it, so those stay in one part.
SECTIONS = [(1, keyboard_checks), (2, main_test), (3, release_test), (3, prefs_test), (3, update_test), (3, safety_test), (3, page_test),
            (1, math_test), (1, mermaid_test), (1, doc_files_test), (1, print_test), (2, reading_test), (2, folder_test),
            (3, new_reading_test), (2, github_test), (1, comment_keys_test), (1, checkbox_test), (1, search_keys_test),
            (2, search_test), (4, comments_test), (4, leftovers_test), (4, slideshow_test),
            (3, page_race_test), (2, big_edit_test)]
PART = os.environ.get("MDVIEW_GTK_PART")


def fake_main():
    w = [x for x in Gtk.Window.list_toplevels() if hasattr(x, "docs")][0]
    sections = [test for part, test in SECTIONS if PART in (None, str(part))]
    shown = [test for test in (keyboard_checks, comment_keys_test, checkbox_test, search_keys_test) if test in sections]
    if OFFSCREEN and shown:   # the only sections that need the window on the screen
        w.set_opacity(0)
        _show(w)
    if not sections:
        fails.append("no part " + PART)

    def run(test):
        began = time.monotonic()
        test(w)
        print("TIME %5.1f s %s" % (time.monotonic() - began, test.__name__))

    try:
        for test in shown:
            run(test)
            sections.remove(test)
        if OFFSCREEN:
            w.hide()
            child = w.get_child(); w.remove(child)
            off = Gtk.OffscreenWindow(); off.set_default_size(1100, 800); off.add(child); off.show_all()
            w.get_allocated_width = lambda: 1100
            pump(0.5)
        for test in sections:
            run(test)
    except Exception:
        import traceback; traceback.print_exc(); fails.append("exception")
    print("\n%d failure(s)" % len(fails))
    for d in w.docs: d.dirty = False
    import shutil; shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1 if fails else 0)
OFFSCREEN = os.environ.get("GDK_BACKEND") != "broadway"
if OFFSCREEN:
    _show = Gtk.Window.show_all
    Gtk.Window.show_all = lambda self: None if hasattr(self, "docs") else _show(self)
Gtk.main = fake_main
server = M.join_instance(M.instance_path("gtk"), M.launch_message([]))[1]   # as main() does
M.run(["mdview"], server)
