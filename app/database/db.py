"""SQLite library database.

One connection per thread (sqlite3 objects are not shared across threads);
WAL journal so the UI can read while workers write.  All multi-row updates go
through ``transaction()``.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterable, List, Optional

log = logging.getLogger(__name__)

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS stories (
    id INTEGER PRIMARY KEY,               -- Fimfiction story id
    title TEXT NOT NULL DEFAULT '',
    author TEXT DEFAULT '',
    author_url TEXT DEFAULT '',
    url TEXT DEFAULT '',
    description TEXT DEFAULT '',
    short_description TEXT DEFAULT '',
    rating TEXT DEFAULT '',               -- Everyone | Teen | Mature
    tags TEXT DEFAULT '[]',               -- JSON list of all tags
    genres TEXT DEFAULT '[]',
    characters TEXT DEFAULT '[]',
    series TEXT DEFAULT '[]',
    warnings TEXT DEFAULT '[]',
    words INTEGER DEFAULT 0,
    chapters INTEGER DEFAULT 0,
    chapter_titles TEXT DEFAULT '[]',
    published TEXT DEFAULT '',
    updated TEXT DEFAULT '',
    status TEXT DEFAULT '',               -- Complete | Incomplete | On Hiatus | Cancelled
    likes INTEGER DEFAULT 0,
    dislikes INTEGER DEFAULT 0,
    views INTEGER DEFAULT 0,
    cover_url TEXT DEFAULT '',
    cover_path TEXT DEFAULT '',           -- relative to stories dir
    local_dir TEXT DEFAULT '',            -- relative to stories dir
    html_path TEXT DEFAULT '',            -- relative to stories dir
    file_size INTEGER DEFAULT 0,
    origin_folder TEXT DEFAULT '',
    origin_folder_url TEXT DEFAULT '',
    date_added TEXT DEFAULT '',
    date_downloaded TEXT DEFAULT '',
    date_checked TEXT DEFAULT '',
    dl_state TEXT DEFAULT 'pending',      -- pending | queued | downloading | done | failed | stopped
    dl_error TEXT DEFAULT '',
    dl_attempts INTEGER DEFAULT 0,
    source TEXT DEFAULT '',               -- fimfiction | fimfetch (where story.html came from)
    search_text TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_stories_state ON stories(dl_state);
CREATE INDEX IF NOT EXISTS ix_stories_title ON stories(title COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS reading (
    story_id INTEGER PRIMARY KEY REFERENCES stories(id) ON DELETE CASCADE,
    status TEXT DEFAULT 'unread',         -- unread | want | reading | finished
    chapter INTEGER DEFAULT 0,
    chapter_title TEXT DEFAULT '',
    chapter_frac REAL DEFAULT 0,
    scroll_y REAL DEFAULT 0,
    percent REAL DEFAULT 0,
    first_opened TEXT DEFAULT '',
    last_opened TEXT DEFAULT '',
    finished_at TEXT DEFAULT '',
    seconds INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    kind TEXT DEFAULT 'user',             -- user | fimfiction
    source_url TEXT DEFAULT '',
    sort_key TEXT DEFAULT '',
    sort_desc INTEGER DEFAULT 0,
    position INTEGER DEFAULT 0,
    created TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS folder_stories (
    folder_id INTEGER REFERENCES folders(id) ON DELETE CASCADE,
    story_id INTEGER REFERENCES stories(id) ON DELETE CASCADE,
    position INTEGER DEFAULT 0,
    added TEXT DEFAULT '',
    PRIMARY KEY (folder_id, story_id)
);
CREATE INDEX IF NOT EXISTS ix_fs_story ON folder_stories(story_id);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,                   -- index
    url TEXT NOT NULL,
    state TEXT DEFAULT 'running',         -- running | done | failed | stopped
    folder_id INTEGER,
    cursor TEXT DEFAULT '{}',             -- JSON: visited pages, pending pages, found ids
    error TEXT DEFAULT '',
    created TEXT DEFAULT '',
    updated TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS stats (key TEXT PRIMARY KEY, value INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY,               -- Fimfiction group id
    name TEXT DEFAULT '', url TEXT DEFAULT '', founder TEXT DEFAULT '', founder_url TEXT DEFAULT '',
    description_html TEXT DEFAULT '', icon_url TEXT DEFAULT '', icon_path TEXT DEFAULT '',
    banner_url TEXT DEFAULT '', banner_path TEXT DEFAULT '', stats TEXT DEFAULT '{}',
    date_indexed TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS authors (
    id INTEGER PRIMARY KEY, name TEXT DEFAULT '', url TEXT DEFAULT '', avatar_url TEXT DEFAULT '',
    avatar_path TEXT DEFAULT '', description_html TEXT DEFAULT '', date_indexed TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS bookmarks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    story_id INTEGER REFERENCES stories(id) ON DELETE CASCADE,
    kind TEXT DEFAULT 'bookmark',         -- bookmark | highlight
    chapter INTEGER DEFAULT 0,
    chapter_frac REAL DEFAULT 0,
    text TEXT DEFAULT '',                 -- highlighted text / context snippet
    note TEXT DEFAULT '',
    color TEXT DEFAULT '',
    created TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_bookmarks_story ON bookmarks(story_id);
CREATE TABLE IF NOT EXISTS reading_log (
    day TEXT, story_id INTEGER, seconds INTEGER DEFAULT 0, PRIMARY KEY (day, story_id)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, story_id INTEGER, kind TEXT, message TEXT
);
"""

