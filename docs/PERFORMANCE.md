# FAG 2.0.2 performance report

This report compares 2.0.2 with the previous release, 2.0.1, on the same machine, in the same session, with the
same benchmark harness. Every number here was measured; nothing was estimated or carried over from older runs.

## Method

* **Machine.** The build container: 4 CPU cores, no GPU (Qt renders in software, offscreen), Linux, Python 3.13,
  PySide6 6.12. Absolute times on a desktop PC with a GPU and an SSD will differ. The ratios are the useful part.
* **Libraries.** `tools/bench.py gen N DIR` builds a synthetic library of N stories with realistic metadata:
  titles, authors, tags, genres, characters, words, chapters, dates and status, plus 5 groups with 40 folders,
  5 user folders and reading history for a tenth of the stories. The *story
  files on disk* rows use libraries generated with `--files`, where every story has a real `story.html` in
  Fimfiction's export layout (4 chapters, about 25 KB). Sizes: 1,000, 10,000, 25,000 and 50,000 stories. The same
  seed gives the same library for both versions. Each version got its own copy, so neither could change the
  other's database.
* **Runs.** `tools/bench.py run DIR steps…` runs every step in a fresh Python process, so caches never carry over
  between steps. Times are wall-clock milliseconds measured inside the process (`time.perf_counter`). Memory is
  peak resident set size. The old version was measured by running the identical harness against the 2.0.1 source
  tree. The full session script is the one in [Reproducing](#reproducing).
* **What each step does:**
  * *gui:*
    - start the real main window;
    - show the library;
    - reload it;
    - scroll 10 pages;
    - search;
    - open the largest folder;
    - return to all stories;
    - show the Reading dashboard;
    - open a story in the QtWebEngine reader.

    Each action is timed until Qt has processed its events and the view has been grabbed (painted).
  * *db:* the library queries the UI makes, called directly.
  * *export:* a ZIP of the whole library with the HTML and legacy readers, then a verification of every checksum.
  * *import:* a ZIP of the whole library without readers, imported into an empty library.
  * *reindex:* *Rebuild library index from disk*, which parses every `story.html` and writes the database. This is
    the metadata indexing path, and it uses the same parser as downloads and the reader.
  * *covers:* the grid view with 400 real JPEG covers. It measures first paint, scrolling 10 screens, and the time
    until every visible cover has been decoded.
* **Noise.** On this machine, repeated runs of the same step vary by about ±10 % (±20 % for steps under 20 ms).
  Treat differences inside that band as "about the same". The table marks them that way.

## Results

__TABLES__

## What changed, and why it is faster

| Change | Where | Effect |
|---|---|---|
| The library list reads lightweight rows on demand (`query_story_list`, `StoryRow`, `LazyStoryList`) instead of building a full story dictionary per story | `app/database/db.py`, `app/ui/library_page.py` | Start-up, reload, search and folder navigation no longer grow with the full record size. Peak memory at 50k stories drops by more than half |
| Generation-counter caches for distinct values, the folder list and automatic-collection counts, invalidated by every write transaction | `app/database/db.py` | Repeated sidebar and filter-panel refreshes cost almost nothing |
| Cached row count in the list model | `app/ui/library_page.py` | Avoids repeated `len()` on large result sets while painting |
| Covers are decoded in background threads at display size (`QImageReader.setScaledSize`), with an LRU cache bounded to 96 MB | `app/ui/theme.py` | The grid paints at once with placeholders. Big covers are never fully decoded on the UI thread, and memory stays bounded |
| The ZIP writer compresses on all cores in an ordered pipeline (raw deflate in worker threads, written in order). Already-compressed formats are stored | `app/export/archive.py` | Same bytes and size, about 2× faster exports |
| `parse_export` parses only the story header and the chapter headers, and finds the description, cover and date in one pass instead of three CSS-selector searches. It falls back to the full parse whenever the shortcut could differ | `app/metadata/parser.py` | Identical results (differential test over mock, synthetic and edge-case documents). On a real 1.1 MB, 64-chapter Fimfiction export: 154 ms → 32 ms. This speeds up re-indexing, the end of every download and opening large stories in the reader |
| Import writes story files without a per-file `fsync` and flushes each batch of 500 once before committing their database rows | `app/export/archive.py`, `app/paths.py` | A row still never points at unflushed data, but there is one flush per batch instead of one per file. On spinning disks this is the difference between minutes and seconds for large imports |

The import now also **verifies every checksum** before merging. This is a security fix: 2.0.1 did not verify, and
let crafted paths escape the library folder. So 2.0.2's import does strictly more work than 2.0.1's and is still
faster.

## Remaining costs

* The Reading dashboard (about 150–270 ms here) is dominated by Qt painting the shelves with software
  rendering. It is unchanged in this release.
* Opening a story in the reader is dominated by QtWebEngine loading the page (about 10 ms for the small
  synthetic stories; longer for big real stories, where the parser change above saves over 100 ms).
* Start-up still pays about 250 ms for importing Qt and the app's modules before the window exists.
* Packaged single-file executables add an unpacking step (5–15 s on the first start) that these benchmarks do not
  include.

## Reproducing

```bash
python tools/bench.py gen 10000 /tmp/lib10000 --files
```

```bash
QTWEBENGINE_DISABLE_SANDBOX=1 QT_QPA_PLATFORM=offscreen python tools/bench.py run /tmp/lib10000 db gui export import reindex
```

To compare with another version, copy `tools/bench.py` into that version's source tree and run it from there on a
copy of the same library. Then turn the session output into these tables with `python tools/bench_report.py`.
The raw output of this session is in [performance-2.0.2-raw.txt](performance-2.0.2-raw.txt).
