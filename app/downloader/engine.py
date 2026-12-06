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
import re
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
        self.on_meta = None   # callback(folder_id, folder_meta) set by GroupIndexer

    def index(self, url: str, cancel: Optional[threading.Event] = None, job_id: Optional[int] = None,
              on_page: Optional[Callable[[str, int, int], None]] = None,
              on_stories: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
              holder: Optional[Dict[str, Any]] = None, accept=None, folder_kind: str = "fimfiction",
              folder_title: str = "") -> IndexResult:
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
                    res.folder_id = self._ensure_folder(url, folder_title or title or "Imported folder", folder_kind)
                    self.db.update_job(job_id, folder_id=res.folder_id)
                try:   # folder description, artwork and sub-folders (group folders)
                    fm = parser.parse_folder_meta(text, final)
                    if self.on_meta is not None:
                        self.on_meta(res.folder_id, fm)
                    else:
                        self.db.update_folder(res.folder_id, {"description_html": fm["description_html"],
                                                              "story_total": fm.get("story_total")})
                except Exception:
                    log.exception("folder metadata parse failed")
            new = [s for s in data["stories"] if s["id"] not in found_set and (accept is None or accept(s))]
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

    def _ensure_folder(self, url: str, title: str, kind: str = "fimfiction") -> int:
        fid = self.db.folder_by_source(parser.normalize_url(url))
        if fid is None:
            fid = self.db.create_folder(title, kind=kind, source_url=parser.normalize_url(url))
        return fid


class AuthorIndexer:
    """Every story authored by one Fimfiction user (stable user id), all pages."""

    def __init__(self, db: Database, client: HttpClient, settings):
        self.db = db
        self.client = client
        self.settings = settings
        self.folders = FolderIndexer(db, client)

    def index(self, url: str, cancel=None, on_page=None, on_stories=None, holder=None) -> Dict[str, Any]:
        m = re.search(r"/user/(\d+)", urlsplit(url).path)
        if not m:
            raise FetchError("invalid", "not a Fimfiction user URL: %s" % url)
        uid = int(m.group(1))
        text, final = self.client.get_text(self.client.base_url + "/user/%d" % uid, cancel)
        fm = re.search(r"/user/(\d+)/([^/?#]+)", urlsplit(final).path)
        if not fm or int(fm.group(1)) != uid:
            # some sites do not redirect: find this user's canonical slug on the page
            fm = re.search(r"/user/%d/([^/\"'?#<>]+)" % uid, text)
            slug = fm.group(1) if fm else "user"
        else:
            slug = fm.group(2)
        a = parser.parse_author(text, final, uid)
        rel = "_authors/%d" % uid
        a["avatar_path"] = GroupIndexer(self.db, self.client, self.settings).cache_image(a.get("avatar_url", ""), rel, cancel)
        a["url"] = self.client.base_url + "/user/%d/%s" % (uid, slug)
        a["date_indexed"] = now_iso()
        self.db.upsert_author(uid, a)
        stories_url = a["url"] + "/stories"

        def mine(s):          # only stories actually authored by this user
            au = s.get("author_url") or ""
            am = re.search(r"/user/(\d+)", au)
            return (int(am.group(1)) == uid) if am else True
        res = self.folders.index(stories_url, cancel, on_page=on_page, on_stories=on_stories, holder=holder,
                                 accept=mine, folder_kind="author", folder_title=a.get("name") or slug)
        self.db.update_folder(res.folder_id, {"name": a.get("name") or slug})
        with self.db.transaction() as c:
            c.execute("UPDATE folders SET author_id=? WHERE id=?", (uid, res.folder_id))
        return {"author_id": uid, "folder_id": res.folder_id, "story_ids": res.story_ids, "pages": len(res.pages),
                "title": a.get("name") or slug}


