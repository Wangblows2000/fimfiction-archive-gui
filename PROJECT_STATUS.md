# Project status — 2.0.2

| Area | State | Evidence |
|---|---|---|
| Desktop app (Windows, Linux) | Released | `tests/` (backend, GUI, themes) pass; packaged builds self-tested ([docs/TEST_REPORT.md](docs/TEST_REPORT.md)) |
| Theme system and Custom Theme Editor | Released | `tests/test_themes.py`, `test_theme_editor_workflow` |
| Exported HTML readers with themes | Released | Chromium, Dillo, NetSurf, lynx/links, acorn ES3 check |
| Export Centre, archive format, discs | Released | `test_archive_export_verify_import`, `test_disc_split_and_verify`, `test_export_formats` |
| Import safety (checksums, path traversal) | Fixed in 2.0.2 | regression tests in `tests/test_backend.py`, `tests/test_gui.py` |
| Performance | Measured | [docs/PERFORMANCE.md](docs/PERFORMANCE.md) |
| Android archiver | Built, JVM-tested, **not run on a device** | 29 Gradle tests, lint, [android/README.md](android/README.md) |
| Dreamcast reader | Experimental, Flycast only | [dreamcast/README.md](dreamcast/README.md) |
| DOS reader | Experimental, DOSBox only | `docs/screenshots/dos/` |

Open items: [TODO.md](TODO.md). Build history: [BUILD_LOG.md](BUILD_LOG.md).
