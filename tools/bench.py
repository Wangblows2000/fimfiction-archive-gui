"""Performance benchmark for FAG.

  python tools/bench.py gen N DIR [--files]   build a synthetic library with N stories in DIR (FFA_HOME layout)
  python tools/bench.py run DIR [steps]       run measurements (db, gui, export) each in a fresh process
Prints JSON. Numbers are wall-clock milliseconds on the machine running it; peak RSS in MB.
"""
from __future__ import annotations

import json
import os
import random
import resource
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

WORDS = ("moon sun harmony library tea pony dragon castle garden storm letter friend crown forest river night "
         "morning train book lantern apple cloud spell song winter summer orchard dream ship market map").split()
GENRES = ["Adventure", "Comedy", "Romance", "Dark", "Sad", "Tragedy", "Drama", "Slice of Life", "Random",
          "Alternate Universe", "Mystery", "Horror", "Sci-Fi", "Thriller"]
CHARS = ["Twilight Sparkle", "Rarity", "Applejack", "Fluttershy", "Pinkie Pie", "Rainbow Dash", "Spike",
         "Princess Celestia", "Princess Luna", "Starlight Glimmer", "Trixie", "Sunset Shimmer", "Discord", "OC"]
STATUS = ["Complete", "Incomplete", "On Hiatus", "Cancelled"]
RATINGS = ["Everyone", "Teen", "Mature"]


def _sentence(r, n=12):
    w = [r.choice(WORDS) for _ in range(n)]
    return " ".join(w).capitalize() + "."


def story_html(r, sid, title, author, chapters):
    parts = ["<!DOCTYPE html><html><head><meta charset='utf-8'><title>%s</title></head><body>" % title,
             "<header><h1><a href='https://www.fimfiction.net/story/%d'>%s</a></h1><h2>by %s</h2></header>" % (sid, title, author)]
    for c in range(chapters):
        parts.append("<article class='chapter'><header><h1>Chapter %d</h1></header>" % (c + 1))
        for _ in range(12):
            parts.append("<p>%s</p>" % " ".join(_sentence(r) for _ in range(5)))
        parts.append("</article>")
    parts.append("</body></html>")
    return "".join(parts).encode()


