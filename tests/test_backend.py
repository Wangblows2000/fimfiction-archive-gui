"""Backend tests against the local mock server (no network needed)."""
from __future__ import annotations

import glob
import hashlib
import json
import os
import threading
import time

import pytest

from tests import mock_server


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FFA_HOME", str(tmp_path))
    srv, base = mock_server.serve()
    mock_server.State.flaky_hits.clear()
    mock_server.State.requests.clear()
    from app.settings import Settings
    from app.database.db import Database
    from app.downloader.http import HttpClient
    from app.downloader.manager import DownloadManager
    s = Settings(str(tmp_path / "settings.json"))
    s.data.update(base_url=base, request_delay=0.0, retry_count=2, concurrency=3, timeout=10,
                  fallback_fimfetch=False, fimfetch_url=base)
    mock_server.State.fimfetch_hits.clear()
    db = Database(str(tmp_path / "library.db"))
    client = HttpClient(s, cookie_file=str(tmp_path / "cookies.json"))
    mgr = DownloadManager(db, client, s)
    yield {"settings": s, "db": db, "client": client, "mgr": mgr, "base": base, "tmp": tmp_path}
    mgr.shutdown(2)
    srv.shutdown()


def wait_idle(mgr, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        snap = mgr.queue_snapshot()
        busy = any(j["state"] == "indexing" for j in mgr.index_jobs.values())
        if snap["queued"] == 0 and snap["active"] == 0 and not busy:
            time.sleep(0.2)
            snap = mgr.queue_snapshot()
            if snap["queued"] == 0 and snap["active"] == 0:
                return
        time.sleep(0.1)
    raise AssertionError("manager did not become idle: %s" % mgr.queue_snapshot())


def test_classify_urls():
    from app.metadata.parser import classify_url
    assert classify_url("https://www.fimfiction.net/group/198207/folder/80431/one-human-in-equestria") == ("group_folder", 80431)
    assert classify_url("https://www.fimfiction.net/story/12345/some-title") == ("story", 12345)
    assert classify_url("https://www.fimfiction.net/story/download/777/html") == ("story", 777)
    assert classify_url("12345") == ("story", 12345)
    assert classify_url("https://www.fimfiction.net/bookshelf/55/favourites")[0] == "bookshelf"
    assert classify_url("not a url")[0] == "unknown"


def test_index_multi_page_irregular_pagination(env):
    from app.downloader.engine import FolderIndexer
    idx = FolderIndexer(env["db"], env["client"])
    res = idx.index(env["base"] + "/group/1/folder/2/test-folder")
    assert sorted(res.story_ids) == list(range(101, 112))  # 11 stories over 3 pages
    assert 999 not in res.story_ids                         # sidebar link ignored
    assert len(res.pages) == 3                              # ?page=2, rel=next cursor page, no duplicates
    assert not any("order=views" in p for p in res.pages)   # sort links not followed
    s = env["db"].get_story(102)
    assert s["title"] == "Test Story 102" and s["author"] == "Author0"
    assert s["rating"] == "Everyone" and s["words"] == 102234 and s["status"] == "Complete"
    s4 = env["db"].get_story(104)
    assert s4["rating"] == "Mature" and s4["status"] == "On Hiatus" and s4["chapters"] == 1
    assert s["characters"] and set(s["characters"]) <= {"Twilight Sparkle", "Rainbow Dash", "Fluttershy", "Human"}
    assert s["genres"] and s["cover_url"].endswith("/images/story_102.png")
    assert s["short_description"].startswith("Description of story 102")
    folders = env["db"].list_folders()
    assert folders[0]["name"] == "One Human Folder" and folders[0]["total"] == 11
    # re-index is idempotent (no duplicates)
    idx.index(env["base"] + "/group/1/folder/2/test-folder")
    assert env["db"].list_folders()[0]["total"] == 11
    assert len(env["db"].list_folders()) == 1


def test_download_folder_end_to_end(env):
    mgr, db, root = env["mgr"], env["db"], env["settings"].stories_dir()
    mgr.start()
    mgr.submit_text(env["base"] + "/group/1/folder/2/test-folder")
    time.sleep(0.5)
    wait_idle(mgr)
    states = {sid: db.get_story(sid)["dl_state"] for sid in range(101, 112)}
    ok = [101, 102, 103, 104, 107, 110, 111]
    for sid in ok:
        assert states[sid] == "done", (sid, db.get_story(sid)["dl_error"])
        st = db.get_story(sid)
        html = os.path.join(root, st["html_path"])
        assert os.path.isfile(html)
        data = open(html, "rb").read()
        assert data.rstrip().endswith(b"</html>")
        assert st["chapters"] == 1 + sid % 4 and len(st["chapter_titles"]) == st["chapters"]
        assert st["cover_path"] and os.path.isfile(os.path.join(root, st["cover_path"]))
        meta = json.load(open(os.path.join(root, st["local_dir"], "metadata.json"), encoding="utf-8"))
        assert meta["id"] == sid and meta["title"] == st["title"]
        assert st["published"] and st["likes"] == sid * 2
    # truncated transfer detected, never promoted
    assert states[105] == "failed" and "ncomplete" in db.get_story(105)["dl_error"]
    assert states[106] == "failed" and "logged in" in db.get_story(106)["dl_error"]
    assert states[108] == "failed" and "</html>" in db.get_story(108)["dl_error"]
    assert states[109] == "failed" and "not found" in db.get_story(109)["dl_error"].lower()
    for sid in (105, 106, 108, 109):
        st = db.get_story(sid)
        assert not st["html_path"]
    assert not [f for _, _, fs in os.walk(root) for f in fs if f.endswith(".part")]
    assert not glob.glob(os.path.join(root, "**", "story.html"), recursive=True) or \
        len(glob.glob(os.path.join(root, "*", "story.html"))) == len(ok)
    # flaky story needed retries
    assert mock_server.State.flaky_hits[107] == 3
    stats = db.download_stats()
    assert stats["archived"] == len(ok) and stats["failed"] == 4 and stats["downloaded_all_time"] == len(ok)
    assert stats["words"] == sum(db.get_story(s)["words"] for s in ok)


def test_no_duplicate_downloads_and_manual_retry(env):
    mgr, db = env["mgr"], env["db"]
    mgr.start()
    mgr.submit_text(env["base"] + "/story/101/x " + env["base"] + "/story/101/x 101")
    wait_idle(mgr)
    hits = [r for r in mock_server.State.requests if r.startswith("/story/download/101/")]
    assert len(hits) == 1
    assert not mgr.enqueue(101)          # already archived -> skipped
    # manual retry of a failed story
    mgr.enqueue(107)
    wait_idle(mgr)
    assert db.get_story(107)["dl_state"] == "done"
    env["settings"].data["retry_count"] = 0
    mock_server.State.flaky_hits.clear()
    db.set_state(107, "failed")
    mgr.retry(107)                       # first hit 500 -> failed (no auto retry)
    wait_idle(mgr)
    assert db.get_story(107)["dl_state"] == "failed"
    mgr.retry(107)
    wait_idle(mgr)
    assert db.get_story(107)["dl_state"] == "failed"
    mgr.retry(107)                       # third hit succeeds
    wait_idle(mgr)
    assert db.get_story(107)["dl_state"] == "done"


def test_stop_and_recover(env):
    mgr, db = env["mgr"], env["db"]
    mock_server.State.delay = 0.4
    try:
        mgr.set_concurrency(1)
        mgr.start()
        for sid in (101, 102, 103, 104):
            mgr.enqueue(sid)
        time.sleep(0.3)
        mgr.stop_all()
        wait_idle(mgr)
        states = [db.get_story(s)["dl_state"] for s in (101, 102, 103, 104)]
        assert "stopped" in states
        root = env["settings"].stories_dir()
        assert not [f for _, _, fs in os.walk(root) for f in fs if f.endswith(".part")]
        # simulate crash: rows left in 'downloading'/'queued'
        db.set_state(103, "downloading")
        db.set_state(104, "queued")
        n = mgr.recover()
        assert n["downloads"] == 2
        wait_idle(mgr)
        assert db.get_story(103)["dl_state"] == "done" and db.get_story(104)["dl_state"] == "done"
        assert mgr.retry_failed() >= 1
        wait_idle(mgr)
        assert all(db.get_story(s)["dl_state"] == "done" for s in (101, 102, 103, 104))
    finally:
        mock_server.State.delay = 0.0


def test_interrupted_index_resumes(env):
    from app.downloader.engine import FolderIndexer
    from app.downloader.http import Cancelled
    db = env["db"]
    idx = FolderIndexer(db, env["client"])
    cancel = threading.Event()
    seen = []

    def on_page(url, n, found):
        seen.append(n)
        if n == 1:
            cancel.set()
    with pytest.raises(Cancelled):
        idx.index(env["base"] + "/group/1/folder/2/test-folder", cancel=cancel, on_page=on_page)
    jobs = db.unfinished_jobs()
    assert len(jobs) == 1 and jobs[0]["cursor"]["visited"] and jobs[0]["cursor"]["pending"]
    db.update_job(jobs[0]["id"], state="running")
    before = len(mock_server.State.requests)
    res = idx.index(jobs[0]["url"], job_id=jobs[0]["id"])
    assert sorted(res.story_ids) == list(range(101, 112))
    page_hits = [r for r in mock_server.State.requests[before:] if r.startswith("/group/")]
    assert len(page_hits) == 2           # page 1 was not fetched again
    assert db.unfinished_jobs() == []


def test_validate_export_rejects_bad_files():
    from app.metadata.parser import validate_export
    good = mock_server.export(mock_server.story(101)).encode()
    assert validate_export(good, len(good), 2)[0]
    assert not validate_export(good[:-200], len(good))[0]
    assert not validate_export(good[:-200])[0]
    assert not validate_export(good, None, 9)[0]
    assert not validate_export(mock_server.LOGIN_PAGE.encode())[0]
    cf = b"<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>cf-chl challenges.cloudflare.com</body></html>"
    ok, reason = validate_export(cf)
    assert not ok and "challenge" in reason
    cut = "<!DOCTYPE html><html><body><p>café</p></body></html>".encode()
    assert not validate_export(cut[:cut.index(b"\xa9")] + b" " * 300)[0]


def test_library_query_search_sort_filter_folders(env):
    from app.downloader.engine import FolderIndexer
    db = env["db"]
    FolderIndexer(db, env["client"]).index(env["base"] + "/group/1/folder/2/test-folder")
    q = db.query_stories
    assert len(q()) == 11
    assert [s["id"] for s in q(search="story 105")] == [105]
    assert len(q(search="author1")) == 3
    assert all("Twilight Sparkle" in s["characters"] for s in q(search="twilight"))
    words = [s["words"] for s in q(sort="words", desc=True)]
    assert words == sorted(words, reverse=True)
    titles = [s["title"].lower() for s in q(sort="title")]
    assert titles == sorted(titles)
    ratings = [s["rating"] for s in q(sort="rating")]
    order = {"Everyone": 0, "Teen": 1, "Mature": 2}
    assert [order[r] for r in ratings] == sorted(order[r] for r in ratings)
    teen = q(filters={"ratings": ["Teen"]})
    assert teen and all(s["rating"] == "Teen" for s in teen)
    comp = q(filters={"completion": ["Complete"], "min_words": 104000})
    assert comp and all(s["status"] == "Complete" and s["words"] >= 104000 for s in comp)
    chars = q(filters={"characters": ["Fluttershy"]})
    assert chars and all("Fluttershy" in s["characters"] for s in chars)
    combo = q(search="human", filters={"ratings": ["Everyone", "Teen"], "max_words": 106000})
    assert all(s["words"] <= 106000 and s["rating"] in ("Everyone", "Teen") for s in combo)
    # folders
    f1 = db.create_folder("Favourites")
    f2 = db.create_folder("To read")
    db.add_to_folder(f1, [101, 102, 103])
    db.add_to_folder(f2, [103])
    assert {s["id"] for s in q(folder_id=f1)} == {101, 102, 103}
    db.move_to_folder(f1, f2, [101])
    assert {s["id"] for s in q(folder_id=f1)} == {102, 103}
    assert {s["id"] for s in q(folder_id=f2)} == {101, 103}
    db.rename_folder(f2, "Later")
    assert db.get_folder(f2)["name"] == "Later"
    db.delete_folder(f1)
    assert db.get_folder(f1) is None and db.get_story(102) is not None
    db.set_folder_sort(f2, "words", True)
    assert db.get_folder(f2)["sort_key"] == "words"


def test_reading_progress_persists(env, tmp_path):
    from app.database.db import Database
    db = env["db"]
    db.upsert_story(5, {"title": "Five"})
    db.mark_opened(5)
    db.save_progress(5, 2, "Chapter 3", 0.25, 61.5, 1234.0, add_seconds=30)
    db.close()
    db2 = Database(db.path)
    r = db2.get_reading(5)
    assert r["chapter"] == 2 and abs(r["chapter_frac"] - 0.25) < 1e-9 and r["percent"] == 61.5 and r["seconds"] == 30
    assert [s["id"] for s in db2.reading_shelf("current")] == [5]
    db2.save_progress(5, 3, "Chapter 4", 1.0, 100.0)
    assert db2.get_reading(5)["status"] == "finished"
    assert [s["id"] for s in db2.reading_shelf("finished")] == [5]
    db2.set_read_status(5, "want")
    assert [s["id"] for s in db2.reading_shelf("want")] == [5]


def test_backup_restore_and_recovery(env):
    from app import recovery
    from app.downloader.engine import FolderIndexer
    db, mgr = env["db"], env["mgr"]
    mgr.start()
    mgr.enqueue(101)
    mgr.enqueue(102)
    wait_idle(mgr)
    root = env["settings"].stories_dir()
    bk = os.path.join(str(env["tmp"]), "b.db")
    db.backup_to(bk)
    db.delete_story(101)
    assert db.get_story(101) is None
    db.restore_from(bk)
    assert db.get_story(101)["dl_state"] == "done"
    # stray .part and missing-file detection
    st = db.get_story(102)
    open(os.path.join(root, st["local_dir"], ".story.html.1.part"), "wb").write(b"partial")
    os.unlink(os.path.join(root, st["html_path"]))
    rep = recovery.run_checks(db, env["settings"])
    assert rep["part_files_removed"] == 1 and 102 in rep["missing_files"]
    assert db.get_story(102)["dl_state"] == "failed"
    # rebuild index from metadata.json files into an empty database
    from app.database.db import Database
    db3 = Database(os.path.join(str(env["tmp"]), "rebuilt.db"))
    n = recovery.rebuild_from_disk(db3, env["settings"])
    assert n == 1 and db3.get_story(101)["dl_state"] == "done"
    assert db3.get_story(101)["chapters"] == 2


def test_fimfetch_fallback(env):
    mgr, db, root = env["mgr"], env["db"], env["settings"].stories_dir()
    env["settings"].data["fallback_fimfetch"] = True
    env["settings"].data["retry_count"] = 1
    mgr.start()
    for sid in (101, 105, 106, 108, 109):
        mgr.enqueue(sid)
    wait_idle(mgr)
    st = {sid: db.get_story(sid) for sid in (101, 105, 106, 108, 109)}
    assert st[101]["dl_state"] == "done" and st[101]["source"] == "fimfiction"
    # truncated (after retries), login-required and deleted stories come from fimfetch
    for sid in (105, 106, 109):
        assert st[sid]["dl_state"] == "done" and st[sid]["source"] == "fimfetch", (sid, st[sid]["dl_error"])
        data = open(os.path.join(root, st[sid]["html_path"]), "rb").read()
        assert data.rstrip().endswith(b"</html>") and st[sid]["chapters"] == 1 + sid % 4
    assert st[109]["title"] == "Test Story 109"        # title recovered from the archive copy
    # missing on both sources: failure message mentions both
    assert st[108]["dl_state"] == "failed" and "fimfetch" in st[108]["dl_error"]
    # transient error: fimfetch only tried on the last attempt (105 hit Fimfiction twice first)
    hits = [r for r in mock_server.State.requests if r.startswith("/story/download/105/")]
    assert len(hits) == 2
    assert 101 not in mock_server.State.fimfetch_hits
    assert not [f for _, _, fs in os.walk(root) for f in fs if f.endswith(".part")]


def test_fimfetch_metadata_fallback(env):
    """When Fimfiction's story page fails, empty fields are filled from fimfetch's story page
    (rating, status, genres, characters, dates, cover); nothing already known is replaced."""
    from app.downloader.engine import StoryDownloader
    from app.metadata import parser
    env["settings"].data["fallback_fimfetch"] = True
    env["settings"].data["fimfetch_url"] = env["base"] + "/ff"
    html = mock_server.fimfetch_page(mock_server.story(109))
    meta = parser.parse_fimfetch_story_page(html, env["base"] + "/ff/story/109")
    assert meta["rating"] == "Teen" and meta["status"] == "Incomplete" and meta["words"] == 109234
    assert meta["cover_url"] == "https://cdn-img.fimfiction.net/story/ab12-1500000000-109-large"
    assert meta["published"] == time.strftime("%Y-%m-%d", time.gmtime(1500000000 + 109 * 86400))
    assert meta["genres"] == ["Drama", "Human", "Comedy"] and meta["tags"] == meta["genres"]
    other = parser.parse_fimfetch_story_page(mock_server.fimfetch_page(mock_server.story(101)), "")
    assert other["characters"] == ["Rainbow Dash"] and other["status"] == "On Hiatus"
    assert parser.parse_fimfetch_story_page(mock_server.fimfetch_page(mock_server.story(102)), "")["status"] == "Complete"
    dl = StoryDownloader(env["db"], env["client"], env["settings"])
    env["db"].upsert_story(109, {"title": "Known title"})
    # 109's Fimfiction story page is a 404, so its metadata comes from fimfetch
    dl._fetch_cover = lambda *a, **k: ""
    dl.download(109)
    st = env["db"].get_story(109)
    assert st["dl_state"] == "done" and st["source"] == "fimfetch"
    assert st["title"] == "Known title"                   # not replaced
    assert st["rating"] == "Teen" and st["status"] == "Incomplete" and st["likes"] == 1109
    assert st["genres"] == ["Drama", "Human", "Comedy"] and st["published"].startswith(meta["published"])
    # the archived file's own cover image wins; fimfetch's CDN cover is used when nothing else is known
    env["db"].upsert_story(110, {"title": "Story 110"})
    got = dl.fimfetch_metadata(110)
    assert got["cover_url"].endswith("-110-large") and got["title"] == "Test Story 110 — Ünïcode"
    assert dl.fimfetch_metadata(110) == {}                # second time: nothing left to fill
    # a readable Fimfiction page means fimfetch's story page is never asked for
    mock_server.State.requests.clear()
    dl.download(101, force=True)
    assert not [r for r in mock_server.State.requests if r.startswith("/ff/story/")]


def test_fimfetch_truncated_copy_rejected(env):
    from app.downloader.engine import StoryDownloader
    from app.downloader.http import FetchError
    env["settings"].data["fallback_fimfetch"] = True
    dl = StoryDownloader(env["db"], env["client"], env["settings"])
    env["db"].upsert_story(104, {"title": "Test Story 104"})
    # force the primary to fail permanently by pointing it at a missing story id path
    env["settings"].data["fetch_story_page"] = False
    orig = dl._fetch_export

    def failing(url, *a, **k):
        if "/story/download/" in url:
            raise FetchError("not_found", "test")
        return orig(url, *a, **k)
    dl._fetch_export = failing
    with pytest.raises(FetchError) as ei:
        dl.download(104)
    assert "fimfetch" in str(ei.value.detail)
    assert env["db"].get_story(104)["dl_state"] != "done"


def test_update_check_and_versioned_redownload(env):
    mgr, db = env["mgr"], env["db"]
    root = env["settings"].stories_dir()
    mgr.start()
    mgr.enqueue(102)
    wait_idle(mgr)
    st = db.get_story(102)
    assert st["chapters"] == 3 and not st["update_available"]
    # live story grows by one chapter
    orig = mock_server.story

    def grown(i):
        s = orig(i)
        if i == 102:
            s["chapters"] = s["chapters"] + ["Chapter 4: New"]
        return s
    mock_server.story = grown
    try:
        mgr.downloader.refresh_metadata(102)
        st = db.get_story(102)
        assert st["update_available"] == 1 and st["remote_chapters"] == 4 and st["chapters"] == 3
        assert [s["id"] for s in db.query_stories(filters={"smart": "updates"})] == [102]
        mgr.retry(102)
        wait_idle(mgr)
        st = db.get_story(102)
        assert st["chapters"] == 4 and st["update_available"] == 0
        vdir = os.path.join(root, st["local_dir"], "versions")
        assert len(os.listdir(vdir)) == 1     # previous archive kept
    finally:
        mock_server.story = orig


def test_cover_from_story_html_and_refind(env):
    from app.metadata.parser import best_cover_url
    assert best_cover_url("https://cdn-img.fimfiction.net/story/2qgw-1432587102-221016-medium") == \
        "https://cdn-img.fimfiction.net/story/2qgw-1432587102-221016-large"
    assert best_cover_url("https://cdn-img.fimfiction.net/story/2qgw-1432587102-221016-large").endswith("-large")
    mgr, db = env["mgr"], env["db"]
    root = env["settings"].stories_dir()
    env["settings"].data["fetch_story_page"] = False
    mgr.start()
    mgr.enqueue(101)
    wait_idle(mgr)
    st = db.get_story(101)
    # cover comes from the image at the top of the archived story
    assert st["cover_path"] and st["cover_url"].endswith("/images/story_101.png")
    # simulate an old archive without a cover: search again finds it from story.html
    os.unlink(os.path.join(root, st["cover_path"]))
    db.upsert_story(101, {"cover_path": "", "cover_url": ""}, overwrite_empty=True)
    assert db.stories_without_cover() == [101]
    rel = mgr.downloader.find_cover(101)
    assert rel and os.path.isfile(os.path.join(root, rel)) and db.stories_without_cover() == []


def test_group_index_and_download(env):
    from app.metadata.parser import classify_url
    assert classify_url("https://www.fimfiction.net/group/824/twilights-library") == ("group", 824)
    assert classify_url("https://www.fimfiction.net/group/824/folder/83778/stories-for-consideration")[0] == "group_folder"
    mgr, db, root = env["mgr"], env["db"], env["settings"].stories_dir()
    mgr.start()
    t = mgr.start_group(env["base"] + "/group/1/test-group", download=True)
    t.join(60)
    wait_idle(mgr)
    g = db.get_group(1)
    assert g["name"] == "Test Group" and g["founder"] == "Boss" and g["stats"].get("members") == 1234
    assert g["icon_path"] and os.path.isfile(os.path.join(root, g["icon_path"]))
    assert g["banner_path"] and os.path.isfile(os.path.join(root, g["banner_path"]))
    assert "<a href" in g["description_html"]
    folders = {f["ff_folder_id"]: f for f in db.group_folders(1)}
    assert set(folders) == {2, 3, 4, 5}                   # page 2 of the folder list + nested sub-folder
    assert 9 not in folders and db.get_group(2) is None   # "Similar groups" box ignored
    assert folders[5]["parent_id"] == folders[3]["id"]    # hierarchy preserved
    assert "Nested picks" in folders[5]["description_html"] and not folders[5]["description_html"].count("Sub Folder")
    assert "ffa-local:" in g["description_html"]          # description image cached locally
    assert g["icon_path"].startswith("_groups/1/img-")
    f3 = folders[3]
    assert "camo" in f3["image_url"] and f3["image_path"] and "Shared picks" in f3["description_html"]
    assert set(db.folder_story_ids(f3["id"])) == {101, 102, 111}
    # shared stories downloaded once, membership kept in both folders
    hits = [r for r in mock_server.State.requests if r.startswith("/story/download/101/")]
    assert len(hits) == 1 and 101 in db.folder_story_ids(folders[2]["id"])
    assert len([d for d in os.listdir(root) if d.startswith("Test Story 101")]) == 1
    # re-index: nothing re-downloaded, folder rows not duplicated
    mgr.start_group(env["base"] + "/group/1/test-group", download=True).join(60)
    wait_idle(mgr)
    assert len([r for r in mock_server.State.requests if r.startswith("/story/download/101/")]) == 1
    assert len(db.group_folders(1)) == 4


def test_group_folder_url_keeps_group_and_blacklist(env):
    mgr, db, s = env["mgr"], env["db"], env["settings"]
    s.data["tag_blacklist_enabled"] = True
    s.data["tag_blacklist"] = ["comedy"]
    mgr.start()
    mgr.submit_text(env["base"] + "/group/1/folder/3/second-folder")
    time.sleep(0.5)
    wait_idle(mgr)
    g = db.get_group(1)
    assert g and g["name"] == "Test Group"
    f = [x for x in db.group_folders(1) if x["ff_folder_id"] == 3][0]
    assert f["name"] == "Second Folder"                      # not a generic name
    assert [x["ff_folder_id"] for x in db.group_folders(1) if x["parent_id"] == f["id"]] == [5]
    excluded = {sid for sid in (101, 102, 111, 103) if "Comedy" in (db.get_story(sid)["tags"] or [])}
    assert excluded
    for sid in excluded:
        assert db.get_story(sid)["dl_state"] == "excluded" and "Comedy" in mgr.excluded[sid]
    for sid in {101, 102, 111, 103} - excluded:
        assert db.get_story(sid)["dl_state"] == "done"
    sid = sorted(excluded)[0]
    mgr.enqueue(sid, force=True, override=True)            # explicit override
    wait_idle(mgr)
    assert db.get_story(sid)["dl_state"] == "done"


def test_wrong_group_rejected(env):
    from app.downloader.engine import GroupIndexer
    from app.downloader.http import FetchError
    gi = GroupIndexer(env["db"], env["client"], env["settings"])
    with pytest.raises(FetchError):
        gi.index(env["base"] + "/group/77/nothing")   # mock serves no such group -> error, nothing stored
    assert env["db"].get_group(77) is None


def test_author_archiving(env):
    from app.metadata.parser import classify_url
    assert classify_url("https://www.fimfiction.net/user/57465/Orthoros") == ("author", 57465)
    mgr, db = env["mgr"], env["db"]
    mgr.start()
    mgr.start_author(env["base"] + "/user/900/Author0", download=True, new_only=True).join(60)
    wait_idle(mgr)
    a = db.get_author(900)
    assert a["name"] == "Author0" and a["avatar_path"]
    f = [x for x in db.list_folders() if x["kind"] == "author"][0]
    ids = set(db.folder_story_ids(f["id"]))
    assert ids == {102, 105, 108, 111}            # both pages, and story 101 by someone else excluded
    assert db.get_story(102)["dl_state"] == "done" and db.get_story(101) is None   # not this author's
    # refresh: no duplicates, nothing re-downloaded
    mgr.start_author(env["base"] + "/user/900", download=True, new_only=True).join(60)
    wait_idle(mgr)
    assert len([x for x in db.list_folders() if x["kind"] == "author"]) == 1
    assert len([r for r in mock_server.State.requests if r.startswith("/story/download/102/")]) == 1


def test_archive_export_verify_import(env, tmp_path):
    import zipfile
    from app.export import archive
    from app.database.db import Database
    mgr, db, s = env["mgr"], env["db"], env["settings"]
    mgr.start()
    mgr.start_group(env["base"] + "/group/1/test-group", download=True).join(60)
    wait_idle(mgr)
    db.save_progress(102, 1, "c2", 0.5, 40.0)
    db.add_bookmark(102, "bookmark", 1, 0.5, "here")
    sel = archive.select(db, "group", [1])
    assert set(sel["story_ids"]) >= {101, 102, 103} and archive.estimate(db, s, sel) > 0
    out_zip = str(tmp_path / "x.fagz")
    man = archive.write_archive(db, s, sel, out_zip, as_zip=True, readers=["html", "static", "dos"])
    v = archive.verify(out_zip)
    assert v["ok"] and v["checked"] == len(man["files"])
    with zipfile.ZipFile(out_zip) as z:
        names = set(z.namelist())
        assert "index.html" in names and "legacy/index.html" in names and "DOS/READ.BAT" in names
        st = db.get_story(101)
        orig = open(os.path.join(s.stories_dir(), st["html_path"]), "rb").read()
        assert z.read("stories/" + st["html_path"]) == orig            # original untouched
        assert any(n.endswith("/read.html") for n in names)
        lib = json.loads(z.read("library.json"))
    f5 = [f for f in lib["folders"] if f["ff_folder_id"] == 5][0]
    f3 = [f for f in lib["folders"] if f["ff_folder_id"] == 3][0]
    assert f5["parent_id"] == f3["id"] and lib["groups"][0]["name"] == "Test Group"
    # directory export + tamper detection
    d = str(tmp_path / "dir")
    archive.write_archive(db, s, sel, d)
    assert archive.verify(d)["ok"]
    with open(os.path.join(d, "stories", st["html_path"]), "ab") as f:
        f.write(b"x")
    assert not archive.verify(d)["ok"]
    # import into an empty library
    os.environ["FFA_HOME"] = str(tmp_path / "home2")
    from app.settings import Settings
    s2 = Settings(str(tmp_path / "s2.json"))
    db2 = Database(str(tmp_path / "db2.db"))
    r = archive.import_archive(db2, s2, out_zip)
    assert r["added"] == len(sel["story_ids"])
    st2 = db2.get_story(101)
    assert open(os.path.join(s2.stories_dir(), st2["html_path"]), "rb").read() == orig
    g2 = [f for f in db2.list_folders() if f.get("ff_folder_id") == 5][0]
    assert db2.get_folder(g2["parent_id"])["ff_folder_id"] == 3 and db2.get_reading(102)["percent"] == 40.0
    assert archive.import_archive(db2, s2, out_zip)["skipped_existing"] == r["added"]   # no duplicates
    # refused as a whole: tampered directory archive (from above), missing manifest, traversal paths
    db3 = Database(str(tmp_path / "db3.db"))
    s3 = Settings(str(tmp_path / "s3.json"))
    with pytest.raises(ValueError, match="checksum"):
        archive.import_archive(db3, s3, d)
    assert db3.get_story(101) is None
    os.remove(os.path.join(d, "fag-archive.json"))
    with pytest.raises(ValueError, match="fag-archive.json"):
        archive.import_archive(db3, s3, d)
    escape = tmp_path / "escaped.html"
    for bad_path in ("../../escaped.html", "/tmp/escaped.html", "a\\..\\..\\escaped.html", "C:/escaped.html"):
        evil = str(tmp_path / "evil.zip")
        with zipfile.ZipFile(out_zip) as zin, zipfile.ZipFile(evil, "w") as zout:
            lib = json.loads(zin.read("library.json"))
            lib["stories"][0]["html_path"] = bad_path
            body = json.dumps(lib).encode()
            m = json.loads(zin.read("fag-archive.json"))
            for e in m["files"]:
                if e["path"] == "library.json":     # consistent manifest: only the path check can catch it
                    e["sha256"], e["size"] = hashlib.sha256(body).hexdigest(), len(body)
            for n in zin.namelist():
                if n not in ("library.json", "fag-archive.json"):
                    zout.writestr(n, zin.read(n))
            zout.writestr("library.json", body)
            zout.writestr("fag-archive.json", json.dumps(m))
        with pytest.raises(ValueError, match="unsafe"):
            archive.import_archive(db3, s3, evil)
        assert not escape.exists() and db3.get_story(101) is None
    # a manifest entry pointing outside the archive is refused too
    with zipfile.ZipFile(out_zip) as zin, zipfile.ZipFile(evil, "w") as zout:
        m = json.loads(zin.read("fag-archive.json"))
        m["files"].append({"path": "../outside.txt", "size": 1, "sha256": "0" * 64})
        for n in zin.namelist():
            zout.writestr(n, zin.read(n) if n != "fag-archive.json" else json.dumps(m))
    with pytest.raises(ValueError, match="unsafe"):
        archive.import_archive(db3, s3, evil)


def test_disc_split_and_verify(env, tmp_path):
    from app.export import archive, disc
    mgr, db, s = env["mgr"], env["db"], env["settings"]
    mgr.start()
    mgr.start_index(env["base"] + "/group/1/folder/2/test-folder").join(60)
    wait_idle(mgr)
    sel = archive.select(db)
    assert len(sel["story_ids"]) >= 5
    cap = 2_800_000      # tiny custom "disc" to force several volumes
    res = disc.build(db, s, sel, str(tmp_path / "iso"), cap, readers=["html"], label="TEST")
    assert len(res) >= 2 and all(r["verified"] and r["fits"] for r in res)
    ids = []
    for r in res:
        ids += disc.verify_iso(r["path"])["manifest"]["story_ids"]
    assert sorted(ids) == sorted(sel["story_ids"])          # every story exactly once, never split


def test_export_formats(env, tmp_path):
    import zipfile
    from app.export import archive, runner
    mgr, db, s = env["mgr"], env["db"], env["settings"]
    mgr.start()
    for sid in (101, 103):
        mgr.enqueue(sid)
    wait_idle(mgr)
    sel = archive.select(db, "stories", [101, 103])
    for kind in ("zip", "portable_html", "epub", "html_files", "structured", "android"):
        ext = {"zip": ".zip", "android": ".fagz"}.get(kind, "")
        r = runner.run(db, s, kind, sel, str(tmp_path / (kind + ext)))
        assert r["verified"] and r["stories"] == 2, kind
    ep = [f for f in os.listdir(tmp_path / "epub") if f.endswith(".epub")]
    with zipfile.ZipFile(tmp_path / "epub" / [e for e in ep if "(103)" in e][0]) as z:
        assert z.namelist()[0] == "mimetype" and z.read("mimetype") == b"application/epub+zip"
        assert sum(1 for n in z.namelist() if n.startswith("OEBPS/ch")) == 4      # story 103 has 4 chapters


def test_dreamcast_cdi(env, tmp_path):
    from app.export import archive, dreamcast
    if not dreamcast.available()["ok"]:
        pytest.skip("Dreamcast toolchain output not bundled: " + dreamcast.available()["why"])
    if not os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from app.qt import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["t"])
    mgr, db, s = env["mgr"], env["db"], env["settings"]
    mgr.start()
    mgr.start_group(env["base"] + "/group/1/test-group").join(60)
    wait_idle(mgr)
    sel = archive.select(db, "group", [1])
    work = str(tmp_path / "dc")
    r = dreamcast.build(db, s, sel, str(tmp_path / "x.cdi"), keep_dir=work)
    assert r["verified"] and r["stories"] == len(sel["story_ids"]) and r["size"] < 20_000_000
    lib = open(os.path.join(work, "FAG", "LIBRARY.TXT"), encoding="utf-8").read().splitlines()
    assert len(lib) == r["stories"] and all(len(l.split("\t")) == 9 for l in lib)
    idx = open(os.path.join(work, "FAG", "S", "00003.IDX"), encoding="utf-8").read().splitlines()
    txt = open(os.path.join(work, "FAG", "S", "00003.TXT"), "rb").read()
    for line in idx:                       # every chapter offset points at a chapter marker
        off = int(line.split("\t")[0])
        assert txt[off:off + 1] == b"C"
    folders = open(os.path.join(work, "FAG", "FOLDERS.TXT"), encoding="utf-8").read()
    assert "Test Group" in folders and "\t-1\t" in folders
    with open(str(tmp_path / "x.cdi"), "rb") as f:
        assert b"1ST_READ.BIN" in f.read()       # boot executable present in the image


