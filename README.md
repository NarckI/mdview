# mdview

A small Markdown-only viewer and editor for Debian, built with GTK 3 and WebKitGTK.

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
- Update notice: when your mdview repo changes, an **Update available** button appears; click it to restart on the new
  version with your tabs reopened. Nothing updates by itself (see [Updating without reinstalling](#updating-without-reinstalling))

## Install

Download the `.deb` from the Releases page, then:

```bash
sudo apt install ./mdview_<version>_all.deb
xdg-mime default mdview.desktop text/markdown   # optional: make it the default for .md files
```

## Run from source

```bash
sudo apt install python3 python3-gi python3-markdown python3-pygments \
    gir1.2-gtk-3.0 gir1.2-webkit2-4.1
python3 src/mdview path/to/file.md
```

On older Debian releases use `gir1.2-webkit2-4.0` instead of `gir1.2-webkit2-4.1`.

## Updating without reinstalling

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
