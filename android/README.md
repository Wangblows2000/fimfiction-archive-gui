# FAG for Android

A native Android archiver and reader for Fimfiction (package `net.fag.reader`, app name **FAG**, versionName 2.0.2,
versionCode 3, Android 5.0+ / API 21, target API 34). It indexes and downloads stories, authors, groups and group
folders on the phone, keeps them in a library that uses the same **fag-archive** format as FAG on the desktop, and reads
them offline. The built APK is copied to `assets/readers/FAG-Reader.apk`.

There is no AndroidX and no WebView-wrapped UI: every screen is built from platform Views. WebViews are used only for
the story text in the reader and for the in-app browser that lets you pass a Cloudflare check or log in yourself.

## Features

**Sections.** Library, Download, Groups, Authors, Reading and Export. Phones get a bottom navigation bar; screens at
least 600dp wide (tablets, landscape phones) get a side navigation rail and a grid of story cards. Settings, Themes,
Storage, Wi-Fi transfer, the in-app browser and Import are in the top bar's overflow menu. Back walks out of detail
screens, then returns to Library, then leaves the app. The navigation stack survives rotation and process recreation.

**Downloader.**
- Paste any Fimfiction link: FAG detects a story, author, group, group folder or story list and offers the matching
  actions (download one story, or index then download all, only new, or a selection).
- Groups and authors are always indexed completely before anything is downloaded. Groups are matched by their exact id.
  Nested folders are followed, and "similar groups" boxes are ignored. Author indexes keep only the author's own stories.
- The index result lists every story as New, Already archived or Excluded. Stories excluded by the tag blacklist (off by
  default) stay visible with the matching tags and can be ticked to download anyway.
- The queue is persistent (`library/.fag/jobs.json`, written atomically). It has pause, resume, retry, cancel, retry
  failed and clear finished. Live progress shows the phase, bytes and percent. After the process is killed, the queue
  resumes: running items go back to the queue, and index jobs continue from their saved cursor.
- Downloads are written to a `.part` file, validated (size, chapters, HTML structure, UTF-8, problem pages), then
  renamed. A story counts as archived only after `metadata.json` and `library.json` have been written and read back.
  Covers are saved next to the story. fimfetch.net is used as a fallback (can be turned off).
- A foreground service (type `dataSync`) keeps work running in the background. Its progress notification has Pause,
  Resume and Cancel buttons. Work resumes after a reboot or an app update; this can be turned off in Settings. On
  Android 13+ the app asks for notification permission the first time you start work.
- Cloudflare and login: Fimfiction normally shows a browser check before it lets an app download, so open it once in
  the in-app browser (wait for the home page, log in if you want mature or private stories, then tap Done). The app
  explains this on first start, and the Download tab shows an *Open Fimfiction* notice until it has been done.
  When Fimfiction later answers with a browser check or a login page, FAG says so and offers the in-app
  browser. You complete the check yourself, and FAG reuses the browser's cookies, sending the WebView's own user agent
  so `cf_clearance` stays valid. Nothing is bypassed. HTTPS certificate validation is never relaxed, and redirects are
  followed only to http(s) URLs.

**Library.** Search across title, author, tags and description. Sort by title, author, download date, update date,
length, last read or rating. Filter by rating, status, read status and tags, and optionally include indexed stories
that are not downloaded yet. Covers are decoded off the UI thread into a bounded memory cache. The story details screen
shows the description, tags, chapters (each one opens the reader at that chapter), bookmarks, the folders the story is
in, Download / Download again, Favourite, Export and Open on Fimfiction.

**Groups and Authors.** The group page shows the banner, icon, founder, statistics, description (with its cached images)
and the nested folder tree with downloaded/total counts per folder. Folder pages show a breadcrumb, description,
subfolders and stories. Group, folder and author pages all offer Download new, Re-index and Export.

**Reading.** Continue reading, Bookmarked and History. The reader shows the original `story.html` from disk one chapter
at a time, fully offline (network loads are blocked, and file access is limited to that file). It has a chapter list,
previous and next buttons, bookmarks and Mark as finished. Its settings cover text size (independent of the interface
size), font, line spacing, margins, reader colours and keep screen on. Position, percent, time read and bookmarks are
saved in `library.json`'s reading fields, so they travel with exports.

