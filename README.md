# FAG

A personal Windows desktop app for archiving Fimfiction stories. It downloads stories, keeps them in an offline library with collections, and has a built-in reader.

* **Downloader**: give it story links, group-folder links or story IDs. It indexes every page of a folder by following the links actually present on each page, so you can review what it found before downloading. Each story is fetched with Fimfiction's own HTML export (`/story/download/<id>/html`). Every download is validated and promoted into place atomically. The queue supports pausing, stopping, retrying, filtering and live progress.
* **Library**: Fimfiction-style story cards with cover, rating, tags, description, statistics and reading progress, in three views: detailed, grid and compact. It has nested folders, automatic collections, favourites, offline search and combinable filters.
* **Reading**: a bookshelf dashboard with Continue Reading, Want to Read, Recently Opened, Finished and reading statistics.
* **Reader**: renders the downloaded HTML with chapter navigation, typography settings, light/sepia/dark themes, bookmarks, highlights and notes, full screen and a distraction-free mode. It resumes exactly where you stopped.

---

## 1. Installation

| Build | File | Windows versions |
|---|---|---|
| Modern | `FAG.exe` | Windows 10 and 11, 64-bit |
| Legacy | `FAG_Legacy.exe` (only if listed in DELIVERY.md) | Windows 7 SP1, 8 and 8.1, 64-bit |

There is no installer. Put the `.exe` in a folder of its own, for example `C:\FAG\`, and run it. Everything the app writes stays next to the exe:

```
FAG\
├── FAG.exe
├── stories\<Story Title>\story.html, cover.jpg, metadata.json, versions\ (older copies)
├── database\library.db
├── settings\settings.json, cookies.json, webprofile\ (built-in browser profile)
├── logs\application.log
└── backups\  (daily automatic database backups, keeps 7)
```

The exe is a single file that unpacks itself on every start, so the first launch takes 5–15 seconds. Windows SmartScreen may warn about an unsigned app. Choose *More info → Run anyway*.

## 2. First-time setup

1. Start the app. With an empty library it opens on the **Downloader**.
2. Open **Settings (gear icon) → Downloads** and check:
   * *Parallel downloads*: default 2. Keep this low to be polite to the site.
   * *Delay between requests*: default 1 s.
   * *Story folder*: defaults to `stories\` next to the exe.
   * *Fall back to fimfetch.net*: on by default (see §4).
3. If you want mature or members-only stories, log in first (§3).

## 3. Authentication

You only need an account for mature stories and stories hidden from guests. Your password is never stored; only session cookies are kept.

* **Recommended:** go to *Settings → Account → Log in with built-in browser* and log in on fimfiction.net in the window that opens. The downloader shares that browser's cookies.
* **Username/password:** uses the site's own login form endpoint. This is best effort: if the site asks for a browser check, use the built-in browser instead.
* **Cookie import:** paste a `name=value; …` cookie header, or pick a Netscape `cookies.txt` exported from your usual browser.
* *Check login status* shows whether the session works. *Log out* clears every stored cookie.

**Cloudflare browser checks.** Fimfiction sometimes answers automated clients with a "Just a moment…" Cloudflare page. The app detects this and never saves that page as a story. With *Connection: Automatic*, it then sends requests through the built-in browser session instead. If a check is still needed, a banner asks you to open the built-in browser, complete the check yourself and press *Done*, then use *Retry failed*. The app never tries to bypass the check automatically, and TLS certificate verification is never disabled.

## 4. Downloading folders and stories

1. Paste one or more links into the box. Mixed lists work: group folders such as `https://www.fimfiction.net/group/198207/folder/80431/one-human-in-equestria`, story links, or bare story IDs.
2. Pick one of two buttons:
   * **Index** finds every story on every page of the folder without downloading anything. The *Discovered stories* table shows cover, title, author, rating, tags, word and chapter counts, and whether each story is already archived. Choose stories with the check boxes (*Select all / Only new / Select none*), then press **Download selected**.
   * **Download all** indexes and downloads everything in one go.
3. The **queue** shows cover, story, rating, words, status, real transfer progress (from Content-Length when the server sends it, otherwise estimated from the word count), speed and details.
   * Click a statistic tile, such as *Failed*, to filter the queue. You can also use the filter menu and the *Find in queue* box. Click a column header to sort.
   * Select a failed row to see the full error message below the table. *Copy* puts it on the clipboard.
   * *Select all, Retry selected, Remove selected, Pause/Resume, Stop all* and *Clear completed* act on the queue.
