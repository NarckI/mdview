# mdview

A small Markdown-only viewer and editor for Linux, Windows and macOS. On Linux it uses GTK 3 and WebKitGTK; on
Windows and macOS (or on Linux with `--qt`) the same app runs on Qt (PySide6 + QtWebEngine).

## Features

- GitHub-style rendering and heading anchors, so `[link](#some-heading)` jumps work
- Obsidian-style `[[#Heading|label]]` links are converted to normal anchors
- Light, dark and auto themes (`Ctrl+D`), with GitHub-like syntax colours in code blocks
- Zoom the preview and editor (`Ctrl+=` / `Ctrl+-` / `Ctrl+scroll`, `Ctrl+0` to reset); the level is remembered
- Edit mode with live preview and synchronized scrolling (`Ctrl+E`, save with `Ctrl+S`)
- Find and replace (`Ctrl+F`, `Ctrl+H`, `F3` / `Shift+F3`)
- Reloads automatically when the file changes on disk (never over unsaved edits), in place and as one undo step:
  `Ctrl+Z` brings back the text from before the reload
- Relative links to other `.md` files open in the same tab, with back / forward (mouse buttons, `Alt+Left` / `Alt+Right`,
  or the header-bar arrows); middle-click or `Ctrl+click` a link to open it in a new tab. Web links open in your browser
- Tabs: open several files at once, switch with `Ctrl+Tab` in most-recently-used order (like Alt+Tab)
- Starts with a blank document when launched without a file. `Ctrl+N` (or **New**) opens another blank tab; the first
  save asks for a name. `mdview notes.md` starts a new file if `notes.md` does not exist yet (created on first save)
- Line-accurate scroll sync between the editor and the preview, including inside block quotes and list items
- Undo / redo in the editor (`Ctrl+Z`, `Ctrl+Y`), with Markdown syntax colouring
- Convert Word (`.docx`) and OpenDocument (`.odt`) files to Markdown: just open them (`Ctrl+O`), or run
  `mdview --convert file.docx` from a terminal. No extra software needed
- Large-file mode (over ~1 MB): the window opens immediately and the preview fills in progressively. While
  editing, only the part of the preview around your edit is rendered again, so live preview, colouring and
  scroll sync keep working
