"""Start-up recovery, consistency checks, index rebuild, backups."""
from __future__ import annotations

import glob
import json
import logging
import os
import time
from typing import Any, Dict

from . import paths
from .database.db import Database, now_iso
from .metadata import parser

log = logging.getLogger(__name__)


def run_checks(db: Database, settings, fix: bool = True, part_min_age: float = 0.0) -> Dict[str, Any]:
    """Database integrity, stray .part files, missing/orphan files, duplicates."""
    root = settings.stories_dir()
    rep: Dict[str, Any] = {"integrity": db.integrity_check(), "part_files_removed": 0, "missing_files": [],
                           "orphan_dirs": [], "duplicates": [], "repaired_paths": 0}
    leftovers = [os.path.join(dp, f) for dp, _, fs in os.walk(root) for f in fs
                 if f.endswith(".part") or f.startswith(".tmp-")]
    for p in leftovers:
        try:
            if part_min_age and time.time() - os.path.getmtime(p) < part_min_age:
                continue  # may belong to a download in progress
            os.unlink(p)
            rep["part_files_removed"] += 1
        except OSError as e:
            log.warning("Could not remove %s: %s", p, e)
    known_dirs = set()
    for st in db.query_stories(filters={"dl_state": "done"}):
        html = os.path.join(root, st["html_path"]) if st.get("html_path") else ""
        if not html or not os.path.isfile(html):
            rep["missing_files"].append(st["id"])
            if fix:
                db.set_state(st["id"], "failed", "Story file missing on disk - retry to download again")
            continue
        known_dirs.add(os.path.normcase(os.path.abspath(os.path.join(root, st["local_dir"]))))
        if st.get("cover_path") and not os.path.isfile(os.path.join(root, st["cover_path"])) and fix:
            db.upsert_story(st["id"], {"cover_path": ""}, overwrite_empty=True)
    seen_ids: Dict[int, str] = {}
    for d in sorted(glob.glob(os.path.join(root, "*", ""))):
        d = d.rstrip("\\/")
        meta = _read_meta(d)
        sid = meta.get("id") if meta else None
        if sid is not None:
            if sid in seen_ids:
                rep["duplicates"].append((sid, seen_ids[sid], d))
            seen_ids[sid] = d
        if os.path.normcase(os.path.abspath(d)) not in known_dirs and os.path.isfile(os.path.join(d, "story.html")):
            rep["orphan_dirs"].append(d)
    log.info("Consistency check: %s", {k: (v if not isinstance(v, list) else len(v)) for k, v in rep.items()})
    return rep


def _read_meta(d: str) -> Dict[str, Any]:
    try:
        with open(os.path.join(d, "metadata.json"), "r", encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) else {}
    except Exception:
        return {}


def rebuild_from_disk(db: Database, settings) -> int:
    """Re-import every validated story folder (metadata.json + story.html)."""
    root = settings.stories_dir()
    n = 0
    for d in sorted(glob.glob(os.path.join(root, "*", ""))):
        d = d.rstrip("\\/")
        html = os.path.join(d, "story.html")
        if not os.path.isfile(html):
            continue
        with open(html, "rb") as f:
            data = f.read()
        ok, reason = parser.validate_export(data)
        if not ok:
            log.warning("Skipping %s: %s", d, reason)
            continue
        meta = _read_meta(d)
        info = parser.parse_export(data.decode("utf-8", "replace"))
        sid = meta.get("id")
        if not sid:
            sid = parser.story_id_from_url(info.get("url", "")) or None
        if not sid:
            log.warning("Skipping %s: unknown story id", d)
            continue
        rel = os.path.relpath(d, root).replace("\\", "/")
        rec = {k: v for k, v in meta.items() if k not in ("id", "folders", "format", "state")}
        rec.update(local_dir=rel, html_path=rel + "/story.html", file_size=len(data), dl_state="done", dl_error="")
        rec.setdefault("title", info.get("title"))
        rec.setdefault("author", info.get("author"))
        rec["chapters"] = len(info["chapters"]) or rec.get("chapters", 0)
        rec["chapter_titles"] = info["chapters"]
        rec.setdefault("date_downloaded", time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(os.path.getmtime(html))))
        for c in ("cover.jpg", "cover.png", "cover.gif", "cover.webp"):
            if os.path.isfile(os.path.join(d, c)):
                rec["cover_path"] = rel + "/" + c
        db.upsert_story(int(sid), rec)
        for fname in meta.get("folders") or []:
            fid = next((f["id"] for f in db.list_folders() if f["name"] == fname), None)
            if fid is None:
                fid = db.create_folder(fname)
            db.add_to_folder(fid, [int(sid)])
        n += 1
    return n


def auto_backup(db: Database, keep: int = 7) -> str:
    d = paths.backups_dir()
    dest = os.path.join(d, "library-%s.db" % time.strftime("%Y%m%d"))
    if not os.path.exists(dest):
        db.backup_to(dest)
    files = sorted(glob.glob(os.path.join(d, "library-*.db")))
    for old in files[:-keep]:
        try:
            os.unlink(old)
        except OSError:
            pass
    return dest


def startup(db: Database, settings) -> Dict[str, Any]:
    rep = {}
    try:
        if db.integrity_check() != "ok":
            log.error("Database integrity check failed")
            rep["integrity"] = "failed"
        rep.update(run_checks(db, settings))
        if settings.get("auto_backup", True):
            auto_backup(db)
    except Exception:
        log.exception("Startup recovery failed")
    with db.transaction() as c:
        c.execute("INSERT OR REPLACE INTO meta VALUES ('last_start', ?)", (now_iso(),))
    return rep