**Export and import.**
- Export scopes: the whole library, a group, a folder, an author, or selected stories.
- Export formats: `.fagz`, `.zip` (the same fag-archive content), EPUB (one story, or a ZIP of EPUBs), or a portable
  HTML library (the fag-archive plus the offline HTML reader, `read.html`, and the same `themes/` directory
  the desktop writes, so the exported pages use your themes and offer a theme selector).
- Files are saved through the system file picker. Archives are built in the cache, every checksum is verified, and only
  then is the file copied to the destination you picked.
- Import accepts `.fagz`, `.zip` and `.fagtheme` files from the file picker, the menu, or "Open with" / "Share" from
  other apps. The merge keeps stories you already have and refuses archives from a newer format version, path traversal
  (zip-slip), bad checksums, or imports that would run out of space.
- The Storage screen shows usage and the largest stories. "Clear cache" removes only temporary files.
- Wi-Fi transfer is opt-in. A small HTTP server runs only while that screen is open, on a random port, with a random
  128-bit token in every URL. A computer on the same network can download `library.fagz` or upload `.fagz` and
  `.fagtheme` files. It is plain HTTP inside the local network.

**Themes.** Fimfiction Light, Fimfiction Dark and Sepia reader are built in. Imported `.fagtheme` packages are validated (fag-theme
v1, size limits, image checks, id clash renaming). Picking a theme applies it at once and is remembered. Themes can be
exported. A simple editor (palette and hex fields with a live preview) customises any theme; editing a built-in theme
saves a copy.

**Text and accessibility.** The interface body text is 14sp and the reader defaults to 16sp; each has its own size
control (interface 85–150 %, reader 12–30sp). Touch targets are at least 48dp. Layouts wrap and scroll at large font
scales. Icons and controls have content descriptions. All disk and network work runs off the main thread.

## Layout

```
android/
  core/   pure Java 8 (no android.*): Http, Parser (jsoup 1.15.4), Indexer, Downloader, Archiver (queue),
          LibraryStore (fag-archive), ArchiveIO (.fagz/.zip/HTML export + merge import), Epub, Themes, Settings, Json
          core/src/test: JUnit tests against tests/mock_server.py and a JDK HttpServer
  app/    the Android app (net.fag.reader); app/src/test: Robolectric UI tests and screenshot generator
```

The library lives in the app's private storage: `files/library/` holds `library.json`, `library.js`, `stories/…`,
`_groups/…` and `_authors/…`. Android-only state is kept in `files/library/.fag/`: `catalog.json` for indexed but not
downloaded stories, `jobs.json`, `settings.json` and `tmp/`. Version 1 ("FAG Reader") archives in `files/archives/` and
its old reading positions are merged into the library once, on first start.

## Building

Requirements: JDK 17+ (built here with JDK 21), Gradle 8.x (built here with 8.14.3; no wrapper is checked in), and the
Android SDK with platform 34 and build-tools 34 (`sdk.dir` in `local.properties`).

```
python3 tools/sync_android_assets.py          # copy the HTML reader from app/export/readers.py into app assets
cd android
gradle :core:test                              # core tests (start tests/mock_server.py themselves; need python3)
gradle :app:testReleaseUnitTest                # Robolectric UI tests + screenshots into docs/screenshots/android/
gradle :app:assembleRelease                    # app/build/outputs/apk/release/app-release.apk
gradle :app:lintRelease
cp app/build/outputs/apk/release/app-release.apk ../assets/readers/FAG-Reader.apk
```

`tools/sync_android_assets.py --check` exits non-zero when the bundled reader is out of date.

The release build is signed with the local debug key. Sign it with your own key before distributing it.
`android.useAndroidX=true` is set only because Robolectric's test dependencies use AndroidX; the app itself has no
AndroidX dependency. Gradle resolves dependencies from Google's mirror of Maven Central first, and Robolectric's
runtime jar is fetched from the same mirror, because Maven Central rate-limits those very large jars (HTTP 429).

