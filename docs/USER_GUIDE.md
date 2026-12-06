# FAG user guide

This guide covers the desktop app (Windows and Linux) in detail. For an overview, see the [README](../README.md); to build from source, see [BUILDING.md](../BUILDING.md).

## Contents

1. [First-time setup](#1-first-time-setup)
2. [Authentication](#2-authentication)
3. [Downloading stories and folders](#3-downloading-stories-and-folders)
4. [Groups and authors](#4-groups-and-authors)
5. [Library organisation](#5-library-organisation)
6. [Reading](#6-reading)
7. [Settings](#7-settings)
8. [Themes and the Custom Theme Editor](#8-themes-and-the-custom-theme-editor)
9. [Export Centre](#9-export-centre)
10. [Optical discs](#10-optical-discs)
11. [Standalone readers](#11-standalone-readers)
12. [Backup, restore and recovery](#12-backup-restore-and-recovery)
13. [Architecture notes](#13-architecture-notes)

## 1. First-time setup

1. Start the app. With an empty library it opens on the **Downloader**.
2. Open **Settings (gear icon) → Downloads** and check:
   * *Parallel downloads*: default 2. Keep this low to be polite to the site.
   * *Delay between requests*: default 1 s.
   * *Story folder*: defaults to `stories\` next to the exe.
   * *Fall back to fimfetch.net*: on by default (see *Downloading stories and folders*).
3. If you want mature or members-only stories, log in first (see *Authentication*).

## 2. Authentication

You only need an account for mature stories and stories hidden from guests. Your password is never stored; only session cookies are kept.

* **Recommended:** go to *Settings → Account → Log in with built-in browser* and log in on fimfiction.net in the window that opens. The downloader shares that browser's cookies.
* **Username/password:** uses the site's own login form endpoint. This is best effort: if the site asks for a browser check, use the built-in browser instead.
* **Cookie import:** paste a `name=value; …` cookie header, or pick a Netscape `cookies.txt` exported from your usual browser.
* *Check login status* shows whether the session works. *Log out* clears every stored cookie.

**Cloudflare browser checks.** Fimfiction sometimes answers automated clients with a "Just a moment…" Cloudflare page. The app detects this and never saves that page as a story. With *Connection: Automatic*, it then sends requests through the built-in browser session instead. If a check is still needed, a banner asks you to open the built-in browser, complete the check yourself and press *Done*, then use *Retry failed*. The app never tries to bypass the check automatically, and TLS certificate verification is never disabled.

## 3. Downloading stories and folders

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

## 4. Groups and authors

* **Groups:** paste a group link (e.g. `https://www.fimfiction.net/group/824/twilights-library`). *Index* reads the group page and its folder-list pages, then every folder and, recursively, every sub-folder. It shows the result for review; *Download all* starts only after indexing completes successfully. The group's identity always comes from the requested id: the page's URL and canonical id must match it, and "Similar groups" boxes are ignored. A single folder link (`/group/<id>/folder/<id>/…`) is indexed under its own group with its sub-folders.
* **Authors:** paste a profile link (`https://www.fimfiction.net/user/<id>/<name>`). Every page of the user's story list is indexed, and only stories whose author link carries that user id are kept. They appear under **Authors** in the Library. Right-click an author to refresh it or to download only new stories.
* **Images:** group icons, banners, folder and description images and author avatars are downloaded once, keyed by URL hash, into `stories/_groups` and `stories/_authors`, and shown from there, so they work offline.
* **Tag blacklist** (Settings → Downloads, off by default): matching stories are not downloaded from any entry point. They stay listed and marked *Excluded* with the tags responsible. Right-click → *Download anyway* overrides it for that story. Archived stories are never changed.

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
  * **Aa** for typography: font, size, line spacing, paragraph spacing, text width, indent, and the reader theme.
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
| Appearance | Application theme, Custom Theme Editor, text size, default sort |
| Reader | Same options as the reader's **Aa** popup |
| Library & recovery | See *Backup, restore and recovery* |

Settings save automatically to `settings\settings.json`. A corrupt settings file is renamed to `.corrupt` and the defaults are used.

## 8. Themes and the Custom Theme Editor

FAG 2.0.2 has a theme system that covers the whole app, the reader, exported HTML libraries, the Android app
and the Dreamcast reader. The package format is documented in [THEME_FORMAT.md](THEME_FORMAT.md).

* **Built-in themes:** *Fimfiction Light* and *Fimfiction Dark* (read-only) and the reader-only *Sepia*. The example
  theme **Midnight Library** is installed as an editable theme on first start.
* **Choosing a theme:** *Settings → Appearance → Application theme*. The theme applies at once to every page (top bar,
  sidebar, cards, dialogs, the reader) and is remembered.
* **Custom Theme Editor:** *Settings → Appearance → Custom Theme Editor…*. Tabs:
  * *Application colours*: every colour of the interface (title bar, sidebar, accent, text, backgrounds, panels,
    cards, borders, inputs). Click a colour for the RGB panel, or type a hex value. A contrast check warns when a
    text/background pair falls below WCAG guidance.
  * *Reader appearance*: reader colours, font, size, line height, paragraph spacing, width, margins, indent, and a
    background image with fit/tile/position, page opacity and overlay.
  * *Logos*: application and reader logos (PNG/JPEG, scaled to 512×512 at most).
  * *New, Duplicate, Rename, Delete, Import…, Export…, Reset all colours, Revert changes, Save, Save and use this theme.*
    Editing a built-in theme saves a copy.
* **Portable packages:** *Export…* writes a `.fagtheme` file (a ZIP with `theme.json` and images). *Import…* validates
  it (format version, size limits, image decoding, path checks) and renames it if its id clashes. The same file imports
  on Android, and Android exports import on the desktop.
* **Exported libraries:** every HTML export carries a `themes/` directory with all installed themes and a theme
  selector. The theme in use when you export is the default. See [ARCHIVE_FORMAT.md](ARCHIVE_FORMAT.md#themes-directory).
* **Dreamcast:** discs carry up to 16 themes; press **B** in the library to choose one. See
  [dreamcast/README.md](../dreamcast/README.md#themes).

## 9. Export Centre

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

Before exporting, the page shows the story count, estimated size, free space and, for discs, the number of discs. Exports run in the background with progress and *Cancel*. Every export writes a manifest with SHA-256 checksums and is verified afterwards. Original story files are never changed; the reader-enabled `read.html` files are separate copies. *Import archive…* merges any FAG archive into the library without overwriting anything. It runs in the background, checks every file against the manifest's SHA-256 first, and refuses the whole archive if a file is damaged, the manifest is missing, the format version is newer than this FAG, or any path in it points outside the archive.

## 10. Optical discs

Presets: CD-R 700 MB, DVD-R 4.7 GB, DVD-DL 8.5 GB, BD-R 25 GB, BD-XL 100/128 GB, or a custom size. FAG plans the volumes so that no story is split, builds `NAME_01_of_03.iso` (ISO 9660:1999 + Rock Ridge + UDF 2.60) with `.sha256` files and `NAME_volumes.json`, then reads every file back out of each image to verify it. *Burn disc image…* opens the Windows Disc Image Burner, or Brasero/K3b/Xfburn on Linux. **FAG prepares and verifies the images; it cannot confirm that a physical disc was burned correctly.** Check a burned disc by importing it.

## 11. Standalone readers

| Reader | Targets | Notes |
|---|---|---|
| Modern HTML (`index.html`) | Windows 10/11, Vista/7/8, **Windows XP with Firefox ESR 52 or Chrome 49**, Linux (old and new), FreeBSD, macOS, Android browsers | ES5 JavaScript: search, sort, rating filter, groups/folders/authors tree, covers, reading position and bookmarks (stored in browser localStorage) |
| Legacy static HTML (`legacy/`) | **Windows 9x** (IE4+/Netscape), old Linux, text browsers | no JavaScript: story table, folder pages, links to the stories; no search or progress |
| DOS text (`DOS/`) | **MS-DOS / FreeDOS** | 8.3 names, CP437 plain-text stories, `INDEX.TXT`, `READ 0001` via `READ.BAT` (uses `MORE`) |
| Android app (`android/FAG-Reader.apk`) | Android 5.0+ | native reader, the Android section of the README |

The HTML readers are one implementation shared by every OS with a browser. FAG does not ship separate native executables for XP, 9x, DOS or FreeBSD: a native GUI for DOS or 9x is not practical, and the browser and text readers are the closest working alternatives. The full FAG desktop app remains Windows 10/11 (and 7 SP1+ legacy) and Linux.

## 12. Backup, restore and recovery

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

## 13. Architecture notes

The Python code was reviewed for moving parts into C/C++. The hot paths are SQLite (already C), zlib/ZIP (C), SHA-256 (C, via hashlib) and Qt (C++). A port would add a native toolchain to three platforms with no measurable gain, so none was made. Measured on a synthetic 25,000-story library: full list 0.65 s, two-term search 0.035 s, tag+rating filter 0.08 s, folder sorted by words 0.23 s, automatic-collection counts 0.04 s. ZIP and ISO exports stream files from disk; they are not held in memory.
