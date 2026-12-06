"""Build the clean demonstration library (used for screenshots and sample exports).

  python tools/demo_library.py OUTDIR [--theme midnight-library]

Starts tools/demo_site.py locally and archives it with FAG's real downloader (groups, nested folders, an
author collection, covers and cached images), then adds some reading progress, favourites and bookmarks.
Everything shown is original demo content; nothing comes from fimfiction.net.
"""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def build(out: str) -> str:
    os.makedirs(out, exist_ok=True)
    os.environ["FFA_HOME"] = out
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtGui
    _app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication(sys.argv[:1])
    from tools import demo_site
    from app import paths, themes
    from app.settings import Settings
    from app.database.db import Database
    from app.downloader.http import HttpClient
    from app.downloader.manager import DownloadManager
    srv, base = demo_site.serve()
    s = Settings()
    s.data.update(base_url=base, request_delay=0.0, fallback_fimfetch=False, fimfetch_url=base, concurrency=3)
    s.save()
    db = Database(paths.database_path())
    client = HttpClient(s)
    mgr = DownloadManager(db, client, s)
    mgr.start()
    try:
        mgr.start_group(base + "/group/9001/the-reading-lantern-society", download=True).join(120)
        mgr.start_group(base + "/group/9002/harmony-archive", download=True).join(120)
        mgr.start_author(base + "/user/501/Quill-Ink", download=True).join(120)
        mgr.submit_text(base + "/story/216/embers-in-the-snow")
        end = time.time() + 180
        while time.time() < end:
            snap = mgr.queue_snapshot()
            if snap["queued"] == 0 and snap["active"] == 0:
                break
            time.sleep(0.3)
    finally:
        mgr.shutdown(5)
        srv.shutdown()
    # reading life
    now = time.time()
    prog = {201: (2, 0.4, 61.0, "reading"), 207: (4, 0.2, 58.0, "reading"), 204: (1, 0.7, 31.0, "reading"),
            202: (6, 1.0, 100.0, "finished"), 205: (1, 1.0, 100.0, "finished"), 211: (3, 1.0, 100.0, "finished"),
            213: (0, 0.0, 0.0, "want"), 209: (0, 0.0, 0.0, "want")}
    with db.transaction() as c:
        for k, (sid, (ch, frac, pct, status)) in enumerate(prog.items()):
            opened = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now - k * 86400 * 2))
            c.execute("INSERT OR REPLACE INTO reading (story_id, status, chapter, chapter_frac, percent, last_opened, seconds)"
                      " VALUES (?,?,?,?,?,?,?)", (sid, status, ch, frac, pct, opened if status != "want" else "", 2400 + k * 900))
            if status == "finished":
                c.execute("UPDATE reading SET finished_at=? WHERE story_id=?", (opened, sid))
        for m in range(8):
            day = time.strftime("%Y-%m-%d", time.localtime(now - m * 86400 * 30))
            c.execute("INSERT OR REPLACE INTO reading_log (day, story_id, seconds) VALUES (?,?,?)",
                      (day, 201 + m, 1800 + (m * 1300) % 5000))
    db.set_favourite([201, 207, 211, 218], True)
    db.add_bookmark(201, "bookmark", 1, 0.3, "The clock in the hall struck eleven", "Re-read this bit")
    db.add_bookmark(207, "highlight", 2, 0.5, "The map was wrong in exactly one place", "", "#f1d488")
    fid = db.create_folder("Weekend reading")
    db.add_to_folder(fid, [203, 205, 208, 214])
    themes.install_examples(s)
    s.data.update(base_url="https://www.fimfiction.net", fimfetch_url="https://fimfetch.net", request_delay=1.0)
    s.save()
    print("demo library:", out, db.count_stories(True), "stories")
    return out


if __name__ == "__main__":
    build(os.path.abspath(sys.argv[1]))
