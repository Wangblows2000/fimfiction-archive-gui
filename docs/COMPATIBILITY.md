# Compatibility notes

What each FAG build runs on, what it was tested on, and why some systems are not supported. "Tested" means the
test was actually run for 2.0.2. Everything else is stated as a requirement or an expectation.

## Desktop app

| Build | Runs on | Tested on |
|---|---|---|
| `FAG.exe` | Windows 10 and 11, x64 | Wine 11 on Linux (self-test, smoke run against the mock server, screenshots). Not tested on real Windows here; the project owner reports FAG works on a real Windows PC (version and `.exe` not recorded) |
| `FAG_Legacy.exe` | Windows 7 SP1, 8 and 8.1, x64 | Wine 11 (self-test, smoke run). **Not on real Windows 7/8.** |
| `FAG-linux-x86_64`, `FAG-x86_64.AppImage` | x86-64 Linux with glibc 2.39+ (Ubuntu 24.04+, Debian 13, Fedora 40+, Arch); the AppImage also needs FUSE 2 | Ubuntu 24.04 container under Xvfb |
| From source | Any OS with Python 3.8+ and PySide6 (or PySide2) | Linux, Python 3.13 / PySide6 6.12 (full test suite) |

macOS: no packaged build is made. Running from source should work but has not been tested.

### Windows toolchains

| | Modern build | Legacy build | Windows XP |
|---|---|---|---|
| Runtime | CPython 3.12, 64-bit | CPython 3.8.10, 64-bit | CPython 3.4.4 is the last release that runs on XP |
| GUI | PySide6 / Qt 6.8 | PySide2 / Qt 5.15 | Qt 5.6 was the last Qt with XP support; PySide2 needs Qt 5.12 or later |
| Embedded browser | QtWebEngine 6.8 (Chromium 122) | QtWebEngine 5.15 (Chromium 83) | QtWebEngine has never supported XP; QtWebKit is only in Qt 5.5 |
| TLS / certificates | OpenSSL 3.0 + certifi CA bundle | OpenSSL 1.1.1 + certifi | XP's SChannel has no TLS 1.2 by default and an outdated root store |
| SQLite | 3.4x with JSON1 | see BUILD_LOG.md | Python 3.4's SQLite lacks JSON1, which the tag filters use |
| Packager | PyInstaller 6.11 | PyInstaller 5.13 | PyInstaller 3.4 was the last for Python 3.4 |

**Why there is no XP build.** No combination of maintained components runs this app on XP:

* **Runtime.** The newest Python for XP (3.4.4) cannot run the code base as written. It lacks postponed annotations and newer standard-library APIs. Its SQLite has no JSON1 extension, and current `requests`, `urllib3`, `beautifulsoup4` and `certifi` no longer support it.
* **GUI and reader.** The last XP-capable Qt (5.6) has no supported Python bindings with the Chromium-based QtWebEngine the reader depends on.
* **HTTPS.** A legitimate XP HTTPS stack would mean bundling OpenSSL 1.0.2 with a current CA file, both end-of-life, and Cloudflare's checks would still require a modern browser engine.
* **Testing.** An XP build could not be tested here, so it would be untested.

The project brief ruled out shipping a broken XP build or weakening certificate checks. The app does include a non-WebEngine reader fallback (QTextBrowser) and a Qt5/Qt6 shim, so a community XP port would start from those.

## Android

The app targets Android 5.0+ (API 21) and API 34. It was built, linted and tested on the JVM: 16 core JUnit tests
and 18 Robolectric UI tests. It has **never run on a device or an emulator**, because the build machine has no
hardware virtualisation. See [android/README.md](../android/README.md#what-was-not-tested) for the parts that only
a device can check. On API 21–23, exports larger than 4 GB or 65,535 files fail, because Zip64 support starts at
API 24.

## Exported readers

| Reader | Targets | Tested with |
|---|---|---|
| Modern HTML (`index.html`, `read.html`) | Current browsers; ES3-compatible script for old ones (Firefox ESR 52 / Chrome 49 on XP, Android browsers) | Chromium (Playwright): theme selector, persistence across pages, no script errors; the script parses as ES3 (acorn) |
| Legacy static HTML (`legacy/`) | No JavaScript needed: IE4+/Netscape on Windows 9x, text browsers | Dillo 3 and NetSurf 3 render the themed pages; lynx and links read them. **Not tested in a real IE4 or Netscape.** |
| DOS (`DOS/`) | MS-DOS 2+, FreeDOS | DOSBox 0.74 (`READ.BAT`, `PAGER.COM`) |
| Dreamcast `.cdi` (experimental) | Stock Dreamcast, self-boot CD-R | Flycast (libretro core in RetroArch) here. The project owner reports it works on a real console (disc medium and console revision not recorded) |

## Fimfiction

Live fimfiction.net could not be reached from the build machine: Cloudflare answered every request with a browser
check. Story, folder, group and author parsing is verified against `tests/mock_server.py`, which reproduces the
documented markup, not against the live site. The fimfetch.net export format was verified once with a live story.
