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
themes/              (HTML and legacy readers only) installed themes, see below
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

## themes directory
Written once per export whenever an HTML or legacy reader is included (desktop `app/export/themepack.py`,
Android `net.fag.core.ThemePack`; both produce the same CSS for the same theme).

| path | content |
|---|---|
| `themes/themes.js` | `window.FAG_THEMES = [{id, name}, …]; window.FAG_DEFAULT_THEME = "<id>";` (plain script so `file://` pages need no XHR) |
| `themes/theme.js` | ES3 bootstrap: applies the remembered theme (`localStorage` key `fag-theme`, falling back to cookie `fagtheme`), `fagThemeSelect()`, `fagSetTheme()` |
| `themes/<id>.css` | styles for the library page (`body.lib`), the story copies (`html.fagstory`) and the legacy pages (`body.legacy`) |
| `themes/<id>/bg.<ext>` | reader background; the desktop bakes opacity and overlay into `bg.jpg` for browsers without `rgba` |
| `themes/<id>/logo.png` | reader logo |
| `themes/packages/<id>.fagtheme` | the theme itself ([THEME_FORMAT.md](THEME_FORMAT.md)), importable on desktop or Android |

The theme in use when exporting is the default. `read.html` copies carry `<html class="fagstory">` and a
`<link id="fagtheme">` to the default theme's CSS, so they are themed even with JavaScript off. Legacy pages
also carry the default theme's colours as `<body bgcolor text link vlink background>` attributes for
browsers without CSS. `story.html` is never modified.

## Dreamcast discs
The Dreamcast export is not a fag-archive. It is a self-booting `.cdi` with its own plain-text layout under
`/FAG/`, described in [dreamcast/README.md](../dreamcast/README.md#disc-contents-fag). Themes are in
`/FAG/THEMES.TXT` (UTF-8, tab-separated): a first line `default<TAB><id>`, then one line per theme with id,
name, 14 `RRGGBB` colours and a background flag (`0`/`1`). A background is a 640×480 RGB565 picture in `/FAG/T/nn.RAW`.

## Compatibility rules
* Readers must ignore unknown keys. New optional keys do not change the version.
* A reader seeing `version` greater than it supports must refuse the archive (desktop and Android do).
* Importers never overwrite an archived story or file that already exists; ids are the merge key.
* Verification = recompute SHA-256 for every `files[]` entry (`archive.verify()`, disc `verify_iso()`).

## Disc sets
Each volume is a complete archive of its own stories (readers included), so any single disc can be read
alone. A story's files are never split across volumes. Images: ISO 9660:1999 (level 4) + Rock Ridge + UDF 2.60.
