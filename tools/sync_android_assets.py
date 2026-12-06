#!/usr/bin/env python3
"""Copy the portable HTML reader written by the desktop exporter into the Android app's assets.

The Android app's "HTML library" export must contain exactly the reader the desktop app writes
(app/export/readers.py: INDEX_HTML, READER_JS, READER_CSS, PAGE_JS).  This script writes those strings to
android/app/src/main/assets/fagreader/ using the same paths they have inside an exported archive:

    index.html  reader/reader.js  reader/reader.css  reader/page.js  themes/theme.js

It is idempotent: files are only rewritten when their content changed.  Run it from anywhere:

    python3 tools/sync_android_assets.py          # sync
    python3 tools/sync_android_assets.py --check  # exit 1 if the assets are out of date
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.join(ROOT, "android", "app", "src", "main", "assets", "fagreader")


def reader_files():
    sys.path.insert(0, ROOT)
    from app.export import readers, themepack  # noqa: E402  (needs the repository root on sys.path)
    return {
        "themes/theme.js": themepack.THEME_JS,
        "index.html": readers.INDEX_HTML,
        "reader/reader.js": readers.READER_JS,
        "reader/reader.css": readers.READER_CSS,
        "reader/page.js": readers.PAGE_JS,
    }


def main(argv) -> int:
    check = "--check" in argv
    stale = []
    for rel, text in reader_files().items():
        data = text.encode("utf-8")
        path = os.path.join(DEST, *rel.split("/"))
        try:
            with open(path, "rb") as f:
                same = f.read() == data
        except OSError:
            same = False
        if same:
            continue
        stale.append(rel)
        if check:
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    if check:
        print("out of date: " + ", ".join(stale) if stale else "Android reader assets are up to date")
        return 1 if stale else 0
    print(("updated: " + ", ".join(stale)) if stale else "Android reader assets already up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
