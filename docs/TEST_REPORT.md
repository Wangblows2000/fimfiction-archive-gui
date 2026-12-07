# FAG 2.0.2 test report

This report lists what was tested for 2.0.2, how it was tested, and the result. It also lists what was **not**
tested, and why. Everything here was run in the build environment: an Ubuntu 24.04 container with 4 CPU cores,
no GPU, and no hardware virtualisation (KVM). Nothing in this report was run on real Windows, a real Android
device or a real Dreamcast. Where an emulator or a compatibility layer was used, it is named.

Live fimfiction.net could not be reached from this environment, because Cloudflare challenged every request.
The automated network tests therefore run against `tests/mock_server.py`, a local imitation of Fimfiction's pages,
fimfetch's story page and the HTML export, including adversarial cases.

## Real-world download run

FAG archived 15 real, public stories with its normal downloader (the GUI queue, 2 in parallel, 1 s between
requests). Every Fimfiction request was refused with HTTP 403 by Cloudflare, and FAG does not try to get around
the check. FAG then took the story files and metadata from fimfetch.net and the covers from
`cdn-img.fimfiction.net`. Results:

* 15/15 stories archived and validated, recorded as *fimfetch copy*.
* 15/15 have a rating, status, genres or characters, likes, views and dates. These came from the new fimfetch
  metadata fallback; before it, these fields were empty.
* 14/15 have their real cover. *Hail to the King* (122954) has no cover in its file or on fimfetch.
* The library was then exported and read back as HTML (Chromium and NetSurf), as a Dreamcast `.cdi` (Flycast), as
  DOS text (DOSBox) and as a `.fagz` imported by the Android app (Robolectric). Every export verified.

This run found two bugs, both fixed in 2.0.2 (see the CHANGELOG):
* missing metadata on fimfetch copies;
* the desktop reader loading the cover from the web instead of the archive.

## Summary

| Area | How | Result |
|---|---|---|
| Desktop app, Python test suite | `pytest tests/` under Xvfb/offscreen, Python 3.13, PySide6 6.8.1 | 48/48 passed |
| Windows modern `FAG.exe` | Wine 11: `--selftest`, smoke run against the mock server, screenshot | self-test passed; smoke: 10 of 11 mock stories downloaded (story 108 is broken on both sources by design), 4 folders, 1 nested, 0 log errors; real-library screenshot |
| Windows legacy `FAG_Legacy.exe` (Python 3.8 / PySide2) | Wine 11: `--selftest`, smoke run, screenshot | self-test passed (Python 3.8.10, OpenSSL 1.1.1k, PySide2); smoke: same result as `FAG.exe`; Midnight Library screenshot |
| Linux binary and AppImage | `--selftest` and smoke run under Xvfb | both self-tests passed; binary smoke: 10 of 11 mock stories, 4 folders (1 nested), 0 log errors |
| Android | Gradle: 16 core JUnit + 18 Robolectric tests (+1 optional, skipped), `lintRelease`, `apksigner verify`, `aapt2 dump badging` | 34/34 passed, lint 0 errors, signature valid |
| Exported HTML reader | Chromium (Playwright), acorn ES3 parse | passed |
| Legacy no-JS HTML | Dillo 3.0.5, NetSurf 3, lynx, links | rendered and themed; no real IE4/Netscape |
| DOS export | DOSBox 0.74 | passed (screenshots in `docs/screenshots/dos/`) |
| Dreamcast `.cdi` | Flycast (libretro core, RetroArch 1.18, Xvfb, scripted input) | passed in the emulator; owner reports it works on a real console (not tested here) |
| Performance | `tools/bench.py`, 1k / 10k / 25k / 50k stories, v2.0.1 vs 2.0.2 | see [PERFORMANCE.md](PERFORMANCE.md) |

## Desktop test suite

`QTWEBENGINE_DISABLE_SANDBOX=1 QT_QPA_PLATFORM=offscreen python -m pytest -q tests/`