4. A folder is imported as a **Fimfiction folder** collection in the Library. Right-click it and choose *Check Fimfiction folder for new stories* to pick up stories added later.

**Reliability rules:**
* Each download streams into a `.part` file. It must pass validation before it becomes `story.html`. Validation checks the exact byte count against Content-Length, that the UTF-8 does not end mid-character, the `</html>` terminator, a single `<body>`, balanced `<article>` chapters, the expected chapter count, and that the file is not a login, Cloudflare, 404 or error page. Only then is it written with a temp-file + `os.replace` swap.
* `.part` files are never renamed into place unvalidated. Leftovers are deleted at startup.
* Network errors, 5xx responses, 429 and incomplete transfers are retried with backoff (*Settings → Automatic retries*). Errors that will not go away (404, login required) are not retried.
* Stories already archived are skipped. Duplicate links in one submission are de-duplicated.
* After a crash or exit, interrupted downloads are re-queued and interrupted folder indexing resumes from its saved cursor.
* Re-downloading a story keeps the previous copy in `versions\`.
* **fimfetch.net fallback:** if Fimfiction refuses a story (deleted, hidden, login or browser check), or a transfer is still incomplete after the last retry, the same HTML export is fetched from `https://fimfetch.net/download_story.php?story=<id>&html`. It passes the same validation, except the chapter count, because the archive copy can be older. Such stories are labelled *fimfetch copy* in the Library. You can turn this off or change the address in Settings.

## 5. Library organisation

* **Views:** *Detailed* (Fimfiction story boxes), *Grid* (large covers) and *Compact* (dense rows for big archives). The buttons are at the right of the toolbar, and your choice is remembered.
* **Open a story:** click a card. Use Ctrl- or Shift-click to select several stories, or drag them to a folder.
* **Right-click a story:** Open/Continue reading, Add to favourites, Add to/Move to folder, Remove from this folder, Reading status, Check for updates, Refresh metadata, Download again/Download update, Open story on Fimfiction, Show files, Remove from library.
* **Collections panel:**
  * *All stories*.
  * *Automatic Collections*: Favourites, Unread, Currently reading, Completed stories, Recently downloaded (30 days), Long stories (100k+ words), and Updates available (shown when there are any).
  * *Fimfiction folders*, which preserve the original folder.
  * *My folders*, which can be nested. Right-click for *New subfolder, Rename, Move into, Delete*.
* **Folders:** drag stories onto a folder to add them, or hold **Shift** while dropping to move them. One story can sit in several folders without duplicating files. Deleting a folder never deletes its stories, and its sub-folders move up one level. Each folder remembers its own sort order.
* **Search:** the top bar and the Library search box both search titles, authors, descriptions, tags, genres and characters, offline, as you type.
* **Filters:** the *Filters* button opens a right-hand panel. It covers rating, completion status, reading status, genre, tag, character, author, word range, chapter range, download date range, favourites only, updates available, and including stories not yet downloaded. Filters combine with each other and with search. Each active filter shows as a chip above the list, with ✕ to remove it and *Clear all* to remove every filter.
* **Random story:** picks a random story from what is currently shown, so it respects search and filters.
* **Sorting:** name, author, word count, rating, download date, publication date, last update, chapter count, reading progress, completion status, likes, last opened, and folder order.

## 6. Reading

* Opening a story adds it to **Reading → Currently Reading**. The most recently opened story is featured at the top with a *Continue Reading* button.
* The shelves scroll sideways. Right-click a book to change its shelf or toggle it as a favourite.
* *Reading statistics* shows total reading time, estimated words read, stories finished, a monthly activity chart and recent reading sessions.
* **Reader controls:**
  * Back.
  * Contents/notes panel (Ctrl+T).
  * Previous chapter, chapter list, next chapter (Ctrl+←/→).
  * Bookmark (Ctrl+B).
  * Highlight the selected text with an optional note (Ctrl+H).
  * **Aa** for typography: font, size, line spacing, paragraph spacing, text width, indent, and light, sepia or dark theme.
  * Distraction-free mode (F10).
  * Full screen (F11).
  * Space and PgUp/PgDn page through the text. Ctrl +/− changes the font size. Esc steps back out.
* The footer shows progress through the chapter and through the whole story separately.
* **Position saving:** the position is stored as *chapter + fraction of the chapter*, so it survives font and width changes. It is saved at most every 5 seconds while you scroll, straight after a chapter jump, and when you close the reader. Reading time only counts while the window is active and you have scrolled within the last 2 minutes. A story counts as finished at the end of the last chapter.

## 7. Settings