LIST_FIELDS = ("tags", "genres", "characters", "series", "warnings", "chapter_titles")
STORY_FIELDS = (
    "title", "author", "author_url", "url", "description", "short_description", "rating",
    "tags", "genres", "characters", "series", "warnings", "words", "chapters", "chapter_titles",
    "published", "updated", "status", "likes", "dislikes", "views", "cover_url", "cover_path",
    "local_dir", "html_path", "file_size", "origin_folder", "origin_folder_url", "date_added",
    "date_downloaded", "date_checked", "dl_state", "dl_error", "dl_attempts", "source",
    "favourite", "update_available", "remote_chapters", "remote_words", "remote_updated",
)

SMART = {
    "favourites": ("Favourites", "s.favourite=1"),
    "unread": ("Unread", "COALESCE(r.status,'unread')='unread'"),
    "reading": ("Currently reading", "r.status='reading'"),
    "completed": ("Completed stories", "s.status='Complete'"),
    "recent": ("Recently downloaded", "s.date_downloaded >= strftime('%Y-%m-%dT%H:%M:%S','now','localtime','-30 days')"),
    "long": ("Long stories (100k+)", "s.words >= 100000"),
    "updates": ("Updates available", "s.update_available=1"),
}

RATING_ORDER = {"Everyone": 0, "Teen": 1, "Mature": 2}

SORTS = {
    "title": "s.title COLLATE NOCASE",
    "author": "s.author COLLATE NOCASE",
    "words": "s.words",
    "rating": "CASE s.rating WHEN 'Everyone' THEN 0 WHEN 'Teen' THEN 1 WHEN 'Mature' THEN 2 ELSE 3 END",
    "downloaded": "s.date_downloaded",
    "published": "s.published",
    "updated": "s.updated",
    "chapters": "s.chapters",
    "progress": "COALESCE(r.percent, 0)",
    "status": "s.status",
    "added": "s.date_added",
    "last_opened": "COALESCE(r.last_opened, '')",
    "position": "fs.position",
    "likes": "s.likes",
    "random": "RANDOM()",
}
SORT_LABELS = [
    ("title", "Name"), ("author", "Author"), ("words", "Word count"), ("rating", "Rating"),
    ("downloaded", "Download date"), ("published", "Publication date"), ("updated", "Last update"),
    ("chapters", "Chapter count"), ("progress", "Reading progress"), ("status", "Completion status"),
    ("likes", "Likes"), ("last_opened", "Last opened"),
]


def _json_has(raw, value) -> int:
    if not raw or raw == "[]" or value not in raw:      # cheap substring pre-check before decoding
        return 0
    try:
        return 1 if value in json.loads(raw) else 0
    except (ValueError, TypeError):
        return 0


def _loads_list(v):
    if v is None or v == "" or v == "[]":
        return []
    if not isinstance(v, str):
        return v
    try:
        return json.loads(v)
    except ValueError:
        return []


class StoryRow(dict):
    """A story dict whose JSON list fields are decoded on first access.

    Listing 50,000 stories used to decode ~300,000 JSON strings up front; most are never looked at."""
    __slots__ = ("_raw",)

    def __init__(self, row=()):
        dict.__init__(self, row)
        self._raw = {k for k in LIST_FIELDS if k in self}

    def _dec(self, k):
        self._raw.discard(k)
        dict.__setitem__(self, k, _loads_list(dict.__getitem__(self, k)))

    def _all(self):
        for k in list(self._raw):
            self._dec(k)

    def __getitem__(self, k):
        if k in self._raw:
            self._dec(k)
        return dict.__getitem__(self, k)

    def get(self, k, default=None):
        if k in self._raw:
            self._dec(k)
        return dict.get(self, k, default)

    def __setitem__(self, k, v):
        self._raw.discard(k)
        dict.__setitem__(self, k, v)

    def __iter__(self):            # forces dict(row) / {**row} through __getitem__
        return iter(dict.keys(self))

    def items(self):
        self._all()
        return dict.items(self)

    def values(self):
        self._all()
        return dict.values(self)

    def pop(self, k, *default):
        if k in self._raw:
            self._dec(k)
        return dict.pop(self, k, *default)

    def copy(self):
        self._all()
        return StoryRow(dict.items(self))

    def __reduce__(self):
        self._all()
        return (StoryRow, (dict(dict.items(self)),))


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _search_text(d: Dict[str, Any]) -> str:
    parts = [d.get("title", ""), d.get("author", ""), d.get("description", ""), d.get("short_description", "")]
    for k in ("tags", "genres", "characters", "series"):
        v = d.get(k) or []
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except ValueError:
                v = [v]
        parts.extend(v)
    return "\n".join(str(p) for p in parts if p).lower()