## What was tested, and how

All of these were run in this environment and passed:

- `gradle :core:test`, 16 JUnit tests against `tests/mock_server.py` and a JDK HttpServer:
  - download, validation and re-read; broken downloads (truncated, login page, missing `</html>`, 404) reported as
    failures; fimfetch fallback; flaky-server retry
  - author pagination with authored-only filtering
  - group indexing with the exact id, nested folders, similar groups ignored and images cached; a single group folder
    keeping its own identity
  - group id mismatch rejected; Cloudflare 503, login page, 429 with Retry-After, and redirect-to-`file:` all reported
  - blacklist off by default, with exclusions kept visible and overridable
  - kill recovery: a child JVM is killed with SIGKILL mid-queue, and the queue resumes
  - library.json rebuilt from story folders
  - `.fagz` round trip and merge; refusal of newer versions, zip-slip and bad checksums
  - EPUB and HTML exports
  - theme package round trip and validation; a `.fagtheme` exported by the desktop imports on Android and the
    package Android writes back imports on the desktop (`tests/test_themes.py`)
  - themed HTML export: `themes/` written, CSS byte-identical to the desktop's `themepack.theme_css`
  - URL classification
- `gradle :app:testReleaseUnitTest`, 18 Robolectric 4.18.1 tests (plus the optional `RealLibraryShotTest`) (SDK 35 runtime, native graphics):
  - Library list, search, back clearing the search, and rating / not-downloaded filters
  - navigation, back and rotation recreate keeping the per-section stack
  - every route building on a phone; the tablet layout using the navigation rail and grid
  - reader progress and bookmarks saved to `library.json`
  - the reader's toolbar arrow, *Close reader* item and `android.R.id.home` close the reader; the in-app browser's
    close button works and records that Fimfiction was opened
  - the first-start browser-check explanation appears once; the Download tab notice until the browser was used;
    a download started before that asks first
  - Wi-Fi transfer on localhost: 404 without the token, `library.fagz` download with every checksum verified, and a
    multipart `.fagz` upload merged into the library
  - choosing a theme persists and restyles
  - 7 screenshot tests
- `gradle :app:lintRelease`: 0 errors, 9 warnings. The warnings are `UsableSpace` (FAG uses
  `File.getUsableSpace`), `SetJavaScriptEnabled` (reader and browser, deliberate), `ViewConstructor`,
  `UnusedAttribute` (`networkSecurityConfig` on API < 24) and `AlwaysShowAction`.
- `aapt2 dump badging` on the APK confirms the package, versions, SDK levels, permissions and the launcher activity.
  `apksigner verify` confirms the signature.

## What was NOT tested

- **No device or emulator.** There is no KVM here, so the app has never run on a real Android system. Everything above
  ran on the JVM. Device-specific behaviour is unverified: the foreground service and its notification, the boot
  receiver, notification permission, the system file pickers, "Open with" / "Share", Android 15's `dataSync` time limit
  (handled by `onTimeout`, which pauses the queue), real Wi-Fi addresses and battery behaviour.
- **Live fimfiction.net was never contacted.** It sits behind Cloudflare and is unreachable from here. All network code
  was checked only against the local mock server and synthetic error responses. Real-site markup changes, and whether
  Cloudflare accepts the WebView's cookies plus user agent for the downloader's requests, are untested.
- **WebView content.** Robolectric does not render WebViews, so these are untested beyond building the screens: the
  reader's chapter switching and CSS injection, position read-back (JavaScript), bookmark text capture, and the in-app
  browser's login/check flow with CookieManager cookie reuse.
- **API 21–23.** Android's `ZipOutputStream` writes Zip64 only from API 24, so exports over 4 GB or 65,535 entries fail
  on older versions. jsoup 1.15.4 references `java.util.function` in a few helpers that FAG does not call; this was not
  verified on an old device.
- Exports need about the export's size in free internal space, because the file is built and verified in the cache
  before being copied to the destination you picked.