| Tab | Contains |
|---|---|
| Downloads | Story folder, parallel downloads, automatic retries, request delay, timeout, connection mode (automatic, direct or built-in browser), fimfetch fallback, covers, full metadata from story pages, skip already-archived stories, mature content |
| Account | Login status, browser login, username/password login, cookie import, log out |
| Appearance | Light or dark theme, text size, default sort |
| Reader | Same options as the reader's **Aa** popup |
| Library & recovery | See §8 |

Settings save automatically to `settings\settings.json`. A corrupt settings file is renamed to `.corrupt` and the defaults are used.

## 8. Backup, restore and recovery

*Settings → Library & recovery* offers:
* **Back up database now / Restore database from backup.** A safety copy of the current database is always made before a restore, and the backup must pass `PRAGMA integrity_check` first.
* **Full backup / Restore full backup:** a zip containing the database (library, folders, reading progress, bookmarks and notes), `settings.json` and a JSON export. Story files are not included; copy the `stories` folder yourself.
* **Export library metadata** as JSON or CSV.
* **Check library consistency:** database integrity, leftover partial files, stories whose files are missing (marked *failed* so you can re-download them), story folders that are not in the library, and duplicate story folders.
* **Validate all archived files:** re-runs the download validation on every `story.html`.
* **Rebuild library index from disk:** re-imports every valid `stories\*\story.html` together with its `metadata.json`, for example after moving the folder or losing the database.
* **Check all stories for updates:** compares the live chapter and word counts and update date with your copy and flags stories that have new chapters.
* **Refresh metadata for all stories**, and **Retry all failed downloads**.

Automatic protection: a daily database backup (the last 7 are kept), consistency checks at startup, and crash logs in `logs\application.log`.

## 9. Rebuilding the executable

You need Windows 10/11 x64 and Python 3.12 (64-bit).

```bat
cd fimfiction_archive
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q tests\test_backend.py
pyinstaller --noconfirm --clean build\FimfictionArchive.spec
```

The result is `dist\FAG.exe`. Check it with `dist\FAG.exe --selftest`, which writes `logs\selftest.json`.

For the legacy build (Windows 7 SP1+), use Python **3.8.10 x64**, `pip install -r requirements-legacy.txt`, then `pyinstaller --noconfirm --clean build\FAG_Legacy.spec`. The app's `app/qt.py` shim selects PySide2 automatically.

Run the tests on any OS with a display, or with `xvfb-run` on Linux:

```bash
python -m pytest -q tests/
```

`tests/mock_server.py` is a local imitation of Fimfiction. It reproduces the real markup and adversarial cases: irregular pagination, truncated transfers, login pages served with HTTP 200, flaky 500 errors, a missing `</html>`, 404s and the fimfetch fallback. Run `python tests/mock_server.py 8765` for manual testing, then `FAG.exe --base-url http://127.0.0.1:8765`.

## 10. Windows compatibility

| | Modern build | Legacy build | Windows XP |
|---|---|---|---|
| Runtime | CPython 3.12, 64-bit | CPython 3.8.10, 64-bit | CPython 3.4.4 is the last release that runs on XP |
| GUI | PySide6 / Qt 6.8 | PySide2 / Qt 5.15 | Qt 5.6 was the last Qt with XP support; PySide2 needs Qt 5.12 or later |
| Embedded browser | QtWebEngine 6.8 (Chromium 122) | QtWebEngine 5.15 (Chromium 83) | QtWebEngine has never supported XP; QtWebKit is only in Qt 5.5 |
| TLS / certificates | OpenSSL 3.0 + certifi CA bundle | OpenSSL 1.1.1 + certifi | XP's SChannel has no TLS 1.2 by default and an outdated root store |
| SQLite | 3.4x with JSON1 | see BUILD_LOG.md | Python 3.4's SQLite lacks JSON1, which the tag filters use |
| Packager | PyInstaller 6.11 | PyInstaller 5.13 | PyInstaller 3.4 was the last for Python 3.4 |

**Why there is no XP build.** No combination of maintained components runs this app on XP:

* **Runtime.** The newest Python for XP (3.4.4) cannot run the code base as written. It lacks postponed annotations and newer standard-library APIs. Its SQLite has no JSON1 extension, and current `requests`, `urllib3`, `beautifulsoup4` and `certifi` no longer support it.
* **GUI and reader.** The last XP-capable Qt (5.6) has no supported Python bindings with the Chromium-based QtWebEngine the reader depends on.
* **HTTPS.** A legitimate XP HTTPS stack would mean bundling OpenSSL 1.0.2 with a current CA file, both end-of-life, and Cloudflare's checks would still require a modern browser engine.
* **Testing.** An XP build could not be tested here, so it would be untested.

