# FAG — Fimfiction Archive

FAG is a personal, offline-first archiver for [Fimfiction](https://www.fimfiction.net) stories. It downloads
single stories, whole group folders, entire groups and authors' story lists into a local library, then lets you
organise, read and export them without a connection. It runs on Windows and Linux as a desktop app and on
Android as a native app. It can also export your archive to portable HTML, EPUB, optical-disc images, a DOS text
reader and an experimental bootable Sega Dreamcast disc.

**Version 2.0.2.** [Changelog](CHANGELOG.md) · **[Building from source → BUILDING.md](BUILDING.md)** ·
[User guide](docs/USER_GUIDE.md)

## Main application

![FAG library in grid view with the Fimfiction Light theme](docs/screenshots/linux/desktop-library-grid.png)

## Key features

* **Downloader.** Paste story, group, group-folder or author links, or bare story IDs.
  - *Index* finds every story, following pagination and nested sub-folders, and lets you review the list before
    anything is downloaded.
  - Every download is validated (size, UTF-8, chapter structure, login/Cloudflare/error pages) before it replaces
    anything.
  - The queue survives crashes.
  - When Fimfiction refuses a story, an optional fimfetch.net fallback fetches it.
* **Library.** Fimfiction-style story cards in detailed, grid and compact views.
  - Fimfiction folders and groups are kept with their structure; you can also make your own nested folders.
  - Automatic collections, offline search, and combinable filters for rating, status, tags, characters, length,
    dates and more.
* **Reader.** Chapter navigation, typography settings, bookmarks, highlights and notes, full screen and a
  distraction-free mode. It resumes exactly where you stopped.
* **Themes.** App-wide themes and a **Custom Theme Editor** covering colours, reader background, typography and
  logos.
  - Themes are portable `.fagtheme` files that work on desktop and Android, in exported HTML libraries and on
    Dreamcast discs.
* **Export Centre.** ZIP, portable HTML library, EPUB, original HTML, structured archive, Android `.fagz`, and
  disc images split across CD-R/DVD/BD volumes.
  - Every export has SHA-256 checksums and is verified after it is written.
  - Importing an archive never overwrites a story you already have.
* **Fast with large libraries.** On a 50,000-story test library, the window opens in about 1.2 s and search
  answers in about 0.4 s ([measurements](docs/PERFORMANCE.md)).

## Supported platforms

**Status key:**
* **Stable:** built and tested here.
* **Experimental:** works in testing, but has known gaps or has only been run in an emulator.
* **Unverified:** built and unit-tested, but never run on the target.

| Platform | File | Status |
|---|---|---|
| Windows 10 / 11 (x64) | `FAG.exe` | **Stable**. Tested here under Wine; the project owner reports it works on a real Windows PC¹ |
| Windows 7 SP1 / 8 / 8.1 (x64) | `FAG_Legacy.exe` | **Stable**, tested under Wine only |
| Linux x86-64 (glibc 2.39+) | `FAG-linux-x86_64`, `FAG-x86_64.AppImage` | **Stable** |
| Android 5.0+ | `FAG-Reader.apk` | **Unverified** on devices: built, linted and tested on the JVM (29 tests), never run on a phone or emulator |
| Exported HTML library | `index.html` | **Stable** in Chromium; the legacy no-JavaScript pages were checked in Dillo, NetSurf, lynx and links |
| MS-DOS / FreeDOS | `DOS/` in an export | **Experimental**, tested in DOSBox |
| Sega Dreamcast | bootable `.cdi` | **Experimental**. Tested here in the Flycast emulator; the project owner reports it works on a real Dreamcast console¹ |
| macOS | none | Not built. Running from source may work, but has not been tested |
| Windows XP | none | Not supported ([why](docs/COMPATIBILITY.md#windows-toolchains)) |

¹ Reported by the project owner after the 2.0.2 build, on their own real hardware: a Windows PC and a Dreamcast
console. These reports did not come from the release tests, and the details (Windows version, which `.exe`,
which disc medium on the Dreamcast, which features were tried) were not recorded. Everything else in this table was tested as described in
[docs/TEST_REPORT.md](docs/TEST_REPORT.md).

Details for each target are in [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## Download and installation

Pre-built files are published as assets on the repository's GitHub **Releases** page. If no release is listed
there yet, build them yourself with [BUILDING.md](BUILDING.md), or run from source:
`pip install -r requirements.txt`, then `python main.py`.

* **Windows:**
  - Put `FAG.exe` (or `FAG_Legacy.exe` on Windows 7/8) in a folder of its own, for example `C:\FAG\`, and run it.
    There is no installer.
  - The single-file exe unpacks itself on every start, so the first launch can take 5–15 s.
  - SmartScreen may warn because the exe is unsigned. Choose *More info → Run anyway*.
* **Linux:**
  - Run `chmod +x FAG-x86_64.AppImage`, then `./FAG-x86_64.AppImage`.
  - The AppImage needs `libfuse2`. Without it, run it with `--appimage-extract-and-run`.
  - The plain `FAG-linux-x86_64` binary works the same way.
* **Android:**
  - Copy `FAG-Reader.apk` to the phone and allow installing from that source.
  - The APK is signed with a debug key. See [Android application](#android-application).

All builds keep their data **next to the program file**; nothing is installed system-wide. See
[Data storage and privacy](#data-storage-and-privacy).

## Getting started

1. Start FAG. With an empty library it opens on the **Downloader**.
2. Paste a link, for example a story (`https://www.fimfiction.net/story/<id>/…`), a group folder
   (`…/group/<id>/folder/<id>/…`), a group (`…/group/<id>/…`) or an author (`…/user/<id>/…`).
3. Press **Index** to review what was found, then **Download selected**. **Download all** indexes and downloads in
   one go.
4. Open the **Library**. Click a story to read it, right-click for more actions, and drag stories into folders.
5. To change the look, open **Settings → Appearance**. Pick a theme there, or open the **Custom Theme Editor**.
6. To make a copy for another device, use **Export**. Pick the content and the format, then press **Export**.

Mature and members-only stories need you to log in: use *Settings → Account → Log in with built-in browser*.
FAG never bypasses Cloudflare checks. If a check appears, complete it yourself in the built-in browser.
Every step is explained in the [user guide](docs/USER_GUIDE.md).

## Screenshot gallery

The screenshots below are real captures of FAG running on a real library. FAG archived 15 public Fimfiction
stories itself on 2026-12-06. The covers are the stories' own cover images. Fimfiction showed this build machine a
Cloudflare check, so the downloader used its fimfetch.net fallback for the text and metadata, as the queue
screenshot shows. The covers came from Fimfiction's image server. The folder, the favourites and the reading
progress were made by using the app. Two kinds of screenshot still use invented demo data: groups and authors,
because Fimfiction's group and user pages could not be reached, and theme previews, which show a built-in sample
page. No account, cookie or personal data appears in any screenshot. The stories, covers and illustrations shown belong to their authors and artists.
They appear only to show what the archiver does. [docs/screenshots/README.md](docs/screenshots/README.md) lists
which screenshots use which data.

| | |
|---|---|
| ![Library, detailed view](docs/screenshots/linux/desktop-library-detailed.png) Library, detailed view | ![Story preview](docs/screenshots/linux/desktop-story-preview.png) Story preview with metadata |
| ![Reader](docs/screenshots/linux/desktop-reader.png) Reader | ![Reading dashboard](docs/screenshots/linux/desktop-reading-dashboard.png) Reading dashboard |
| ![Downloader queue](docs/screenshots/linux/desktop-downloader-queue.png) Downloader queue | ![Export Centre](docs/screenshots/linux/desktop-export-centre.png) Export Centre |
| ![Custom Theme Editor](docs/screenshots/linux/desktop-theme-editor.png) Custom Theme Editor | ![Midnight Library theme](docs/screenshots/linux/desktop-theme-midnight-library.png) Midnight Library theme |
| ![Reader with the Midnight Library theme](docs/screenshots/linux/desktop-reader-midnight-library.png) Themed reader | ![Dark theme](docs/screenshots/linux/desktop-theme-dark.png) Fimfiction Dark |
| ![Windows build under Wine](docs/screenshots/windows/windows-library.png) `FAG.exe` under Wine | ![Exported HTML library](docs/screenshots/linux/html-reader-index-midnight.png) Exported HTML library, themed |
| ![Legacy HTML in NetSurf](docs/screenshots/linux/html-reader-netsurf-legacy.png) Legacy HTML in NetSurf (no JavaScript) | ![Android library](docs/screenshots/android/phone-library.png) Android library (JVM-rendered) |
| ![Dreamcast library](docs/screenshots/dreamcast/flycast-library-midnight.png) Dreamcast reader in Flycast | ![DOS reader](docs/screenshots/dos/dosbox-reading.png) DOS reader in DOSBox |

More screenshots:
* [docs/screenshots/linux](docs/screenshots/linux)
* [windows](docs/screenshots/windows)
* [android](docs/screenshots/android): rendered by Robolectric, not on a device; see its README
* [dreamcast](docs/screenshots/dreamcast)
* [dos](docs/screenshots/dos)

## Export formats

| Format | Result | Status |
|---|---|---|
| ZIP archive | `.zip` in the unified [fag-archive format](docs/ARCHIVE_FORMAT.md), with the HTML readers | Stable |
| Portable HTML library | Folder; open `index.html` in any browser, offline, with a theme selector | Stable |
| Legacy static HTML | `legacy/` pages that need no JavaScript (old browsers, text browsers) | Stable |
| EPUB | One EPUB 3 per story, plus `fag-export.json` | Stable |
| Original HTML files | `Author - Title (id).html` copies, plus `fag-export.json` | Stable |
| Structured archive | Unified-format folder | Stable |
| Android archive | `.fagz` for the Android app | Stable (format); app unverified on devices |
| Disc images | ISO 9660 + UDF volumes for CD-R 700 MB, DVD-R 4.7 GB, DVD-DL 8.5 GB, BD-R 25 GB, BD-XL 100/128 GB or a custom size | Stable (images verified); burning not verifiable by FAG |
| DOS text reader | `DOS/`: 8.3 names, CP437 text, `READ.BAT`, `PAGER.COM` | Experimental |
| Sega Dreamcast | Bootable `.cdi` (about 650 MB maximum) | Experimental, emulator only |

Before exporting, the page shows the story count, estimated size, free space and, for discs, the number of
volumes. Original story files are never modified.

## Android application

FAG for Android is a native app with no WebView-wrapped UI. It has six sections: **Library, Download, Groups,
Authors, Reading and Export**.

* It indexes and downloads stories, groups, nested folders and authors on the phone, with the same validation and
  rules as the desktop. A foreground service keeps the queue running.
* The library and reader work fully offline.
* Imports and exports `.fagz`/`.zip` archives. A desktop can send one over Wi-Fi with *Export → Send to Android
  over Wi-Fi*.
* Themes: imports and exports `.fagtheme` files, with an editor. HTML exports carry the same `themes/` directory
  as the desktop.
* Phones get a bottom bar; tablets and landscape get a side rail and grid.

**Status: unverified on devices.** The build machine has no hardware virtualisation, so the app was tested only
on the JVM: 16 core tests against the mock server and 18 Robolectric UI tests. The screenshots are JVM renders. The library and story screenshots show the real
15-story library from the desktop, imported as a `.fagz` through the app's own *Import* path.
The foreground service, file pickers, notifications and the in-app browser's Cloudflare flow have not been
checked on a real Android system. Details are in [android/README.md](android/README.md).

| | | |
|---|---|---|
| ![Android library](docs/screenshots/android/phone-library.png) | ![Android story details](docs/screenshots/android/phone-story-details.png) | ![Android themes](docs/screenshots/android/phone-themes.png) |
| ![First start: open Fimfiction in the browser](docs/screenshots/android/phone-first-run.png) First start | ![Download tab browser-check notice](docs/screenshots/android/phone-download-browser-check.png) Download tab before the browser check | |

## Dreamcast and DOS experimental builds

**Sega Dreamcast (experimental).**
* *Export → EXPERIMENTAL — SEGA DREAMCAST* builds a self-booting `.cdi` disc image. It contains a KallistiOS
  reader and your selected stories.
* The reader has a library with covers, collections, search, chapters, bookmarks, text sizes and up to 16 themes
  from the desktop.
* Progress and the theme are saved to the VMU.
* Tested here in the Flycast emulator. The project owner reports it works on a real console (details not
  recorded; see the note under [Supported platforms](#supported-platforms)).
* See [dreamcast/README.md](dreamcast/README.md).

![Dreamcast reader in Flycast](docs/screenshots/dreamcast/flycast-reader-midnight.png)

**DOS (experimental).**
* Every archive export can include a `DOS/` folder: CP437 plain-text stories with 8.3 names, `INDEX.TXT`,
  `READ.BAT` and a 668-byte pager (`PAGER.COM`).
* Run `READ 0001` to read story 1. In the pager, Space moves to the next page, B to the previous one and Q quits.
* Tested in DOSBox 0.74 only.

## Data storage and privacy

* **Everything stays local.** Data is kept next to the program file:
  - `stories/` holds the story files, covers and cached group and author images;
  - `database/library.db` holds the library;
  - `settings/` holds settings, cookies and the built-in browser profile;
  - `logs/` and `backups/` hold logs and daily database backups.
* FAG has no telemetry, no analytics and no update check. It contacts only Fimfiction (the site and the image
  addresses its pages link to, for covers and group or author images), and fimfetch.net if the fallback is enabled.
* **Passwords are never stored.** Only session cookies are kept, in `settings/`. *Log out* deletes them.
* HTTPS certificate verification is always on and cannot be turned off.
* The Android app keeps its library in its private app storage. Wi-Fi transfer is off until you open that screen,
  and each session uses a random token.
* Exports contain your library and, in `library.json`, your reading progress and bookmarks. They do not contain
  cookies or settings. Think about that before sharing an export.

## Known limitations

* **Live Fimfiction was not reachable from the build machine.** Cloudflare challenged every request, so parsing is
  verified against a faithful local mock and not the live site. If the site's markup changes, indexing may need an
  update.
* **The release tests ran the Windows builds under Wine only.** The project owner reports FAG works on a real
  Windows PC; the Windows version and `.exe` were not recorded.
* **The Android app has never run on a device or emulator.** See [above](#android-application).
* **The release tests ran the Dreamcast reader in Flycast only.** The project owner reports it works on a real
  console; the disc medium and console revision were not recorded.
  - Self-boot CD-Rs do not boot on every console revision.
  - The reader shows no images inside stories and no bold or italic text.
  - CJK text shows as boxes.
  - One disc only (about 650 MB).
* **Disc images are verified, burned discs are not.** FAG cannot check a physical disc. Import a burned disc to
  check it.
* EPUB export keeps the alt text of remote images inside chapters rather than embedding the images.
* The username/password login uses the site's own endpoint and may stop working if the site changes. Browser login
  is the reliable path.
* Linux binaries need glibc 2.39 or newer. Older systems can run from source.
* No Windows XP build ([why](docs/COMPATIBILITY.md#windows-toolchains)). No macOS build.
* The Windows exe and the Android APK are not code-signed.

## FAQ and troubleshooting

**The download stopped with "browser check" or "Cloudflare".** Open *Settings → Account → Log in with built-in
browser* and complete the check yourself, then press *Retry failed*. FAG will not bypass it.

**A story failed with "login required".** It is mature or members-only. Log in with the built-in browser.

**The first start of `FAG.exe` is slow.** The single-file exe unpacks itself each time. Later starts are faster.

**Windows says the app is unrecognised.** The exe is unsigned. Choose *More info → Run anyway*.

**The AppImage does not start.** Install `libfuse2`, or run it with `--appimage-extract-and-run`. In a container or
as root, set `QTWEBENGINE_DISABLE_SANDBOX=1`.

**I moved the folder, or lost the database.** *Settings → Library & recovery → Rebuild library index from disk*
re-imports every valid story file.

**Will importing an archive overwrite my stories?** No. Imports only add stories and files you don't already have.

**The exported HTML page ignores my theme choice.** Some browsers block `localStorage` for `file://` pages. FAG then
falls back to a cookie. If both are blocked, the page uses the theme chosen at export.

**How do I check an export?** Every export is verified automatically. *Import archive…* also verifies the
checksums before merging.

More help is in the [user guide](docs/USER_GUIDE.md) and in [BUILDING.md → Troubleshooting](BUILDING.md#troubleshooting).

## Documentation and issue reporting

| Document | Contents |
|---|---|
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Every feature of the desktop app in detail |
| [BUILDING.md](BUILDING.md) | Building for Windows, Linux, Android, Dreamcast and DOS; packaging; tests; troubleshooting |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each version |
| [docs/ARCHIVE_FORMAT.md](docs/ARCHIVE_FORMAT.md) | The shared `fag-archive` format used by every export, Android and the readers |
| [docs/THEME_FORMAT.md](docs/THEME_FORMAT.md) | The `.fagtheme` package format and per-platform support |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | What runs where, what was tested, and why there is no XP build |
| [docs/PERFORMANCE.md](docs/PERFORMANCE.md) | Benchmark method and before/after results at 1k–50k stories |
| [docs/TEST_REPORT.md](docs/TEST_REPORT.md) | What was tested for 2.0.2, how, and what was not |
| [android/README.md](android/README.md), [dreamcast/README.md](dreamcast/README.md) | Platform details |

**Reporting an issue.** Open an issue on the GitHub repository and include:
* the FAG version (the `Starting FAG …` line in `logs/application.log`) and the platform;
* the steps to reproduce the problem;
* the relevant part of `logs/application.log`.

Remove story titles, cookies or anything personal from the log before posting it. Never post `settings/cookies.json`.
