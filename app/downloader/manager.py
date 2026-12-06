"""Download queue: worker threads, concurrency limit, pause/stop/retry.

Pure Python; the UI subscribes through ``add_listener(callback)``.  Callbacks
run on worker threads, so the Qt adapter re-emits them as queued signals.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict, deque
from typing import Any, Callable, Deque, Dict, List, Optional

from ..database.db import Database
from ..metadata import parser
from .engine import AuthorIndexer, FolderIndexer, GroupIndexer, StoryDownloader
from .http import Cancelled, FetchError, HttpClient

log = logging.getLogger(__name__)


class DownloadManager:
    def __init__(self, db: Database, client: HttpClient, settings):
        self.db = db
        self.client = client
        self.settings = settings
        self.downloader = StoryDownloader(db, client, settings)
        self.indexer = FolderIndexer(db, client)
        self.group_indexer = GroupIndexer(db, client, settings)
        self.author_indexer = AuthorIndexer(db, client, settings)
        self._listeners: List[Callable[[str, Dict[str, Any]], None]] = []
        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self._queue: Deque[int] = deque()
        self._force: set = set()
        self.items: "OrderedDict[int, Dict[str, Any]]" = OrderedDict()
        self._active: Dict[int, threading.Event] = {}
        self._workers: List[threading.Thread] = []
        self._target_workers = max(1, int(settings.get("concurrency", 2)))
        self.paused = False
        self._shutdown = False
        self._index_cancel: Dict[int, threading.Event] = {}
        self.index_jobs: "OrderedDict[int, Dict[str, Any]]" = OrderedDict()
        self._session_counts = {"done": 0, "failed": 0, "skipped": 0}
        self.excluded: Dict[int, List[str]] = {}
        self._override: set = set()

    # -------------------------------------------------------------- events
    def add_listener(self, cb: Callable[[str, Dict[str, Any]], None]) -> None:
        self._listeners.append(cb)

    def _emit(self, kind: str, **payload) -> None:
        for cb in list(self._listeners):
            try:
                cb(kind, payload)
            except Exception:
                log.exception("listener failed")

    def _item(self, sid: int, **kw) -> None:
        with self._lock:
            it = self.items.setdefault(sid, {"id": sid, "state": "queued", "percent": 0.0, "speed": 0.0,
                                             "error": "", "phase": "", "bytes": 0})
            it.update(kw)
            snap = dict(it)
        self._emit("item", **snap)

    # ---------------------------------------------------------------- start
    def start(self) -> None:
        with self._lock:
            self._shutdown = False
            self._ensure_workers()

    def _ensure_workers(self) -> None:
        self._workers = [w for w in self._workers if w.is_alive()]
        while len(self._workers) < self._target_workers:
            t = threading.Thread(target=self._worker, name="dl-worker-%d" % (len(self._workers) + 1), daemon=True)
            self._workers.append(t)
            t.start()

    def set_concurrency(self, n: int) -> None:
        with self._cv:
            self._target_workers = max(1, min(8, int(n)))
            self._ensure_workers()
            self._cv.notify_all()

    def shutdown(self, wait: float = 5.0) -> None:
        with self._cv:
            self._shutdown = True
            for ev in list(self._active.values()) + list(self._index_cancel.values()):
                ev.set()
            self._cv.notify_all()
        end = time.monotonic() + wait
        for w in self._workers:
            w.join(max(0.0, end - time.monotonic()))

    # --------------------------------------------------------------- submit
    @staticmethod
    def parse_input(text: str):
        """Split user input into (story ids, listing urls, invalid tokens)."""
        stories, listings, bad = [], [], []
        for tok in [t.strip() for t in text.replace(",", " ").split()]:
            if not tok:
                continue
            kind, ident = parser.classify_url(tok)
            if kind == "story" and ident:
                stories.append(ident)
            elif kind in ("group_folder", "bookshelf", "listing", "group", "author"):
                listings.append(tok)
            else:
                bad.append(tok)
        return stories, listings, bad

    def submit_text(self, text: str) -> Dict[str, int]:
        """Accept one or more URLs / ids separated by whitespace or commas."""
        out = {"stories": 0, "folders": 0, "invalid": 0}
        for tok in [t.strip() for t in text.replace(",", " ").split()]:
            if not tok:
                continue
            kind, ident = parser.classify_url(tok)
            if kind == "story" and ident:
                self.enqueue(ident)
                out["stories"] += 1
            elif kind == "group":
                url = tok if tok.startswith("http") else self.client.base_url + "/" + tok.lstrip("/")
                self.start_group(url)
                out["folders"] += 1
            elif kind == "author":
                url = tok if tok.startswith("http") else self.client.base_url + "/" + tok.lstrip("/")
                self.start_author(url)
                out["folders"] += 1
            elif kind == "group_folder":
                url = tok if tok.startswith("http") else self.client.base_url + "/" + tok.lstrip("/")
                self.start_group_folder(url)
                out["folders"] += 1
            elif kind in ("bookshelf", "listing"):
                url = tok if tok.startswith("http") else self.client.base_url + "/" + tok.lstrip("/")
                self.start_index(url)
                out["folders"] += 1
            else:
                out["invalid"] += 1
                self._emit("message", level="warning", text="Not a recognised Fimfiction URL: %s" % tok)
        return out

    def blacklisted(self, sid: int) -> List[str]:
        """Tags of this story that are on the (enabled) tag blacklist."""
        if not self.settings.get("tag_blacklist_enabled", False):
            return []
        bl = {t.strip().lower() for t in self.settings.get("tag_blacklist", []) or [] if t.strip()}
        st = self.db.get_story(sid) or {}
        return [t for t in (st.get("tags") or []) if t.lower() in bl]

    def enqueue(self, sid: int, force: bool = False, override: bool = False) -> bool:
        if not override:
            hit = self.blacklisted(sid)
            if hit:
                st = self.db.get_story(sid) or {}
                if st.get("dl_state") != "done":      # never touch an archived story
                    self.db.set_state(sid, "excluded", "Excluded by tag blacklist: " + ", ".join(hit))
                self.excluded[sid] = hit
                self._item(sid, state="excluded", phase="excluded", error="Excluded by tag blacklist: " + ", ".join(hit),
                           title=st.get("title", ""), author=st.get("author", ""))
                return False
        with self._cv:
            if sid in self._active or sid in self._queue:
                return False
            if override:
                self._override.add(sid)
            if not force and self.settings.get("skip_existing", True) and self.downloader.is_complete(sid):
                self._item(sid, state="done", percent=100.0, phase="already archived", error="")
                return False
            if not self.db.story_exists(sid):
                self.db.upsert_story(sid, {"url": self.client.base_url + "/story/%d" % sid})
            self.db.set_state(sid, "queued")
            self._queue.append(sid)
            if force:
                self._force.add(sid)
            self._cv.notify()
        st = self.db.get_story(sid) or {}
        self._item(sid, state="queued", percent=0.0, speed=0.0, error="", phase="waiting",
                   title=st.get("title", ""), author=st.get("author", ""))
        self._emit_stats()
        return True

    def retry(self, sid: int) -> bool:
        return self.enqueue(sid, force=True)

    def retry_failed(self) -> int:
        n = 0
        for sid in self.db.all_story_ids("failed") + self.db.all_story_ids("stopped"):
            n += int(self.enqueue(sid, force=True))
        return n

    def cancel(self, sid: int) -> None:
        with self._cv:
            if sid in self._queue:
                self._queue.remove(sid)
                self.db.set_state(sid, "stopped", "Stopped by user")
                self._item(sid, state="stopped", phase="stopped", error="Stopped by user")
            ev = self._active.get(sid)
            if ev:
                ev.set()
        self._emit_stats()

    def pause(self) -> None:
        with self._cv:
            self.paused = True
        self._emit("paused", paused=True)

    def resume(self) -> None:
        with self._cv:
            self.paused = False
            self._cv.notify_all()
        self._emit("paused", paused=False)

    def stop_all(self) -> None:
        """Stop everything: empty the queue and abort in-flight downloads."""
        with self._cv:
            queued = list(self._queue)
            self._queue.clear()
            for ev in self._active.values():
                ev.set()
            for ev in self._index_cancel.values():
                ev.set()
        for sid in queued:
            self.db.set_state(sid, "stopped", "Stopped by user")
            self._item(sid, state="stopped", phase="stopped", error="Stopped by user")
        self._emit_stats()

    def remove(self, sid: int) -> None:
        """Drop a story from the queue view (cancels it if waiting or running)."""
        self.cancel(sid)
        with self._lock:
            self.items.pop(sid, None)

    def clear_finished(self) -> None:
        with self._lock:
            for sid in [k for k, v in self.items.items() if v["state"] in ("done", "skipped")]:
                del self.items[sid]
        self._emit("cleared")

    def queue_snapshot(self) -> Dict[str, int]:
        with self._lock:
            return {"queued": len(self._queue), "active": len(self._active), "paused": int(self.paused)}

    # --------------------------------------------------------------- worker
    def _worker(self) -> None:
        me = threading.current_thread()
        while True:
            with self._cv:
                while not self._shutdown and (self.paused or not self._queue):
                    if len([w for w in self._workers if w.is_alive()]) > self._target_workers and me in self._workers:
                        self._workers.remove(me)
                        return
                    self._cv.wait(1.0)
                if self._shutdown:
                    return
                if len(self._workers) > self._target_workers and me in self._workers:
                    self._workers.remove(me)
                    return
                sid = self._queue.popleft()
                force = sid in self._force
                self._force.discard(sid)
                cancel = threading.Event()
                self._active[sid] = cancel
            try:
                self._run_one(sid, cancel, force)
            except Exception as e:  # defensive: never kill the worker
                log.exception("Unexpected error downloading %d", sid)
                self.db.set_state(sid, "failed", "Internal error: %s" % e)
                self._item(sid, state="failed", error="Internal error: %s" % e)
            finally:
                with self._cv:
                    self._active.pop(sid, None)
                self._emit_stats()

    def _run_one(self, sid: int, cancel: threading.Event, force: bool) -> None:
        retries = max(0, int(self.settings.get("retry_count", 3)))
        self.db.set_state(sid, "downloading", bump_attempt=True)
        self.db.bump_stat("downloads_attempted")
        st = self.db.get_story(sid) or {}
        self._item(sid, state="downloading", phase="starting", percent=0.0, error="",
                   title=st.get("title", ""), author=st.get("author", ""))
        attempt = 0
        while True:
            try:
                def prog(p):
                    kw = {"phase": p.get("phase", "")}
                    if p.get("percent") is not None:
                        kw["percent"] = p["percent"]
                    if "speed" in p:
                        kw["speed"] = p["speed"]
                    if "bytes" in p:
                        kw["bytes"] = p["bytes"]
                    if p.get("phase") == "download" and attempt == 0 and p.get("bytes") == 0:
                        s2 = self.db.get_story(sid) or {}
                        kw["title"] = s2.get("title", "")
                        kw["author"] = s2.get("author", "")
                    self._item(sid, **kw)
                bl = None if sid in self._override else self.blacklisted
                res = self.downloader.download(sid, cancel, prog, force=force, allow_fallback=attempt >= retries,
                                               blacklist=bl)
                st = self.db.get_story(sid) or {}
                if res.get("skipped"):
                    self.db.set_state(sid, "done")
                    self._item(sid, state="done", percent=100.0, phase="already archived")
                else:
                    self._session_counts["done"] += 1
                    self._item(sid, state="done", percent=100.0, speed=0.0,
                               phase="archived (from fimfetch.net)" if res.get("source") == "fimfetch" else "archived",
                               title=st.get("title", ""), author=st.get("author", ""))
                    self.db.log_event(sid, "downloaded", "%d bytes from %s" % (res.get("bytes", 0), res.get("source")))
                self._emit("story_done", id=sid)
                return
            except Cancelled:
                self.db.set_state(sid, "stopped", "Stopped by user")
                self._item(sid, state="stopped", phase="stopped", error="Stopped by user", speed=0.0)
                return
            except FetchError as e:
                if cancel.is_set():
                    self.db.set_state(sid, "stopped", "Stopped by user")
                    self._item(sid, state="stopped", phase="stopped", error="Stopped by user", speed=0.0)
                    return
                if e.code == "excluded":
                    self.db.set_state(sid, "excluded", e.user_message())
                    self.excluded[sid] = self.blacklisted(sid)
                    self._item(sid, state="excluded", phase="excluded", error=e.user_message(), speed=0.0)
                    return
                if e.retryable and attempt < retries:
                    attempt += 1
                    wait = min(60, (2 ** attempt) * (5 if e.code == "rate_limited" else 1))
                    self._item(sid, phase="retry %d/%d in %ds" % (attempt, retries, wait), error=e.user_message(), speed=0.0)
                    if cancel.wait(wait):
                        self.db.set_state(sid, "stopped", "Stopped by user")
                        self._item(sid, state="stopped", phase="stopped", error="Stopped by user")
                        return
                    continue
                msg = e.user_message()
                self.db.set_state(sid, "failed", msg)
                self.db.bump_stat("downloads_failed")
                self.db.log_event(sid, "failed", msg)
                self._session_counts["failed"] += 1
                self._item(sid, state="failed", phase="failed", error=msg, speed=0.0)
                if e.code == "challenge":
                    self._emit("challenge", id=sid)
                return

    def _emit_stats(self) -> None:
        self._emit("stats", **self.queue_snapshot())

    # ------------------------------------------------------------- indexing
    def start_index(self, url: str, job_id: Optional[int] = None, download: bool = True) -> threading.Thread:
        cancel = threading.Event()
        key = job_id or -int(time.time() * 1000)
        self._index_cancel[key] = cancel
        info = {"key": key, "url": url, "state": "indexing", "pages": 0, "found": 0, "title": "", "error": ""}
        self.index_jobs[key] = info
        self._emit("index", **info)

        holder: Dict[str, Any] = {}

        def run():
            try:
                def on_page(page_url, n_pages, n_found):
                    info.update(pages=n_pages, found=n_found, current=page_url)
                    self._emit("index", **info)

                def on_stories(stories):   # stage 1 only: nothing is queued until indexing completes
                    self._emit("discovered", key=key, url=url, ids=[s["id"] for s in stories], download=download)
                    self._emit("library_changed")

                res = self.indexer.index(url, cancel, job_id=job_id, on_page=on_page, on_stories=on_stories,
                                         holder=holder)
                info.update(state="done", title=res.title, found=len(res.story_ids), pages=len(res.pages),
                            folder_id=res.folder_id)
                if job_id is not None and res.story_ids:   # resumed job: report everything found
                    self._emit("discovered", key=key, url=url, ids=list(res.story_ids), download=download)
                if download:                    # stage 2 after a complete index
                    self._queue_many(res.story_ids, info)
            except Cancelled:
                info.update(state="stopped")
                if self._shutdown and holder.get("job_id"):
                    # interrupted by application exit: resume on next start
                    self.db.update_job(holder["job_id"], state="running")
            except FetchError as e:
                info.update(state="failed", error=e.user_message())
                if e.code == "challenge":
                    self._emit("challenge", url=url)
            except Exception as e:
                log.exception("Indexing failed")
                info.update(state="failed", error=str(e))
            finally:
                self._index_cancel.pop(key, None)
                self._emit("index", **info)
                self._emit("library_changed")

        t = threading.Thread(target=run, name="indexer", daemon=True)
        t.start()
        return t

    def start_group(self, url: str, job_id: Optional[int] = None, download: bool = True,
                    only_folders: Optional[List[int]] = None) -> threading.Thread:
        """Index a whole group (all folders, all pages); optionally queue every story."""
        cancel = threading.Event()
        key = job_id or -int(time.time() * 1000)
        self._index_cancel[key] = cancel
        info = {"key": key, "url": url, "state": "indexing", "pages": 0, "found": 0, "title": "", "error": "",
                "group": True, "folders_found": 0, "folders_done": 0, "already": 0}
        self.index_jobs[key] = info
        self._emit("index", **info)
        holder: Dict[str, Any] = {}

        def run():
            try:
                def on_progress(p):
                    info.update(p, found=p.get("stories_found", 0))
                    self._emit("index", **info)
                    self._emit("library_changed")

                ids_found: List[int] = []

                def on_stories(stories):   # stage 1 only
                    ids_found.extend(s["id"] for s in stories)
                    self._emit("discovered", key=key, url=url, ids=[s["id"] for s in stories], download=download)
                res = self.group_indexer.index(url, cancel, job_id=job_id, on_progress=on_progress,
                                               on_stories=on_stories, holder=holder, only_folders=only_folders)
                complete = res.get("complete", True)
                info.update(res, state="done" if complete else "incomplete", found=len(set(ids_found)))
                if download and complete:          # stage 2 only after a complete index
                    self._queue_many(list(dict.fromkeys(ids_found)), info)
                elif download:
                    info["error"] = "Not downloaded: %d folder(s) could not be indexed (%s). Index again to resume." % (
                        len(res["failed_folders"]), ", ".join(f["name"] or str(f["id"]) for f in res["failed_folders"]))
            except Cancelled:
                info.update(state="stopped")
                if self._shutdown and holder.get("job_id"):
                    self.db.update_job(holder["job_id"], state="running")
            except FetchError as e:
                info.update(state="failed", error=e.user_message())
                if e.code == "challenge":
                    self._emit("challenge", url=url)
            except Exception as e:
                log.exception("Group indexing failed")
                info.update(state="failed", error=str(e))
            finally:
                self._index_cancel.pop(key, None)
                self._emit("index", **info)
                self._emit("library_changed")
        t = threading.Thread(target=run, name="group-indexer", daemon=True)
        t.start()
        return t

    def _queue_many(self, ids, info) -> None:
        new = excl = already = 0
        for sid in ids:
            if self.downloader.is_complete(sid):
                already += 1
            elif self.enqueue(sid):
                new += 1
            elif sid in self.excluded:
                excl += 1
        info.update(queued_new=new, excluded=excl, already=already)
        self._emit("index", **info)

    def start_author(self, url: str, download: bool = True, new_only: bool = False) -> threading.Thread:
        """Index every story by one author (all pages), then queue (all or only not-yet-archived)."""
        cancel = threading.Event()
        key = -int(time.time() * 1000)
        self._index_cancel[key] = cancel
        info = {"key": key, "url": url, "state": "indexing", "pages": 0, "found": 0, "title": "", "error": "", "author": True}
        self.index_jobs[key] = info
        self._emit("index", **info)

        def run():
            try:
                def on_page(page_url, n_pages, n_found):
                    info.update(pages=n_pages, found=n_found)
                    self._emit("index", **info)

                def on_stories(stories):
                    self._emit("discovered", key=key, url=url, ids=[s["id"] for s in stories], download=download)
                    self._emit("library_changed")
                res = self.author_indexer.index(url, cancel, on_page=on_page, on_stories=on_stories)
                info.update(state="done", title=res["title"], found=len(res["story_ids"]), pages=res["pages"],
                            folder_id=res["folder_id"])
                if download:
                    ids = res["story_ids"]
                    if new_only:
                        ids = [i for i in ids if not self.downloader.is_complete(i)]
                    self._queue_many(ids, info)
            except Cancelled:
                info.update(state="stopped")
            except FetchError as e:
                info.update(state="failed", error=e.user_message())
                if e.code == "challenge":
                    self._emit("challenge", url=url)
            except Exception as e:
                log.exception("Author indexing failed")
                info.update(state="failed", error=str(e))
            finally:
                self._index_cancel.pop(key, None)
                self._emit("index", **info)
                self._emit("library_changed")
        t = threading.Thread(target=run, name="author-indexer", daemon=True)
        t.start()
        return t

    def start_group_folder(self, url: str, download: bool = True) -> threading.Thread:
        """A single group folder: indexed (with its sub-folders) under its own group."""
        m = parser.GROUP_FOLDER.search(parser.urlsplit(url).path)
        gid, ffid = int(m.group(1)), int(m.group(2))
        return self.start_group(self.client.base_url + "/group/%d" % gid, download=download, only_folders=[ffid])

    def download_folder(self, folder_id: int, recursive: bool = True) -> int:
        """Queue an indexed folder (and its sub-folders) - stage 2."""
        ids, todo = [], [folder_id]
        while todo:
            f = todo.pop()
            ids.extend(self.db.folder_story_ids(f))
            if recursive:
                todo.extend(x["id"] for x in self.db.list_folders() if x.get("parent_id") == f)
        info: Dict[str, Any] = {}
        self._queue_many(list(dict.fromkeys(ids)), info)
        return info.get("queued_new", 0)
        n = 0
        for sid in self.db.folder_story_ids(folder_id):
            n += int(self.enqueue(sid))
        return n

    # ------------------------------------------------------------- recovery
    def recover(self) -> Dict[str, int]:
        """Re-queue downloads and resume indexing interrupted by a crash/exit."""
        n_dl = 0
        for state in ("downloading", "queued"):
            for sid in self.db.all_story_ids(state):
                self.db.set_state(sid, "pending")
                n_dl += int(self.enqueue(sid, force=True))
        n_jobs = 0
        for job in self.db.unfinished_jobs():
            if job["state"] == "running" and job["kind"] == "index":
                self.start_index(job["url"], job_id=job["id"])
                n_jobs += 1
            elif job["state"] == "running" and job["kind"] == "group":
                self.start_group(job["url"], job_id=job["id"])
                n_jobs += 1
        return {"downloads": n_dl, "index_jobs": n_jobs}