* **`tests/test_backend.py`** (no GUI, against the mock server):
  - URL classification.
  - Multi-page folder indexing with irregular pagination.
  - End-to-end folder download.
  - No duplicate downloads; manual retry.
  - Stop and crash recovery; interrupted indexing resumes.
  - Validation rejects truncated, login, Cloudflare, 404 and broken files.
  - Library search, sort, filters and folders.
  - Reading progress persistence.
  - Backup, restore and rebuild from disk.
  - fimfetch fallback, and rejection of a truncated fallback copy.
  - Update check and versioned re-download.
  - Cover discovery.
  - Group indexing:
    - by exact id, with nested sub-folders;
    - "similar groups" ignored;
    - wrong group rejected;
    - folder URL keeps its group;
    - blacklist.
  - Author archiving.
  - Archive export, verify and import (new in 2.0.2: tampered archives, a missing manifest and path traversal
    are refused).
  - Disc split and verify.
  - EPUB, HTML and structured exports.
  - Dreamcast CDI build.
  - New: the fast `parse_export` path gives exactly the full-parse result, and the one-pass matcher equals the
    CSS selectors.
  - New: the fimfetch metadata fallback fills only empty fields, never replaces known ones, and is not used when
    Fimfiction's page works (`test_fimfetch_metadata_fallback`).
* **`tests/test_gui.py`** (the real main window, offscreen):
  - Launch and sidebar.
  - Index, then download selected.
  - Library views, search, sort and filters.
  - Folders, automatic collections and favourites.
  - Reader progress, bookmarks and highlights; (new) the reader shows the archived cover, not the remote one.
  - Reading dashboard.
  - Retry failed; settings.
  - Responsive sizes and dark theme.
  - Group pages.
  - Export page: ZIP export verified, then (new) *Import archive…* in the background, plus refusal of a tampered
    copy.
  - New: the full Custom Theme Editor workflow (below).
* **`tests/test_themes.py`**:
  - Built-ins and colours.
  - Save, edit, duplicate, rename and delete.
  - Example theme import/export round trip.
  - Bad packages rejected or cleaned: newer version, wrong format, not a ZIP, path traversal, non-images, unsafe
    colour values.
  - Contrast warnings.
  - Migration of the 2.0.1 `light`/`dark` setting.
  - Example installed once.
  - Exported reader themes, including the ES3 check.
  - Dreamcast `THEMES.TXT` and backgrounds.
  - A theme exported by Android imports on desktop.
  - Android CSS is byte-identical to the desktop's.

Result: **48 passed, 0 failed** in 169 s (24 backend, 13 GUI, 11 theme tests), run on the final 2.0.2 source.

## Theme testing (spec checklist)