The project brief ruled out shipping a broken XP build or weakening certificate checks. The app does include a non-WebEngine reader fallback (QTextBrowser) and a Qt5/Qt6 shim, so a community XP port would start from those.

## 11. Known limitations

* Live Fimfiction could not be reached from the build machine: Cloudflare answered every request with a browser challenge. Folder and story parsing was therefore developed against the documented Fimfiction markup and verified with a faithful local mock. The real fimfetch.net export format *was* verified with a live 1.17 MB, 64-chapter story. If Fimfiction changes its markup, the parser falls back to generic `/story/<id>` link discovery.
* The username/password login uses the site's AJAX endpoint and may stop working if the site changes. Browser login is the reliable path.
* Highlights are drawn inline only in the QtWebEngine reader. In the QTextBrowser fallback they are listed in the notes panel.
* The single-file exe unpacks to a temporary folder on every launch (5–15 s on the first run).

## 12. Linux builds

| File | Notes |
|---|---|
| `FAG-linux-x86_64` | Single-file executable. Run `chmod +x` on it, then `./FAG-linux-x86_64`. Data is stored next to it. |
| `FAG-x86_64.AppImage` | Run `chmod +x` on it, then `./FAG-x86_64.AppImage`. Data is stored next to the .AppImage file. |

Both builds were made on Ubuntu 24.04 with Python 3.13 and PySide6. They need x86-64 Linux with **glibc 2.39 or newer**, for example Ubuntu 24.04+, Debian 13, Fedora 40+ or Arch. The AppImage needs FUSE 2 (`libfuse2`). Without it, run `./FAG-x86_64.AppImage --appimage-extract-and-run`. If the embedded browser fails to start inside a sandboxed container, set `QTWEBENGINE_DISABLE_SANDBOX=1`.

To rebuild: `build/linux/build_linux.sh` (needs `appimagetool` on PATH).

## 13. Groups and authors (v1.3–2.0)
* **Groups:** paste a group link (e.g. `https://www.fimfiction.net/group/824/twilights-library`). *Index* reads the group page and its folder-list pages, then every folder and, recursively, every sub-folder. It shows the result for review; *Download all* starts only after indexing completes successfully. The group's identity always comes from the requested id: the page's URL and canonical id must match it, and "Similar groups" boxes are ignored. A single folder link (`/group/<id>/folder/<id>/…`) is indexed under its own group with its sub-folders.
* **Authors:** paste a profile link (`https://www.fimfiction.net/user/<id>/<name>`). Every page of the user's story list is indexed, and only stories whose author link carries that user id are kept. They appear under **Authors** in the Library. Right-click an author to refresh it or to download only new stories.
* **Images:** group icons, banners, folder and description images and author avatars are downloaded once, keyed by URL hash, into `stories/_groups` and `stories/_authors`, and shown from there, so they work offline.
* **Tag blacklist** (Settings → Downloads, off by default): matching stories are not downloaded from any entry point. They stay listed and marked *Excluded* with the tags responsible. Right-click → *Download anyway* overrides it for that story. Archived stories are never changed.

## 14. Export Centre
The **Export** page (sidebar, below Reading) exports the whole archive, the stories selected in the Library, a group, a folder or sub-folder, or an author.

| Format | Result |
|---|---|
| ZIP archive | `.zip` in the unified format, with the HTML readers |
| Portable HTML library | folder; open `index.html` in any browser, offline |
| EPUB | one EPUB 3 per story (chapters, cover, title/author/description/tags) plus `fag-export.json` |
| Original HTML files | `Author - Title (id).html` copies plus `fag-export.json` |
| Structured archive | unified-format folder (stories, metadata, images, folder relationships) |
| Android archive | `.fagz`, imported by the Android app |
| Disc-ready | ISO images, split into volumes |

Before exporting, the page shows the story count, estimated size, free space and, for discs, the number of discs. Exports run in the background with progress and *Cancel*. Every export writes a manifest with SHA-256 checksums and is verified afterwards. Original story files are never changed; the reader-enabled `read.html` files are separate copies. *Import archive…* merges any FAG archive into the library without overwriting anything.