def gen(n, d, files=False):
    os.makedirs(d, exist_ok=True)
    os.environ["FFA_HOME"] = d
    from app.database.db import Database, _search_text
    from app import paths
    from app.settings import Settings
    r = random.Random(n)
    db = Database(paths.database_path())
    st = Settings()
    sd = st.stories_dir()
    rows = []
    for i in range(1, n + 1):
        sid = 10000 + i
        title = " ".join(r.choice(WORDS).capitalize() for _ in range(r.randint(1, 4)))
        author = "Author %d" % r.randint(1, max(10, n // 20))
        genres = r.sample(GENRES, r.randint(1, 3))
        chars = r.sample(CHARS, r.randint(1, 4))
        tags = genres + chars
        ch = r.randint(1, 30)
        d_ = {"title": title, "author": author, "author_url": "https://www.fimfiction.net/user/%d/x" % r.randint(1, 9999),
              "url": "https://www.fimfiction.net/story/%d" % sid, "description": " ".join(_sentence(r) for _ in range(6)),
              "short_description": _sentence(r), "rating": r.choice(RATINGS), "tags": tags, "genres": genres,
              "characters": chars, "words": r.randint(1000, 400000), "chapters": ch,
              "chapter_titles": ["Chapter %d" % (k + 1) for k in range(ch)],
              "published": "20%02d-%02d-%02dT10:00:00" % (r.randint(11, 25), r.randint(1, 12), r.randint(1, 28)),
              "updated": "2025-%02d-%02dT10:00:00" % (r.randint(1, 12), r.randint(1, 28)), "status": r.choice(STATUS),
              "likes": r.randint(0, 5000), "dl_state": "done", "date_added": "2026-01-01T00:00:00",
              "date_downloaded": "2026-%02d-%02dT00:00:00" % (r.randint(1, 11), r.randint(1, 28)),
              "local_dir": "s%d" % sid, "html_path": "s%d/story.html" % sid, "file_size": 20000}
        rows.append((sid, d_))
        if files:
            os.makedirs(os.path.join(sd, "s%d" % sid), exist_ok=True)
            with open(os.path.join(sd, "s%d" % sid, "story.html"), "wb") as f:
                f.write(story_html(r, sid, title, author, min(ch, 4)))
    with db.transaction() as c:
        for sid, d_ in rows:
            db._upsert(c, sid, d_)
    # groups / folders / nesting
    ids = [sid for sid, _ in rows]
    for g in range(1, 6):
        db.upsert_group(g, {"name": "Group %d" % g, "url": "https://www.fimfiction.net/group/%d/g" % g})
        for k in range(8):
            fid = db.create_folder("Folder %d.%d" % (g, k), kind="group")
            db.update_folder(fid, {"group_id": g, "ff_folder_id": g * 100 + k})
            db.add_to_folder(fid, r.sample(ids, min(len(ids), max(10, n // 20))))
    for k in range(5):
        fid = db.create_folder("My folder %d" % k)
        db.add_to_folder(fid, r.sample(ids, min(len(ids), n // 10 or 1)))
    with db.transaction() as c:   # some reading history
        for sid in r.sample(ids, min(len(ids), n // 10 or 1)):
            c.execute("INSERT OR REPLACE INTO reading (story_id, status, percent, last_opened) VALUES (?,?,?,?)",
                      (sid, r.choice(["reading", "read", "unread"]), r.random() * 100, "2026-11-01T00:00:00"))
    print(json.dumps({"generated": n, "dir": d}))


def _ms(t):
    return round((time.perf_counter() - t) * 1000, 1)


def _rss():
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def step_db(d):
    os.environ["FFA_HOME"] = d
    from app import paths
    from app.database.db import Database
    out = {}
    t = time.perf_counter(); db = Database(paths.database_path()); out["db_open"] = _ms(t)
    t = time.perf_counter(); rows = (db.query_story_list if hasattr(db, "query_story_list") else db.query_stories)(only_downloaded=True); out["library_all"] = _ms(t); out["n"] = len(rows)
    t = time.perf_counter(); db.query_stories(only_downloaded=True); out["library_all_full_rows"] = _ms(t)
    t = time.perf_counter(); db.query_stories(search="moon", only_downloaded=True); out["search_1term"] = _ms(t)
    t = time.perf_counter(); db.query_stories(search="moon dragon tea", only_downloaded=True); out["search_3terms"] = _ms(t)
    t = time.perf_counter(); db.query_stories(filters={"tags": ["Rarity"]}, only_downloaded=True); out["filter_tag"] = _ms(t)
    t = time.perf_counter(); db.query_stories(filters={"ratings": ["Teen"], "min_words": 50000, "genres": ["Comedy"]},
                                              sort="words", desc=True, only_downloaded=True); out["filter_combo"] = _ms(t)
    t = time.perf_counter(); db.smart_counts(); out["smart_counts"] = _ms(t)
    t = time.perf_counter(); fl = db.list_folders(); out["list_folders"] = _ms(t)
    big = max(fl, key=lambda f: f["total"])
    t = time.perf_counter(); db.query_stories(folder_id=big["id"], sort="position", only_downloaded=True); out["folder_open"] = _ms(t)
    t = time.perf_counter()
    for k in ("characters", "genres", "tags"):
        db.distinct_values(k)
    out["filter_choices"] = _ms(t)
    ids = [r["id"] for r in rows[:200]]
    t = time.perf_counter()
    for i in ids:
        db.get_story(i)
    out["get_story_x200"] = _ms(t)
    out["peak_rss_mb"] = _rss()
    return out


def step_gui(d):
    os.environ["FFA_HOME"] = d
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    t0 = time.perf_counter()
    from app.qt import QtWidgets, QtCore, Qt, HAS_WEBENGINE
    if HAS_WEBENGINE:
        QtCore.QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
    app = QtWidgets.QApplication([])
    app.setStyle("Fusion")
    from app.settings import Settings
    from app.database.db import Database
    from app.downloader.http import HttpClient
    from app.downloader.manager import DownloadManager
    from app import paths
    from app.ui import theme
    from app.ui.main_window import AppContext, MainWindow
    out = {"imports": _ms(t0)}
    t = time.perf_counter()
    st = Settings()
    theme.set_mode("light")
    app.setStyleSheet(theme.stylesheet(1.0))
    db = Database(paths.database_path())
    client = HttpClient(st)
    ctx = AppContext(st, db, client, DownloadManager(db, client, st))
    win = MainWindow(ctx)
    win.resize(1400, 900)
    win.show()
    app.processEvents()
    out["window_ready"] = _ms(t)
    out["startup_total"] = _ms(t0)
    lib = win.library
    t = time.perf_counter(); win.go(1); app.processEvents(); win.grab(); out["library_page_show"] = _ms(t)
    t = time.perf_counter(); lib.reload(); app.processEvents(); lib.view.grab(); out["library_reload"] = _ms(t)
    t = time.perf_counter()
    for _ in range(10):
        sb = lib.view.verticalScrollBar(); sb.setValue(sb.value() + lib.view.viewport().height()); app.processEvents(); lib.view.viewport().grab()
    out["scroll_10_pages"] = _ms(t)
    t = time.perf_counter(); lib.set_search("moon"); lib.reload(); app.processEvents(); lib.view.grab(); out["search_ui"] = _ms(t)
    lib.set_search(""); lib.reload()
    fl = db.list_folders()
    big = max(fl, key=lambda f: f["total"])
    t = time.perf_counter(); lib.select_folder(big["id"]); app.processEvents(); lib.view.grab(); out["folder_nav"] = _ms(t)
    t = time.perf_counter(); lib.select_all_stories(); app.processEvents(); out["back_to_all"] = _ms(t)
    t = time.perf_counter(); win.go(2); app.processEvents(); win.grab(); out["reading_dashboard"] = _ms(t)
    sid = db.query_stories(limit=1, only_downloaded=True)[0]["id"]
    if HAS_WEBENGINE and os.path.exists(os.path.join(st.stories_dir(), db.get_story(sid)["html_path"])):
        done = []
        t = time.perf_counter()
        win.open_story(sid)
        view = getattr(win.reader, "view", None)
        if view is not None:
            view.loadFinished.connect(lambda *_: done.append(1))
            end = time.time() + 20
            while not done and time.time() < end:
                app.processEvents(QtCore.QEventLoop.AllEvents, 50)
        out["story_open"] = _ms(t)
    out["peak_rss_mb"] = _rss()
    win.close()
    return out


def step_export(d):
    os.environ["FFA_HOME"] = d
    from app import paths
    from app.database.db import Database
    from app.settings import Settings
    from app.export import archive
    db = Database(paths.database_path())
    st = Settings()
    sel = archive.select(db)
    dest = os.path.join(d, "_bench.fagz")
    t = time.perf_counter()
    archive.write_archive(db, st, sel, dest, as_zip=True, readers=["html", "static"])
    out = {"export_zip_html": _ms(t), "size_mb": round(os.path.getsize(dest) / 1e6, 1)}
    t = time.perf_counter(); v = archive.verify(dest); out["verify"] = _ms(t); out["verify_ok"] = v["ok"]
    os.remove(dest)
    out["peak_rss_mb"] = _rss()
    return out


def make_covers(d, n=400):
    """Give the first n stories (by title) a real-size JPEG cover (1000x1420), like Fimfiction covers."""
    from app.qt import QtGui, QtCore, Qt
    from app import paths
    from app.database.db import Database
    db = Database(paths.database_path())
    ids = [r[0] for r in db.conn.execute("SELECT id FROM stories WHERE dl_state='done' ORDER BY title COLLATE NOCASE "
                                         "LIMIT ?", (n,))]
    r = random.Random(7)
    with db.transaction() as c:
        for sid in ids:
            rel = "covers/c%d.jpg" % sid
            p = os.path.join(d, "stories", rel)
            if not os.path.exists(p):
                os.makedirs(os.path.dirname(p), exist_ok=True)
                img = QtGui.QImage(1000, 1420, QtGui.QImage.Format_RGB32)
                img.fill(QtGui.QColor(r.randrange(256), r.randrange(256), r.randrange(256)))
                pt = QtGui.QPainter(img)
                for _ in range(40):
                    pt.setBrush(QtGui.QColor(r.randrange(256), r.randrange(256), r.randrange(256), 120))
                    pt.setPen(Qt.NoPen)
                    pt.drawEllipse(r.randrange(1000), r.randrange(1420), r.randrange(80, 500), r.randrange(80, 500))
                pt.end()
                img.save(p, "JPEG", 88)
            c.execute("UPDATE stories SET cover_path=? WHERE id=?", (rel, sid))


def step_covers(d):
    """Grid view with real covers: first paint, scrolling 10 screens, and time until every cover is decoded."""
    os.environ["FFA_HOME"] = d
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from app.qt import QtWidgets
    app = QtWidgets.QApplication([])
    app.setStyle("Fusion")
    make_covers(d)
    from app.settings import Settings
    from app.database.db import Database
    from app.downloader.http import HttpClient
    from app.downloader.manager import DownloadManager
    from app import paths
    from app.ui import theme
    from app.ui.main_window import AppContext, MainWindow
    st = Settings()
    st.data["library_view"] = "grid"
    theme.set_mode("light")
    app.setStyleSheet(theme.stylesheet(1.0))
    db = Database(paths.database_path())
    client = HttpClient(st)
    ctx = AppContext(st, db, client, DownloadManager(db, client, st))
    win = MainWindow(ctx)
    win.resize(1400, 900)
    win.show()
    app.processEvents()
    win.go(1)
    lib = win.library
    out = {}
    lib.set_view_mode("detailed", save=False)
    app.processEvents()
    t = time.perf_counter()
    lib.set_view_mode("grid", save=False)
    app.processEvents(); lib.view.viewport().grab(); out["grid_first_paint"] = _ms(t)
    t = time.perf_counter()
    for _ in range(10):
        sb = lib.view.verticalScrollBar(); sb.setValue(sb.value() + lib.view.viewport().height())
        app.processEvents(); lib.view.viewport().grab()
    out["grid_scroll_10_screens"] = _ms(t)
    t = time.perf_counter()
    loader = getattr(theme, "cover_loader", None)
    if loader:
        loader().pool.waitForDone(30000)
    app.processEvents(); lib.view.viewport().grab()
    out["covers_settled_after_scroll"] = _ms(t)
    out["peak_rss_mb"] = _rss()
    win.close()
    return out


def step_import(d):
    """Export the library as a plain .fagz (no readers), then time importing it into an empty library."""
    import shutil
    import tempfile
    os.environ["FFA_HOME"] = d
    from app import paths
    from app.database.db import Database
    from app.settings import Settings
    from app.export import archive
    db = Database(paths.database_path())
    sel = archive.select(db)
    tmp = tempfile.mkdtemp(prefix="fagbench-")
    try:
        src = os.path.join(tmp, "x.fagz")
        t = time.perf_counter()
        archive.write_archive(db, Settings(), sel, src, as_zip=True, readers=[])
        out = {"export_zip_plain": _ms(t), "size_mb": round(os.path.getsize(src) / 1e6, 1)}
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        os.environ["FFA_HOME"] = home
        db2 = Database(os.path.join(home, "library.db"))
        s2 = Settings(os.path.join(home, "settings.json"))
        t = time.perf_counter()
        r = archive.import_archive(db2, s2, src)
        out["import_into_empty"] = _ms(t)
        out["imported"] = r["added"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out["peak_rss_mb"] = _rss()
    return out


def step_reindex(d):
    """Rebuild a library database from the story files on disk (Library & recovery > Rebuild library index)."""
    import shutil
    import tempfile
    os.environ["FFA_HOME"] = d
    from app.database.db import Database
    from app.settings import Settings
    from app import recovery
    tmp = tempfile.mkdtemp(prefix="fagbench-")
    try:
        db2 = Database(os.path.join(tmp, "library.db"))
        t = time.perf_counter()
        n = recovery.rebuild_from_disk(db2, Settings())
        out = {"reindex_from_disk": _ms(t), "stories": n}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out["peak_rss_mb"] = _rss()
    return out

STEPS = {"db": step_db, "gui": step_gui, "export": step_export, "covers": step_covers, "import": step_import,
         "reindex": step_reindex}

if __name__ == "__main__":
    if sys.argv[1] == "gen":
        gen(int(sys.argv[2]), os.path.abspath(sys.argv[3]), "--files" in sys.argv)
    elif sys.argv[1] == "step":
        print("BENCH" + json.dumps(STEPS[sys.argv[2]](sys.argv[3])))
    elif sys.argv[1] == "run":
        d = os.path.abspath(sys.argv[2])
        res = {}
        for s in (sys.argv[3:] or ["db", "gui", "export"]):
            p = subprocess.run([sys.executable, os.path.abspath(__file__), "step", s, d], capture_output=True, text=True)
            line = [l for l in p.stdout.splitlines() if l.startswith("BENCH")]
            res[s] = json.loads(line[-1][5:]) if line else {"error": (p.stderr or p.stdout)[-800:]}
        print(json.dumps(res, indent=1))
