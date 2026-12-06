"""FAG unified archive format ("fag-archive", version 1).

Layout (identical in a directory, a .zip/.fagz, or on each disc volume)::

    fag-archive.json      manifest: format, version, created, app, counts, files[{path,size,sha256}]
    library.json          stories, folders (with group/author/parent links), groups, authors,
                          memberships, reading progress, bookmarks
    library.js            the same data as `window.FAG_LIBRARY = {...}` (for file:// readers)
    stories/<dir>/story.html, cover.*      original files, byte-for-byte
    stories/_groups/<id>/img-*, stories/_authors/<id>/img-*   cached artwork
    reader/ ...           optional standalone readers

Paths inside the archive always use '/'. Original story files are copied, never modified.
See docs/ARCHIVE_FORMAT.md.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import time
import zipfile
from typing import Any, Callable, Dict, Iterable, List, Optional, Set

from .. import APP_NAME, APP_VERSION

FORMAT = "fag-archive"
VERSION = 1
STORY_KEYS = ("id", "title", "author", "author_url", "url", "description", "short_description", "rating", "tags",
              "genres", "characters", "series", "warnings", "words", "chapters", "chapter_titles", "published",
              "updated", "status", "likes", "dislikes", "views", "cover_url", "cover_path", "local_dir", "html_path",
              "file_size", "date_downloaded", "source", "favourite")
FOLDER_KEYS = ("id", "name", "kind", "source_url", "parent_id", "group_id", "ff_folder_id", "author_id",
               "description_html", "image_url", "image_path", "removed", "position")


class ExportCancelled(Exception):
    pass


# ------------------------------------------------------------------ selection
def select(db, scope: str = "all", ids: Optional[Iterable[int]] = None) -> Dict[str, Any]:
    """Resolve what to export.  scope: all | stories | folder | group | author.
    Returns {"story_ids": [...], "folder_ids": [...]} (folders include sub-folders)."""
    ids = list(ids or [])
    folders = db.list_folders()
    by_parent: Dict[Any, List[int]] = {}
    for f in folders:
        by_parent.setdefault(f.get("parent_id"), []).append(f["id"])
    fids: Set[int] = set()
    if scope == "all":
        fids = {f["id"] for f in folders}
        sids = db.all_story_ids("done")
    elif scope == "stories":
        sids = ids
    else:
        roots = []
        if scope == "folder":
            roots = ids
        elif scope == "group":
            roots = [f["id"] for f in folders if f.get("group_id") in ids]
        elif scope == "author":
            roots = [f["id"] for f in folders if f.get("author_id") in ids]
        todo = list(roots)
        while todo:
            f = todo.pop()
            if f in fids:
                continue
            fids.add(f)
            todo.extend(by_parent.get(f, []))
        sids = []
        for f in fids:
            sids.extend(db.folder_story_ids(f))
    done = []
    seen = set()
    info = db.story_paths(None if scope == "all" else sids)
    for sid in sids:
        st = info.get(sid)
        if sid not in seen and st and st[0] == "done" and st[1]:
            seen.add(sid)
            done.append(sid)
    return {"story_ids": done, "folder_ids": sorted(fids)}


def estimate(db, settings, sel: Dict[str, Any]) -> int:
    """Bytes the selection will take.  Exact (file sizes) up to 3,000 stories; above that the recorded story
    sizes plus covers measured on a sample, so the Export page stays instant for huge libraries."""
    root = settings.stories_dir()
    ids = sel["story_ids"]
    info = db.story_paths(ids)
    exact = len(ids) <= 3000
    total = 0
    sampled = covers = 0
    step = max(1, len(ids) // 300)
    for k, sid in enumerate(ids):
        st = info.get(sid)
        if not st:
            continue
        _, html, cover, size = st
        if exact or not size:
            if html:
                p = os.path.join(root, html)
                total += os.path.getsize(p) if os.path.isfile(p) else 0
        else:
            total += int(size)
        if cover:
            if exact:
                p = os.path.join(root, cover)
                total += os.path.getsize(p) if os.path.isfile(p) else 0
            elif k % step == 0:
                p = os.path.join(root, cover)
                covers += os.path.getsize(p) if os.path.isfile(p) else 0
                sampled += 1
    if not exact and sampled:
        n_cov = sum(1 for sid in ids if info.get(sid) and info[sid][2])
        total += int(covers / sampled * n_cov)
    return total + 4096 * max(1, len(ids))


# --------------------------------------------------------------- library json
def library_data(db, sel: Dict[str, Any]) -> Dict[str, Any]:
    sids = set(sel["story_ids"])
    stories = []
    for sid in sel["story_ids"]:
        st = db.get_story(sid)
        d = {k: st.get(k) for k in STORY_KEYS}
        r = db.get_reading(sid)
        d["reading"] = {k: r.get(k) for k in ("status", "chapter", "chapter_frac", "percent", "last_opened", "seconds")}
        d["bookmarks"] = [{k: b[k] for k in ("kind", "chapter", "chapter_frac", "text", "note", "created")}
                          for b in db.bookmarks(sid)]
        stories.append(d)
    fids = set(sel["folder_ids"])
    folders, members = [], {}
    for f in db.list_folders():
        mem = [s for s in db.folder_story_ids(f["id"]) if s in sids]
        if f["id"] in fids or mem:
            folders.append({k: f.get(k) for k in FOLDER_KEYS})
            members[str(f["id"])] = mem
    present = {f["id"] for f in folders}
    for f in folders:                       # keep parents so the hierarchy is complete
        if f["parent_id"] and f["parent_id"] not in present:
            f["parent_id"] = None
    gids = {f["group_id"] for f in folders if f.get("group_id")}
    aids = {f["author_id"] for f in folders if f.get("author_id")}
    groups = [g for g in (db.get_group(i) for i in sorted(gids)) if g]
    authors = [a for a in (db.get_author(i) for i in sorted(aids)) if a]
    return {"format": FORMAT, "version": VERSION, "stories": stories, "folders": folders,
            "memberships": members, "groups": groups, "authors": authors}


# ------------------------------------------------------------------- writers
STORED_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".fagtheme", ".fagz", ".zip", ".epub", ".gz", ".mp3", ".ogg")
PIPELINE_MAX = 8 * 1024 * 1024       # files up to this size are read and compressed by worker threads


def _pack(arc: str, src: Optional[str], data: Optional[bytes]):
    """Worker: read + sha256 + crc32 + raw deflate (zlib releases the GIL, so this runs in parallel)."""
    import zlib
    if data is None:
        with open(src, "rb") as f:
            data = f.read()
    sha = hashlib.sha256(data).hexdigest()
    crc = zlib.crc32(data) & 0xFFFFFFFF
    if arc.lower().endswith(STORED_EXT) or len(data) < 64:
        return len(data), sha, crc, zipfile.ZIP_STORED, data
    c = zlib.compressobj(6, zlib.DEFLATED, -15)
    payload = c.compress(data) + c.flush()
    return len(data), sha, crc, zipfile.ZIP_DEFLATED, payload


class Sink:
    """Destination abstraction: a directory or a streaming zip file.

    Zip exports compress on all cores: worker threads read, hash and deflate entries; the main thread writes
    them in submission order (so the archive and manifest are deterministic).  Already-compressed formats
    are stored.  Files larger than PIPELINE_MAX are streamed as before."""

    def __init__(self, dest: str, as_zip: bool):
        self.dest = dest
        self.as_zip = as_zip
        self.files: List[Dict[str, Any]] = []
        self._pool = None
        self._pending = None
        if as_zip:
            os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
            self.tmp = dest + ".part"
            self.zf = zipfile.ZipFile(self.tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True)
            try:
                from concurrent.futures import ThreadPoolExecutor
                from collections import deque
                self._pool = ThreadPoolExecutor(max_workers=max(2, min(8, os.cpu_count() or 2)))
                self._pending = deque()
            except Exception:                       # pragma: no cover - no threads available
                self._pool = None
        else:
            os.makedirs(dest, exist_ok=True)

    # ---- zip pipeline
    def _submit(self, arc: str, src: Optional[str], data: Optional[bytes], record: bool) -> None:
        self._pending.append((arc, record, self._pool.submit(_pack, arc, src, data)))
        while len(self._pending) > 64:
            self._drain_one()

    def _drain_one(self) -> None:
        arc, record, fut = self._pending.popleft()
        size, sha, crc, ctype, payload = fut.result()
        self._write_raw(arc, size, crc, ctype, payload)
        if record:
            self.files.append({"path": arc, "size": size, "sha256": sha})

    def _drain(self) -> None:
        while self._pending:
            self._drain_one()

    def _write_raw(self, arc: str, size: int, crc: int, ctype: int, payload: bytes) -> None:
        """Append an entry whose data is already compressed (what ZipFile.writestr does, minus compressing)."""
        zf = self.zf
        zi = zipfile.ZipInfo(arc, date_time=time.localtime(time.time())[:6])
        zi.compress_type = ctype
        zi.external_attr = 0o600 << 16
        zi.file_size, zi.compress_size, zi.CRC = size, len(payload), crc
        zip64 = size > zipfile.ZIP64_LIMIT or len(payload) > zipfile.ZIP64_LIMIT
        zf._writecheck(zi)
        zf._didModify = True
        zf.fp.seek(zf.start_dir)
        zi.header_offset = zf.fp.tell()
        zf.fp.write(zi.FileHeader(zip64))
        zf.fp.write(payload)
        zf.start_dir = zf.fp.tell()
        zf.filelist.append(zi)
        zf.NameToInfo[zi.filename] = zi

    def add_file(self, src: str, arc: str, record: bool = True) -> None:
        if self.as_zip and self._pool is not None and os.path.getsize(src) <= PIPELINE_MAX:
            self._submit(arc, src, None, record)
            return
        if self.as_zip and self._pending:
            self._drain()                           # keep the order of entries
        h = hashlib.sha256()
        size = 0
        if self.as_zip:
            with open(src, "rb") as f, self.zf.open(arc, "w", force_zip64=True) as out:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
                    size += len(chunk)
                    out.write(chunk)
        else:
            dst = os.path.join(self.dest, *arc.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(src, "rb") as f, open(dst + ".part", "wb") as out:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
                    size += len(chunk)
                    out.write(chunk)
            os.replace(dst + ".part", dst)
        if record:
            self.files.append({"path": arc, "size": size, "sha256": h.hexdigest()})

    def add_bytes(self, data: bytes, arc: str, record: bool = True) -> None:
        if self.as_zip and self._pool is not None:
            self._submit(arc, None, bytes(data), record)
            return
        if self.as_zip:
            self.zf.writestr(arc, data)
        else:
            dst = os.path.join(self.dest, *arc.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst + ".part", "wb") as f:
                f.write(data)
            os.replace(dst + ".part", dst)
        if record:
            self.files.append({"path": arc, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    def flush(self) -> None:
        """Finish every queued entry (the manifest is complete afterwards)."""
        if self._pending:
            self._drain()

    def close(self, ok: bool = True) -> None:
        if self.as_zip:
            try:
                if ok:
                    self._drain()
            finally:
                if self._pool is not None:
                    self._pool.shutdown(wait=True)
                if self._pending:
                    self._pending.clear()
            self.zf.close()
            if ok:
                os.replace(self.tmp, self.dest)
            elif os.path.exists(self.tmp):
                os.unlink(self.tmp)


def write_archive(db, settings, sel: Dict[str, Any], dest: str, as_zip: bool = False, readers: Iterable[str] = (),
                  progress: Optional[Callable[[int, int, str], None]] = None, cancel=None,
                  extra_note: str = "", volume: Optional[Dict[str, Any]] = None, sink=None) -> Dict[str, Any]:
    """Write a unified archive. Returns the manifest."""
    root = settings.stories_dir()
    data = library_data(db, sel)
    sink = sink or Sink(dest, as_zip)
    sink.src_root = root
    sink.settings = settings
    ok = False
    try:
        images: Set[str] = set()
        for f in data["folders"]:
            if f.get("image_path"):
                images.add(f["image_path"])
            for rel in _local_refs(f.get("description_html")):
                images.add(rel)
        for g in data["groups"]:
            for k in ("icon_path", "banner_path"):
                if g.get(k):
                    images.add(g[k])
            for rel in _local_refs(g.get("description_html")):
                images.add(rel)
        for a in data["authors"]:
            if a.get("avatar_path"):
                images.add(a["avatar_path"])
        total = len(data["stories"]) + len(images)
        n = 0
        for st in data["stories"]:
            if cancel is not None and cancel.is_set():
                raise ExportCancelled()
            for k in ("html_path", "cover_path"):
                rel = st.get(k)
                if rel and os.path.isfile(os.path.join(root, rel)):
                    sink.add_file(os.path.join(root, rel), "stories/" + rel)
            n += 1
            if progress:
                progress(n, total, st.get("title") or "")
        for rel in sorted(images):
            p = os.path.join(root, rel)
            if os.path.isfile(p):
                sink.add_file(p, "stories/" + rel)
            n += 1
            if progress:
                progress(n, total, rel)
        lib = json.dumps(data, ensure_ascii=False, indent=1, default=str).encode("utf-8")
        sink.add_bytes(lib, "library.json")
        sink.add_bytes(b"window.FAG_LIBRARY = " + lib + b";\n", "library.js")
        from . import readers as rd
        for r in readers:
            rd.write_reader(r, sink, data)
        if hasattr(sink, "flush"):
            sink.flush()                            # every queued file is in sink.files before the manifest
        manifest = {
            "format": FORMAT, "version": VERSION, "app": "%s %s" % (APP_NAME, APP_VERSION),
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "note": extra_note,
            "counts": {"stories": len(data["stories"]), "folders": len(data["folders"]),
                       "groups": len(data["groups"]), "authors": len(data["authors"])},
            "story_ids": [s["id"] for s in data["stories"]], "readers": list(readers),
            "volume": volume, "files": sink.files,
        }
        sink.add_bytes(json.dumps(manifest, indent=1).encode("utf-8"), "fag-archive.json", record=False)
        ok = True
        return manifest
    finally:
        sink.close(ok)


def _local_refs(html: Optional[str]) -> List[str]:
    import re
    return re.findall(r'src="ffa-local:([^"]+)"', html or "")


# ------------------------------------------------------------------ verify
def verify(path: str) -> Dict[str, Any]:
    """Re-read an archive (directory or zip) and check every file against the manifest."""
    bad, n = [], 0
    if os.path.isdir(path):
        with open(os.path.join(path, "fag-archive.json"), encoding="utf-8") as f:
            man = json.load(f)
        for e in man["files"]:
            n += 1
            if not safe_rel(e.get("path")):
                bad.append(str(e.get("path")))
                continue
            p = os.path.join(path, *e["path"].split("/"))
            if not os.path.isfile(p) or not _within(path, p) or _sha(open(p, "rb")) != e["sha256"]:
                bad.append(e["path"])
    else:
        with zipfile.ZipFile(path) as z:
            man = json.loads(z.read("fag-archive.json"))
            for e in man["files"]:
                n += 1
                if not safe_rel(e.get("path")):
                    bad.append(str(e.get("path")))
                    continue
                try:
                    with z.open(e["path"]) as f:
                        if _sha(f) != e["sha256"]:
                            bad.append(e["path"])
                except KeyError:
                    bad.append(e["path"])
    return {"ok": not bad, "checked": n, "bad": bad, "manifest": man}


def _sha(f) -> str:
    h = hashlib.sha256()
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
    f.close()
    return h.hexdigest()


# ------------------------------------------------------------------ import
def safe_rel(rel: Any) -> bool:
    """True for a plain relative archive path ("a/b.html"): no absolute paths, drive letters, backslashes,
    empty, "." or ".." segments. Used for every path an archive asks the importer to read or write."""
    if not isinstance(rel, str) or not rel or "\\" in rel or "\x00" in rel or rel.startswith("/") or ":" in rel:
        return False
    return all(p not in ("", ".", "..") for p in rel.split("/"))


def _within(base: str, p: str) -> bool:
    base = os.path.realpath(base)
    p = os.path.realpath(p)
    return p == base or p.startswith(base.rstrip(os.sep) + os.sep)


def _archive_paths(data: Dict[str, Any]) -> List[str]:
    out = []
    for st in data.get("stories") or []:
        out += [st.get(k) for k in ("html_path", "cover_path")]
    for coll in ("groups", "authors"):
        for g in data.get(coll) or []:
            out += [g.get(k) for k in ("icon_path", "banner_path", "avatar_path")]
    for f in data.get("folders") or []:
        out.append(f.get("image_path"))
    return [x for x in out if x]


IMPORT_BATCH = 500        # stories whose files are flushed to disk together before their rows are committed


def import_archive(db, settings, path: str) -> Dict[str, int]:
    """Merge a unified archive into this library. Existing stories/files are never overwritten.

    The archive is checked first and refused as a whole if any file fails its SHA-256 check, if the manifest is
    missing, if it comes from a newer format version, or if any path in it is not a plain relative path inside
    the archive (zip-slip / directory traversal)."""
    from ..paths import atomic_write_bytes
    root = settings.stories_dir()
    if os.path.isdir(path):
        if not os.path.isfile(os.path.join(path, "fag-archive.json")):
            raise ValueError("Not a FAG archive: fag-archive.json is missing")
    else:
        with zipfile.ZipFile(path) as z:
            if "fag-archive.json" not in z.namelist():
                raise ValueError("Not a FAG archive: fag-archive.json is missing")
    ver = verify(path)
    man_paths = [e.get("path") for e in ver["manifest"].get("files") or []]
    if not all(safe_rel(p) for p in man_paths):
        raise ValueError("Archive refused: it contains unsafe file paths")
    if not ver["ok"]:
        raise ValueError("Archive refused: %d of %d files fail the checksum check (first: %s)"
                         % (len(ver["bad"]), ver["checked"], ver["bad"][0]))
    if os.path.isdir(path):
        def _src(arc):
            p = os.path.join(path, *arc.split("/"))
            return p if safe_rel(arc) and _within(path, p) else None
        read = lambda arc: open(_src(arc), "rb").read()
        exists = lambda arc: bool(_src(arc)) and os.path.isfile(_src(arc))
    else:
        z = zipfile.ZipFile(path)
        names = set(z.namelist())
        read = z.read
        exists = lambda arc: safe_rel(arc) and arc in names
    data = json.loads(read("library.json"))
    if data.get("format") != FORMAT or int(data.get("version", 0)) > VERSION:
        raise ValueError("Unsupported archive format/version: %s %s" % (data.get("format"), data.get("version")))
    if not all(safe_rel(p) for p in _archive_paths(data)):
        raise ValueError("Archive refused: library.json contains unsafe file paths")
    os.makedirs(root, exist_ok=True)
    from ..paths import sync_files
    added = skipped = 0
    batch: List[Dict[str, Any]] = []
    written: List[str] = []

    def commit_batch():
        # files first, made durable together, then their library rows: a row never points at unflushed data
        sync_files(written)
        for st in batch:
            rec = {k: st.get(k) for k in STORY_KEYS if k != "id"}
            rec["dl_state"] = "done"
            db.upsert_story(st["id"], rec)
            rd_ = st.get("reading") or {}
            if rd_.get("percent") or rd_.get("status") not in (None, "unread"):
                db.save_progress(st["id"], rd_.get("chapter") or 0, "", rd_.get("chapter_frac") or 0, rd_.get("percent") or 0)
                if rd_.get("status"):
                    db.set_read_status(st["id"], rd_["status"]) if rd_["status"] != "reading" else None
        del batch[:]
        del written[:]

    for st in data["stories"]:
        cur = db.get_story(st["id"])
        if cur and cur.get("dl_state") == "done":
            skipped += 1
            continue
        for k in ("html_path", "cover_path"):
            rel = st.get(k)
            if rel and exists("stories/" + rel) and not os.path.exists(os.path.join(root, rel)):
                atomic_write_bytes(os.path.join(root, rel), read("stories/" + rel), fsync=False)
                written.append(os.path.join(root, rel))
        batch.append(st)
        added += 1
        if len(batch) >= IMPORT_BATCH:
            commit_batch()
    commit_batch()
    for coll in ("groups", "authors"):
        for g in data.get(coll) or []:
            for k in ("icon_path", "banner_path", "avatar_path"):
                rel = g.get(k)
                if rel and exists("stories/" + rel) and not os.path.exists(os.path.join(root, rel)):
                    atomic_write_bytes(os.path.join(root, rel), read("stories/" + rel))
            (db.upsert_group if coll == "groups" else db.upsert_author)(g["id"], g)
    idmap: Dict[int, int] = {}
    for f in data["folders"]:
        fid = db.folder_by_source(f["source_url"]) if f.get("source_url") else None
        if fid is None:
            fid = db.create_folder(f["name"], kind=f.get("kind") or "user", source_url=f.get("source_url") or "")
        idmap[f["id"]] = fid
        upd = {k: f.get(k) for k in ("group_id", "ff_folder_id", "description_html", "image_url", "image_path", "removed")
               if f.get(k) is not None}
        db.update_folder(fid, upd)
        if f.get("image_path") and exists("stories/" + f["image_path"]) and not os.path.exists(os.path.join(root, f["image_path"])):
            atomic_write_bytes(os.path.join(root, f["image_path"]), read("stories/" + f["image_path"]))
        if f.get("author_id"):
            with db.transaction() as c:
                c.execute("UPDATE folders SET author_id=? WHERE id=?", (f["author_id"], fid))
    for f in data["folders"]:
        if f.get("parent_id") in idmap:
            db.set_folder_parent(idmap[f["id"]], idmap[f["parent_id"]])
        db.add_to_folder(idmap[f["id"]], data["memberships"].get(str(f["id"]), []))
    return {"added": added, "skipped_existing": skipped, "folders": len(idmap)}