## 15. Optical discs
Presets: CD-R 700 MB, DVD-R 4.7 GB, DVD-DL 8.5 GB, BD-R 25 GB, BD-XL 100/128 GB, or a custom size. FAG plans the volumes so that no story is split, builds `NAME_01_of_03.iso` (ISO 9660:1999 + Rock Ridge + UDF 2.60) with `.sha256` files and `NAME_volumes.json`, then reads every file back out of each image to verify it. *Burn disc image…* opens the Windows Disc Image Burner, or Brasero/K3b/Xfburn on Linux. **FAG prepares and verifies the images; it cannot confirm that a physical disc was burned correctly.** Check a burned disc by importing it.

## 16. Standalone readers (offline only; no downloader, accounts or indexing)
| Reader | Targets | Notes |
|---|---|---|
| Modern HTML (`index.html`) | Windows 10/11, Vista/7/8, **Windows XP with Firefox ESR 52 or Chrome 49**, Linux (old and new), FreeBSD, macOS, Android browsers | ES5 JavaScript: search, sort, rating filter, groups/folders/authors tree, covers, reading position and bookmarks (stored in browser localStorage) |
| Legacy static HTML (`legacy/`) | **Windows 9x** (IE4+/Netscape), old Linux, text browsers | no JavaScript: story table, folder pages, links to the stories; no search or progress |
| DOS text (`DOS/`) | **MS-DOS / FreeDOS** | 8.3 names, CP437 plain-text stories, `INDEX.TXT`, `READ 0001` via `READ.BAT` (uses `MORE`) |
| Android app (`android/FAG-Reader.apk`) | Android 5.0+ | native reader, §17 |

The HTML readers are one implementation shared by every OS with a browser. FAG does not ship separate native executables for XP, 9x, DOS or FreeBSD: a native GUI for DOS or 9x is not practical, and the browser and text readers are the closest working alternatives. The full FAG desktop app remains Windows 10/11 (and 7 SP1+ legacy) and Linux.

## 17. Android app (`android/`)
A native Java app for Android 5.0+, with no third-party libraries. It imports `.fagz`/`.zip` archives from files or USB storage (Storage Access Framework), or from the desktop over Wi-Fi (*Export → Send to Android over Wi-Fi* shows the address). The re-import of an identical archive is detected. Features:
* Library with covers, search, sort (title, author, words, updated, progress) and rating filter.
* Collections tree (groups → folders → sub-folders, authors, user folders).
* Reader with chapter list, bookmarks, text size, font, margins and line spacing, sepia/light/dark themes and orientation lock. The position is saved every 4 s and on leaving.
* Works fully offline: remote images are blocked unless enabled, and no account is needed.

Build it with `cd android && gradle assembleRelease`, which needs Android SDK 34 (set `sdk.dir` in `local.properties`). The APK is signed with a debug key; sign it with your own key for distribution.

## 18. Architecture notes
The Python code was reviewed for moving parts into C/C++. The hot paths are SQLite (already C), zlib/ZIP (C), SHA-256 (C, via hashlib) and Qt (C++). A port would add a native toolchain to three platforms with no measurable gain, so none was made. Measured on a synthetic 25,000-story library: full list 0.65 s, two-term search 0.035 s, tag+rating filter 0.08 s, folder sorted by words 0.23 s, automatic-collection counts 0.04 s. ZIP and ISO exports stream files from disk; they are not held in memory.

## 19. Known limitations (v2.0)
* Live fimfiction.net could not be reached from the build machine (Cloudflare). Group, folder and author parsing is verified against a local mock of the markup, not the live site.
* The Android APK was built and its archive code tested on the JVM; its screens were **not** run on a device or emulator (no hardware virtualisation available).
* Windows builds were produced and smoke-tested under Wine, not on real Windows.
* EPUB export does not embed remote images inside chapters; it keeps their alt text.

## 20. EXPERIMENTAL — Sega Dreamcast export (v2.0.1)
*Export → Format → "EXPERIMENTAL — SEGA DREAMCAST (bootable .cdi)"* builds a self-booting `.cdi` containing the FAG Reader for Dreamcast (KallistiOS, C) and the selected content: the whole archive, selected stories, a group, a folder or sub-folder, or an author. Before exporting, the page shows the estimated size against the about 650 MB that fits on a self-boot CD. The disc tool is bundled for Windows and Linux. Controller reference, disc layout, build steps, Flycast testing and limitations: see `dreamcast/README.md`. The reader has been tested in Flycast only, not on real hardware.

## 21. DOS reader fix (v2.0.1)
`READ.BAT` now uses its own `PAGER.COM` (668 bytes, `app/export/dos/pager.asm`) instead of `MORE`, which DOSBox does not provide. Keys: Space/PgDn next, B/PgUp back, Home first, Q quit. Tested in DOSBox 0.74.
