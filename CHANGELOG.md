# Changelog

All notable changes to FAG. Dates are build dates. "Tested" notes say how something was checked; see
[docs/TEST_REPORT.md](docs/TEST_REPORT.md) for the full record.

## 2.0.2 — 2026-12-06

### Added
- **Theme system.** Themes now apply to the whole desktop app: top bar, sidebar, library cards, dialogs and the
  reader. Built in: *Fimfiction Light* and *Fimfiction Dark* (read-only) and the reader-only *Sepia*. The example
  theme *Midnight Library* is installed on first start.
- **Custom Theme Editor** (*Settings → Appearance*). It covers:
  - every application colour, with an RGB panel and hex entry;
  - a WCAG contrast check;
  - reader colours and typography, including font size;
  - a reader background image with fit, tile, position, page opacity and overlay;
  - application and reader logos;
  - New, Duplicate, Rename, Delete, Import, Export, Revert and Reset.
- **Portable `.fagtheme` packages.** A theme package is a ZIP with `theme.json` and images, validated on import
  ([docs/THEME_FORMAT.md](docs/THEME_FORMAT.md)). The same file works on desktop and Android, in both directions.
- **Themes in exported HTML libraries.** Every HTML export has a `themes/` directory holding all installed themes
  and a theme selector on the library page and in every story.
  - The chosen theme is remembered across pages, in `localStorage`, falling back to a cookie.
  - Pages are themed without JavaScript. The legacy reader uses body attributes and a baked background picture.
  - Each theme's `.fagtheme` package is included, so a reader can import it.
- **Dreamcast themes (experimental).** Discs carry up to 16 themes. `/FAG/THEMES.TXT` holds the colours and
  `/FAG/T/nn.RAW` holds a 640×480 background, composited on the PC. Press **B** in the library, or choose
  START → Theme in a story, to open the theme chooser with a live preview. The chosen theme is saved on the VMU.
  Tested in Flycast only.
- **Android: full native archiver.** It has six sections: Library, Download, Groups, Authors, Reading and Export.
  - Stories, authors, groups and nested group folders are indexed and downloaded with the same rules as the
    desktop: exact group id, index before download, blacklist visible and overridable.
  - The queue is persistent and runs in a foreground service.
  - Cloudflare and login checks are completed by you in an in-app browser.
  - Export formats: `.fagz`, `.zip`, EPUB and themed HTML. Import accepts `.fagz`, `.zip` and `.fagtheme`.
  - Opt-in Wi-Fi transfer protected by a token.
  - The layout adapts: a bottom bar on phones, a side rail and grid on tablets and in landscape.
  - Theme list and editor.
  - Tested on the JVM (29 tests) and never on a device; see [android/README.md](android/README.md).
- **Export Centre:** a note showing which theme exported readers will default to.
- **Documentation:**
  - README rewritten.
  - New [BUILDING.md](BUILDING.md), [docs/USER_GUIDE.md](docs/USER_GUIDE.md),
    [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md), [docs/PERFORMANCE.md](docs/PERFORMANCE.md) and
    [docs/TEST_REPORT.md](docs/TEST_REPORT.md).
  - Screenshots in `docs/screenshots/`.
- **Tooling:**
  - `tools/bench.py` (synthetic 1k–50k libraries).
  - `tools/demo_library.py` and `tools/screenshots.py` (invented demo data only).
  - `tools/sync_android_assets.py`.

### Performance
Measured with `tools/bench.py` on the same machine before and after. Details are in
[docs/PERFORMANCE.md](docs/PERFORMANCE.md).
- The library loads lazily: list views read light rows on demand instead of building full story objects for the
  whole library. On a 50,000-story library, measured in a fresh process:
  - window start-up: 10.5 s → 1.1 s
  - search as you type: 4.3 s → 0.35 s
  - reload: 2.4 s → 0.16 s
  - peak memory: 892 MB → 337 MB
- Cached distinct values, folder lists and automatic-collection counts, invalidated whenever the library changes.
- Covers are decoded in the background at display size, with an LRU cache bounded to 96 MB. Scrolling ten screens
  of a grid with 400 covers dropped from 1.1 s to 0.39 s. The first paint was already fast and is unchanged.
  Peak memory in that test is about 12 % higher, because decoded covers stay cached (within the 96 MB bound).
- ZIP exports compress on all CPU cores in an ordered pipeline. Formats that are already compressed (JPEG, PNG,
  GIF, WebP and others) are stored rather than compressed again. A 10,000-story ZIP export with both HTML readers
  went from 12.8 s to 6.6 s, with the same output size.
- Metadata indexing (*Rebuild library index from disk*, and the end of every download) parses only what it needs:
  2.4–2.5× faster at every library size.
- Importing an archive is about 2× faster from 10,000 stories up, even though it now verifies every checksum.
  For small archives (1,000 stories) it is about 1.3× slower than 2.0.1, because of that verification.
- Not faster: opening a story in the reader (about 10 ms either way). The Reading dashboard was about 35 ms
  slower at 10,000 stories in repeated runs (median 239 → 274 ms) and equal or faster at the other sizes; the cause
  was not found (see [docs/PERFORMANCE.md](docs/PERFORMANCE.md)).

