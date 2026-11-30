# Project status

## Done (v1, tested)
- Backend: SQLite DB (`app/database/db.py`), parser (`app/metadata/parser.py`), HTTP client with direct + embedded-browser transport (`app/downloader/http.py`), folder indexer + story downloader with .part → validate → atomic promote (`app/downloader/engine.py`), queue manager with retries, pause, stop and recovery (`app/downloader/manager.py`), recovery/backup (`app/recovery.py`).
- fimfetch.net fallback (same HTML export format at `/download_story.php?story=ID&html`): used for permanent Fimfiction errors, and on the last retry of transient errors.
- UI: top bar, collapsible sidebar, Downloader, Library (cards, folders, filters), Reading dashboard, reader (QtWebEngine + QTextBrowser fallback), Settings.
- Tests: `tests/test_backend.py` (12), `tests/test_gui.py` (6) against `tests/mock_server.py`. All passing.
- Windows build: `dist/FAG.exe`, built with Wine 11, Python 3.12.8 and PyInstaller 6.11.1. `--selftest` passes under Wine.

## In progress (v1.1 UI/UX polish)
See TODO.md.

## Build environment (container)
- Wine 11 (winehq), prefix /opt/wp; Windows Python at /opt/winpy/py312/tools/python.exe; build script /opt/winpy/build.sh
- Linux tests: `xvfb-run -a python3 -m pytest -q tests/` (env QTWEBENGINE_DISABLE_SANDBOX=1)