- Regular-expression find (in the editor and the preview) and replace, with `\1` / `\g<name>` group references
- Copy button on every code block (appears on hover)
- Update notice: when a new version is released on GitHub, an **⬆ Update to x.y.z** button appears (Windows, macOS
  and Linux; see [Update notifications](#update-notifications)). On Linux, running from a clone also offers
  **Update available** whenever your repo changes, and restarts on the new code with your tabs reopened
  (see [Updating without reinstalling](#updating-without-reinstalling-linux-from-a-clone))

## Install

Download from the [latest release](https://github.com/NarckI/mdview/releases/latest):

- **Windows:** `mdview-<version>-windows-setup.exe`. Run it; it installs for your user without admin rights and can
  make mdview the app for `.md` files. Windows SmartScreen may warn because the installer is not code-signed: click
  **More info → Run anyway**.
- **macOS (Apple silicon):** `mdview-<version>-macos.dmg`. Open it and drag mdview to Applications. The app is not
  notarized, so the first time right-click it and choose **Open** (or run
  `xattr -dr com.apple.quarantine /Applications/mdview.app`).
- **Debian / Ubuntu:**

  ```bash
  sudo apt install ./mdview_<version>_all.deb
  xdg-mime default mdview.desktop text/markdown   # optional: make it the default for .md files
  ```

## Update notifications

mdview checks the GitHub releases when it starts and every 6 hours. When there is a newer version, the toolbar shows
**⬆ Update to x.y.z**; click it to see what changed and download the installer for your system (install it over the
old version; your settings stay). Set `MDVIEW_NO_UPDATE_CHECK=1` to turn the check off.

### Publishing a new version (maintainers)

1. Bump `VERSION` at the top of `src/mdview` and `Version:` in `packaging/DEBIAN/control` (they must match).
2. Commit and push to `main`.

The [Release workflow](.github/workflows/release.yml) then tests the code, builds the Windows installer, the macOS
disk image and the `.deb`, starts each built app once (`--smoke-test`) to check it renders, and publishes release
`v<version>` with the commit messages as notes. Running copies of mdview pick it up at their next check. A push that
doesn't change the version builds nothing.

## Run from source

```bash
sudo apt install python3 python3-gi python3-markdown python3-pygments \
    gir1.2-gtk-3.0 gir1.2-webkit2-4.1
python3 src/mdview path/to/file.md
```

On older Debian releases use `gir1.2-webkit2-4.0` instead of `gir1.2-webkit2-4.1`.

On Windows or macOS (or for the Qt version on Linux):

```bash
pip install PySide6 markdown pygments
python3 src/mdview path/to/file.md            # Windows/macOS use Qt automatically
python3 src/mdview --qt path/to/file.md       # force the Qt version on Linux (or MDVIEW_UI=qt)
```

On macOS the Qt version uses Cmd for the shortcuts below. Ctrl+Tab stays Ctrl+Tab, Back/Forward are Cmd+[ / Cmd+],
Replace is Cmd+Option+F, and Alt+1..9 becomes Cmd+1..9.

## Updating without reinstalling (Linux, from a clone)

Tell mdview where your clone lives (once):

```bash
mdview --set-repo ~/path/to/mdview     # or run it inside the clone: mdview --set-repo
mdview --unset-repo                    # stop watching
```

From then on, whenever `src/mdview` in that clone differs from the copy that is running (and still compiles), the
header bar shows **⬆ Update available**. Click it and mdview restarts from the repo, reopening your tabs (it asks
about unsaved edits first). Once restarted it keeps running from the repo, so later changes show the button again
and you do not need to rebuild or reinstall the `.deb`. `MDVIEW_REPO=/path` works instead of `--set-repo`, and
running `python3 src/mdview` from the clone is watched automatically.

## Tests

```bash
python3 -m unittest discover tests     # scanning, chunking, colouring, regex translation, undo
python3 tests/gui_test.py              # drives the real window off screen (needs an X11 display)
QT_QPA_PLATFORM=offscreen python3 tests/qt_gui_test.py   # the same for the Qt (Windows/macOS) version
python3 src/mdview --qt --smoke-test   # renders a sample page in the Qt window, exit code 0 = OK
```

## Build the .deb

```bash
./build-deb.sh        # writes dist/mdview_<version>_all.deb
```

## Shortcuts

| Key | Action |
| --- | --- |
| `Ctrl+N` | New blank file (in a new tab) |
| `Ctrl+O` | Open a file (in a new tab) |
| `Ctrl+W` | Close the current tab |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | Switch to the previous / next tab in most-recently-used order (hold `Ctrl`, tap `Tab` to go further back, release to switch, `Esc` to cancel) |
| `Ctrl+PgDn` / `Ctrl+PgUp` | Next / previous tab in tab-bar order |
| `Alt+1` ... `Alt+9` | Jump to that tab |
| `Alt+Left` / `Alt+Right`, mouse back / forward | Back / forward through followed links in this tab |
| `Ctrl+E` | Toggle edit mode |
| `Ctrl+S` | Save |
| `Ctrl+Z` / `Ctrl+Y` (or `Ctrl+Shift+Z`) | Undo / redo (while the editor has focus) |
| `Ctrl+F` / `Ctrl+H` | Find / find and replace |
| `F3` / `Shift+F3` | Next / previous match |
| `Ctrl+D` | Cycle theme (Auto, Light, Dark) |
| `Ctrl+=` / `Ctrl+-` | Zoom in / out (also `Ctrl+scroll`) |
| `Ctrl+0` | Reset zoom to 100% |
| `Ctrl+R` | Reload from disk |
| `Ctrl+Q` | Quit |

## Troubleshooting

If the app does not start, run it from a terminal (`mdview file.md`). Crashes are also saved to
`~/.cache/mdview/last-error.log`.

## Known limitations

- Scroll sync pairs each source block with its rendered element. A block it cannot pair (unusual raw HTML,
  for example) is skipped, and the sync interpolates between its neighbours there
- Editor colouring follows the preview's block rules, but inline syntax is coloured line by line, so emphasis
  that spans two lines is not coloured. Files over ~400 KB are coloured around the visible part as you scroll
- Large files (over ~1 MB) take a while to render the first time, and the editor text is loaded the first
  time you press Edit. Changing a link definition (`[id]: url`) renders the whole preview again
- Preview regex search uses the browser's engine: Python syntax is translated, and what has no equivalent
  (verbose mode `(?x)`, for example) shows "Not supported in the preview". Replace works in the editor only
- Undo history belongs to the tab: it is kept for files you follow links to and come back to (up to 20), and
  is lost when the tab is closed

## License

MIT, see [LICENSE](LICENSE).

## Converting Word and OpenDocument files

Open a `.docx` or `.odt` file (or pass it on the command line) and mdview asks where to save the Markdown,
converts it, and opens the result in a new tab. Images are saved in a `<name>_media` folder next to it.

From a terminal, without opening a window:

```
mdview --convert report.docx                # writes report.md (and report_media/) next to it
mdview --convert report.odt -o notes.md     # choose the output file
mdview --convert report.docx -o -           # print Markdown to stdout (images are not extracted)
mdview --convert report.docx --force        # overwrite an existing .md
```

What comes across: headings, paragraphs, bold / italic / strikethrough (as `<del>`), inline and block code
(monospace fonts or code styles), links, bulleted and numbered lists (nested), tables, block quotes, images,
footnotes (as superscript numbers with a list at the end) and line breaks.

What does not: colours, fonts and layout, underline, text boxes, comments, tracked-change history, and
formulas. Old binary `.doc` and `.rtf` files are not supported; save them as `.docx` or `.odt` first.
Tables become plain Markdown tables, so merged cells are flattened.
