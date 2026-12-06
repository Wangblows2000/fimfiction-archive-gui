# Screenshots: what each one shows

Every image here is a capture of the real program: the desktop app, a browser or emulator showing an export, or
the Android app rendered on the JVM by Robolectric. Nothing was drawn or edited by hand. The table says which data
each image shows.

## Real library (15 public Fimfiction stories, archived by FAG on 2026-12-06)

FAG downloaded these stories itself with its normal downloader. Fimfiction showed the build machine a Cloudflare
check, which FAG does not try to get around, so FAG used its documented fimfetch.net fallback for the story files
and metadata. The covers came from Fimfiction's image server (`cdn-img.fimfiction.net`). One story, *Hail to the
King*, has no cover in either source, so it shows FAG's placeholder. The folder "Weekend reading", the favourites
and the reading progress were made by using the app.

The stories, covers and illustrations belong to their authors and artists. They are shown only to illustrate the
archiver.

| Folder | Images |
|---|---|
| `linux/` | `desktop-library-grid`, `-detailed`, `-compact`, `desktop-story-preview`, `desktop-downloader-queue` (the real download run), `desktop-reading-dashboard`, `desktop-reader`, `desktop-reader-midnight-library`, `desktop-theme-midnight-library`, `desktop-theme-dark`, `desktop-export-centre`, `html-reader-index-midnight`, `html-reader-story-midnight` (Chromium), `html-reader-netsurf-legacy` (NetSurf) |
| `windows/` | `windows-library`, `windows-reading`: `FAG.exe` under Wine 11 on a copy of the same library. Wine substitutes fonts, so some button labels are cut short; this is how it looked under Wine, not on real Windows |
| `android/` | `phone-library`, `phone-story-details`: the library imported as a `.fagz` (`RealLibraryShotTest`) |
| `dreamcast/` | `flycast-library-midnight`, `flycast-reader-midnight`: a `.cdi` of the library in Flycast |
| `dos/` | `dosbox-reading`: *My Little Dashie* in `PAGER.COM`, DOSBox 0.74 |

## Invented demo data

These need data that could not be fetched from this machine: Fimfiction's group and user pages were behind the
same Cloudflare check. Theme-preview images show the built-in sample page. Demo data comes from
`tools/demo_library.py` (desktop) and `DemoData.java` (Android).

* `linux/`: `desktop-group-overview`, `desktop-folder-mysteries`, `desktop-nested-folder`,
  `desktop-author-collection`, `desktop-automatic-collections`, `desktop-settings-appearance`,
  `desktop-theme-editor-logos`, `html-reader-index-dark`, `html-reader-story-dark`, `html-reader-legacy-*`,
  `html-reader-dillo-*` and `html-reader-netsurf-story`.
* `windows/`: `windows-legacy-midnight-demo` (`FAG_Legacy.exe` under Wine with the Midnight Library theme).
* `android/`: every image not listed above.
* `dreamcast/`: every image not listed above.
* `dos/`: every image not listed above.
* `desktop-theme-editor*.png`: the reader preview pane shows the built-in sample story *The Lantern in the
  Library*.
