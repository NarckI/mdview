# mdview

[![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-support-FF5E5B?logo=kofi&logoColor=white)](https://ko-fi.com/narck) [![GCash / Maya](https://img.shields.io/badge/GCash%20%2F%20Maya-QR-007DFE)](.github/gcash-qr.png)

**Pinoy?** Tip via GCash or Maya: scan the [QR code](.github/gcash-qr.png) with your GCash, Maya or bank app.

A small Markdown-only viewer and editor for Linux, Windows, macOS and Android. On Linux it uses GTK 3 and WebKitGTK; on
Windows and macOS (or on Linux with `--qt`) the same app runs on Qt (PySide6 + QtWebEngine). The Android app
(`mobile/`) is a separate, smaller app with the same look (see [Android](#android)).

## Screenshots

![mdview with the folder sidebar, light theme](screenshots/desktop-light.png)

![Live-preview editor, dark theme](screenshots/desktop-dark-editor.png)

<img src="mobile/store/01-reading.png" alt="mdview on Android" width="260">

## Features

- [Open from GitHub](#open-from-github) on desktop and Android. Browse a repository and read Markdown without cloning it.
- GitHub-style rendering and heading anchors, so `[link](#some-heading)` jumps work
- GitHub alerts on desktop and Android. Start a quote with `> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]` or `> [!CAUTION]` on its own line.
- Drop Markdown files onto the desktop window to open new tabs or switch to existing ones.
- Choose **☰ → Open Folder…** (`Ctrl+Shift+F`) or run `mdview DIR` to browse a desktop folder.
  Expand folders with the arrow keys. Click a file or press Enter to open it or select its existing tab.
  The tree highlights the active file. **Folders** (`Ctrl+B`) hides the sidebar or reopens the last folder.
  Drag the divider to resize it. The width and last folder are saved, and **Recent** lists up to ten folders.
- The tree follows the disk: files another program adds or removes show up within a few seconds.
  Filter by file or folder name, or choose **Refresh** to look again at once. The tree shows
  `.md`, `.markdown` and `.txt` files and their folders, skipping dotfiles, hidden dot folders,
  symbolic links and `node_modules`. Each expansion checks at most 5,000 entries including searches
  inside subfolders. A note appears when the list may be incomplete.
- Choose **☰ → Search in Folder…** (`Ctrl+Shift+G`), or **Text** above the sidebar, to search the text of all these files
  (desktop). Results appear while you type, grouped by file. Click a line or press Enter to open the file there, with the
  matches marked. The down arrow goes from the box to the results. `Esc` clears the text, and then goes back to **Names**.
  Upper and lower case are the same. Tabs with unsaved edits are searched as you see them. Files over 10 MB and files that
  aren't text are skipped. A search lists up to 100 lines per file and 10,000 in all, and says so when it stops early.
  It searches the Markdown source, so a match in a link address, for example, can't be marked in the preview.
  It doesn't work for GitHub repositories, whose files would all have to be downloaded.
- **Slideshow** (`F5` or the ☰ menu, desktop). Shows the current document as full-screen slides, unsaved edits included.
  A line with `---` between two empty lines starts a new slide. Without such lines, each heading of level 1 or 2 does.
  It starts at the place you are reading, and the preview is at the last slide shown when you close it.
  Go on with the arrow keys, `Space`, `Enter` or a click, back with `Backspace`, and close it with `Esc`.
  Text is as large as fits on the screen. A slide that is still too long scrolls before the next one comes, and so does a
  very tall Mermaid diagram, so that its words can be read. A very wide one scrolls to the right first, with the same keys.
  Footnotes are at the bottom of the slide that uses them. Links work, and a click on one doesn't turn the slide.
- **Print…** and **Export PDF…** use the live desktop preview, including rendered math and Mermaid diagrams.
  Both use light colours on paper, even in dark mode.
- Choose **Export Word (.docx)…** from the desktop ☰ menu to save an editable Word copy, including
  unsaved changes. Local PNG, JPEG and GIF images are embedded. Remote images use their alt text.
  Word numbers footnotes automatically. Code blocks use the light preview colours when Pygments is available.
  Inline and display math become editable Word equations for common LaTeX such as scripts, fractions,
  roots, Greek letters, functions, limits, sums, integrals, accents, math alphabets, cases and matrices.
  Unsupported formulas and Mermaid diagrams stay as source code. Raw HTML tables keep their caption and merged cells.
- Choose **Export HTML…** from the desktop ☰ menu to save the current document with its theme and no app JavaScript.
  Math and Mermaid stay as source text. Relative image paths stay unchanged, so save beside the Markdown file to keep them working.
- **See what changed.** When another program (an AI agent, a sync tool) rewrites an open file, mdview reloads it and
  marks the new text in green and places where text was removed in red. Changes made while the file was closed are
  marked when you open it again. `F8` / `Shift+F8` or the arrows in the corner go from change to change, `Ctrl+F8` or ✕
  hides the marks. Your own edits aren't marked, and prints and exports leave the marks out. For this mdview keeps a
  short code (a hash) per line of the last 500 files, never their text. Turn it off in Preferences. The Android app has
  this too, with a button for the next change (see [Android](#android)).
- **Comment on passages** (desktop and Android) and hand them to the AI agent that wrote the file. Select text in the preview, click
  **Comment** (`Ctrl+Shift+M`) and write; `Ctrl+Enter` saves. **Copy as prompt** (`Ctrl+Shift+C`) puts all comments of the
  file on the clipboard, with line numbers and quotes. See [Comments](#comments)
- A file with unsaved edits is never replaced silently: if another program changed it meanwhile, mdview asks before
  saving over the newer version (desktop and Android).
- Obsidian-style links: `[[Note]]`, `[[folder/Note#Heading]]` and `[[Note|label]]` open the note, also when it is in
  another folder of the vault, repository or open folder (desktop and Android). `[[#Heading|label]]` jumps within the file
- GitHub extras: task lists, `~~strikethrough~~`, bare `https://` links, footnotes (`[^1]`), and YAML front
  matter shown as a small table. Footnotes share one numbered list even in large files.
- Turn off **Show front matter** in Preferences or Android settings to hide the table in preview,
  print and rendered exports. The Markdown source and shared Markdown still include it.
- Use **☰ → Bookmarks** to toggle the current spot, jump to a saved line or remove all bookmarks for
  this file. In Edit, the caret sets the spot. Android has **Bookmark this spot** and a ✕ beside each
  drawer entry. Each file keeps its 100 most recent bookmarks locally. Line numbers stay fixed after edits.
- Lists as on GitHub: nested with 2, 3 or 4 spaces, right after a line of text, and numbered with `1.` or `1)`
- Code blocks as on GitHub: also indented inside lists, quotes and footnotes, and with extra words after the language
  (` ```js title="a.js" `). Diagrams and formulas work in lists too,
  and in quotes on the desktop
- Math with KaTeX (bundled, works offline), following GitHub's rules: `$x^2$` and `` $`x^2`$ `` inline, `$$...$$`
  and ` ```math ` blocks for display. Dollar amounts such as "$5 and $10" stay text; write `\$` for a plain dollar
- Mermaid diagrams in ` ```mermaid ` blocks (bundled, works offline; flowcharts, sequence, class, state, pie,
  Gantt and more). They follow the light/dark theme. A diagram with an error shows its source and the error
  message. The library loads only for documents that have a diagram
- Light, dark and auto themes (`Ctrl+D`), with GitHub-like syntax colours in code blocks
- Zoom the preview and editor (`Ctrl+=` / `Ctrl+-` / `Ctrl+scroll`, `Ctrl+0` to reset); the level is remembered
- Toggle the heading outline with `Ctrl+Shift+O`. Click a heading to jump in the preview and editor. The panel remembers its visibility.
- Reopen files from ☰ → Recent (up to 10 paths, with Clear Recent). Desktop and Android remember your reading position for up to 200 files.
- Tick the boxes of task lists (`- [ ]`) right in the preview, with a click or with `Tab` and `Space`. It is an
  edit like any other: the tab shows unsaved changes, `Ctrl+Z` takes it back and `Ctrl+S` saves it. Boxes in raw HTML and
  in files opened from GitHub can't be ticked.
- Edit mode with live preview and synchronized scrolling (`Ctrl+E`, save with `Ctrl+S`, Save As with `Ctrl+Shift+S`)
- Find and replace (`Ctrl+F`, `Ctrl+H`, `F3` / `Shift+F3`)
- Safe saves: the file is replaced in one step (a crash mid-save can't leave it half written), and its
  encoding (UTF-8, UTF-16, Windows-1252), byte-order mark and line endings (LF/CRLF) are kept as they were
- Reloads automatically when the file changes on disk (never over unsaved edits), in place and as one undo step:
  `Ctrl+Z` brings back the text from before the reload. If you have unsaved edits when another program (an AI agent,
  say) changes the file, the tab shows ⚠ and **Save** asks before replacing the newer version
- Relative links to other `.md` files open in the same tab, with back / forward (mouse buttons, `Alt+Left` / `Alt+Right`,
  or the header-bar arrows); middle-click or `Ctrl+click` a link to open it in a new tab. Web links open in your browser
- One window: opening another file (from the file manager or with `mdview file.md`) adds a tab to the window that is
  already open. `mdview -n file.md` opens a separate window, and so does `--edit`, which returns when you close it
- Read what a command prints: `some-command | mdview -` opens it in a tab, as soon as the command has finished. Handy for
  the answers of an AI tool in a terminal. The tab is named after the first heading and is an unsaved document:
  `Ctrl+S` asks where to keep it. Relative links and images start in the shell's folder. The limit is 64 MB
- Tabs: open several files at once, switch with `Ctrl+Tab` in most-recently-used order (like Alt+Tab).
  A tab in the background shows ○ when its file changed on disk since you last looked at it. Open the tab and the mark goes away
- Starts with a blank document when launched without a file. `Ctrl+N` (or **New**) opens another blank tab; the first
  save asks for a name. `mdview notes.md` starts a new file if `notes.md` does not exist yet (created on first save)
- Line-accurate scroll sync between the editor and the preview, including inside block quotes and list items
- Undo / redo in the editor (`Ctrl+Z`, `Ctrl+Y`), with Markdown syntax colouring. Each file keeps its undo
  history when you follow a link away from it or close its tab: open it again in the same window (or reopen the
  tab with `Ctrl+Shift+T`) and `Ctrl+Z` still works, even for changes you discarded when closing
- Convert Word (`.docx`) and OpenDocument (`.odt`) files to Markdown: just open them (`Ctrl+O`), or run
  `mdview --convert file.docx` from a terminal. No extra software needed
- Large-file mode (over ~1 MB): the window opens immediately and the preview fills in progressively. You can
  edit meanwhile: what is already shown follows first. While editing, only the part of the preview around your edit is rendered again (and, when you change a link
  definition, only the parts that use it), so live preview, colouring and scroll sync keep working. Rendered
  parts are cached, so a large file opens almost instantly the next time
- Regular-expression find (in the editor and the preview, verbose `(?x)` mode included) and replace, with
  `\1` / `\g<name>` group references
- Copy button on every code block (appears on hover)
- Safe to open files from anywhere: raw HTML in a document is shown, but its scripts (including `onerror=` and
  `javascript:` links), forms and plugins don't run. Web and e-mail links open in your browser or mail app when
  you click them; links to other files (a program or script, say) or to other apps (`steam:`, `ms-settings:`...)
  ask first, and nothing opens without a click
- Menu (☰ at the right of the toolbar): **Preferences** (`Ctrl+,`), **Keyboard Shortcuts** (`Ctrl+?` or `F1`),
  **Check for Updates**, **Report an Issue** and **About** (version, library versions, license). See
  [Preferences](#preferences)
- Update notice: when a new version is released on GitHub, an **⬆ Update to x.y.z** button appears (Windows, macOS
  and Linux; see [Update notifications](#update-notifications)). On Linux, running from a clone also offers
  **Update available** whenever your repo changes, and restarts on the new code with your tabs reopened
  (see [Updating without reinstalling](#updating-without-reinstalling-linux-from-a-clone))

## Open from GitHub

Choose **☰ → Open from GitHub…** on desktop or Android. Enter `owner/repo`, a repository URL such as
`https://github.com/NarckI/mdview`, or a GitHub URL containing `/tree/<ref>/<folder>` or `/blob/<ref>/<file.md>`.
mdview uses the default branch unless the URL specifies a ref. It opens the requested file, or the folder’s
`README.md` first when available. Otherwise it opens the first Markdown file it finds there.

Use the desktop folder sidebar or **☰ → Browse owner/repo** on Android to choose another file. Relative
Markdown links and images resolve inside the repository. Back returns to the previous linked document.
**Recent** remembers repositories locally. GitHub documents are read-only. **Save As…** (desktop **Ctrl+S**)
saves a local Markdown copy. Linked files and images stay in the repository.

Public repositories work without a token. For private repositories or higher rate limits, enter a personal
access token with read access to repository contents. mdview sends it only to `api.github.com` over HTTPS.
It stores the token in a separate `github-token` file beside desktop settings (mode 0600 on Unix) or in
Android WebView localStorage. Both are plain text. Leave the field blank to reuse the token. Use **Forget
saved token** and click **Open** on desktop, or tap **Forget token** on Android, to remove it.

mdview caches repository trees in memory for the session and keeps up to 32 MB of file and image responses.
Restart to fetch fresh copies. The limits are 5 MB per Markdown file and 10 MB per image.
Repositories whose recursive tree GitHub truncates cannot be browsed.
If GitHub reports a rate limit, wait for it to reset or supply a token.

## Comments

Select a passage in the preview and click **Comment**, or press `Ctrl+Shift+M`. Commented passages are coloured: click one
to change or delete its comment. The bar at the bottom left lists all comments of the file, copies them as one prompt
(`Ctrl+Shift+C`) and removes them (✕, after asking). The ☰ menu has the same actions.

Comments follow their passage when you or another program edit the file: when lines above it change, when it is moved or
edited a little, and when only the list markers, numbers, indentation or table layout change. If mdview isn't sure where a
passage went, it doesn't guess. The comment stays in the list as "passage changed", and the prompt says so. That happens
when a passage is gone or was rewritten, and also when it reads like others in the file (the same "Status: done" in
several sections) and its surroundings changed too much to tell them apart. If the passage comes back, so does its mark.

The quote has the text you can see: what raw HTML hides, and the inside of a closed `<details>`, is left out. Formulas and
diagrams are quoted as their source. mdview can't notice every trick, such as text covered by a picture, so read the
prompt before you use it on a file you don't trust.

A comment you are still writing survives a reload, following a link and coming back, and closing its tab, but not closing
mdview; the prompt doesn't include it until you save it. The Markdown file itself is never changed, and prints and exports
leave comments out. A file can have up to 200 comments.

**What is stored:** mdview saves your comments in `comments.json` in the [config folder](#preferences), readable only by
your user (mode 0600 on Linux and macOS). For each comment it holds the path of the file, your text, the passage it is
about (the first 8,000 characters or so, and 1,000 of a line) and the start of up to 20 lines on each side of it, so
parts of your documents are in there as plain text. It stays when you use **Clear Recent** or turn off change marks, and
when you delete the document. Comments belong to the path of a file: if you rename or move it outside mdview, they don't
go with it, and are there again when it is back under the old name. **Remove All Comments…** removes those of
the open file; delete `comments.json` to remove them all. If it is ever damaged, mdview starts a new one and keeps the old
one next to it as `comments.json.bad`. Comments on files opened from GitHub are kept only until you close mdview, those on
untitled documents until you close their tab; saving the document as a file stores them.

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
- **Android (7.0+):** `mdview-<version>-android.apk`. Open it on the phone and allow installing from your browser
  or file manager when Android asks. After that mdview updates itself (tap **⬆**), keeping your settings.

## Update notifications

mdview checks the GitHub releases when it starts and every 6 hours (or now: ☰ → **Check for Updates**). When there
is a newer version, the toolbar shows **⬆ Update to x.y.z**; click it to see what changed. Nothing is installed
until you choose to:

- **Linux (installed from the .deb) and Windows:** **Download and install** downloads the new version, checks it
  against the SHA-256 that GitHub publishes for the file, and installs it.
  - Linux: installs with `pkexec apt-get install` (your desktop asks for your password), then offers to restart
    mdview with your tabs reopened.
  - Windows: closes mdview, runs the installer silently (same folder and choices as before) and starts mdview again
    with your tabs.
- **macOS, or running from source:** **Download** opens the download in your browser; install it over the old
  version.

Your settings stay. Set `MDVIEW_NO_UPDATE_CHECK=1` (or untick it in Preferences) to turn the automatic check off.

### Publishing a new version (maintainers)

1. Bump `VERSION` at the top of `src/mdview` and `Version:` in `packaging/DEBIAN/control` (they must match).
2. Commit and push to `main`.

The [Release workflow](.github/workflows/release.yml) then tests the code, builds the Windows installer, the macOS
disk image and the `.deb`, starts each built app once (`--smoke-test`) to check it renders, and publishes release
`v<version>` with the commit messages as notes. Running copies of mdview pick it up at their next check. A push that
doesn't change the version builds nothing.

## Run from source

```bash
sudo apt install python3 python3-gi python3-gi-cairo python3-markdown python3-pygments \
    gir1.2-gtk-3.0 gir1.2-webkit2-4.1
python3 src/mdview path/to/file.md
python3 src/mdview --help              # all command-line options
```

On older Debian releases use `gir1.2-webkit2-4.0` instead of `gir1.2-webkit2-4.1`.

On Windows or macOS (or for the Qt version on Linux):

```bash
pip install PySide6 markdown pygments
python3 src/mdview path/to/file.md            # Windows/macOS use Qt automatically
python3 src/mdview --qt path/to/file.md       # force the Qt version on Linux (or MDVIEW_UI=qt)
python3 src/mdview --edit path/to/file.md     # open with the editor shown (e.g. EDITOR="mdview --edit")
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
python3 tests/run_all.py               # everything below plus the Android tests, side by side (about a minute)
python3 -m unittest discover tests     # scanning, chunking, colouring, regex translation, undo
python3 tests/gui_test.py              # drives the real window off screen (needs an X11 display)
QT_QPA_PLATFORM=offscreen python3 tests/qt_gui_test.py   # the same for the Qt (Windows/macOS) version
python3 src/mdview --qt --smoke-test   # renders a sample page in the Qt window, exit code 0 = OK
```

`run_all.py` counts a suite that can't run as a failure. Name suites to run only those (`run_all.py unit gtk`), and set
`MDVIEW_QT_PYTHON` to a Python that has PySide6.

## Android

The Android app lives in `mobile/`: a [Capacitor](https://capacitorjs.com) app (the web UI in Android's WebView)
plus a small native plugin for files. It is one document at a time rather than tabs.

- Open `.md` files from the file manager (**Open with → mdview**), from **Share**, or with **☰ → Open**. Files opened
  with ☰ → Open stay in **Recent**; files from other apps usually can't be reopened later (Android only lends them).
- GitHub-style preview (light/dark/auto theme, text size, syntax colours, task lists, strikethrough, bare links,
  footnotes, front matter as a table, math, Mermaid diagrams, copy buttons on code blocks).
- Editor with a formatting bar above the keyboard (undo/redo, heading, bold, italic, code, link, lists, task,
  quote, indent); Enter continues lists. On tablets and in landscape (840 px+) the editor and preview are side by side.
- **Tick task boxes** (`- [ ]`) by tapping them in the preview. A tick is an edit that isn't saved yet: tap **Save** to keep
  it, or tap the box again to take it back. Boxes in raw HTML and in files from GitHub can't be ticked.
- Tap a heading in **☰ → Outline** to jump there. The app remembers your place when you reopen the same file URI.
- **See what changed:** when another app changed the file, new text gets a green bar and a red line shows where text was
  removed, also for changes made while the file was closed. The button at the bottom left goes from change to change, and
  ✕ clears the marks. Your own edits aren't marked, and prints and shared files leave the marks out. For this the app keeps
  a short code (a hash) per line of the last 200 files (fewer if they are long), never their text. Files from GitHub aren't
  marked. Turn it off with **Mark what changed** in ☰.
- Edit ↔ preview keeps your place. Find in the preview and find/replace in the editor (match case, regex).
  A regular expression that takes too long is stopped with a message. **All** is one undo step, in long files too.
- Lists or quotes nested more than about 50 to 100 deep show their innermost part as text.
- Saves back to the same file when the app that provided it allows it, otherwise offers **Save a copy**. Unsaved
  changes are kept as a draft and offered back if the app is closed.
- Choose **☰ → Print or save as PDF…** to print the rendered document or select **Save as PDF** in Android’s print dialog.
- Use **☰ → Share…** to send the current edits as a Markdown file, standalone HTML, or plain text.
- If the WebView stops unexpectedly, mdview tries to reopen the document and recover its latest draft.
- When Android restarts the app's screen (you changed the font size, or it needed memory while mdview was in the
  background), the document comes back as it was, with unsaved text, mode and place, and so do undo and redo (the newest
  steps, up to about 300,000 characters), the files **Back** returns to and the find bar. A file you were picking or saving
  at that moment is still opened or saved. Files from GitHub have to be opened again. Swiping mdview away in the recent
  apps ends it: the next start shows the start page.
- Shows **⬆ x.y.z** when a newer release is out. **Update** downloads it inside the app, checks it against GitHub's
  SHA-256 checksum and opens Android's installer: confirm there, then tap **Open**. The first time, Android asks you to allow
  installing apps from mdview. Your document, with unsaved changes, opens
  again afterwards. (Up to 1.37.0 the button opened the browser instead.)
- Choose **Open folder** on the welcome screen or in ☰ and grant access once. Under **Folders**, browse the folder
  and its subfolders. Relative Markdown links and images work inside that tree. Back returns to the previous file.
  To forget a folder and release access, tap **✕** beside it. If you opened a file separately, tap a relative link
  or image placeholder to grant access. Some file providers require reopening the file through **Folders**.
- **Search a folder:** open it under **Folders** and type in **Search text in this folder**. mdview looks through the
  Markdown and text files of that folder and all its subfolders, except hidden ones and `node_modules`. Results appear as
  they are found, by file, with the matching lines. Tap one to open the file in the preview at the match; Back returns to the results.
  - Upper and lower case are the same. The open file is searched with your unsaved edits.
  - Files over 10 MB and files that can't be read are skipped and counted. A search lists up to 100 lines per file and
    10,000 in all, and stops after 20,000 files or 5,000 folders. It says so when it stops early.
  - Phones read files one by one, so a folder with thousands of files takes a while. The search waits while a result is open.
  - It searches the Markdown source, so a match in a link address, for example, can't be marked in the preview.
  - GitHub repositories can't be searched this way.
- `[[Note]]` links work there too: mdview looks next to the file first, then for a note with that name anywhere in the
  open folder or GitHub repository. In a very large folder it stops after 2,000 subfolders or 20,000 entries.
- **Comments:** select text in the preview, tap **Comment** at the bottom right and write your note. Commented passages are
  coloured: tap one to change or delete its comment. **☰ → Comments** lists all comments of the file, with **Copy as
  prompt**, **Share…** and **Delete all**. The prompt is the same as on the desktop (see [Comments](#comments)).
  - Comments follow their passage when the file changes. The phone is stricter than the desktop: if it isn't sure where a
    passage went, the comment says "passage changed".
  - Back keeps a note you haven't saved: it is in ☰ → Comments as "unfinished". **Cancel** throws it away.
  - Comments are stored on the phone as plain text, together with their passage and a few lines around it. This includes
    comments on GitHub files. They stay when you forget a folder or remove the file from Recent. **Delete all** removes
    those of the open file; clearing mdview's storage in Android's settings removes everything.
  - Comments on a new file go with it when you save it, and are gone if you discard it. **Save a copy** takes them along.
  - They are never in the file, in prints or in what you send with ☰ → Share. A file can have up to 200.
- Large files (over about 200 KB) show the part you were reading first. The rest of the page follows in the background,
  so the scroll bar still changes for a moment.
- Editor colouring is still unavailable.

Build it (needs Node 22, JDK 21 and the Android SDK):

```bash
cd mobile
npm ci
npm test                          # renderer, find, version checks
npm run sync                      # bundles src/ into www/ and copies it into android/
cd android && ./gradlew assembleGithubDebug   # app/build/outputs/apk/github/debug/app-github-debug.apk
```

The version is the desktop's (`VERSION` in `src/mdview`): Gradle reads it, so a release covers every platform.
CI (`.github/workflows/android.yml`) builds and signs the APK and installs it on an emulator as a smoke test.
On branches it also lets an old build update itself to the latest release (`mobile/tools/update-test.py`).
`node build.mjs --dev` plus any static server on `mobile/www` runs the UI in a desktop browser (with a file-input
fallback instead of the native plugin).

## Build the .deb

```bash
./build-deb.sh        # writes dist/mdview_<version>_all.deb
```

## Preferences

Open them from the ☰ menu or with `Ctrl+,` (`Cmd+,` on macOS). Changes apply at once, to every open tab:

- **Theme**: follow the system, light or dark (same as `Ctrl+D`)
- **Show front matter** (on by default) controls the YAML table in previews and rendered exports.
- **Preview width**: normal (900 px), wide (1200 px) or the full window
- **Editor font**: the system monospace font, or any monospaced font and size (zoom still scales it)
- **Wrap long lines** in the editor (on by default)
- **Open files in edit mode**: show the editor next to the preview whenever a file is opened
- **Restore tabs on startup without files** (off by default) reopens saved files and selects the last active tab. Unsaved changes and untitled buffers are excluded.
- **Sync scrolling** between the editor and the preview (on by default)
- **Check GitHub for new versions** (on by default; **Check for Updates** in the menu always works)
- Keyboard shortcuts are changed in their own window: see [Shortcuts](#shortcuts)

They are saved in `settings.json` in the config folder (`~/.config/mdview` on Linux, `%APPDATA%\mdview` on
Windows, `~/Library/Application Support/mdview` on macOS), next to the theme and zoom level.

## Shortcuts

These are the defaults. To change one, open **Keyboard Shortcuts** (☰ menu, `Ctrl+?` or `F1`), click its key and
press the new one (`Esc` cancels, `Backspace` removes the shortcut). A key already used by another action moves to
the new one; ↺ puts a single shortcut back and **Reset All** puts them all back. Your choices are saved in
`settings.json` (`"shortcuts": {"replace": ["Ctrl+Shift+J"]}`), using `Ctrl` for Cmd on macOS. Tab switching
(`Ctrl+Tab`, `Alt+1`...`9`), undo/redo, copy/paste and `Esc` stay fixed, and a shortcut needs `Ctrl` or `Alt` unless
it is an F key, so it can't get in the way of typing.

| Key | Action |
| --- | --- |
| `Ctrl+N` | New blank file (in a new tab) |
| `Ctrl+O` | Open a file (in a new tab) |
| `Ctrl+Shift+F` | Open Folder… |
| `Ctrl+B` | Toggle folder sidebar |
| `Ctrl+Shift+E` | Export HTML… |
| `Ctrl+Shift+W` | Export Word (.docx)… |
| `Ctrl+P` | Print… |
| `Ctrl+Shift+P` | Export PDF… |
| `Ctrl+W` | Close the current tab |
| `Ctrl+Shift+T` | Reopen the last closed tab (with its undo history) |
| `Ctrl+Tab` / `Ctrl+Shift+Tab` | Switch to the previous / next tab in most-recently-used order (hold `Ctrl`, tap `Tab` to go further back, release to switch, `Esc` to cancel) |
| `Ctrl+PgDown` / `Ctrl+PgUp` | Next / previous tab in tab-bar order |
| `Alt+1` ... `Alt+9` | Jump to that tab |
| `Alt+Left` / `Alt+Right`, mouse back / forward | Back / forward through followed links in this tab |
| `Ctrl+E` | Toggle edit mode |
| `Ctrl+Shift+O` | Toggle outline |
| `Ctrl+S` | Save |
| `Ctrl+Shift+S` | Save As… |
| `Ctrl+Z` / `Ctrl+Y` (or `Ctrl+Shift+Z`) | Undo / redo (while the editor has focus, or in the preview for ticked boxes) |
| `Ctrl+F` / `Ctrl+H` | Find / find and replace |
| `F3` / `Shift+F3` | Next / previous match |
| `Ctrl+Shift+G` (`Cmd+Option+G` on macOS) | Search in the text of all files in the open folder |
| `F10` | Open the ☰ menu (arrow keys to navigate, Esc to close) |
| `Ctrl+Shift+D` | Toggle bookmark |
| `F8` / `Shift+F8` | Next / previous change since you last read the file |
| `Ctrl+F8` | Hide change marks |
| `Ctrl+Shift+M` | Comment on the selected text |
| `Ctrl+Shift+C` | Copy comments as a prompt |
| `F5` | Slideshow (full screen) |
| `Right` / `Down` / `PgDown` / `Space` / `Enter` / click | In the slideshow: scroll down a long slide, then the next slide |
| `Left` / `Up` / `PgUp` / `Shift+Space` / `Backspace` | In the slideshow: the same, back |
| `Home` / `End` | In the slideshow: first / last slide |
| `Esc` / `F5` | In the slideshow: close it |
| `Ctrl+D` | Cycle theme (Auto, Light, Dark) |
| `Ctrl+=` (or `Ctrl++`) / `Ctrl+-` | Zoom in / out (also `Ctrl+scroll`) |
| `Ctrl+0` | Reset zoom to 100% |
| `Ctrl+R` | Reload from disk |
| `Ctrl+Q` | Quit |
| `Ctrl+,` | Preferences |
| `Ctrl+?` / `F1` | Keyboard shortcuts window (where you can change them) |

## Troubleshooting

If the app does not start, run it from a terminal (`mdview file.md`). On Linux, mdview logs error
types and locations in `~/.cache/mdview/errors.log` (up to 256 KiB). **☰ → Copy Diagnostics** copies
versions, config and cache paths, and the last 50 log lines to the clipboard. Review paths before sharing.

Rendered parts of large files are cached in `~/.cache/mdview/chunks` (on Windows `%LOCALAPPDATA%\mdview\cache`,
on macOS `~/Library/Caches/mdview`), up to 200 MB, oldest removed first. `seen`, next to it, holds the line codes for
**See what changed**. Both are safe to delete.

## Known limitations

- Scroll sync pairs each source block with its rendered element (every block in 268 of 269 real-world files
  tested). Broken raw HTML, such as an unclosed inline tag, can still leave blocks unpaired; the sync then
  interpolates between their neighbours
- Files over ~400 KB are coloured around the visible part of the editor as you scroll
- The first time a large file (over ~1 MB) is opened, its preview fills in piece by piece (about 1.5 s per MB);
  later opens come from the cache. Footnotes are numbered in definition order across chunks. Edits
  refresh affected chunks and update the endnotes when definitions or backlinks change
- Preview regex search uses the browser's engine: Python syntax is translated, but atomic groups `(?>...)`,
  possessive quantifiers and scoped flags `(?i:...)` show "Not supported in the preview" (they work in the
  editor). Replace works on the editor text, so `Ctrl+H` switches Edit on
- A regular expression that needs more than 3 seconds, such as `(a+)+$`, is stopped and the find bar says "Takes too long".
  In the preview, the page is then loaded again. Some of these are given up by the browser's engine itself, and
  the find bar then says that there are no results
- Lists and quotes nested more than 100 levels deep are shown at level 100
- Inline `$...$` math must start and end on the same line (`$$...$$` may span lines); a formula with a `|` inside
  a table cell splits the cell, as on GitHub
- Mermaid diagrams are drawn in strict mode: `click` callbacks and links inside diagrams don't work. Text inside a
  diagram's shapes is only found by the preview search where Mermaid draws it as HTML (most flowchart labels)
- In a file over ~1 MB, task boxes inside footnotes can't be ticked in the preview.
- Undo histories are kept for up to 20 files until the window is closed (not across restarts), and not for
  files in large-file mode

## License

MIT, see [LICENSE](LICENSE). Bundled: [KaTeX](https://katex.org) (MIT, `src/vendor/katex/LICENSE`) and
[Mermaid](https://mermaid.js.org) (MIT, `src/vendor/mermaid/LICENSE`).

## Converting Word and OpenDocument files

Open a `.docx` or `.odt` file (or pass it on the command line) and mdview asks where to save the Markdown,
converts it, and opens the result in a new tab. Images are saved in a `<name>_media` folder next to it.
If images of another document are already there, the folder is called `<name>_media2`.

From a terminal, without opening a window:

```
mdview --export-docx notes.md               # writes notes.docx next to notes.md
mdview --export-docx notes.md -o draft.docx --force  # replace an existing output
mdview --convert report.docx                # writes report.md (and report_media/) next to it
mdview --convert report.odt -o notes.md     # choose the output file
mdview --convert report.docx -o -           # print Markdown to stdout (images are not extracted)
mdview --convert report.docx --force        # overwrite an existing .md
```

What comes across: headings, paragraphs, bold / italic / strikethrough (as `<del>`), inline and block code
(monospace fonts or code styles), links, bulleted and numbered lists (nested), tables, block quotes, images,
footnotes (as superscript numbers with a list at the end) and line breaks. Pictures keep their links.

What does not: colours, fonts and layout, underline, text boxes, comments, tracked-change history, and
formulas. Old binary `.doc` and `.rtf` files are not supported; save them as `.docx` or `.odt` first.
Tables become plain Markdown tables, so merged cells are flattened.
