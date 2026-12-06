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

### Start-up and GUI (fresh process, offscreen)

| Measurement | 1,000 stories: 2.0.1 → 2.0.2 | 10,000 stories: 2.0.1 → 2.0.2 | 25,000 stories: 2.0.1 → 2.0.2 | 50,000 stories: 2.0.1 → 2.0.2 |
|---|---|---|---|---|
| Start-up to window ready (imports + window) | 813 → **615** (1.3× faster) | 2,749 → **811** (3.4× faster) | 5,096 → **1,006** (5.1× faster) | 10,500 → **1,134** (9.3× faster) |
| Library reload (all stories) | 53.9 → **19.5** (2.8× faster) | 364 → **43.1** (8.4× faster) | 1,013 → **89.1** (11.4× faster) | 2,436 → **163** (14.9× faster) |
| Search as you type (one term, UI) | 48.1 → **23.2** (2.1× faster) | 754 → **54.0** (14.0× faster) | 1,768 → **102** (17.4× faster) | 4,305 → **354** (12.2× faster) |
| Clear search, back to all stories | 47.1 → **13.9** (3.4× faster) | 443 → **48.6** (9.1× faster) | 1,218 → **125** (9.7× faster) | 2,637 → **253** (10.4× faster) |
| Open a folder | 19.0 → **12.8** (1.5× faster) | 106 → **24.3** (4.4× faster) | 270 → **29.0** (9.3× faster) | 518 → **40.7** (12.7× faster) |
| Scroll 10 pages | 126 → **104** (1.2× faster) | 105 → **96.3** (about the same) | 103 → **113** (about the same) | 118 → **108** (about the same) |
| Open a story in the reader | 9.4 → **10.7** (1.1× slower) | 10.0 → **11.7** (1.2× slower) | — | — |
| Reading dashboard | 197 → **148** (1.3× faster) | 224 → **272** (1.2× slower) | 239 → **244** (about the same) | 304 → **253** (1.2× faster) |
| Peak memory (MB) | 358 → **348** (same) | 426 → **356** (-16 %) | 603 → **338** (-44 %) | 892 → **337** (-62 %) |

### Database

| Measurement | 1,000 stories: 2.0.1 → 2.0.2 | 10,000 stories: 2.0.1 → 2.0.2 | 25,000 stories: 2.0.1 → 2.0.2 | 50,000 stories: 2.0.1 → 2.0.2 |
|---|---|---|---|---|
| Open database | 1.3 → **0.7** (1.9× faster) | 1.6 → **0.7** (2.3× faster) | 1.4 → **0.7** (2.0× faster) | 1.2 → **0.8** (1.5× faster) |
| Library query, all stories (as the UI uses it) | 31.7 → **1.9** (16.7× faster) | 270 → **11.9** (22.7× faster) | 768 → **31.2** (24.6× faster) | 1,770 → **73.3** (24.2× faster) |
| Library query, all stories as full records | 27.0 → **12.7** (2.1× faster) | 294 → **133** (2.2× faster) | 903 → **391** (2.3× faster) | 1,907 → **828** (2.3× faster) |
| Search, one term | 22.0 → **9.1** (2.4× faster) | 272 → **134** (2.0× faster) | 840 → **325** (2.6× faster) | 1,781 → **671** (2.7× faster) |
| Search, three terms | 19.8 → **8.2** (2.4× faster) | 307 → **118** (2.6× faster) | 728 → **289** (2.5× faster) | 1,887 → **701** (2.7× faster) |
| Filter by tag | 5.4 → **2.3** (2.3× faster) | 68.8 → **28.2** (2.4× faster) | 218 → **71.7** (3.0× faster) | 362 → **157** (2.3× faster) |
| Tag + rating + status filter | 1.9 → **1.1** (1.7× faster) | 20.8 → **10.1** (2.1× faster) | 49.8 → **34.2** (1.5× faster) | 109 → **58.1** (1.9× faster) |
| Automatic collection counts | 2.6 → **0.8** (3.2× faster) | 28.6 → **7.9** (3.6× faster) | 72.8 → **26.1** (2.8× faster) | 169 → **48.4** (3.5× faster) |
| List folders | 5.1 → **1.1** (4.6× faster) | 63.8 → **23.2** (2.8× faster) | 160 → **60.6** (2.6× faster) | 390 → **136** (2.9× faster) |
| Folder contents | 2.3 → **1.0** (2.3× faster) | 26.1 → **10.2** (2.6× faster) | 95.2 → **27.8** (3.4× faster) | 150 → **64.5** (2.3× faster) |
| Filter panel choices | 5.7 → **6.4** (1.1× slower) | 67.7 → **54.7** (1.2× faster) | 158 → **127** (1.2× faster) | 349 → **311** (1.1× faster) |
| 200 single-story reads | 5.4 → **3.1** (1.7× faster) | 6.7 → **3.0** (2.2× faster) | 5.8 → **3.0** (1.9× faster) | 6.5 → **3.7** (1.8× faster) |
| Peak memory (MB) | 34.6 → **26.7** (-23 %) | 140 → **67.4** (-52 %) | 314 → **134** (-57 %) | 606 → **246** (-59 %) |