| Item | How it was verified |
|---|---|
| Live previews | `test_theme_editor_workflow`: an edit restyles the main window before saving; the reader preview pane is rebuilt on every edit (screenshots `desktop-theme-editor*.png`) |
| Preset creation and restoration | `test_theme_editor_workflow`: New preset; *Revert changes* restores the saved preset; *Reset all colours* returns to the base colours. `test_save_edit_duplicate_rename_delete` |
| Rename, duplicate, delete | Both tests above; deleting the theme in use falls back to Fimfiction Light |
| Theme import/export | `test_theme_editor_workflow` (through the editor's buttons), `test_example_import_export_roundtrip`, `test_import_rejects_bad_packages` |
| Background image persistence | `test_theme_editor_workflow`: the image is stored in the theme, saved, still there in a new editor session and after export/import |
| Custom logo persistence | Same test, for the application and reader logos |
| Application-wide consistency | `test_theme_editor_workflow`: after *Save and use*, every page has the theme's window colour and the app stylesheet carries the theme colours; screenshots of every page in Midnight Library and Dark |
| Existing theme compatibility | `test_settings_migration`: 2.0.1's `light`/`dark` settings map to Fimfiction Light/Dark; built-ins are read-only |
| Desktop-to-Android portability | `test_theme_exported_by_android_imports_on_desktop` (a package written by the Android code imports on desktop), `DesktopThemeTest.java` (the desktop's example theme imports on Android), and the CSS byte-identity test |
| Portable HTML theme switching | Chromium (Playwright) on an exported library: the selector lists every theme, switching restyles the page, the choice persists to story pages and across reloads, no script errors; `theme.js` parses as ES3 (acorn) |
| Legacy Windows fallbacks | Legacy pages carry `bgcolor/text/link/vlink/background` attributes and a baked background, rendered correctly in Dillo and NetSurf (no JavaScript); `FAG_Legacy.exe` (Qt 5) runs with a custom theme under Wine (screenshot). **No real Windows 9x/IE4 test** |
| Dreamcast conversion and switching | `test_dreamcast_themes` (THEMES.TXT, RGB565 backgrounds); in Flycast: the chooser (B), live preview, apply, the reader in the new theme, and the theme kept across a reboot via the VMU |

## Exported readers

* **Modern HTML** (`index.html`, `read.html`), Chromium via Playwright, on an export of the demo library:
  - library page and story page render with the default theme;
  - the theme selector switches themes and the choice is remembered on other pages;
  - covers load from the archive (2.0.2 fix: the `read.html` copies used the remote cover URL);
  - no console errors.

  Screenshots: `docs/screenshots/linux/html-reader-*.png`.
* **ES3 compatibility.** `themes/theme.js` and the inline scripts parse with acorn at `ecmaVersion: 3`.
* **Legacy static HTML.** Dillo 3.0.5 and NetSurf render the themed index and story pages with no JavaScript.
  lynx and links show the story table and text, and lynx with `-display_charset=utf-8` shows non-ASCII titles
  correctly.
* **DOS.** In DOSBox 0.74, `READ.BAT` lists the index and `READ 0001` opens a story in `PAGER.COM`. Paging forward
  and back works. Screenshots: `docs/screenshots/dos/`.

## Android

Run with Gradle 8.14.3 and JDK 21: `:core:test :app:testReleaseUnitTest :app:assembleRelease :app:lintRelease`.

* **Core** (16 JUnit tests, against the mock server and a JDK HTTP server):
  - download and validation;
  - fimfetch fallback;
  - retries;
  - author pagination;
  - group indexing by exact id, nested folders and similar groups;
  - Cloudflare, login, 429 and `file:` redirect handling;
  - blacklist;
  - queue recovery after SIGKILL;
  - `library.json` rebuild;
  - `.fagz` round trip and merge, with refusal of newer versions, zip-slip and bad checksums;
  - EPUB and HTML exports;
  - theme packages;
  - desktop theme import;
  - themed HTML export.
* **App** (18 Robolectric tests, SDK 35 runtime):
  - library search and filters;
  - navigation and rotation;
  - every route on a phone;
  - tablet rail and grid;
  - reader progress and bookmarks;
  - the reader's and the in-app browser's close buttons (toolbar arrow, menu item, `android.R.id.home`);
  - the first-run browser-check explanation (shown once), the Download tab notice, and the question before a
    download when the browser has not been used yet;
  - Wi-Fi transfer on localhost;
  - theme persistence;
  - 7 screenshot generators;
  - `RealLibraryShotTest`, which runs only when given a `.fagz` (`-Dfag.realFagz=FILE`) and is reported as
    skipped otherwise.
* **Lint:** 0 errors. **APK:** `aapt2 dump badging` shows `net.fag.reader` 2.0.2 (versionCode 3), min SDK 21, target
  SDK 34. `apksigner verify` passes (debug key).

**Not tested:** the app has never run on a device or an emulator. The build machine has no KVM, so the Android
emulator cannot run. Robolectric does not render WebViews. The details are in
[android/README.md](../android/README.md#what-was-not-tested).

## Dreamcast

The Flycast libretro core in RetroArch 1.18 under Xvfb, with scripted keyboard-to-controller input. Tested:
* boot;
* library and covers;
* paging and sorting;
* reading, chapters and the chapter list;
* bookmarks;
* options;
* the collections tree;
* the search keyboard;
* the VMU save across a reboot;
* a 1,500-story disc;
* 2.0.2 themes: the chooser, live preview, the Midnight Library background, and the theme persisting after a
  reboot.

CDIs made by both the Linux and the Windows `mkdcdisc` boot. In this harness, one scripted d-pad tap is sometimes
read as a held button; the 2.0.1 build behaves the same, so the theme tests avoid depending on it.

**Not tested:** real hardware, burned CD-Rs, and real controllers or VMUs.

## Windows and Linux builds

All four were built from the final 2.0.2 source on 2026-12-06 and then tested as packaged files.

| File | Built with | Size | Self-test | Smoke run (mock group, 60 s) |
|---|---|---|---|---|
| `FAG.exe` | PyInstaller, Python 3.12 (Windows) under Wine 11 | 185 MB | passed: OpenSSL 3.0.15, SQLite JSON1, export ZIP/ISO/CDI, QtWebEngine | 10/11 stories, 4 folders (1 nested), 0 errors |
| `FAG_Legacy.exe` | PyInstaller, Python 3.8.10, PySide2 (Windows) under Wine 11 | 131 MB | passed: OpenSSL 1.1.1k, same checks | 10/11 stories, 4 folders (1 nested), 0 errors |
| `FAG-linux-x86_64` | PyInstaller, Python 3.13, PySide6 6.8.1 | 241 MB | passed: OpenSSL 3.5, same checks | 10/11 stories, 4 folders (1 nested), 0 errors |
| `FAG-x86_64.AppImage` | the binary above plus `appimagetool` | 240 MB | passed (run with `--appimage-extract-and-run`, no FUSE in the container) | not run separately; it contains the same binary |

The eleventh mock story (108) is broken on both the mock Fimfiction and the mock fimfetch on purpose; it must
fail, and it did. `FAG.exe` also ran on a copy of the real 15-story library and drew every cover
(`docs/screenshots/windows/windows-library.png`).

**Under Wine only.** Wine is not Windows. The earlier Wine screenshots had oversized icons and cut-off button
labels. That was a real bug (the themed icon engine returned 2x pixmaps without a high-DPI ratio), not a font
problem. The owner saw it on a real Windows PC as well. It is fixed, and the screenshots were retaken.
Nothing was run on real Windows 7, 8, 10 or 11, or on Windows 9x.

## Release integrity

* Every export written by the tests and the self-tests was verified against its SHA-256 manifest.
* `tools/sync_android_assets.py --check`: the Android app bundles the current HTML reader and `theme.js`.
* The documentation links and screenshot paths in README.md were checked by a script (every relative link and
  image path exists).
* The README screenshots show a real library of 15 public stories, archived by FAG in this session (see below).
  The others use invented demo data (`tools/demo_library.py`, `DemoData.java`); the list is in
  [screenshots/README.md](screenshots/README.md). Before committing, every screenshot was checked for host paths,
  user names and accounts. The exports were made from a neutral home folder, `/home/reader`.
* The repository was checked for private data: no e-mail addresses, cookies, tokens or local paths in tracked
  files.

## Reports from outside the build environment

After the 2.0.2 build, the project owner reported that FAG works on real hardware: on a Windows PC and on a
Dreamcast console. This report did not come from the tests above, and its details were not recorded: the Windows
version, which `.exe`, the disc medium used on the Dreamcast, and which features were tried. The table below lists what the release process itself did not test.

## Not tested, and why

| What | Why |
|---|---|
| Real Windows 7/8/10/11 | No Windows machine here; Wine only. The owner reports it works on a real Windows PC (above) |
| Android device or emulator | No KVM in the build environment |
| Real Dreamcast, burned CD-R | No hardware here. The owner reports it works on a real console (above) |
| Real IE4/Netscape/Windows 9x | Not available; Dillo and NetSurf are the closest no-JavaScript browsers tested |
| macOS | No macOS machine; no build made |
| Live fimfiction.net | Cloudflare challenges every request from this environment |
| Physical disc burning | FAG verifies images, not burned discs |