### Fixed
- **Security: Import archive could write outside the library.** The desktop import did not check the paths
  in an archive's `library.json`, so a crafted archive with `../` paths could write files outside the stories
  folder. It also did not verify checksums. Imports now verify every file's SHA-256 and refuse the whole archive
  on any unsafe path (`..`, absolute paths, drive letters, backslashes), a missing manifest or a damaged file.
  The import also runs in the background now. Regression tests are in `tests/test_backend.py` and
  `tests/test_gui.py`. The Android importer already had these checks.
- **Stories archived through the fimfetch.net fallback had almost no metadata.** When Fimfiction refused the
  story page (for example behind a Cloudflare check), the story text still came from fimfetch, but rating, status,
  genres, characters, likes, views and the update date stayed empty, and a story whose file has no cover image got
  no cover. FAG now reads fimfetch's story page in that case and fills in the fields that are still empty. It never
  replaces anything read from Fimfiction. Tested against a mock fimfetch page (`test_fimfetch_metadata_fallback`) and
  on 15 real stories.
- **Fresh clones were missing `app/database/`.** An unanchored `database/` rule in `.gitignore`, meant for user
  data, also hid the source package. Data-directory rules are now anchored to the repository root.
- The desktop reader loaded the cover at the top of a story from fimfiction.net instead of the archived copy, so
  it was missing offline or when the image server was slow. It now shows the archived `cover.jpg`.
- The story copies in HTML exports (`read.html`) showed a broken cover, because they pointed at the remote URL.
  They now use the archived cover.
- **Windows: button and sidebar icons were drawn too large** (reported on a real Windows PC, and visible under
  Wine). The themed icon engine handed Qt a pixmap twice the requested size without marking it as high-DPI, and Qt
  on Windows drew it at that size, which also cut off labels such as "Queue", "Random story" and "Filters". Icons
  are now rendered at the requested size, with a separate high-DPI path. Checked under Wine with both `FAG.exe`
  (Qt 6) and `FAG_Legacy.exe` (Qt 5), plus a regression test (`test_icon_pixmaps_have_requested_size`). The
  Windows screenshots were retaken.
- The top search box was hard to read while it had keyboard focus. It turns light when focused, but its
  placeholder text and search icon kept the top bar's light colour. They now switch to the muted text colour
  (`test_focused_top_search_stays_readable`).
- **Android: the reader's close arrow did nothing**, and neither did the in-app browser's close button. Both set
  their click handler before `setActionBar()`, which replaces it. They now work, and the reader's menu also has a
  *Close reader* item. Covered by Robolectric tests.
- **Android: it was not clear that Fimfiction has to be opened in the in-app browser first.** On first start the
  app now explains the browser check and offers *Open Fimfiction*. The Download tab shows a notice with the same
  button until the browser has been used. Starting a download before that asks first, with *Try anyway* as an
  option. Failed downloads caused by a browser check or login also get an *Open browser* button, as index jobs
  already had.
- `pycdlib`, needed for disc images, is now listed in both requirements files.
- Dreamcast: d-pad auto-repeat starts later, so a short press moves one row.
- Android built-in themes are named like the desktop ones (*Fimfiction Light* / *Fimfiction Dark*).

### Known limitations
Unchanged from 2.0.1 except where noted in [README → Known limitations](README.md#known-limitations).

## 2.0.1 — 2026-12-06
- **Experimental Sega Dreamcast export:**
  - a self-booting `.cdi` with a KallistiOS reader;
  - bitmap fonts;
  - a VMU save;
  - bundled `mkdcdisc` for Linux and Windows.

  Tested in Flycast.
- The DOS reader uses its own `PAGER.COM` instead of `MORE`, which DOSBox lacks.
- Dreamcast export drops web-only links.

## 2.0.0
- Unified `fag-archive` format with checksums, verification and a non-destructive import.
- Export Centre:
  - ZIP;
  - portable HTML library;
  - EPUB;
  - original HTML;
  - structured archive;
  - Android `.fagz`;
  - disc images (CD-R, DVD-R, DVD-DL, BD-R, BD-XL, custom) as ISO 9660 + UDF, split into volumes and read back
    to verify.
- Standalone readers: modern HTML, legacy static HTML, DOS text and an Android reader app.
- Author archiving (paginated, author-filtered).

## 1.3.0
- Renamed to FAG.
- Fimfiction group archiving:
  - canonical group id;
  - recursive sub-folders;
  - index before download;
  - "similar groups" ignored.
- Tag blacklist (off by default).
- Adaptive panels.

## 1.2
- The cover is now the image at the top of the archived story. CDN thumbnails are upgraded to the large size.
- New *Find cover again* and *Find missing covers*.

## 1.0 – 1.1
- First release:
  - downloader with folder indexing, validation and atomic promotion;
  - fimfetch.net fallback;
  - library with folders, automatic collections, search and filters;
  - Reading dashboard;
  - reader with bookmarks, highlights and notes;
  - recovery tools;
  - Windows modern and legacy builds.
