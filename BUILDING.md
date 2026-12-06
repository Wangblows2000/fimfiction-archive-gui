# Building FAG from source

This document covers every target FAG ships: the Windows desktop app (modern and legacy), Linux, Android, the
Sega Dreamcast reader and the DOS pager. It also covers packaging, testing and common build problems.
The versions listed are the ones the 2.0.2 release was built and tested with. Other versions may work, but they
have not been checked.

* [Prerequisites](#prerequisites)
* [Running from source](#running-from-source)
* [Windows](#windows)
* [Linux](#linux)
* [Android](#android)
* [Dreamcast](#dreamcast-experimental)
* [DOS](#dos)
* [Packaging a release](#packaging-a-release)
* [Testing](#testing)
* [Troubleshooting](#troubleshooting)

## Prerequisites

| Target | Needs |
|---|---|
| Desktop, modern (Windows 10/11, Linux) | Python 3.12 or 3.13 (64-bit), the packages in `requirements.txt` (PySide6 6.8, requests, beautifulsoup4, certifi, pycdlib, PyInstaller, pytest) |
| Desktop, legacy (Windows 7 SP1 / 8 / 8.1) | Python **3.8.10** x64, `requirements-legacy.txt` (PySide2 5.15.2.1, PyInstaller 5.13.2) |
| Linux AppImage | `appimagetool` on `PATH` (or its path in `APPIMAGETOOL`); FUSE 2 to run the result |
| Android | JDK 17 or newer (built with JDK 21), Gradle 8.x (built with 8.14.3; no wrapper is checked in), Android SDK platform 34 and build-tools 34 |
| Dreamcast reader | KallistiOS and its SH-4 toolchain; `mkdcdisc` (prebuilt copies for Linux x86-64 and Windows x64 are bundled in `assets/dreamcast/bin/`) |
| DOS pager | NASM 2.x (only to rebuild `assets/dos/PAGER.COM`) |
| Tests | pytest; on Linux without a display, Xvfb (`xvfb-run`) or `QT_QPA_PLATFORM=offscreen` |

The code must stay compatible with **Python 3.8**, because the legacy Windows build uses it. `app/qt.py` selects
PySide6 or PySide2 at runtime. Set `FFA_QT_API=pyside2` to force PySide2.

## Running from source

```bash
python -m venv .venv
```

```bash
. .venv/bin/activate        # Windows: .venv\Scripts\activate
```

```bash
pip install -r requirements.txt
```

```bash
python main.py
```

Data (stories, database, settings, logs, backups) is written next to `main.py`, just as it is written next to the
executable in packaged builds. `python main.py --selftest` runs the packaged-build self-test and writes
`logs/selftest.json`. `python main.py --base-url http://127.0.0.1:8765` points the app at the local mock server
(see [Testing](#testing)).

## Windows

### Modern build (`FAG.exe`, Windows 10/11 x64)

On Windows 10/11 with 64-bit Python 3.12:

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pyinstaller --noconfirm --clean build\FimfictionArchive.spec
dist\FAG.exe --selftest
```

The result is a single-file `dist\FAG.exe` (about 175 MB) with QtWebEngine. `--selftest` writes `logs\selftest.json`.
It checks Python, OpenSSL, SQLite, certifi and the bundled assets, and runs a ZIP, ISO and Dreamcast CDI export with
verification.

### Legacy build (`FAG_Legacy.exe`, Windows 7 SP1 / 8 / 8.1 x64)

With Python 3.8.10 x64 (the last Python with an installer for Windows 7):

```bat
py -3.8 -m venv .venv38
.venv38\Scripts\activate
pip install -r requirements-legacy.txt
set FFA_QT_API=pyside2
pyinstaller --noconfirm --clean build\FimfictionArchive_Legacy.spec
```

### Building the Windows executables on Linux with Wine

This is how the release builds were made. You need Wine 11, the Windows embeddable/NuGet Python 3.12.8 and 3.8.10
installed into a Wine prefix, and the requirements installed with each Windows Python:

```bash
export WINEDEBUG=-all WINEPREFIX=/path/to/prefix
```

```bash
wine /path/to/py312/tools/python.exe -m PyInstaller --noconfirm --clean --distpath dist --workpath /tmp/pyi-work build/FimfictionArchive.spec
```

```bash
FFA_QT_API=pyside2 wine /path/to/py38/tools/python.exe -m PyInstaller --noconfirm --clean --distpath dist --workpath /tmp/pyi-work38 build/FimfictionArchive_Legacy.spec
```

To run a Wine build headless, use a dedicated Xvfb display (`xvfb-run -a -s "-screen 0 1600x1000x24" wine dist/FAG.exe`).
Builds made this way have been tested under Wine only. See *Known limitations* in the README.

Windows XP is not supported; [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) explains why.

## Linux

```bash
build/linux/build_linux.sh
```

The script installs `requirements.txt` and builds `dist-linux/FAG-linux-x86_64` (a single file) with PyInstaller.
It then wraps that file in `dist-linux/FAG-x86_64.AppImage` with `appimagetool`, using `build/linux/AppRun` and the
`.desktop` file. The binaries need the same or a newer glibc than the build machine. The 2.0.2 builds were made on
Ubuntu 24.04, so they need glibc 2.39 or newer. Build on an older distribution for wider compatibility.

Check the result:

```bash
./dist-linux/FAG-x86_64.AppImage --selftest && cat dist-linux/logs/selftest.json
```

When running as root or inside a container, QtWebEngine needs `QTWEBENGINE_DISABLE_SANDBOX=1`.

## Android

The Android project lives in `android/`. `core/` is plain Java 8 (archiver, parser, library, export) and `app/` is
the Android app. More detail is in [android/README.md](android/README.md).

1. Create `android/local.properties` with `sdk.dir=/path/to/android-sdk`.
2. Copy the shared HTML reader and theme script into the app's assets. This must be re-run whenever
   `app/export/readers.py` or `app/export/themepack.py` changes:

   ```bash
   python3 tools/sync_android_assets.py
   ```

3. Build and test from `android/`:

   ```bash
   gradle :core:test :app:testReleaseUnitTest :app:assembleRelease :app:lintRelease
   ```

   * `:core:test` runs the JUnit tests. They start `tests/mock_server.py` themselves, so `python3` must be on `PATH`.
   * `:app:testReleaseUnitTest` runs the Robolectric UI tests and regenerates `docs/screenshots/android/`.
   * The APK is written to `app/build/outputs/apk/release/app-release.apk`.
4. Copy the APK to where the desktop exporter bundles it:

   ```bash
   cp android/app/build/outputs/apk/release/app-release.apk assets/readers/FAG-Reader.apk
   ```

The release APK is signed with the local **debug** key. Before distributing it, sign it with your own key
(`apksigner sign --ks your.jks app-release.apk`). `tools/sync_android_assets.py --check` exits non-zero when the
bundled reader is out of date.

## Dreamcast (experimental)

The reader is a C program for KallistiOS in `dreamcast/reader/`. Building it is only needed when the reader
itself changes: the exporter uses the prebuilt `assets/dreamcast/fagread.elf`.

1. Build the KallistiOS toolchain: in `KallistiOS/utils/kos-chain`, copy `Makefile.dreamcast.cfg` to `Makefile.cfg`,
   then run `make`. The C compiler alone is enough.
2. Build KallistiOS: copy `doc/environ.sh.sample` to `environ.sh`, run `. ./environ.sh`, then run `make`.
3. Build the reader. The script copies `fagread.elf` to `assets/dreamcast/`:

   ```bash
   KOS_ENV=/opt/toolchains/dc/kos/environ.sh dreamcast/build.sh
   ```

4. Fonts (only if you change them):

   ```bash
   python dreamcast/tools/make_fonts.py DejaVuSans.ttf assets/dreamcast
   ```

5. The disc writer is [mkdcdisc](https://gitlab.com/simulant/mkdcdisc). To rebuild it, run `meson setup builddir`
   and then `ninja -C builddir`. The Windows binary is a static MinGW cross-build.

Test a disc by exporting one (*Export → EXPERIMENTAL — SEGA DREAMCAST*) and opening the `.cdi` in Flycast.
Controller reference, disc layout and the test procedure are in [dreamcast/README.md](dreamcast/README.md).

## DOS

The DOS export is plain text plus `READ.BAT` and a 668-byte pager, `assets/dos/PAGER.COM`, which the exporter
copies into `DOS/`. Nothing has to be built to export. To rebuild the pager after changing its source:

```bash
nasm -f bin -o assets/dos/PAGER.COM app/export/dos/pager.asm
```
 Test it with DOSBox: `mount c <export>/DOS`,
`c:`, `READ 0001`.

## Packaging a release

1. Set `APP_VERSION` in `app/__init__.py`, and `versionName`/`versionCode` in `android/app/build.gradle`.
2. Run the full test suite (below) and the Android Gradle build.
3. Build `FAG.exe` and `FAG_Legacy.exe` (Windows or Wine), and `FAG-linux-x86_64` and `FAG-x86_64.AppImage`.
4. Run `--selftest` on every executable.
5. Copy the APK to `assets/readers/FAG-Reader.apk` **before** building the desktop executables, so they bundle the
   current APK.
6. Add an entry to [CHANGELOG.md](CHANGELOG.md) and a row to `BUILD_LOG.md`.

## Testing

```bash
QTWEBENGINE_DISABLE_SANDBOX=1 xvfb-run -a python -m pytest -q tests/
```

| Suite | Covers |
|---|---|
| `tests/test_backend.py` | Downloader, validation, fimfetch fallback, groups, folders, authors, blacklist, library database, archive format, exports, import, discs, Dreamcast export |
| `tests/test_gui.py` | Main window, library views, reader, export page, smoke runs against the mock server |
| `tests/test_themes.py` | Theme packages, the editor, exported HTML themes (with an ES3 syntax check when `acorn` is available), Dreamcast `THEMES.TXT`, and the desktop/Android exchange (Android-written files are used when present) |

`tests/mock_server.py` imitates Fimfiction, including its adversarial cases: irregular pagination, truncated
transfers, login pages served with HTTP 200, flaky 500 errors, a missing `</html>`, 404s and the fimfetch fallback. Run it on its own with `python tests/mock_server.py 8765`.

Performance benchmarks build a synthetic library, then time each step in a fresh process:

```bash
python tools/bench.py gen 10000 /tmp/lib10000 --files
```

```bash
xvfb-run -a python tools/bench.py run /tmp/lib10000 db gui export covers
```

The steps cover the database, the GUI, exports and covers. The
method and the latest results are in [docs/PERFORMANCE.md](docs/PERFORMANCE.md).

Screenshots: `python tools/demo_library.py DIR` creates the invented demo library. Then
`xvfb-run -s "-screen 0 1600x1000x24" python tools/screenshots.py DEMO_COPY OUTDIR` captures the desktop
screenshots; use a copy of the library, because the script changes it.

## Troubleshooting

| Problem | Fix |
|---|---|
| `qt.qpa.xcb: could not connect to display` | Run under `xvfb-run -a` or set `QT_QPA_PLATFORM=offscreen` |
| QtWebEngine crashes or prints `Running as root without --no-sandbox` | Set `QTWEBENGINE_DISABLE_SANDBOX=1` (containers and root only) |
| `ModuleNotFoundError: pycdlib` when exporting discs | `pip install pycdlib` (it is in both requirements files) |
| Legacy build picks PySide6 | Set `FFA_QT_API=pyside2` before running PyInstaller |
| Wine: the exe exits at once with no window | Give Wine its own display (`xvfb-run -a -s "-screen 0 1600x1000x24" wine …`). A second `xvfb-run` in the same shell can collide |
| AppImage: `dlopen(): error loading libfuse.so.2` | Install `libfuse2`, or run with `--appimage-extract-and-run` |
| Linux binary: `GLIBC_2.39 not found` | Build on an older distribution, or run from source |
| Gradle: `SDK location not found` | Create `android/local.properties` with `sdk.dir=…` |
| Gradle: HTTP 429 while downloading Robolectric | Retry later. The build already prefers Google's Maven mirror |
| `sync_android_assets.py --check` fails | Run `python3 tools/sync_android_assets.py`, then rebuild the APK |
| Dreamcast: `kos-cc: not found` | Source KallistiOS's `environ.sh` first, or set `KOS_ENV` for `dreamcast/build.sh` |
| Tests hang on network | The tests only use `127.0.0.1`. Check that a proxy variable is not forcing local traffic through a proxy (`NO_PROXY=127.0.0.1,localhost`) |
