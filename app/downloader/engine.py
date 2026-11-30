"""Folder indexing and story downloading (no Qt dependency).

Download pipeline for one story:
  1. optional metadata refresh from the story page;
  2. stream the HTML export into ``<story dir>/.story.html.<pid>.part``;
  3. validate it (length, HTML structure, chapter count, not a login/error page);
  4. ``os.replace`` it to ``story.html`` (atomic on the same volume);
  5. fetch cover, write ``metadata.json`` atomically, commit DB in one transaction.
A ``.part`` file is never promoted without passing validation; leftovers are
deleted on start-up by the recovery module.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urljoin, urlsplit

from .. import paths
from ..database.db import Database, now_iso
from ..metadata import parser
from .http import Cancelled, FetchError, HttpClient

log = logging.getLogger(__name__)

EXPORT_PATH = "/story/download/%d/html"
MAX_PAGES = 500


class IndexResult:
    def __init__(self):
        self.title = ""
        self.story_ids: List[int] = []
        self.pages: List[str] = []
        self.folder_id: Optional[int] = None


class FolderIndexer:
    """Breadth-first crawl of a listing's pagination links."""

    def __init__(self, db: Database, client: HttpClient):
        self.db = db
        self.client = client
        self.images = None    # callback(folder_id, image_url) set by GroupIndexer

    def index(self, url: str, cancel: Optional[threading.Event] = None, job_id: Optional[int] = None,
              on_page: Optional[Callable[[str, int, int], None]] = None,
              on_stories: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
              holder: Optional[Dict[str, Any]] = None) -> IndexResult:
        res = IndexResult()
        cursor = {}
        if job_id is not None:
            for j in self.db.unfinished_jobs():
                if j["id"] == job_id:
                    cursor = j["cursor"] or {}
                    res.folder_id = j.get("folder_id")
        pending = deque(cursor.get("pending") or [url])
        visited = list(cursor.get("visited") or [])
        visited_norm = {parser.normalize_url(u) for u in visited}
        found: List[int] = list(cursor.get("found") or [])
        found_set = set(found)
        title = cursor.get("title", "")
        fingerprints = set()
        if job_id is None:
            job_id = self.db.create_job("index", url)
        if holder is not None:
            holder["job_id"] = job_id
        while pending:
            if cancel is not None and cancel.is_set():
                self.db.update_job(job_id, state="stopped", cursor=self._cursor(pending, visited, found, title))
                raise Cancelled()
            page = pending.popleft()
            norm = parser.normalize_url(page)
            if norm in visited_norm:
                continue
            if len(visited) >= MAX_PAGES:
                log.warning("Page limit reached for %s", url)
                break
            text, final = self._fetch_page(page, cancel)
            visited.append(page)
            visited_norm.add(norm)
            visited_norm.add(parser.normalize_url(final))
            data = parser.parse_listing(text, final)
            fp = tuple(st["id"] for st in data["stories"])
            if fp and fp in fingerprints:
                continue  # same content under another URL (e.g. ?page=1 == base)
            fingerprints.add(fp)
            if not title:
                title = data["title"]
                if res.folder_id is None:
                    res.folder_id = self._ensure_folder(url, title or "Imported folder")
                    self.db.update_job(job_id, folder_id=res.folder_id)
                try:   # folder description and artwork (group folders)
                    fm = parser.parse_folder_meta(text, final)
                    upd = {"description_html": fm["description_html"], "story_total": fm.get("story_total")}
                    if fm["images"]:
                        upd["image_url"] = fm["images"][0]
                    self.db.update_folder(res.folder_id, upd)
                    if fm["images"] and self.images is not None:
                        self.images(res.folder_id, fm["images"][0])
                except Exception:
                    log.exception("folder metadata parse failed")
            new = [s for s in data["stories"] if s["id"] not in found_set]
            with self.db.transaction() as c:
                for s in new:
                    sid = s.pop("id")
                    s.setdefault("origin_folder", title)
                    s.setdefault("origin_folder_url", url)
                    s["date_checked"] = now_iso()
                    self.db._upsert(c, sid, s)
                    found.append(sid)
                    found_set.add(sid)
                    s["id"] = sid
                if res.folder_id is not None and new:
                    self.db._add_to_folder(c, res.folder_id, [s["id"] for s in new])
            for p in data["pages"]:
                if parser.normalize_url(p) not in visited_norm and p not in pending:
                    pending.append(p)
            self.db.update_job(job_id, cursor=self._cursor(pending, visited, found, title))
            if on_page:
                on_page(final, len(visited), len(found))
            if on_stories and new:
                on_stories(new)
        self.db.update_job(job_id, state="done", cursor=self._cursor(pending, visited, found, title))
        res.title, res.story_ids, res.pages = title, found, visited
        return res

    @staticmethod
    def _cursor(pending, visited, found, title):
        return {"pending": list(pending), "visited": visited, "found": found, "title": title}

    def _fetch_page(self, url: str, cancel) -> tuple:
        attempts = max(1, int(self.client.settings.get("retry_count", 3)) + 1)
        for i in range(attempts):
            try:
                return self.client.get_text(url, cancel)
            except FetchError as e:
                if not e.retryable or i == attempts - 1:
                    raise
                _sleep(2 ** i * (5 if e.code == "rate_limited" else 1), cancel)
        raise FetchError("network", url)

    def _ensure_folder(self, url: str, title: str) -> int:
        fid = self.db.folder_by_source(parser.normalize_url(url))
        if fid is None:
            fid = self.db.create_folder(title, kind="fimfiction", source_url=parser.normalize_url(url))
        return fid


