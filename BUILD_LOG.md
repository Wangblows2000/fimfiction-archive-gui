# Build & test log

| Date | Step | Result |
|---|---|---|
| 2026-11-30 | pytest tests/test_backend.py | 12 passed |
| 2026-11-30 | xvfb pytest tests/ (backend + GUI) | 18 passed |
| 2026-11-30 | Wine + PyInstaller 6.11.1 build of FimfictionArchive.exe | OK (175.9 MB, onefile) |
| 2026-11-30 | `FimfictionArchive.exe --selftest` under Wine 11 | pass: python 3.12.8, OpenSSL 3.0.15, db/json1/validate/certifi/assets true, webengine true |
| 2026-11-30 | Real fimfetch.net export (story 270847, 1.17 MB) through validate_export/parse_export | valid, 64 chapters, metadata parsed; truncated half rejected |
| 2026-11-30 | Packaged exe under Wine + Xvfb vs mock server: `--base-url ... --submit <folder> --smoke` | 3 pages indexed, 11 stories; 8 archived (106/109 via fimfetch fallback); 108 failed correctly (missing on both sources). BUG: 105/110 failed with Unicode dir names on non-UTF-8 volume → fixed with ASCII dir-name fallback |
| 2026-11-30 | v1.1 pytest (backend 13 + GUI 8) under Xvfb | 21 passed |
| 2026-11-30 | Modern exe (Py 3.12.8, PySide6 6.8.1, PyInstaller 6.11.1) under Wine: --selftest + smoke (index 3 pages, download, fimfetch fallback) | pass: 10 archived (7 Fimfiction, 3 fimfetch), 1 correctly failed (missing on both sources) |
| 2026-11-30 | Legacy exe (Py 3.8.10, PySide2 5.15.2.1, PyInstaller 5.13.2) under Wine: same tests | pass: identical results. JSON1 missing in Py 3.8 SQLite → replaced with portable SQL function |
| 2026-11-30 | First smoke attempt of both exes | crashed: Wine had no display driver (xvfb-run collision); passed on rerun with a dedicated Xvfb |
| 2026-11-30 | v1.2 cover fix: the cover is the image at the top of the archived story (img.cover), CDN -medium/-small upgraded to -large; "Find cover again" / "Find missing covers" plus an automatic search at start-up | pytest 14 backend + 8 GUI passed; both exes rebuilt and smoke-tested under Wine |
| 2026-11-30 | v1.2.1 fixes: CDN cover images now fetched directly (the browser transport failed with a CORS "Failed to fetch"); reader now shows remote images in local story files; removed window methods wrongly pasted into AppContext (fixed the "Find missing covers" crash) | 14 backend + 8 GUI passed; both exes rebuilt |
| 2026-11-30 | Linux builds (PyInstaller 6, Py 3.13, PySide6; AppImage via appimagetool): --selftest + smoke vs mock under Xvfb | both pass: 10 archived, 10 covers |
| 2026-11-30 | v1.3.0 group archiving + rename to FAG: 15 backend + 9 GUI tests | 24 passed (group index across folder-list pagination, icon/banner/folder-image caching, dedup with memberships, re-index) |
| 2026-11-30 | v1.3.0 builds: FAG.exe, FAG_Legacy.exe (Wine), FAG-linux-x86_64, FAG-x86_64.AppImage | all built; AppImage --selftest pass |
| 2026-12-06 | v2.0.0 pytest (21 backend + 10 GUI) | 31 passed: canonical group id, similar-group rejection, nested sub-folders, folder URL keeps group, blacklist + override, author paging/filter, archive export/verify/tamper/import, disc split + ISO verify, all export formats, EPUB structure, Export page |
| 2026-12-06 | HTML reader in Chromium (Playwright) | index lists 7, search works, read.html bar, progress saved to localStorage, legacy table 8 rows |
| 2026-12-06 | Android: gradle assembleRelease (SDK 34, AGP 8.5.2) | APK 31 KB built; Library.java JVM test: import, re-import detected, 7 stories, nested folders, groups OK. UI not run (no KVM/emulator) |
| 2026-12-06 | Synthetic 25,000-story DB | full list 0.65 s, search 0.035 s, tag+rating 0.08 s, folder sort 0.23 s |
| 2026-12-06 | FAG.exe / FAG_Legacy.exe (Wine), FAG-linux-x86_64, FAG-x86_64.AppImage | all: --selftest pass incl. ZIP + ISO export verify; group smoke: 10 archived, 4 group folders, 1 nested |
| 2026-12-06 | KallistiOS toolchain (GCC 15.2 sh-elf, kos-chain stable) + KOS + fagread.elf | built, no warnings |
| 2026-12-06 | Dreamcast CDI (10 stories, 3.1 MB) in Flycast libretro core / RetroArch 1.18 (Xvfb, scripted input) | boots; library, covers, select, open, page, chapter next, chapter list, bookmark, options, large text, collections (nested), search keyboard, VMU progress after reboot: all OK. Fixed: unsorted font table (em dash box), empty last page, clipped hints |
| 2026-12-06 | Dreamcast CDI stress: 1,500 stories (71 MB) in Flycast | 215 library pages, sort by author, search, folder filter, story open: no crash; CJK chars shown as boxes |
| 2026-12-06 | mkdcdisc Windows cross-build (MinGW, static) run under Wine | CDI boots and reads in Flycast |
| 2026-12-06 | DOS PAGER.COM in DOSBox 0.74 | READ 0002 → page 1, next, next, back, quit OK |
| 2026-12-06 | v2.0.1 packaged builds (FAG.exe, FAG_Legacy.exe under Wine; Linux exe; AppImage) | selftest incl. ZIP, ISO and Dreamcast CDI export: all pass; group smoke: 10 archived, nested folder kept |