class GroupIndexer:
    """Stage 1 of group archiving: group page -> every folder (recursively,
    including sub-folders) -> each folder's stories.  Nothing is downloaded here."""

    def __init__(self, db: Database, client: HttpClient, settings):
        self.db = db
        self.client = client
        self.settings = settings
        self.folders = FolderIndexer(db, client)

    # ------------------------------------------------------------ images
    def cache_image(self, url: str, rel_dir: str, cancel=None) -> str:
        """Download once into stories/<rel_dir>/img-<hash>.<ext>; return the relative path or ''."""
        if not url or not url.startswith("http"):
            return ""
        import glob
        import hashlib
        h = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
        root = self.settings.stories_dir()
        hit = glob.glob(os.path.join(root, rel_dir, "img-%s.*" % h))
        if hit:
            return os.path.relpath(hit[0], root).replace("\\", "/")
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
            log.info("Image %s is not a supported image (%s)", url, ctype)
            return ""
        rel = "%s/img-%s%s" % (rel_dir, h, ext)
        paths.atomic_write_bytes(os.path.join(root, rel), body)
        return rel

    def localize(self, html: str, rel_dir: str, cancel=None):
        """Cache every embedded image; return (html with local refs, [cached paths])."""
        if not html:
            return html, []
        soup = parser.soup_of(html)
        cached = []
        for img in soup.find_all("img"):
            src = img.get("data-original") or img.get("src") or ""
            loc = self.cache_image(src, rel_dir, cancel)
            img["data-original"] = src           # original URL kept for attribution
            if loc:
                img["src"] = "ffa-local:" + loc
                cached.append(loc)
        return str(soup), cached

    # ------------------------------------------------------------- index
    def index(self, url: str, cancel=None, job_id: Optional[int] = None, on_progress=None, on_stories=None,
              holder=None, only_folders: Optional[List[int]] = None) -> Dict[str, Any]:
        want = parser.GROUP.search(urlsplit(url).path) or parser.GROUP_FOLDER.search(urlsplit(url).path)
        want_gid = int(want.group(1)) if want else 0
        cursor = {}
        if job_id is not None:
            for j in self.db.unfinished_jobs():
                if j["id"] == job_id:
                    cursor = j["cursor"] or {}
        else:
            job_id = self.db.create_job("group", url)
        if holder is not None:
            holder["job_id"] = job_id
        prog = {"folders_found": 0, "folders_done": 0, "stories_found": 0, "already": 0, "title": "",
                "removed_folders": 0, "failed_folders": [], "story_ids": []}

        def report():
            if on_progress:
                on_progress(dict(prog, story_ids=None))
        group_url = self.client.base_url + "/group/%d" % want_gid if want_gid else url
        text, final = self._get(group_url, cancel)
        g = parser.parse_group(text, final)
        gid = g["id"]
        # identity check: requested id == page URL id == canonical id
        if not want_gid or gid != want_gid or g.get("canonical_id", gid) != want_gid:
            raise FetchError("invalid", "requested group %s but the page is group %s (canonical %s) - not accepted"
                             % (want_gid, gid, g.get("canonical_id")))
        top = {f["id"]: f for f in g["folders"]}
        seen = {parser.normalize_url(final)}
        pending = list(g["pages"])
        while pending:                                   # every folder-list page of the group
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
            if g2["id"] != gid:
                continue
            for f in g2["folders"]:
                top.setdefault(f["id"], f)
            for q in g2["pages"]:
                if parser.normalize_url(q) not in seen:
                    pending.append(q)
            for k in ("description_html", "icon_url", "banner_url", "founder", "founder_url"):
                if not g.get(k) and g2.get(k):
                    g[k] = g2[k]
        prog["title"] = g["name"]
        rel = "_groups/%d" % gid
        g["icon_path"] = self.cache_image(g.get("icon_url", ""), rel, cancel)
        g["banner_path"] = self.cache_image(g.get("banner_url", ""), rel, cancel)
        g["description_html"], _ = self.localize(g.get("description_html", ""), rel, cancel)
        g["date_indexed"] = now_iso()
        self.db.upsert_group(gid, g)
        # ---------------------------------------------- recursive folder walk
        known = {f.get("ff_folder_id"): f for f in self.db.group_folders(gid)}
        queue = [(fid, None) for fid in top]            # (ff id, parent ff id)
        names = {fid: f["name"] for fid, f in top.items()}
        urls = {fid: f["url"] for fid, f in top.items()}
        if only_folders:
            queue = [(fid, (known.get(fid) or {}).get("_parent_ff")) for fid in only_folders]
            for fid in only_folders:
                urls.setdefault(fid, self.client.base_url + "/group/%d/folder/%d" % (gid, fid))
        visited = set()
        local_of = {ff: f["id"] for ff, f in known.items() if ff}
        done = set(cursor.get("done") or [])
        while queue:
            ffid, parent = queue.pop(0)
            if ffid in visited:
                continue
            visited.add(ffid)
            prog["folders_found"] = len(visited) + len(queue)
            local = local_of.get(ffid) or self.folders._ensure_folder(urls[ffid], names.get(ffid) or "Folder %d" % ffid)
            local_of[ffid] = local
            upd = {"group_id": gid, "ff_folder_id": ffid, "removed": 0}
            if names.get(ffid):
                upd["name"] = names[ffid]
            self.db.update_folder(local, upd)
            if parent is not None and parent in local_of:
                self.db.set_folder_parent(local, local_of[parent])
            meta_box: Dict[str, Any] = {}

            def on_meta(local_fid, fm, ffid=ffid):
                meta_box.update(fm)
                if not names.get(ffid) and fm.get("name"):
                    self.db.update_folder(local_fid, {"name": fm["name"]})
                html_, cached = self.localize(fm.get("description_html", ""), rel, cancel)
                up = {"description_html": html_, "story_total": fm.get("story_total")}
                if fm.get("images"):
                    up["image_url"] = fm["images"][0]
                    up["image_path"] = cached[0] if cached else ""
                self.db.update_folder(local_fid, up)
            self.folders.on_meta = on_meta

            def stories(new):
                prog["stories_found"] += len(new)
                prog["already"] += sum(1 for s_ in new if (self.db.get_story(s_["id"]) or {}).get("dl_state") == "done")
                report()
            try:
                if ffid in done:
                    # already indexed in an interrupted run: still need its sub-folders
                    t3, f3 = self._get(urls[ffid], cancel)
                    on_meta(local, parser.parse_folder_meta(t3, f3))
                else:
                    res = self.folders.index(urls[ffid], cancel, on_stories=stories)
                    if on_stories:
                        on_stories([{"id": i} for i in res.story_ids])
            except FetchError as e:
                if e.code == "cancelled":
                    self.db.update_job(job_id, state="stopped", cursor={"done": sorted(done)})
                    raise
                log.warning("folder %s failed: %s", urls[ffid], e)
                prog["failed_folders"].append({"id": ffid, "name": names.get(ffid, ""), "error": e.user_message()})
                if e.code in ("not_found", "unavailable"):
                    self.db.update_folder(local, {"removed": 1})
                continue
            finally:
                self.folders.on_meta = None
            for sub in meta_box.get("subfolders") or []:
                if sub["id"] not in visited and sub["id"] not in top:   # siblings in a sidebar are not children
                    names.setdefault(sub["id"], sub["name"])
                    urls.setdefault(sub["id"], sub["url"])
                    queue.append((sub["id"], ffid))
            done.add(ffid)
            prog["folders_done"] += 1
            self.db.update_job(job_id, cursor={"done": sorted(done)})
            report()
        if not only_folders:
            for ffid, f in known.items():
                if ffid and ffid not in visited:
                    self.db.update_folder(f["id"], {"removed": 1})
                    prog["removed_folders"] += 1
        self.db.upsert_group(gid, {"stats": dict(g.get("stats") or {}, folders=len(self.db.group_folders(gid)))})
        state = "failed" if prog["failed_folders"] else "done"
        self.db.update_job(job_id, state="done" if state == "done" else "running", cursor={"done": sorted(done)})
        prog["group_id"] = gid
        prog["folder_ids"] = [local_of[f] for f in visited if f in local_of]
        prog["complete"] = not prog["failed_folders"]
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

    def fimfetch_metadata(self, sid: int, cancel=None) -> Dict[str, Any]:
        """Fill in metadata from fimfetch.net's story page when Fimfiction's could not
        be read.  Only fields that are still empty are written, so nothing read from
        Fimfiction is ever replaced by fimfetch's (possibly older) snapshot."""
        url = self.settings.get("fimfetch_url").rstrip("/") + "/story/%d" % sid
        text, final = self.client.get_text(url, cancel)
        meta = parser.parse_fimfetch_story_page(text, final)
        # counts come from the archived file itself; a snapshot's chapter count must not
        # become the minimum the export is checked against
        for k in ("chapters", "chapter_titles", "words"):
            meta.pop(k, None)
        st = self.db.get_story(sid) or {}
        fill = {}
        for k, v in meta.items():
            cur = st.get(k)
            if not cur or cur == [] or (k == "title" and cur == "Story %d" % sid):
                fill[k] = v
        if fill:
            self.db.upsert_story(sid, fill)
        return fill

    def download(self, sid: int, cancel: Optional[threading.Event] = None,
                 progress: Optional[Callable[[Dict[str, Any]], None]] = None, force: bool = False,
                 allow_fallback: bool = False, blacklist=None) -> Dict[str, Any]:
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
                if self.fallback_enabled():
                    try:
                        got = self.fimfetch_metadata(sid, cancel)
                        log.info("Story %d: %d metadata fields filled from fimfetch", sid, len(got))
                    except FetchError as e2:
                        if e2.code == "cancelled":
                            raise
                        log.warning("fimfetch story page for %d failed too (%s)", sid, e2)
        if blacklist is not None:        # tags may only be known after the story page was read
            hit = blacklist(sid)
            if hit:
                raise FetchError("excluded", "Excluded by tag blacklist: " + ", ".join(hit))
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
        self.db.mark_cover_checked(sid)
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