class GroupIndexer:
    """Group page -> folders (all folder-list pages) -> each folder's stories."""

    def __init__(self, db: Database, client: HttpClient, settings):
        self.db = db
        self.client = client
        self.settings = settings
        self.folders = FolderIndexer(db, client)

    def _cache_image(self, url: str, rel: str, cancel=None) -> str:
        """Download an image to stories/_groups/...; '' on failure (never fatal)."""
        if not url:
            return ""
        try:
            body, final, ctype, status = self.client.get(url, cancel, binary=True)
        except FetchError as e:
            if e.code == "cancelled":
                raise
            log.info("Image %s failed: %s", url, e)
            return ""
        ext = ".png" if body[:8] == b"\x89PNG\r\n\x1a\n" else ".gif" if body[:4] == b"GIF8" else \
            ".webp" if body[8:12] == b"WEBP" else ".jpg" if body[:3] == b"\xff\xd8\xff" else ""
        if not ext:
            return ""
        rel = rel + ext
        paths.atomic_write_bytes(os.path.join(self.settings.stories_dir(), rel), body)
        return rel.replace("\\", "/")

    def index(self, url: str, cancel=None, job_id: Optional[int] = None, on_progress=None, on_stories=None,
              holder=None, only_folders: Optional[List[int]] = None) -> Dict[str, Any]:
        cursor = {}
        if job_id is not None:
            for j in self.db.unfinished_jobs():
                if j["id"] == job_id:
                    cursor = j["cursor"] or {}
        else:
            job_id = self.db.create_job("group", url)
        if holder is not None:
            holder["job_id"] = job_id
        prog = {"folders_found": 0, "folders_done": 0, "stories_found": 0, "already": 0, "title": "", "removed_folders": 0}

        def report():
            if on_progress:
                on_progress(dict(prog))
        text, final = self._get(url, cancel)
        g = parser.parse_group(text, final)
        gid = g["id"]
        if not gid:
            raise FetchError("invalid", "not a Fimfiction group page: %s" % url)
        folders = {f["id"]: f for f in g["folders"]}
        seen = {parser.normalize_url(final)}
        pending = list(g["pages"])
        while pending:                                   # every folder-list page
            p = pending.pop(0)
            n = parser.normalize_url(p)
            if n in seen or len(seen) > 200:
                continue
            seen.add(n)
            try:
                t2, f2 = self._get(p, cancel)
            except FetchError as e:
                if e.code == "cancelled":
                    raise
                log.info("group page %s failed: %s", p, e)
                continue
            g2 = parser.parse_group(t2, f2)
            for f in g2["folders"]:
                folders.setdefault(f["id"], f)
            for q in g2["pages"]:
                if parser.normalize_url(q) not in seen:
                    pending.append(q)
            for k in ("description_html", "icon_url", "banner_url", "founder", "founder_url"):
                if not g.get(k) and g2.get(k):
                    g[k] = g2[k]
        prog["title"] = g["name"]
        prog["folders_found"] = len(folders)
        rel = "_groups/%d/" % gid
        g["icon_path"] = self._cache_image(g.get("icon_url", ""), rel + "icon", cancel)
        g["banner_path"] = self._cache_image(g.get("banner_url", ""), rel + "banner", cancel)
        g["stats"] = dict(g.get("stats") or {}, folders=len(folders))
        g["date_indexed"] = now_iso()
        self.db.upsert_group(gid, g)
        report()
        # folders: create/link, flag ones that disappeared (never delete)
        known = {f.get("ff_folder_id"): f for f in self.db.group_folders(gid)}
        for ffid, f in known.items():
            if ffid and ffid not in folders:
                self.db.update_folder(f["id"], {"removed": 1})
                prog["removed_folders"] += 1
        done = set(cursor.get("done") or [])
        for ffid, f in folders.items():
            if only_folders and ffid not in only_folders:
                continue
            local = self.folders._ensure_folder(f["url"], f["name"] or "Folder %d" % ffid)
            self.db.update_folder(local, {"group_id": gid, "ff_folder_id": ffid, "removed": 0,
                                          "name": f["name"] or None})
            if ffid in done:
                prog["folders_done"] += 1
                continue

            def img(local_fid, img_url, ffid=ffid):
                p_ = self._cache_image(img_url, rel + "folder-%d" % ffid, cancel)
                if p_:
                    self.db.update_folder(local_fid, {"image_path": p_})
            self.folders.images = img

            def stories(new):
                prog["stories_found"] += len(new)
                prog["already"] += sum(1 for s in new if (self.db.get_story(s["id"]) or {}).get("dl_state") == "done")
                report()
                if on_stories:
                    on_stories(new)
            try:
                self.folders.index(f["url"], cancel, on_stories=stories)
            except FetchError as e:
                if e.code == "cancelled":
                    self.db.update_job(job_id, state="stopped", cursor={"done": sorted(done)})
                    raise
                log.warning("folder %s failed: %s", f["url"], e)
                if e.code in ("not_found", "unavailable"):
                    self.db.update_folder(local, {"removed": 1})
            finally:
                self.folders.images = None
            done.add(ffid)
            prog["folders_done"] += 1
            self.db.update_job(job_id, cursor={"done": sorted(done)})
            report()
        self.db.update_job(job_id, state="done", cursor={"done": sorted(done)})
        prog["group_id"] = gid
        return prog

    def _get(self, url, cancel):
        attempts = max(1, int(self.settings.get("retry_count", 3)) + 1)
        for i in range(attempts):
            try:
                return self.client.get_text(url, cancel)
            except FetchError as e:
                if not e.retryable or i == attempts - 1:
                    raise
                _sleep(2 ** i * (5 if e.code == "rate_limited" else 1), cancel)
        raise FetchError("network", url)


