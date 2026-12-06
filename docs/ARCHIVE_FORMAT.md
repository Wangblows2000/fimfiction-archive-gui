# FAG unified archive format — `fag-archive` version 1

The same format is used by every export (ZIP, `.fagz` Android archive, portable HTML library, structured
archive, every disc volume), by the Android app and by the standalone readers. It can be a directory or a
ZIP file (`.zip` / `.fagz`, Deflate, ZIP64 allowed).

```
fag-archive.json     manifest (see below), written last
library.json         all metadata
library.js           window.FAG_LIBRARY = <library.json>;  (lets file:// pages load the data without a server)
stories/<dir>/story.html        original Fimfiction HTML export, byte-for-byte
stories/<dir>/cover.<ext>       cover image
stories/<dir>/read.html         (HTML reader only) a copy of story.html with the reader bar injected
stories/_groups/<gid>/img-<sha1-16>.<ext>    cached group icon, banner and description images
stories/_authors/<uid>/img-<sha1-16>.<ext>   cached author avatar
index.html, reader/  legacy/  DOS/  android/   optional standalone readers
```

## fag-archive.json
| key | meaning |
|---|---|
| `format`, `version` | `"fag-archive"`, `1` |
| `app`, `created`, `note` | producer, ISO time, free text |
| `counts` | stories, folders, groups, authors |
| `story_ids` | Fimfiction story ids in this archive/volume |
| `readers` | readers included |
| `volume` | `{number, of, label}` for disc sets, else `null` |
| `files` | `[{path, size, sha256}]` for every file except the manifest itself |

## library.json
* `stories[]`: `id` (Fimfiction id, stable), `title, author, author_url, url, description, short_description,
  rating, tags[], genres[], characters[], series[], warnings[], words, chapters, chapter_titles[], published,
  updated, status, likes, dislikes, views, cover_url, cover_path, local_dir, html_path, file_size,
  date_downloaded, source ("fimfiction"|"fimfetch"), favourite`, `reading{status, chapter, chapter_frac,
  percent, last_opened, seconds}`, `bookmarks[{kind, chapter, chapter_frac, text, note, created}]`.
  Paths are relative to `stories/`.
* `folders[]`: `id` (archive-local), `name, kind ("fimfiction"|"author"|"user"), source_url, parent_id,
  group_id, ff_folder_id (Fimfiction folder id), author_id, description_html, image_url, image_path,
  removed, position`. `parent_id` gives the folder/sub-folder hierarchy.
* `memberships`: `{"<folder id>": [story ids]}`. A story listed in several folders is stored once.
* `groups[]`: `id` (Fimfiction group id), `name, url, founder, founder_url, description_html, icon_url,
  icon_path, banner_url, banner_path, stats{}, date_indexed`.
* `authors[]`: `id` (Fimfiction user id), `name, url, avatar_url, avatar_path, description_html, date_indexed`.
* In `description_html`, cached images appear as `src="ffa-local:<path under stories/>"`; the original URL is
  kept in `data-original`.

## Compatibility rules
* Readers must ignore unknown keys. New optional keys do not change the version.
* A reader seeing `version` greater than it supports must refuse the archive (desktop and Android do).
* Importers never overwrite an archived story or file that already exists; ids are the merge key.
* Verification = recompute SHA-256 for every `files[]` entry (`archive.verify()`, disc `verify_iso()`).

## Disc sets
Each volume is a complete archive of its own stories (readers included), so any single disc can be read
alone. A story's files are never split across volumes. Images: ISO 9660:1999 (level 4) + Rock Ridge + UDF 2.60.
