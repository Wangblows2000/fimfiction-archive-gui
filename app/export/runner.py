"""One entry point for every export format used by the Export Centre (and tests)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from typing import Any, Callable, Dict, Optional

from .. import APP_NAME, APP_VERSION, paths
from . import archive, disc
from .epub import build_epub

FORMATS = {
    "zip": "ZIP archive (unified format + HTML reader)",
    "portable_html": "Portable offline HTML library (folder)",
    "epub": "EPUB e-books (one per story)",
    "html_files": "Original HTML files",
    "structured": "Structured archive (folder: stories, metadata, images, folders)",
    "android": "Android archive (.fagz)",
    "disc": "Disc-ready ISO images",
    "dreamcast": "EXPERIMENTAL \u2014 SEGA DREAMCAST (bootable .cdi)",
}
DEFAULT_READERS = {"zip": ["html", "static"], "portable_html": ["html", "static"], "structured": [],
                   "android": [], "disc": ["html", "static"]}


def _safe(n: str) -> str:
    return paths.safe_name(n, 120)


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def run(db, settings, kind: str, sel: Dict[str, Any], dest: str, readers=None, capacity: int = 0, label: str = "FAG",
        progress: Optional[Callable[[int, int, str], None]] = None, cancel=None) -> Dict[str, Any]:
    readers = list(DEFAULT_READERS.get(kind, []) if readers is None else readers)
    t0 = time.time()
    if kind in ("zip", "android"):
        man = archive.write_archive(db, settings, sel, dest, as_zip=True, readers=readers, progress=progress, cancel=cancel)
        ver = archive.verify(dest)
        return {"kind": kind, "path": dest, "stories": len(man["story_ids"]), "verified": ver["ok"], "bad": ver["bad"],
                "size": os.path.getsize(dest), "seconds": time.time() - t0}
    if kind in ("portable_html", "structured"):
        man = archive.write_archive(db, settings, sel, dest, readers=readers, progress=progress, cancel=cancel)
        ver = archive.verify(dest)
        return {"kind": kind, "path": dest, "stories": len(man["story_ids"]), "verified": ver["ok"], "bad": ver["bad"],
                "size": sum(f["size"] for f in man["files"]), "seconds": time.time() - t0}
    if kind == "dreamcast":
        from . import dreamcast
        if not dest.lower().endswith(".cdi"):
            dest += ".cdi"
        r = dreamcast.build(db, settings, sel, dest, progress=progress, cancel=cancel)
        return {"kind": kind, "path": dest, "stories": r["stories"], "verified": r["verified"], "bad": [],
                "size": r["size"], "seconds": time.time() - t0}
    if kind == "disc":
        res = disc.build(db, settings, sel, dest, capacity, readers=readers, label=label, progress=progress, cancel=cancel)
        return {"kind": kind, "path": dest, "volumes": res, "stories": sum(r["stories"] for r in res),
                "verified": all(r["verified"] and r["fits"] for r in res), "size": sum(r["size"] for r in res),
                "seconds": time.time() - t0}
    if kind in ("epub", "html_files"):
        root = settings.stories_dir()
        os.makedirs(dest, exist_ok=True)
        files, n = [], 0
        for sid in sel["story_ids"]:
            if cancel is not None and cancel.is_set():
                raise archive.ExportCancelled()
            st = db.get_story(sid)
            src = os.path.join(root, st["html_path"])
            base = _safe("%s - %s (%d)" % (st.get("author") or "Unknown", st.get("title") or "Untitled", sid))
            if kind == "epub":
                out = os.path.join(dest, base + ".epub")
                build_epub(st, src, os.path.join(root, st["cover_path"]) if st.get("cover_path") else "", out)
            else:
                out = os.path.join(dest, base + ".html")
                shutil.copyfile(src, out + ".part")
                os.replace(out + ".part", out)
            files.append({"path": os.path.basename(out), "story_id": sid, "title": st.get("title"),
                          "author": st.get("author"), "url": st.get("url"), "size": os.path.getsize(out),
                          "sha256": _sha(out)})
            n += 1
            if progress:
                progress(n, len(sel["story_ids"]), st.get("title") or "")
        man = {"format": "fag-export", "kind": kind, "app": "%s %s" % (APP_NAME, APP_VERSION),
               "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "files": files}
        with open(os.path.join(dest, "fag-export.json"), "w", encoding="utf-8") as f:
            json.dump(man, f, indent=1, ensure_ascii=False)
        bad = [e["path"] for e in files if _sha(os.path.join(dest, e["path"])) != e["sha256"]]
        return {"kind": kind, "path": dest, "stories": len(files), "verified": not bad, "bad": bad,
                "size": sum(e["size"] for e in files), "seconds": time.time() - t0}
    raise ValueError(kind)