def _sleep(sec: float, cancel: Optional[threading.Event]) -> None:
    if cancel is None:
        time.sleep(sec)
    elif cancel.wait(sec):
        raise Cancelled()


class StoryDownloader:
    def __init__(self, db: Database, client: HttpClient, settings):
        self.db = db
        self.client = client
        self.settings = settings
        self._dir_lock = threading.Lock()

    @property
    def root(self) -> str:
        return self.settings.stories_dir()

    def is_complete(self, sid: int) -> bool:
        st = self.db.get_story(sid)
        if not st or st["dl_state"] != "done" or not st.get("html_path"):
            return False
        return os.path.isfile(os.path.join(self.root, st["html_path"]))

    def story_dir_for(self, sid: int, title: str) -> str:
        """Pick (and reserve) a directory name for a story; reuse its previous one."""
        st = self.db.get_story(sid)
        if st and st.get("local_dir") and os.path.isdir(os.path.join(self.root, st["local_dir"])):
            return st["local_dir"]
        with self._dir_lock:
            name = paths.safe_name(title or "Story %d" % sid)
            cand = name
            full = os.path.join(self.root, cand)
            if os.path.exists(full) and _dir_story_id(full) not in (None, sid):
                cand = "%s (%d)" % (name, sid)
            full = os.path.join(self.root, cand)
            try:
                os.makedirs(full, exist_ok=True)
            except OSError:
                # filesystem cannot represent the name (e.g. non-Unicode volume): ASCII fallback
                import unicodedata
                ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
                cand = "%s (%d)" % (paths.safe_name(ascii_name or "Story"), sid)
                full = os.path.join(self.root, cand)
                os.makedirs(full, exist_ok=True)
            marker = os.path.join(full, "metadata.json")
            if not os.path.exists(marker):
                paths.atomic_write_text(marker, json.dumps({"id": sid, "title": title, "state": "downloading"}))
            return cand

    def refresh_metadata(self, sid: int, cancel=None) -> Dict[str, Any]:
        """Re-read the story page.  For archived stories, live chapter/word counts
        go to remote_* columns and set ``update_available`` instead of
        overwriting what describes the local copy."""
        url = urljoin(self.client.base_url + "/", "story/%d" % sid)
        text, final = self.client.get_text(url, cancel)
        meta = parser.parse_story_page(text, final)
        meta["url"] = final.split("#")[0]
        meta["date_checked"] = now_iso()
        st = self.db.get_story(sid)
        if st and st.get("dl_state") == "done" and st.get("html_path"):
            rc, rw = int(meta.pop("chapters", 0) or 0), int(meta.pop("words", 0) or 0)
            meta.pop("chapter_titles", None)
            meta["remote_chapters"], meta["remote_words"] = rc, rw
            meta["remote_updated"] = meta.get("updated", "")
            newer = (rc and rc > int(st.get("chapters") or 0)) or (rw and st.get("words") and rw > int(st["words"]) * 1.01) \
                or (meta.get("updated") and st.get("date_downloaded") and meta["updated"][:19] > st["date_downloaded"][:19]
                    and meta["updated"][:19] > (st.get("updated") or "")[:19])
            meta["update_available"] = 1 if newer else 0
            self.db.upsert_story(sid, meta)
            if not newer:
                self.db.upsert_story(sid, {"update_available": 0}, overwrite_empty=True)
        else:
            self.db.upsert_story(sid, meta)
        return meta

    def fallback_enabled(self) -> bool:
        return bool(self.settings.get("fallback_fimfetch", True) and self.settings.get("fimfetch_url"))

    def download(self, sid: int, cancel: Optional[threading.Event] = None,
                 progress: Optional[Callable[[Dict[str, Any]], None]] = None, force: bool = False,
                 allow_fallback: bool = False) -> Dict[str, Any]:
        """Download one story.  Raises FetchError on failure.

        Primary source: Fimfiction's HTML export.  When it fails with a
        permanent error (or ``allow_fallback`` is set, i.e. the last retry of a
        transient error) and the fallback is enabled, the same export format
        is fetched from fimfetch.net, validated identically, and recorded with
        ``source='fimfetch'``.
        """
        if not force and self.settings.get("skip_existing", True) and self.is_complete(sid):
            return {"skipped": True}
        if not self.db.story_exists(sid):
            self.db.upsert_story(sid, {"url": urljoin(self.client.base_url + "/", "story/%d" % sid)})

        def report(**kw):
            if progress:
                progress(kw)

        report(phase="metadata", percent=0.0)
        meta_error: Optional[FetchError] = None
        if self.settings.get("fetch_story_page", True):
            try:
                self.refresh_metadata(sid, cancel)
            except FetchError as e:
                if e.code == "cancelled":
                    raise
                meta_error = e
                log.warning("Story page for %d failed (%s); continuing with listing metadata", sid, e)
        st = self.db.get_story(sid) or {}
        url = urljoin(self.client.base_url + "/", EXPORT_PATH.lstrip("/") % sid)
        source = "fimfiction"
        try:
            if meta_error is not None and meta_error.code in ("challenge", "login_required", "not_found",
                                                             "unavailable", "mature_gate", "forbidden", "blocked") \
                    and not self.fallback_enabled():
                raise meta_error
            data, info = self._fetch_export(url, sid, st, int(st.get("chapters") or 0), cancel, report)
        except FetchError as e:
            if e.code == "cancelled" or not self.fallback_enabled() or (e.retryable and not allow_fallback):
                raise
            fb = self.settings.get("fimfetch_url").rstrip("/") + "/download_story.php?story=%d&html" % sid
            report(phase="fimfetch fallback", percent=0.0, bytes=0)
            log.info("Story %d: Fimfiction failed (%s); trying fimfetch", sid, e.code)
            try:
                # an archive snapshot may be older than the live story: chapter count is not enforced
                data, info = self._fetch_export(fb, sid, st, 0, cancel, report)
            except FetchError as e2:
                if e2.code == "cancelled":
                    raise
                raise FetchError(e.code, "%s | fimfetch fallback: %s" % (e.user_message(), e2.user_message()), e.status)
            source = "fimfetch"
        return self._finalize(sid, st, data, info, source, cancel, report)

    def _fetch_export(self, url: str, sid: int, st: Dict[str, Any], exp_ch: int, cancel, report):
        """Stream, validate and return (bytes, parsed info).  Uses a .part file
        in the stories root; nothing is promoted here."""
        part = os.path.join(self.root, ".story-%d.%d.%d.part" % (sid, os.getpid(), threading.get_ident()))
        estimate = max(20000, int((st.get("words") or 0) * 6.2)) if st.get("words") else None
        t0 = time.monotonic()
        last = [0.0]

        def on_bytes(n: int, expected: Optional[int]):
            now = time.monotonic()
            if now - last[0] < 0.15 and (expected is None or n < expected):
                return
            last[0] = now
            total = expected or estimate
            pct = min(99.0, 100.0 * n / total) if total else None
            report(phase="download", bytes=n, total=expected, percent=pct, speed=n / max(0.001, now - t0))

        report(phase="download", percent=0.0, bytes=0)
        try:
            with open(part, "wb") as fp:
                written, expected, ctype = self.client.download(url, fp, on_bytes, cancel)
                fp.flush()
                os.fsync(fp.fileno())
            with open(part, "rb") as fp:
                data = fp.read()
        finally:
            if os.path.exists(part):
                try:
                    os.unlink(part)
                except OSError:
                    pass
        if len(data) != written:
            raise FetchError("incomplete", "file size %d differs from received %d bytes" % (len(data), written))
        ok, reason = parser.validate_export(data, expected, exp_ch, ctype)
        if not ok:
            code = "incomplete" if "incomplete" in reason else "invalid"
            if "login" in reason:
                code = "login_required"
            elif "challenge" in reason:
                code = "challenge"
            elif "not found" in reason or "unavailable" in reason:
                code = "not_found"
            raise FetchError(code, reason)
        info = parser.parse_export(data.decode("utf-8", "replace"))
        if not info["chapters"]:
            raise FetchError("invalid", "export contains no chapters")
        return data, info

    def _finalize(self, sid, st, data: bytes, info: Dict[str, Any], source: str, cancel, report) -> Dict[str, Any]:
        title = st.get("title") or ""
        if not title or title.startswith("Story "):
            title = info.get("title") or "Story %d" % sid
        rel_dir = self.story_dir_for(sid, title)
        full_dir = os.path.join(self.root, rel_dir)
        # keep the previous archived copy before replacing it (never lose a validated archive)
        target = os.path.join(full_dir, "story.html")
        if os.path.isfile(target):
            with open(target, "rb") as f:
                old = f.read()
            if old != data:
                vdir = os.path.join(full_dir, "versions")
                os.makedirs(vdir, exist_ok=True)
                paths.atomic_write_bytes(os.path.join(vdir, "story-%s.html" % time.strftime("%Y%m%d-%H%M%S")), old)
        # validated bytes -> temp file in the target dir -> atomic rename to story.html
        paths.atomic_write_bytes(target, data)
        report(phase="finalize", percent=99.5)
        cover_url = info.get("cover_url") or parser.best_cover_url(st.get("cover_url") or "")
        cover_rel = ""
        if self.settings.get("download_covers", True) and cover_url:
            cover_rel = self._fetch_cover(cover_url, full_dir, rel_dir, cancel)
        upd = {
            "local_dir": rel_dir, "html_path": rel_dir + "/story.html", "file_size": len(data),
            "date_downloaded": now_iso(), "dl_state": "done", "dl_error": "", "source": source,
            "update_available": 0,
            "chapters": len(info["chapters"]) or st.get("chapters") or 0,
            "chapter_titles": info["chapters"],
        }
        if cover_rel:
            upd["cover_path"] = cover_rel
        if cover_url:
            upd["cover_url"] = cover_url
        if not st.get("title") or st.get("title", "").startswith("Story "):
            upd["title"] = title
        for k in ("author", "author_url", "description", "published", "url"):
            if not st.get(k) and info.get(k):
                upd[k] = info[k]
        if not st.get("words"):
            upd["words"] = _count_words(data)
        with self.db.transaction() as c:
            self.db._upsert(c, sid, upd)
            c.execute("UPDATE stories SET dl_error='', update_available=0 WHERE id=?", (sid,))
            c.execute("INSERT OR IGNORE INTO stats (key, value) VALUES ('downloads_completed', 0)")
            c.execute("UPDATE stats SET value=value+1 WHERE key='downloads_completed'")
        self.write_metadata_json(sid)
        report(phase="done", percent=100.0, bytes=len(data), total=len(data))
        return {"skipped": False, "bytes": len(data), "chapters": len(info["chapters"]), "source": source}

    def find_cover(self, sid: int, cancel=None) -> str:
        """Find and download a cover for an archived story that has none.
        Order: image at the top of the archived story.html, then the stored
        cover URL, then a fresh read of the story page.  Returns the cover path or ''."""
        st = self.db.get_story(sid)
        if not st or not st.get("local_dir"):
            return ""
        full_dir = os.path.join(self.root, st["local_dir"])
        cands = []
        html = os.path.join(self.root, st.get("html_path") or "")
        if os.path.isfile(html):
            with open(html, "rb") as f:
                info = parser.parse_export(f.read().decode("utf-8", "replace"))
            if info.get("cover_url"):
                cands.append(info["cover_url"])
        if st.get("cover_url"):
            cands.append(parser.best_cover_url(st["cover_url"]))
        tried = set()
        for attempt in range(2):
            for url in cands:
                if url in tried:
                    continue
                tried.add(url)
                rel = self._fetch_cover(url, full_dir, st["local_dir"], cancel)
                if rel:
                    self.db.upsert_story(sid, {"cover_path": rel, "cover_url": url})
                    self.write_metadata_json(sid)
                    return rel
            if attempt == 0:
                try:
                    url = parser.best_cover_url(self.refresh_metadata(sid, cancel).get("cover_url") or "")
                except FetchError as e:
                    if e.code == "cancelled":
                        raise
                    url = ""
                cands = [url] if url else []
        return ""

    def _fetch_cover(self, cover_url: str, full_dir: str, rel_dir: str, cancel) -> str:
        try:
            body, final, ctype, status = self.client.get(cover_url, cancel, binary=True)
        except FetchError as e:
            if e.code == "cancelled":
                raise
            log.info("Cover download failed: %s", e)
            return ""
        ext = ".jpg"
        ct = (ctype or "").lower()
        if "png" in ct or body[:8] == b"\x89PNG\r\n\x1a\n":
            ext = ".png"
        elif "gif" in ct or body[:4] == b"GIF8":
            ext = ".gif"
        elif "webp" in ct or body[8:12] == b"WEBP":
            ext = ".webp"
        elif not (body[:3] == b"\xff\xd8\xff" or "jpeg" in ct or "jpg" in ct):
            log.info("Cover is not an image (%s)", ctype)
            return ""
        for old in ("cover.jpg", "cover.png", "cover.gif", "cover.webp"):
            if old != "cover" + ext and os.path.exists(os.path.join(full_dir, old)):
                os.unlink(os.path.join(full_dir, old))
        paths.atomic_write_bytes(os.path.join(full_dir, "cover" + ext), body)
        return rel_dir + "/cover" + ext

    def write_metadata_json(self, sid: int) -> None:
        st = self.db.get_story(sid)
        if not st or not st.get("local_dir"):
            return
        keep = {k: v for k, v in st.items() if k not in ("search_text", "dl_attempts", "read_status", "percent",
                                                          "read_chapter", "read_chapter_title", "chapter_frac",
                                                          "last_opened", "seconds")}
        keep["folders"] = [f["name"] for f in self.db.story_folders(sid)]
        keep["format"] = "fimfiction-archive/1"
        paths.atomic_write_text(os.path.join(self.root, st["local_dir"], "metadata.json"),
                                json.dumps(keep, indent=2, ensure_ascii=False))


def _count_words(data: bytes) -> int:
    import re
    text = re.sub(rb"<[^>]+>", b" ", data)
    return len(text.split())


def _dir_story_id(full: str) -> Optional[int]:
    try:
        with open(os.path.join(full, "metadata.json"), "r", encoding="utf-8") as f:
            return int(json.load(f).get("id"))
    except Exception:
        return None