class LazyStoryList:
    """Sequence of story dicts backed by an ordered id list; rows are fetched 400 at a time when first touched.

    Lets the library show 50,000 stories while only reading the rows that are actually on screen."""
    CHUNK = 400

    def __init__(self, db, ids: List[int]):
        self.db = db
        self.ids = ids
        self._chunks: Dict[int, List[Any]] = {}

    def __len__(self):
        return len(self.ids)

    def __bool__(self):
        return bool(self.ids)

    def _chunk(self, n):
        ch = self._chunks.get(n)
        if ch is None:
            ids = self.ids[n * self.CHUNK:(n + 1) * self.CHUNK]
            rows = {r["id"]: r for r in self.db.stories_by_ids(ids)}
            ch = [rows.get(i) or StoryRow({"id": i, "title": "", "dl_state": "missing"}) for i in ids]
            if len(self._chunks) > 60:          # bounded: about 24,000 rows kept at most
                self._chunks.pop(next(iter(self._chunks)))
            self._chunks[n] = ch
        return ch

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[k] for k in range(*i.indices(len(self.ids)))]
        if i < 0:
            i += len(self.ids)
        if not 0 <= i < len(self.ids):
            raise IndexError(i)
        return self._chunk(i // self.CHUNK)[i % self.CHUNK]

    def __iter__(self):
        for n in range((len(self.ids) + self.CHUNK - 1) // self.CHUNK):
            yield from self._chunk(n)

    def index_of(self, sid: int) -> int:
        try:
            return self.ids.index(sid)
        except ValueError:
            return -1


class Database:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._local = threading.local()
        self._write_lock = threading.RLock()
        self._gen = 0
        self._cache: Dict[Any, Any] = {}
        self._cols: Optional[str] = None
        self._init_schema()

    # ------------------------------------------------------------------ infra
    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
            c.row_factory = sqlite3.Row
            # portable list membership test (SQLite builds without JSON1, e.g. Python 3.8 on Windows)
            c.create_function("ffa_has", 2, _json_has, deterministic=True) if sys.version_info >= (3, 8) \
                else c.create_function("ffa_has", 2, _json_has)
            c.execute("PRAGMA foreign_keys=ON")
            try:
                c.execute("PRAGMA journal_mode=WAL")
            except sqlite3.DatabaseError:
                pass
            c.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = c
        return c

    def close(self) -> None:
        c = getattr(self._local, "conn", None)
        if c is not None:
            c.close()
            self._local.conn = None

    @contextmanager
    def transaction(self):
        with self._write_lock:
            c = self.conn
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                c.execute("ROLLBACK")
                raise
            else:
                c.execute("COMMIT")
                self._gen += 1

    def _init_schema(self) -> None:
        c = self.conn
        c.executescript(SCHEMA)
        self._cols = None
        cols = {r[1] for r in c.execute("PRAGMA table_info(stories)")}
        for col, ddl in (("source", "TEXT DEFAULT ''"), ("favourite", "INTEGER DEFAULT 0"),
                         ("update_available", "INTEGER DEFAULT 0"), ("remote_chapters", "INTEGER DEFAULT 0"),
                         ("remote_words", "INTEGER DEFAULT 0"), ("remote_updated", "TEXT DEFAULT ''"),
                         ("cover_checked", "TEXT DEFAULT ''")):
            if col not in cols:
                c.execute("ALTER TABLE stories ADD COLUMN %s %s" % (col, ddl))
        fcols = {r[1] for r in c.execute("PRAGMA table_info(folders)")}
        if "parent_id" not in fcols:
            c.execute("ALTER TABLE folders ADD COLUMN parent_id INTEGER DEFAULT NULL")
        for col, ddl in (("group_id", "INTEGER DEFAULT NULL"), ("ff_folder_id", "INTEGER DEFAULT NULL"),
                         ("description_html", "TEXT DEFAULT ''"), ("image_url", "TEXT DEFAULT ''"),
                         ("image_path", "TEXT DEFAULT ''"), ("removed", "INTEGER DEFAULT 0"),
                         ("story_total", "INTEGER DEFAULT 0"), ("author_id", "INTEGER DEFAULT NULL")):
            if col not in fcols:
                c.execute("ALTER TABLE folders ADD COLUMN %s %s" % (col, ddl))
        row = c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row is None:
            c.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        c.commit()
        self._gen += 1

    def integrity_check(self) -> str:
        return self.conn.execute("PRAGMA integrity_check").fetchone()[0]

    def backup_to(self, dest: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        tmp = dest + ".part"
        dst = sqlite3.connect(tmp)
        try:
            with self._write_lock:
                self.conn.backup(dst)
        finally:
            dst.close()
        os.replace(tmp, dest)

    def restore_from(self, src: str) -> None:
        """Replace the live database with a backup (validated first)."""
        test = sqlite3.connect(src)
        try:
            ok = test.execute("PRAGMA integrity_check").fetchone()[0]
            test.execute("SELECT count(*) FROM stories").fetchone()
        finally:
            test.close()
        if ok != "ok":
            raise ValueError("Backup failed integrity check: %s" % ok)
        with self._write_lock:
            s = sqlite3.connect(src)
            try:
                s.backup(self.conn)
            finally:
                s.close()
        self._init_schema()

    # ---------------------------------------------------------------- stories
    @staticmethod
    def row_to_story(row) -> Dict[str, Any]:
        return StoryRow(zip(row.keys(), row)) if isinstance(row, sqlite3.Row) else StoryRow(row)

    def get_story(self, sid: int) -> Optional[Dict[str, Any]]:
        row = self.conn.execute(
            "SELECT s.*, r.status AS read_status, r.percent, r.chapter AS read_chapter, r.chapter_title AS read_chapter_title,"
            " r.chapter_frac, r.last_opened, r.seconds FROM stories s LEFT JOIN reading r ON r.story_id=s.id WHERE s.id=?",
            (sid,)).fetchone()
        return self.row_to_story(row) if row else None

    def story_exists(self, sid: int) -> bool:
        return self.conn.execute("SELECT 1 FROM stories WHERE id=?", (sid,)).fetchone() is not None

    def upsert_story(self, sid: int, data: Dict[str, Any], overwrite_empty: bool = False) -> None:
        """Insert or merge metadata.  Empty values never overwrite existing ones
        unless overwrite_empty is set."""
        with self.transaction() as c:
            self._upsert(c, sid, data, overwrite_empty)

    def _upsert(self, c, sid: int, data: Dict[str, Any], overwrite_empty: bool = False) -> None:
        row = c.execute("SELECT * FROM stories WHERE id=?", (sid,)).fetchone()
        clean: Dict[str, Any] = {}
        for k in STORY_FIELDS:
            if k not in data:
                continue
            v = data[k]
            if k in LIST_FIELDS:
                v = json.dumps(list(v or []), ensure_ascii=False)
                empty = v == "[]"
            else:
                empty = v in (None, "", 0)
            if empty and not overwrite_empty and row is not None:
                continue
            clean[k] = "" if v is None else v
        if row is None:
            clean.setdefault("date_added", now_iso())
            clean.setdefault("title", "Story %d" % sid)
            cols = ["id"] + list(clean)
            c.execute("INSERT INTO stories (%s) VALUES (%s)" % (",".join(cols), ",".join("?" * len(cols))),
                      [sid] + list(clean.values()))
        elif clean:
            c.execute("UPDATE stories SET %s WHERE id=?" % ",".join("%s=?" % k for k in clean),
                      list(clean.values()) + [sid])
        merged = dict(row) if row is not None else {}
        merged.update(clean)
        c.execute("UPDATE stories SET search_text=? WHERE id=?", (_search_text(merged), sid))

    def set_state(self, sid: int, state: str, error: str = "", bump_attempt: bool = False) -> None:
        with self.transaction() as c:
            c.execute("UPDATE stories SET dl_state=?, dl_error=?, dl_attempts=dl_attempts+? WHERE id=?",
                      (state, error, 1 if bump_attempt else 0, sid))

    def delete_story(self, sid: int) -> None:
        with self.transaction() as c:
            c.execute("DELETE FROM folder_stories WHERE story_id=?", (sid,))
            c.execute("DELETE FROM reading WHERE story_id=?", (sid,))
            c.execute("DELETE FROM stories WHERE id=?", (sid,))

    def all_story_ids(self, state: Optional[str] = None) -> List[int]:
        if state:
            rows = self.conn.execute("SELECT id FROM stories WHERE dl_state=?", (state,))
        else:
            rows = self.conn.execute("SELECT id FROM stories")
        return [r[0] for r in rows]

    def query_stories(self, search: str = "", folder_id: Optional[int] = None, sort: str = "title",
                      desc: bool = False, filters: Optional[Dict[str, Any]] = None,
                      only_downloaded: bool = False, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        sql, args = self._story_query(None, search, folder_id, sort, desc, filters, only_downloaded, limit)
        return [self.row_to_story(r) for r in self.conn.execute(sql, args)]

    def query_story_list(self, search: str = "", folder_id: Optional[int] = None, sort: str = "title",
                         desc: bool = False, filters: Optional[Dict[str, Any]] = None,
                         only_downloaded: bool = False, limit: Optional[int] = None) -> "LazyStoryList":
        """Same result as query_stories(), but only the ordered ids are read now; rows load in chunks on access."""
        sql, args = self._story_query("s.id", search, folder_id, sort, desc, filters, only_downloaded, limit)
        return LazyStoryList(self, [r[0] for r in self.conn.execute(sql, args)])

    def stories_by_ids(self, ids: List[int]) -> List[Dict[str, Any]]:
        out: Dict[int, Any] = {}
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            sql = ("SELECT %s, COALESCE(r.status,'unread') AS read_status, COALESCE(r.percent,0) AS percent,"
                   " r.chapter AS read_chapter, r.chapter_title AS read_chapter_title, r.last_opened, r.seconds"
                   " FROM stories s LEFT JOIN reading r ON r.story_id=s.id WHERE s.id IN (%s)"
                   % (self._story_cols(), ",".join("?" * len(chunk))))
            for r in self.conn.execute(sql, chunk):
                out[r["id"]] = self.row_to_story(r)
        return [out[i] for i in ids if i in out]

    def _story_query(self, select, search, folder_id, sort, desc, filters, only_downloaded, limit):
        filters = filters or {}
        where, args = [], []
        join = ""
        if folder_id is not None:
            join = "JOIN folder_stories fs ON fs.story_id=s.id AND fs.folder_id=?"
            args.append(folder_id)
        elif sort == "position":
            sort = "title"
        if only_downloaded:
            where.append("s.dl_state='done'")
        for term in (search or "").lower().split():
            where.append("s.search_text LIKE ? ESCAPE '\\'")
            args.append("%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        if filters.get("ratings"):
            where.append("s.rating IN (%s)" % ",".join("?" * len(filters["ratings"])))
            args.extend(filters["ratings"])
        for key, col in (("tags", "tags"), ("genres", "genres"), ("characters", "characters")):
            for t in filters.get(key) or []:
                where.append("ffa_has(s.%s, ?)" % col)
                args.append(t)
        if filters.get("min_words"):
            where.append("s.words >= ?")
            args.append(int(filters["min_words"]))
        if filters.get("max_words"):
            where.append("s.words <= ?")
            args.append(int(filters["max_words"]))
        if filters.get("completion"):
            vals = filters["completion"]
            where.append("s.status IN (%s)" % ",".join("?" * len(vals)))
            args.extend(vals)
        if filters.get("read_status"):
            vals = filters["read_status"]
            where.append("COALESCE(r.status,'unread') IN (%s)" % ",".join("?" * len(vals)))
            args.extend(vals)
        if filters.get("author"):
            where.append("s.author LIKE ?")
            args.append("%" + filters["author"] + "%")
        if filters.get("downloaded_after"):
            where.append("s.date_downloaded >= ?")
            args.append(filters["downloaded_after"])
        if filters.get("downloaded_before"):
            where.append("s.date_downloaded != '' AND s.date_downloaded <= ?")
            args.append(filters["downloaded_before"] + "T23:59:59")
        if filters.get("min_chapters"):
            where.append("s.chapters >= ?")
            args.append(int(filters["min_chapters"]))
        if filters.get("max_chapters"):
            where.append("s.chapters <= ?")
            args.append(int(filters["max_chapters"]))
        if filters.get("favourite"):
            where.append("s.favourite=1")
        if filters.get("update_available"):
            where.append("s.update_available=1")
        smart = filters.get("smart")
        if smart:
            where.append(SMART[smart][1])
        if filters.get("dl_state"):
            where.append("s.dl_state=?")
            args.append(filters["dl_state"])
        order = SORTS.get(sort, SORTS["title"])
        cols = select or ("%s, COALESCE(r.status,'unread') AS read_status, COALESCE(r.percent,0) AS percent,"
                          " r.chapter AS read_chapter, r.chapter_title AS read_chapter_title, r.last_opened, r.seconds"
                          % self._story_cols())
        sql = ("SELECT %s FROM stories s LEFT JOIN reading r ON r.story_id=s.id %s %s ORDER BY %s %s, s.title COLLATE NOCASE"
               % (cols, join, ("WHERE " + " AND ".join(where)) if where else "", order, "DESC" if desc else "ASC"))
        if limit:
            sql += " LIMIT %d" % int(limit)
        return sql, args

    def _story_cols(self) -> str:
        """Every story column except the bulky, derived search_text."""
        if self._cols is None:
            self._cols = ",".join("s." + r[1] for r in self.conn.execute("PRAGMA table_info(stories)") if r[1] != "search_text")
        return self._cols

    @property
    def generation(self) -> int:
        """Bumped by every committed write; lets callers cache derived data."""
        return self._gen

    def distinct_values(self, field: str) -> List[str]:
        key = ("distinct", field)
        hit = self._cache.get(key)
        if hit and hit[0] == self._gen:
            return list(hit[1])
        vals = self._distinct_values(field)
        self._cache[key] = (self._gen, vals)
        return list(vals)

    def _distinct_values(self, field: str) -> List[str]:
        if field in LIST_FIELDS:
            vals = set()
            for (raw,) in self.conn.execute("SELECT DISTINCT %s FROM stories" % field):
                vals.update(v for v in _loads_list(raw) if isinstance(v, str) and v)
            return sorted(vals, key=str.lower)
        elif field in ("author", "rating", "status"):
            rows = self.conn.execute("SELECT DISTINCT %s FROM stories WHERE %s != '' ORDER BY %s COLLATE NOCASE" % (field, field, field))
        else:
            raise ValueError(field)
        return [r[0] for r in rows if r[0]]

    def count_stories(self, only_downloaded: bool = True) -> int:
        q = "SELECT count(*) FROM stories" + (" WHERE dl_state='done'" if only_downloaded else "")
        return self.conn.execute(q).fetchone()[0]

    # ---------------------------------------------------------------- folders
    def create_folder(self, name: str, kind: str = "user", source_url: str = "", parent_id: Optional[int] = None) -> int:
        with self.transaction() as c:
            pos = c.execute("SELECT COALESCE(MAX(position),0)+1 FROM folders").fetchone()[0]
            cur = c.execute("INSERT INTO folders (name, kind, source_url, position, created, parent_id) VALUES (?,?,?,?,?,?)",
                            (name, kind, source_url, pos, now_iso(), parent_id))
            return cur.lastrowid

    # ----------------------------------------------------------------- groups
    def upsert_group(self, gid: int, data: Dict[str, Any]) -> None:
        cols = ("name", "url", "founder", "founder_url", "description_html", "icon_url", "icon_path",
                "banner_url", "banner_path", "stats", "date_indexed")
        clean = {k: (json.dumps(v) if k == "stats" else v) for k, v in data.items() if k in cols and v not in (None, "", {})}
        with self.transaction() as c:
            c.execute("INSERT OR IGNORE INTO groups (id) VALUES (?)", (gid,))
            if clean:
                c.execute("UPDATE groups SET %s WHERE id=?" % ",".join("%s=?" % k for k in clean), list(clean.values()) + [gid])

    def upsert_author(self, uid: int, data: Dict[str, Any]) -> None:
        cols = ("name", "url", "avatar_url", "avatar_path", "description_html", "date_indexed")
        clean = {k: v for k, v in data.items() if k in cols and v not in (None, "")}
        with self.transaction() as c:
            c.execute("INSERT OR IGNORE INTO authors (id) VALUES (?)", (uid,))
            if clean:
                c.execute("UPDATE authors SET %s WHERE id=?" % ",".join("%s=?" % k for k in clean), list(clean.values()) + [uid])

    def get_author(self, uid: int) -> Optional[Dict[str, Any]]:
        r = self.conn.execute("SELECT * FROM authors WHERE id=?", (uid,)).fetchone()
        return dict(r) if r else None

    def list_authors(self) -> List[Dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM authors ORDER BY name COLLATE NOCASE")]

    def get_group(self, gid: int) -> Optional[Dict[str, Any]]:
        r = self.conn.execute("SELECT * FROM groups WHERE id=?", (gid,)).fetchone()
        if not r:
            return None
        d = dict(r)
        try:
            d["stats"] = json.loads(d.get("stats") or "{}")
        except ValueError:
            d["stats"] = {}
        return d

    def list_groups(self) -> List[Dict[str, Any]]:
        return [self.get_group(r[0]) for r in self.conn.execute("SELECT id FROM groups ORDER BY name COLLATE NOCASE")]

    def group_folders(self, gid: int) -> List[Dict[str, Any]]:
        return [f for f in self.list_folders() if f.get("group_id") == gid]

    def update_folder(self, fid: int, data: Dict[str, Any]) -> None:
        cols = ("name", "group_id", "ff_folder_id", "description_html", "image_url", "image_path", "removed",
                "story_total", "source_url")
        clean = {k: v for k, v in data.items() if k in cols and v is not None}
        if clean:
            with self.transaction() as c:
                c.execute("UPDATE folders SET %s WHERE id=?" % ",".join("%s=?" % k for k in clean), list(clean.values()) + [fid])

    def folder_story_ids(self, fid: int) -> List[int]:
        return [r[0] for r in self.conn.execute("SELECT story_id FROM folder_stories WHERE folder_id=? ORDER BY position", (fid,))]

    def set_folder_parent(self, fid: int, parent_id: Optional[int]) -> None:
        # refuse cycles
        p = parent_id
        while p is not None:
            if p == fid:
                raise ValueError("A folder cannot be moved inside itself")
            r = self.conn.execute("SELECT parent_id FROM folders WHERE id=?", (p,)).fetchone()
            p = r[0] if r else None
        with self.transaction() as c:
            c.execute("UPDATE folders SET parent_id=? WHERE id=?", (parent_id, fid))

    def smart_counts(self) -> Dict[str, int]:
        # cached per database generation; "recent" depends on the clock, so the cache also expires hourly
        hit = self._cache.get("smart")
        hour = int(time.time() // 3600)
        if hit and hit[0] == (self._gen, hour):
            return dict(hit[1])
        out = self._smart_counts()
        self._cache["smart"] = ((self._gen, hour), out)
        return dict(out)

    def _smart_counts(self) -> Dict[str, int]:
        keys = list(SMART)
        sql = ("SELECT " + ",".join("COALESCE(SUM(CASE WHEN %s THEN 1 ELSE 0 END),0)" % SMART[k][1] for k in keys)
               + " FROM stories s LEFT JOIN reading r ON r.story_id=s.id WHERE s.dl_state='done'")
        return dict(zip(keys, self.conn.execute(sql).fetchone()))

    def stories_without_cover(self, recheck_days: Optional[int] = None, limit: Optional[int] = None) -> List[int]:
        """Archived stories with no cover.  With recheck_days, skip ones searched more recently than that."""
        q = "SELECT id FROM stories WHERE dl_state='done' AND COALESCE(cover_path,'')=''"
        args: List[Any] = []
        if recheck_days is not None:
            q += " AND COALESCE(cover_checked,'') < ?"
            args.append(time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - recheck_days * 86400)))
        q += " ORDER BY date_downloaded DESC"
        if limit:
            q += " LIMIT %d" % int(limit)
        return [r[0] for r in self.conn.execute(q, args)]

    def mark_cover_checked(self, sid: int) -> None:
        with self.transaction() as c:
            c.execute("UPDATE stories SET cover_checked=? WHERE id=?", (now_iso(), sid))

    def story_paths(self, ids: Optional[Iterable[int]] = None) -> Dict[int, tuple]:
        """{id: (dl_state, html_path, cover_path, file_size)} in one query (all stories when ids is None)."""
        out: Dict[int, tuple] = {}
        q = "SELECT id, dl_state, html_path, cover_path, file_size FROM stories"
        if ids is None:
            for r in self.conn.execute(q):
                out[r[0]] = tuple(r[1:])
            return out
        ids = list(ids)
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            for r in self.conn.execute(q + " WHERE id IN (%s)" % ",".join("?" * len(chunk)), chunk):
                out[r[0]] = tuple(r[1:])
        return out

    def set_favourite(self, ids: Iterable[int], fav: bool) -> None:
        with self.transaction() as c:
            for sid in ids:
                c.execute("UPDATE stories SET favourite=? WHERE id=?", (1 if fav else 0, sid))

    # -------------------------------------------------------------- bookmarks
    def add_bookmark(self, sid: int, kind: str, chapter: int, frac: float, text: str = "", note: str = "",
                     color: str = "") -> int:
        with self.transaction() as c:
            cur = c.execute("INSERT INTO bookmarks (story_id, kind, chapter, chapter_frac, text, note, color, created)"
                            " VALUES (?,?,?,?,?,?,?,?)", (sid, kind, int(chapter), float(frac), text[:4000], note, color, now_iso()))
            return cur.lastrowid

    def bookmarks(self, sid: int, kind: Optional[str] = None) -> List[Dict[str, Any]]:
        q = "SELECT * FROM bookmarks WHERE story_id=?" + (" AND kind=?" if kind else "") + " ORDER BY chapter, chapter_frac"
        return [dict(r) for r in self.conn.execute(q, (sid, kind) if kind else (sid,))]

    def update_bookmark_note(self, bid: int, note: str) -> None:
        with self.transaction() as c:
            c.execute("UPDATE bookmarks SET note=? WHERE id=?", (note, bid))

    def delete_bookmark(self, bid: int) -> None:
        with self.transaction() as c:
            c.execute("DELETE FROM bookmarks WHERE id=?", (bid,))

    # ------------------------------------------------------------ statistics
    def reading_activity(self, months: int = 12) -> List[tuple]:
        rows = self.conn.execute("SELECT substr(day,1,7) AS m, SUM(seconds) FROM reading_log GROUP BY m ORDER BY m DESC LIMIT ?",
                                 (months,)).fetchall()
        return [(r[0], r[1] or 0) for r in reversed(rows)]

    def reading_history(self, limit: int = 30) -> List[Dict[str, Any]]:
        rows = self.conn.execute("SELECT l.day, l.story_id, l.seconds, s.title, s.author FROM reading_log l"
                                 " JOIN stories s ON s.id=l.story_id ORDER BY l.day DESC, l.seconds DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def words_read(self) -> int:
        r = self.conn.execute("SELECT COALESCE(SUM(CAST(s.words * r.percent / 100.0 AS INTEGER)),0)"
                              " FROM reading r JOIN stories s ON s.id=r.story_id").fetchone()
        return int(r[0] or 0)

    def export_library(self) -> List[Dict[str, Any]]:
        out = []
        for st in self.query_stories(sort="title"):
            st = {k: v for k, v in st.items() if k != "search_text"}
            st["folders"] = [f["name"] for f in self.story_folders(st["id"])]
            st["bookmarks"] = self.bookmarks(st["id"])
            out.append(st)
        return out

    def folder_by_source(self, url: str) -> Optional[int]:
        r = self.conn.execute("SELECT id FROM folders WHERE source_url=?", (url,)).fetchone()
        return r[0] if r else None

    def rename_folder(self, fid: int, name: str) -> None:
        with self.transaction() as c:
            c.execute("UPDATE folders SET name=? WHERE id=?", (name, fid))

    def delete_folder(self, fid: int) -> None:
        """Delete the folder only; stories stay in the library.  Sub-folders move up one level."""
        with self.transaction() as c:
            parent = c.execute("SELECT parent_id FROM folders WHERE id=?", (fid,)).fetchone()
            c.execute("UPDATE folders SET parent_id=? WHERE parent_id=?", (parent[0] if parent else None, fid))
            c.execute("DELETE FROM folder_stories WHERE folder_id=?", (fid,))
            c.execute("DELETE FROM folders WHERE id=?", (fid,))

    def set_folder_sort(self, fid: int, key: str, desc: bool) -> None:
        with self.transaction() as c:
            c.execute("UPDATE folders SET sort_key=?, sort_desc=? WHERE id=?", (key, int(desc), fid))

    def list_folders(self) -> List[Dict[str, Any]]:
        hit = self._cache.get("folders")
        if hit and hit[0] == self._gen:
            return [dict(f) for f in hit[1]]
        rows = self.conn.execute(
            "SELECT f.*, COALESCE(c.done,0) AS count, COALESCE(c.total,0) AS total FROM folders f LEFT JOIN"
            " (SELECT fs.folder_id AS fid, SUM(s.dl_state='done') AS done, count(*) AS total FROM folder_stories fs"
            "  JOIN stories s ON s.id=fs.story_id GROUP BY fs.folder_id) c ON c.fid=f.id"
            " ORDER BY f.kind DESC, f.position, f.name COLLATE NOCASE")
        out = [dict(r) for r in rows]
        self._cache["folders"] = (self._gen, out)
        return [dict(f) for f in out]

    def get_folder(self, fid: int) -> Optional[Dict[str, Any]]:
        r = self.conn.execute("SELECT * FROM folders WHERE id=?", (fid,)).fetchone()
        return dict(r) if r else None

    def add_to_folder(self, fid: int, story_ids: Iterable[int], position: Optional[int] = None) -> None:
        with self.transaction() as c:
            self._add_to_folder(c, fid, story_ids, position)

    def _add_to_folder(self, c, fid: int, story_ids: Iterable[int], position: Optional[int] = None) -> None:
        nxt = c.execute("SELECT COALESCE(MAX(position),0)+1 FROM folder_stories WHERE folder_id=?", (fid,)).fetchone()[0]
        for i, sid in enumerate(story_ids):
            pos = position + i if position is not None else nxt + i
            c.execute("INSERT OR IGNORE INTO folder_stories (folder_id, story_id, position, added) VALUES (?,?,?,?)",
                      (fid, sid, pos, now_iso()))

    def remove_from_folder(self, fid: int, story_ids: Iterable[int]) -> None:
        with self.transaction() as c:
            for sid in story_ids:
                c.execute("DELETE FROM folder_stories WHERE folder_id=? AND story_id=?", (fid, sid))

    def move_to_folder(self, src: Optional[int], dst: int, story_ids: Iterable[int]) -> None:
        ids = list(story_ids)
        with self.transaction() as c:
            self._add_to_folder(c, dst, ids)
            if src is not None and src != dst:
                for sid in ids:
                    c.execute("DELETE FROM folder_stories WHERE folder_id=? AND story_id=?", (src, sid))

    def story_folders(self, sid: int) -> List[Dict[str, Any]]:
        rows = self.conn.execute("SELECT f.* FROM folders f JOIN folder_stories fs ON fs.folder_id=f.id WHERE fs.story_id=?", (sid,))
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- reading
    def get_reading(self, sid: int) -> Dict[str, Any]:
        r = self.conn.execute("SELECT * FROM reading WHERE story_id=?", (sid,)).fetchone()
        return dict(r) if r else {"story_id": sid, "status": "unread", "chapter": 0, "chapter_frac": 0.0,
                                  "percent": 0.0, "scroll_y": 0.0, "seconds": 0, "last_opened": "", "chapter_title": ""}

    def mark_opened(self, sid: int) -> None:
        t = now_iso()
        with self.transaction() as c:
            c.execute("INSERT OR IGNORE INTO reading (story_id, status, first_opened) VALUES (?, 'reading', ?)", (sid, t))
            c.execute("UPDATE reading SET last_opened=?, status=CASE WHEN status IN ('unread','want') THEN 'reading' ELSE status END"
                      " WHERE story_id=?", (t, sid))

    def save_progress(self, sid: int, chapter: int, chapter_title: str, chapter_frac: float, percent: float,
                      scroll_y: float = 0.0, add_seconds: int = 0) -> None:
        percent = max(0.0, min(100.0, float(percent)))
        with self.transaction() as c:
            c.execute("INSERT OR IGNORE INTO reading (story_id, status, first_opened) VALUES (?, 'reading', ?)", (sid, now_iso()))
            c.execute("UPDATE reading SET chapter=?, chapter_title=?, chapter_frac=?, percent=?, scroll_y=?, seconds=seconds+?"
                      " WHERE story_id=?", (int(chapter), chapter_title or "", float(chapter_frac), percent, float(scroll_y),
                                            int(add_seconds), sid))
            if add_seconds:
                day = time.strftime("%Y-%m-%d")
                c.execute("INSERT OR IGNORE INTO reading_log (day, story_id, seconds) VALUES (?,?,0)", (day, sid))
                c.execute("UPDATE reading_log SET seconds=seconds+? WHERE day=? AND story_id=?", (int(add_seconds), day, sid))
            if percent >= 99.5:
                c.execute("UPDATE reading SET status='finished', finished_at=CASE WHEN finished_at='' THEN ? ELSE finished_at END"
                          " WHERE story_id=? AND status!='finished'", (now_iso(), sid))

    def set_read_status(self, sid: int, status: str) -> None:
        with self.transaction() as c:
            c.execute("INSERT OR IGNORE INTO reading (story_id, status) VALUES (?, ?)", (sid, status))
            c.execute("UPDATE reading SET status=? WHERE story_id=?", (status, sid))
            if status == "finished":
                c.execute("UPDATE reading SET percent=100, finished_at=? WHERE story_id=?", (now_iso(), sid))
            elif status == "unread":
                c.execute("UPDATE reading SET percent=0, chapter=0, chapter_frac=0, scroll_y=0 WHERE story_id=?", (sid,))

    def reading_shelf(self, shelf: str, limit: int = 200) -> List[Dict[str, Any]]:
        base = ("SELECT s.*, r.status AS read_status, r.percent, r.chapter AS read_chapter, r.chapter_title AS read_chapter_title,"
                " r.last_opened, r.seconds FROM reading r JOIN stories s ON s.id=r.story_id ")
        q = {
            "current": base + "WHERE r.status='reading' ORDER BY r.last_opened DESC",
            "recent": base + "WHERE r.last_opened != '' ORDER BY r.last_opened DESC",
            "finished": base + "WHERE r.status='finished' ORDER BY r.finished_at DESC, r.last_opened DESC",
            "want": base + "WHERE r.status='want' ORDER BY s.title COLLATE NOCASE",
        }[shelf]
        return [self.row_to_story(r) for r in self.conn.execute(q + " LIMIT %d" % limit)]

    def reading_totals(self) -> Dict[str, int]:
        r = self.conn.execute("SELECT COALESCE(SUM(seconds),0), SUM(status='finished'), SUM(status='reading') FROM reading").fetchone()
        return {"seconds": r[0] or 0, "finished": r[1] or 0, "reading": r[2] or 0}

    # ------------------------------------------------------------------ stats
    def bump_stat(self, key: str, n: int = 1) -> None:
        with self.transaction() as c:
            c.execute("INSERT OR IGNORE INTO stats (key, value) VALUES (?, 0)", (key,))
            c.execute("UPDATE stats SET value=value+? WHERE key=?", (n, key))

    def stat(self, key: str) -> int:
        r = self.conn.execute("SELECT value FROM stats WHERE key=?", (key,)).fetchone()
        return r[0] if r else 0

    def download_stats(self) -> Dict[str, int]:
        c = self.conn
        r = c.execute("SELECT SUM(dl_state='done'), SUM(dl_state='failed'), SUM(dl_state='downloading'),"
                      " SUM(dl_state='queued'), COALESCE(SUM(CASE WHEN dl_state='done' THEN words END),0),"
                      " COALESCE(SUM(CASE WHEN dl_state='done' THEN file_size END),0), count(*) FROM stories").fetchone()
        return {
            "downloaded_all_time": self.stat("downloads_completed"),
            "attempts_all_time": self.stat("downloads_attempted"),
            "failures_all_time": self.stat("downloads_failed"),
            "archived": r[0] or 0, "failed": r[1] or 0, "downloading": r[2] or 0, "queued": r[3] or 0,
            "words": r[4] or 0, "bytes": r[5] or 0, "known": r[6] or 0,
        }

    def log_event(self, sid: Optional[int], kind: str, message: str) -> None:
        with self.transaction() as c:
            c.execute("INSERT INTO events (ts, story_id, kind, message) VALUES (?,?,?,?)", (now_iso(), sid, kind, message[:2000]))

    # ------------------------------------------------------------------- jobs
    def create_job(self, kind: str, url: str, folder_id: Optional[int] = None) -> int:
        with self.transaction() as c:
            cur = c.execute("INSERT INTO jobs (kind, url, folder_id, created, updated) VALUES (?,?,?,?,?)",
                            (kind, url, folder_id, now_iso(), now_iso()))
            return cur.lastrowid

    def update_job(self, jid: int, state: Optional[str] = None, cursor: Optional[dict] = None,
                   error: Optional[str] = None, folder_id: Optional[int] = None) -> None:
        sets, args = ["updated=?"], [now_iso()]
        if state is not None:
            sets.append("state=?"); args.append(state)
        if cursor is not None:
            sets.append("cursor=?"); args.append(json.dumps(cursor))
        if error is not None:
            sets.append("error=?"); args.append(error)
        if folder_id is not None:
            sets.append("folder_id=?"); args.append(folder_id)
        with self.transaction() as c:
            c.execute("UPDATE jobs SET %s WHERE id=?" % ",".join(sets), args + [jid])

    def unfinished_jobs(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM jobs WHERE state IN ('running','stopped') ORDER BY id")
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["cursor"] = json.loads(d["cursor"] or "{}")
            except ValueError:
                d["cursor"] = {}
            out.append(d)
        return out

    def recent_jobs(self, limit: int = 20) -> List[Dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,))]


def copy_file(src: str, dst: str) -> None:
    shutil.copy2(src, dst)
