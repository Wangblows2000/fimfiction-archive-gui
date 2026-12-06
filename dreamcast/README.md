# FAG Reader for Sega Dreamcast — EXPERIMENTAL

A standalone, offline story reader for the Sega Dreamcast. FAG's **Export → "EXPERIMENTAL — SEGA DREAMCAST (bootable .cdi)"** writes it, together with the selected stories, into a self-booting MIL-CD image in DiscJuggler `.cdi` format.

* **Hardware target:** the stock Dreamcast (SH-4, 16 MB RAM), 640×480 output and a standard controller. A VMU is optional; it stores progress.
* **No network, no downloader, no account.** Only the stories you selected are on the disc.

## Controller reference
| Button | Library | Reader | Lists (chapters, collections) |
|---|---|---|---|
| D-pad / stick up-down | move selection | previous / next page | move |
| D-pad left-right | previous / next library page | previous / next page | — |
| **A** | read story | next page | open |
| **B** | clear folder/search filter | back to library (saves progress) | back |
| **X** | sort by title ↔ author | set bookmark | — |
| **Y** | collections (groups, folders, sub-folders, authors) | chapter list | — |
| **L / R triggers** | previous / next library page | previous / next chapter | page up / down |
| **Start** | search (on-screen keyboard) | menu: text size, theme, go to bookmark, back | — |

On the search keyboard: the D-pad moves, **A** types, **X** deletes, **Y** clears, **Start** searches and **B** cancels. Every screen shows its controls along the bottom.

## Disc contents (`/FAG/`)
`LIBRARY.TXT` (index, id, title, author, rating, status, words, chapters, cover flag), `FOLDERS.TXT` (folder tree with story indices), `S/nnnnn.TXT` (chapter-marked plain text converted from the original HTML), `S/nnnnn.IDX` (chapter byte offsets), `C/nnnnn.RAW` (96×136 RGB565 covers), `F16/F20/F26.FNT` (DejaVu Sans bitmap fonts, 599 glyphs: Latin, Latin-1, Latin Extended-A, Greek, Cyrillic, typographic punctuation), `LICENSES.TXT`, and `MANIFEST.JSN` (story ids, titles, SHA-256 of every file).

## How it works
* **Rendering:** software text rendering into a 640×480 RGB565 back buffer, copied to video RAM after vblank. Glyphs are anti-aliased 8-bit coverage bitmaps.
* **Unsupported characters:** characters missing from the font (e.g. CJK) are drawn as a small box. On the PC side, accented characters are first decomposed where possible.
* **Memory:** only the library index and the current chapter are held in RAM. A chapter is streamed from disc when opened, and word-wrapped for the chosen text size. Chapters over 1.5 MB are shortened, with a notice.
* **Saves:** progress (chapter and page) and one bookmark per story go to the first VMU, in file `FAGREAD`, holding up to 240 stories. Without a VMU, reading works but nothing is saved.

## Building
1. **KallistiOS toolchain:** `KallistiOS/utils/kos-chain`, with `Makefile.dreamcast.cfg` copied to `Makefile.cfg`, then `make` (C only is enough).
2. **KallistiOS:** copy `doc/environ.sh.sample` to `environ.sh`, then run `. ./environ.sh; make`.
3. **The reader:** `dreamcast/build.sh` (set `KOS_ENV` to point at `environ.sh`). It builds `reader/fagread.elf` and copies it to `assets/dreamcast/`.
4. **Fonts:** `python dreamcast/tools/make_fonts.py DejaVuSans.ttf assets/dreamcast`.
5. **Disc tool:** [mkdcdisc](https://gitlab.com/simulant/mkdcdisc) (MIT). Prebuilt `assets/dreamcast/bin/mkdcdisc` (Linux x86-64) and `mkdcdisc.exe` (Windows x64, MinGW cross-build) are bundled. FAG calls `mkdcdisc -e fagread.elf -d FAG -N -o out.cdi`.

## Testing in Flycast
Open the `.cdi` in Flycast (standalone, or the RetroArch Flycast core). No BIOS is needed with HLE BIOS enabled. Enable a VMU in port A, slot 1 to keep progress.

What was run here, on the Flycast libretro core (nightly) in RetroArch 1.18 under Xvfb, with scripted keyboard→controller input:
* boot;
* library and cover display;
* selection, paging and sorting;
* opening a story, page turns, next/previous chapter and the chapter list;
* bookmarks and the options menu (text sizes, theme);
* themes (2.0.2): the theme chooser (B in the library, or START > Theme in a story) with live preview; the
  Midnight Library theme with its reader background; the chosen theme kept on the VMU across a reboot
  (screenshots in `docs/screenshots/dreamcast/`);
* the collections tree with nested sub-folders;
* the search keyboard;
* progress persisting on the VMU across a reboot;
* a 1,500-story disc (215 library pages; search, sort and folder filter), with no crash.

CDIs made by both the Linux and the Windows `mkdcdisc` were booted.

## Themes
FAG writes every installed theme (up to 16) to `/FAG/THEMES.TXT`: the 14 colours the console reader uses
(background, panels, cards, text, muted text, links, top bar, selection, borders, page, ink, accent) plus a
640×480 RGB565 page background (`/FAG/T/nn.RAW`) for themes with a background image. Opacity, overlay and
the reading column are composited on the PC; the Dreamcast only copies the picture. The theme in use in FAG
is the disc's default. The chosen theme and text size are saved to the VMU with the reading progress (an
older FAGREAD save still loads; the new fields are appended). Discs made before 2.0.2 have no THEMES.TXT and
use the built-in Sepia and Dark themes. Logos and fonts from desktop themes are not used on the console.

Test-harness note: in this container's RetroArch/Xvfb setup one scripted d-pad tap is sometimes read as a held
button, so the list jumps several rows. The v2.0.1 reader behaves the same in that setup, so it comes from the
harness, not the reader. The theme tests use moves that clamp at the end of a list, so they don't depend on it.

## Known limitations
* Tested here only in Flycast. The project owner reports that it works on a real Dreamcast console; the disc medium
  and console revision were not recorded. Self-boot CD-Rs do not boot on every console revision.
* No images inside stories; only covers are shown. No bold, italic or other inline styles.
* CJK and other scripts outside the font show as boxes.
* One disc only: about 650 MB, which FAG checks before exporting. Multi-disc Dreamcast sets are not implemented.
* One bookmark per story.