def test_parse_export_outline_matches_full_parse():
    """parse_export's fast path (header + chapter headers only) must give exactly the full-parse result."""
    from app.metadata import parser
    full = lambda h: parser._parse_export_soup(parser.soup_of(h))[0]
    docs = [mock_server.export(mock_server.story(i)) for i in range(100, 112)]
    b = docs[0]
    docs += [
        b.replace('<header><h1>', '<div><h1>', 1),
        b.replace('</header>\n<hr>', '<time datetime="2020-01-01T00:00:00">x</time></header>\n<hr>'),
        b.replace('<p class="double">', '<header><time datetime="2021-05-05T00:00:00">t</time></header><p class="double">', 1),
        b.replace('<img class="cover"', '<img class="nocover"').replace(
            '<p class="double">', '<img class="cover" src="http://x/y-medium.jpg"><p class="double">', 1),
        b.replace('<p class="double">', '<div class="description">in chapter</div><p class="double">', 1),
        b.replace('<p class="double">', '<details>spoiler</details><p class="double">', 1),
        b.replace('</header>\n<hr>', '<section class="description">top</section></header>\n<hr>').replace(
            '<p class="double">', '<div class="description">later</div><p class="double">', 1),
        b.replace('<body><header>', '<body><div>').replace('</header>\n<hr>', '</div>\n<hr>'),
        b.replace('<p class="double">', '<article><header><h2>nested</h2></header>x</article><p class="double">', 1),
        b.replace('<p class="double">', '<article><p>nested, no header</p></article><p class="double">', 1),
        b.replace('<article class="chapter">', '<ARTICLE class="chapter">').replace('</article>', '</ARTICLE>'),
        b.replace('<article class="chapter"><header><h1>', '<article class="chapter"><header><span>x</span></header><h1>'),
        "<html><body><h1>T</h1><h1>c1</h1><h1>c2</h1></body></html>",
        b.replace('</body>', '<header><img src="http://cdn/x.png"><time datetime="2023-03-03T00:00:00"></time></header></body>'),
    ]
    docs += [
        b.replace('<img class="cover"', '<img class="Cover"'),
        b.replace('<img class="cover"', '<IMG class="x cover y"'),
        b.replace('<p class="double">', '<span class="a  story-description\tb">m</span><p class="double">', 1),
        b.replace('<hr>', '<hr><details>body child</details>', 1),
        b.replace('<hr>', '<hr><div><details>not a body child</details></div>', 1),
        b.replace('</header>\n<hr>', '<time datetime="">x</time><time>no attr</time></header>\n<hr>'),
        b.replace('<article class="chapter">', '<article class="story chapter">'),
        b.replace('<article class="chapter">', '<article class="Chapter">'),
    ]
    for h in docs:
        assert parser.parse_export(h) == full(h)
        soup = parser.soup_of(h)                                # the one-pass matcher == the CSS selectors
        assert parser._export_extras(soup) == tuple(soup.select_one(q) for q in parser.EXPORT_EXTRA_SELECTORS)
        assert soup.find_all("article", class_="chapter") == soup.select("article.chapter")
    assert parser._export_outline(docs[0]) is not None          # the shortcut is really used for normal exports