### Export, import and indexing (story files on disk)

| Measurement | 1,000 stories: 2.0.1 → 2.0.2 | 10,000 stories: 2.0.1 → 2.0.2 | 25,000 stories: 2.0.1 → 2.0.2 | 50,000 stories: 2.0.1 → 2.0.2 |
|---|---|---|---|---|
| ZIP export with HTML + legacy readers | 1,419 → **673** (2.1× faster) | 12,810 → **6,609** (1.9× faster) | 30,373 → **16,338** (1.9× faster) | 61,872 → **35,606** (1.7× faster) |
| ZIP size (MB) | 9.5 → **9.5** (same) | 94.8 → **95.0** (same) | 237 → **238** (same) | 474 → **476** (same) |
| Verify ZIP checksums | 197 → **181** (about the same) | 1,695 → **1,806** (about the same) | 4,571 → **4,491** (about the same) | 8,570 → **9,044** (about the same) |
| ZIP export, no readers | 668 → **397** (1.7× faster) | 6,458 → **3,899** (1.7× faster) | 16,600 → **9,530** (1.7× faster) | 32,810 → **19,648** (1.7× faster) |
| Import that ZIP into an empty library | 890 → **1,132** (1.3× slower) | 9,719 → **4,412** (2.2× faster) | 24,433 → **13,213** (1.8× faster) | 55,872 → **27,144** (2.1× faster) |
| Rebuild library index from disk (metadata indexing) | 2,369 → **997** (2.4× faster) | 24,424 → **9,887** (2.5× faster) | 61,404 → **24,845** (2.5× faster) | 124,314 → **51,463** (2.4× faster) |

### Grid view with covers (1,000 stories, 400 JPEG covers)

| Measurement | 2.0.1 | 2.0.2 | Change |
|---|---|---|---|
| covers settled after scroll | 13.1 | 12.0 | about the same |
| grid first paint | 27.2 | 25.9 | about the same |
| grid scroll 10 screens | 1,124 | 392 | 2.9× faster |
| peak rss mb | 371 | 416 | +12 % |

"—" means not measured: the 25,000 and 50,000-story GUI libraries have no story files, so no story could be
opened. "about the same" means inside the noise band described above.

### Reading the results

* **Faster.** Start-up, reloading, searching and folder navigation, by 1.3–3× at 1,000 stories and by 9–17× at
  50,000. Every database query used by the library is faster. Peak memory at 50,000 stories is down by about 60 %.
  Exports are about 1.7–2× faster with the same output size. Metadata indexing is about 2.5× faster. Scrolling a grid
  of covers is about 3× faster.
* **About the same.** Scrolling list views, verifying a ZIP, and the first paint of the cover grid.
* **Slower, and why:**
  * *Import of a 1,000-story archive* (0.9 s → 1.1 s). 2.0.2 checks every file's SHA-256 before importing, which
    2.0.1 did not do (see the security fix below). From 10,000 stories up, the batched flushing more than pays for
    this, and import is about 2× faster.
  * *Opening a story in the reader* (+1–2 ms on about 10 ms). This is inside the noise band for a step this short,
    and the code it runs is the same apart from the faster parser.
  * *Reading dashboard at 10,000 stories* (224 → 272 ms in the session run). The dashboard code did not change, and
    the other three sizes are equal or faster. Five more interleaved runs of the full GUI step confirmed a small
    slowdown: median 239 ms (2.0.1) against 274 ms (2.0.2), with single runs from 208 to 317 ms. When only the
    dashboard was profiled after the same preceding steps, both versions took the same time (2.0.1: 217–286 ms;
    2.0.2: 234–310 ms; 6 runs each). The cause was not found. It is under 0.1 s and is accepted for this release.
* **Cover grid memory** is about 12 % higher, because decoded covers stay in their cache, bounded at 96 MB.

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
