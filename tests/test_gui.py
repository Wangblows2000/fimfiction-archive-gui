"""GUI integration test: drives the real main window against the mock server.

Run with a display (xvfb-run).  Screenshots are written to $FFA_SHOTS when set.
"""
from __future__ import annotations

import json
import os
import time

import pytest

from tests import mock_server

SHOTS = os.environ.get("FFA_SHOTS", "")


def _pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def _wait(app, cond, timeout=60, msg="condition"):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return
        time.sleep(0.03)
    raise AssertionError("timeout waiting for " + msg)


def _shot(w, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        w.grab().save(os.path.join(SHOTS, name + ".png"))


def _idle(ctx):
    q = ctx.manager.queue_snapshot()
    busy = any(j["state"] == "indexing" for j in ctx.manager.index_jobs.values())
    return q["active"] == 0 and q["queued"] == 0 and not busy


@pytest.fixture(scope="module")
def gui(tmp_path_factory):
    home = tmp_path_factory.mktemp("ffa_gui")
    os.environ["FFA_HOME"] = str(home)
    srv, base = mock_server.serve()
    from app.settings import Settings
    from app import paths
    s = Settings(paths.settings_path())
    s.data.update(base_url=base, request_delay=0.0, retry_count=2, concurrency=3, timeout=10,
                  fallback_fimfetch=False, fimfetch_url=base)
    s.save()
    from app.qt import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["test"])
    app.setStyle("Fusion")
    from app.database.db import Database
    from app.downloader.http import HttpClient
    from app.downloader.manager import DownloadManager
    from app.ui import theme
    from app.ui.main_window import AppContext, MainWindow
    from app import recovery
    theme.set_mode("light")
    app.setStyleSheet(theme.stylesheet())
    db = Database(paths.database_path())
    recovery.startup(db, s)
    client = HttpClient(s)
    mgr = DownloadManager(db, client, s)
    ctx = AppContext(s, db, client, mgr)
    win = MainWindow(ctx)
    win.resize(1400, 900)
    win.show()
    mgr.start()
    yield {"app": app, "win": win, "ctx": ctx, "base": base, "home": home}
    win.close()
    srv.shutdown()


def test_launch_and_sidebar(gui):
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    _pump(app, 0.5)
    assert win.isVisible()
    for i in (1, 2, 0):
        win.sidebar.buttons[i].click()
        _pump(app, 0.1)
        assert win.stack.currentIndex() == i
    win.sidebar.flip()
    _pump(app, 0.5)
    assert win.sidebar.width() == win.sidebar.COLLAPSED
    assert ctx.settings.get("sidebar_collapsed") is True       # persisted immediately
    _shot(win, "00_sidebar_collapsed")
    win.sidebar.flip()
    _pump(app, 0.5)
    assert win.sidebar.width() == win.sidebar.EXPANDED and ctx.settings.get("sidebar_collapsed") is False


def test_index_then_download_selected(gui):
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    win.go(0)
    d = win.downloader
    d.input.setPlainText(gui["base"] + "/group/1/folder/2/test-folder")
    d.index_btn.click()
    _wait(app, lambda: _idle(ctx) and d.disc.rowCount() == 11, 30, "index")
    _pump(app, 0.5)
    assert d.disc_panel.isVisible()
    assert ctx.manager.queue_snapshot()["queued"] == 0 and d.model.rowCount() == 0   # nothing downloaded yet
    assert len(d.disc.checked) == 11
    _shot(win, "01_discovered")
    d.disc.set_all(False)
    for sid in (101, 102, 103, 104, 107, 110, 111, 105):
        row = d.disc.ids.index(sid)
        d.disc.setData(d.disc.index(row, 0), 2, 10)   # Qt.CheckStateRole == 10
    d._update_disc_buttons()
    assert "8" in d.dl_selected.text()
    d.dl_selected.click()
    _wait(app, lambda: _idle(ctx) and d.model.rowCount() == 8, 90, "downloads")
    _pump(app, 1.0)
    states = {sid: d.model.items[sid]["state"] for sid in d.model.rows}
    assert sum(1 for v in states.values() if v == "done") == 7 and states[105] == "failed"
    assert ctx.db.get_story(106)["dl_state"] != "done"      # not selected -> not downloaded
    assert d.tiles["archived"].value.text() == "7" and d.tiles["success"].value.text().endswith("%")
    # stat tile click filters the queue
    d.tiles["failed"].clicked.emit("failed")
    _pump(app, 0.3)
    assert d.proxy.rowCount() == 1 and d.tiles["failed"].property("active")
    d.table.selectRow(0)
    _pump(app, 0.3)
    assert d.details.isVisible() and "ncomplete" in d.details_text.text()
    _shot(win, "02_downloader_failed_filter")
    d.set_queue_filter("all")
    _pump(app, 0.3)
    assert d.proxy.rowCount() == 8
    d.qsearch.setText("Story 103")
    _pump(app, 0.2)
    assert d.proxy.rowCount() == 1
    d.qsearch.setText("")
    from app.qt import Qt
    d.table.sortByColumn(3, Qt.DescendingOrder)   # words, descending
    _pump(app, 0.3)
    _shot(win, "03_downloader")
    # remove selected
    d.set_queue_filter("failed")
    _pump(app, 0.2)
    d.table.selectAll()
    d.remove_sel.click()
    d.set_queue_filter("all")
    _pump(app, 0.3)
    assert d.proxy.rowCount() == 7


def test_library_views_search_sort_filter(gui):
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    lib = win.library
    win.go(1)
    _pump(app, 0.8)
    assert lib.model.rowCount() == 7 and "7" in win.top.count.text()
    for mode in ("detailed", "grid", "compact"):
        lib.set_view_mode(mode)
        _pump(app, 0.4)
        _shot(win, "04_library_%s" % mode)
        assert ctx.settings.get("library_view") == mode
    lib.set_view_mode("detailed")
    win.top.edit.setText("story 103")
    _pump(app, 0.6)
    assert [s["id"] for s in lib.model.stories] == [103]
    assert lib.chip_host.isVisible()
    win.top.edit.setText("")
    _pump(app, 0.6)
    lib.sort.setCurrentIndex(lib.sort.findData("words"))
    lib.sort_dir.setChecked(True)
    _pump(app, 0.4)
    w = [s["words"] for s in lib.model.stories]
    assert w == sorted(w, reverse=True)
    lib.filter_btn.setChecked(True)
    lib.filters.rating["Teen"].setChecked(True)
    lib.filters.min_ch.setValue(2)
    _pump(app, 0.6)
    assert lib.model.stories and all(s["rating"] == "Teen" and s["chapters"] >= 2 for s in lib.model.stories)
    assert lib.chip_flow.count() >= 3          # two chips + "Clear all"
    _shot(win, "05_library_filters")
    lib.filters.clear()
    lib.filter_btn.setChecked(False)
    _pump(app, 0.5)
    assert lib.model.rowCount() == 7 and not lib.chip_host.isVisible()


def test_folders_smart_collections_favourites(gui):
    from app.ui.library_page import ROLE_KEY
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    db, lib = ctx.db, win.library
    fid = db.create_folder("Favourites shelf")
    sub = db.create_folder("Nested", parent_id=fid)
    lib.reload_folders()
    lib._dropped(fid, [101, 102], False)
    lib._dropped(sub, [103], False)
    _pump(app, 0.3)
    assert {s["id"] for s in db.query_stories(folder_id=fid)} == {101, 102}
    st = db.get_story(101)
    meta = json.load(open(os.path.join(ctx.settings.stories_dir(), st["local_dir"], "metadata.json"), encoding="utf-8"))
    assert "Favourites shelf" in meta["folders"]
    item = lambda key: [it for it in lib._all_items() if it.data(0, ROLE_KEY) == key][0]
    child = item(("folder", sub))
    assert child.parent().data(0, ROLE_KEY) == ("folder", fid)          # nested folder in the tree
    lib.tree.setCurrentItem(child)
    _pump(app, 0.4)
    assert lib.current_folder == sub and lib.model.rowCount() == 1
    lib.tree.setCurrentItem(item(("folder", fid)))
    _pump(app, 0.3)
    lib.sort.setCurrentIndex(lib.sort.findData("title"))
    lib.sort_dir.setChecked(True)
    _pump(app, 0.3)
    assert db.get_folder(fid)["sort_key"] == "title" and db.get_folder(fid)["sort_desc"] == 1
    _shot(win, "06_folder_tree")
    lib._favourite([104], True)
    lib.tree.setCurrentItem(item(("smart", "favourites")))
    _pump(app, 0.4)
    assert [s["id"] for s in lib.model.stories] == [104]
    lib.tree.setCurrentItem(item(("smart", "completed")))
    _pump(app, 0.4)
    assert lib.model.stories and all(s["status"] == "Complete" for s in lib.model.stories)
    db.delete_folder(fid)
    assert db.get_story(101) is not None and db.get_folder(sub)["parent_id"] is None
    lib.select_all_stories()
    _pump(app, 0.3)
    md = lib.model.mimeData([lib.model.index(0)])
    assert json.loads(bytes(md.data("application/x-ffa-story-ids")).decode())


def test_reader_progress_bookmarks_highlights(gui):
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    lib = win.library
    lib.view.story_clicked.emit(103)          # single click on a card opens it
    _wait(app, lambda: win.reader.state.get("count") == 4, 30, "4 chapters")
    _pump(app, 1.0)
    assert win.stack.currentIndex() == win.PAGE_READER
    _shot(win, "07_reader")
    # the export's cover <img> points at the website; the reader shows the archived cover instead
    if ctx.db.get_story(103).get("cover_path"):
        src = {}
        win.reader.backend.run("document.querySelector('img.cover').src", lambda v: src.update(v=v))
        _wait(app, lambda: src, 5, "cover src")
        assert src["v"].startswith("file:") and src["v"].endswith(ctx.db.get_story(103)["cover_path"].rsplit("/", 1)[1])
    win.reader.goto(2)
    _wait(app, lambda: win.reader.state.get("chapter") == 2, 10, "chapter 2")
    win.reader.backend.page_step(1)
    _pump(app, 2.0)
    st = dict(win.reader.state)
    assert st["chapter"] == 2 and 0 < st["percent"] < 100
    win.reader.add_bookmark()
    _pump(app, 0.3)
    win.reader.backend.run("(function(){var p=document.querySelectorAll('article.chapter')[2].querySelector('p');"
                           "var r=document.createRange();r.setStart(p.firstChild,0);r.setEnd(p.firstChild,22);"
                           "var s=window.getSelection();s.removeAllRanges();s.addRange(r);})()")
    _pump(app, 0.4)
    got = {}
    win.reader.backend.selection(lambda v: got.update(v or {}))
    _wait(app, lambda: got, 5, "selection")
    assert got["chapter"] == 2 and got["text"].startswith("Words of chapter 3")
    ctx.db.add_bookmark(win.reader.sid, "highlight", got["chapter"], got["frac"], got["text"], "my note")
    win.reader._reload_notes()
    win.reader._apply_marks()
    _pump(app, 0.6)
    marks = {}
    win.reader.backend.run("document.querySelectorAll('mark.ffa-hl').length", lambda v: marks.update(n=v))
    _wait(app, lambda: "n" in marks, 5, "marks")
    assert marks["n"] >= 1
    assert len(ctx.db.bookmarks(103)) == 2
    win.reader.toc_btn.setChecked(True)
    win.reader.side.setCurrentIndex(1)
    _pump(app, 0.5)
    _shot(win, "08_reader_notes")
    win.reader.toc_btn.setChecked(False)
    win.reader.set_distraction_free(True)
    _pump(app, 0.8)
    assert not win.reader.bar.isVisible() and not win.top.isVisible()
    _shot(win, "09_reader_distraction_free")
    win.reader.set_distraction_free(False)
    _pump(app, 0.8)
    assert win.reader.bar.isVisible() and win.top.isVisible()
    win.reader.close_reader()
    _pump(app, 0.3)
    r = ctx.db.get_reading(103)
    assert r["chapter"] == 2 and r["status"] == "reading" and r["percent"] > 0
    win.open_story(103)
    _wait(app, lambda: win.reader.state.get("count") == 4 and not win.reader._restoring, 30, "restore")
    _pump(app, 1.5)
    assert win.reader.state["chapter"] == 2 and abs(win.reader.state["frac"] - r["chapter_frac"]) < 0.05
    win.reader._apply_settings(dict(ctx.settings.reader(), theme="dark"))
    _pump(app, 1.0)
    _shot(win, "10_reader_dark")
    win.reader._apply_settings(dict(ctx.settings.reader(), theme="sepia"))
    win.reader.close_reader()
    _pump(app, 0.3)


def test_reading_dashboard(gui):
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    ctx.db.set_read_status(101, "want")
    ctx.db.set_read_status(102, "finished")
    ctx.db.mark_opened(104)
    ctx.db.save_progress(104, 0, "Chapter 1", 0.3, 30.0, add_seconds=600)
    win.go(2)
    _pump(app, 0.8)
    rp = win.reading
    assert rp.hero.isVisible() and rp.hero_sid == 104       # most recently opened is featured
    assert rp.shelves["want"].area.isVisible() and rp.shelves["finished"].area.isVisible()
    assert rp.stat_labels["finished"].text() == "1" and rp.history.count() >= 1
    _shot(win, "11_reading")
    rp.hero_btn.click()
    _wait(app, lambda: win.stack.currentIndex() == win.PAGE_READER and win.reader.sid == 104, 10, "hero opens")
    win.reader.close_reader()
    _pump(app, 0.3)


def test_retry_failed_and_settings(gui):
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    win.go(0)
    mock_server.State.flaky_hits.clear()
    ctx.db.set_state(107, "failed", "x")
    ctx.settings.data["retry_count"] = 3
    ctx.manager.retry_failed()
    _wait(app, lambda: _idle(ctx) and ctx.db.get_story(107)["dl_state"] in ("done", "failed"), 60, "retry")
    assert ctx.db.get_story(107)["dl_state"] == "done"
    from app.ui.settings_dialog import SettingsDialog
    d = SettingsDialog(ctx, "maintenance", win)
    d.show()
    _pump(app, 0.3)
    d._validate_all()
    assert "Validated" in d.maint_out.toPlainText()
    if SHOTS:
        d.grab().save(os.path.join(SHOTS, "12_settings.png"))
    d.close()


def test_responsive_sizes_and_dark(gui):
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    for w, h in ((1280, 720), (1400, 900), (1920, 1080)):
        win.resize(w, h)
        for page, name in ((0, "downloader"), (1, "library"), (2, "reading")):
            win.go(page)
            _pump(app, 0.4)
            if page == 1:
                assert not win.library.view.horizontalScrollBar().isVisible()
                assert win.library.search.width() >= 150
            _shot(win, "size_%dx%d_%s" % (w, h, name))
    win.resize(1400, 900)
    ctx.settings.set("theme", "dark")
    win.apply_theme()
    win.go(1)
    _pump(app, 0.5)
    _shot(win, "13_library_dark")
    ctx.settings.set("theme", "light")
    win.apply_theme()


def test_group_pages(gui):
    from app.ui.library_page import ROLE_KEY
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    ctx.manager.start_group(gui["base"] + "/group/1/test-group", download=True)
    _wait(app, lambda: _idle(ctx) and ctx.db.get_group(1) and len(ctx.db.group_folders(1)) == 4, 90, "group")
    win.go(1)
    lib = win.library
    lib.reload_folders()
    gi = [it for it in lib._all_items() if it.data(0, ROLE_KEY) == ("fgroup", 1)][0]
    assert gi.childCount() == 3 and sum(gi.child(i).childCount() for i in range(3)) == 1 and gi.parent().text(0).startswith("FIMFICTION")
    lib.tree.setCurrentItem(gi)
    _pump(app, 0.6)
    assert lib.center.currentIndex() == 1 and lib.group_page.model.rowCount() == 3
    for mode in ("grid", "detailed", "compact"):
        lib.group_page.set_mode(mode)
        _pump(app, 0.3)
        _shot(win, "14_group_%s" % mode)
    f3 = [f for f in ctx.db.group_folders(1) if f["ff_folder_id"] == 3][0]
    lib.group_page.open_folder.emit(f3["id"])
    _pump(app, 0.6)
    assert lib.center.currentIndex() == 0 and lib.folder_header.isVisible()
    assert {s["id"] for s in lib.model.stories} == {101, 102, 111}
    _shot(win, "15_group_folder")


def test_export_page(gui, tmp_path):
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    win.go(3)
    _pump(app, 0.5)
    ep = win.export
    assert win.stack.currentIndex() == win.PAGE_EXPORT
    ep.scope.setCurrentIndex(ep.scope.findData("group"))
    ep.kind.setCurrentIndex(ep.kind.findData("zip"))
    ep.dest.setText(str(tmp_path / "out.zip"))
    _pump(app, 0.3)
    assert "stories" in ep.summary.text()
    _shot(win, "16_export")
    ep.start()
    _wait(app, lambda: ep.go.isEnabled() and ep.last_result, 60, "export")
    assert ep.last_result.get("verified"), ep.last_result
    # Import archive… runs in the background: re-importing our own export skips every story, a tampered copy is refused
    import zipfile
    from app.qt import QtWidgets as _QW
    out = str(tmp_path / "out.zip")
    bad = str(tmp_path / "tampered.zip")
    with zipfile.ZipFile(out) as zin, zipfile.ZipFile(bad, "w") as zout:
        for n in zin.namelist():
            data = zin.read(n)
            zout.writestr(n, data + b"x" if n.endswith("story.html") else data)
    orig = _QW.QFileDialog.getOpenFileName
    try:
        for path, expect in ((out, "already in the library"), (bad, "Import failed: Archive refused")):
            _QW.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (path, ""))
            ep._import()
            _wait(app, lambda: ep.imp.isEnabled(), 60, "import")
            assert expect in ep.log.toPlainText().splitlines()[-1], ep.log.toPlainText()[-300:]
    finally:
        _QW.QFileDialog.getOpenFileName = orig


def test_theme_editor_workflow(gui, tmp_path, monkeypatch):
    """Custom Theme Editor: new preset, live preview, background and logo images, save and use (applied app-wide),
    persistence across editor sessions, revert/reset, duplicate, rename, export/import, delete with fallback."""
    from app.qt import QtWidgets, QtGui
    from app import themes
    from app.ui import theme
    from app.ui.theme_editor import ThemeEditor
    app, win, ctx = gui["app"], gui["win"], gui["ctx"]
    answers = []
    monkeypatch.setattr(QtWidgets.QInputDialog, "getText", staticmethod(lambda *a, **k: (answers.pop(0), True)))
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Yes))
    files = []
    monkeypatch.setattr(QtWidgets.QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (files.pop(0), "")))
    monkeypatch.setattr(QtWidgets.QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (files.pop(0), "")))
    imgs = []
    for i, col in enumerate(("#335577", "#aa2244", "#22aa66")):
        im = QtGui.QImage(64, 48, QtGui.QImage.Format_RGB32)
        im.fill(QtGui.QColor(col))
        p = str(tmp_path / ("img%d.png" % i))
        assert im.save(p)
        imgs.append(p)

    ed = ThemeEditor(ctx, win)
    ed.show()
    _pump(app, 0.3)
    assert ed.work["id"] == "fimfiction-light" and not ed.btn["del"].isEnabled()      # built-ins are read-only
    answers.append("GUI Test Theme")
    ed._new()
    tid = ed.work["id"]
    assert ed.work["name"] == "GUI Test Theme" and not ed.work.get("builtin")
    # live preview: an edit restyles the main window before anything is saved
    ed._app_color("top", "#123456")
    _wait(app, lambda: theme.colors()["top"] == "#123456", 5, "live preview")
    assert "#123456" in app.styleSheet().lower() and ctx.settings.get("theme") != tid
    files += [imgs[0], imgs[1], imgs[2]]
    ed._choose_image("bg")
    ed._choose_image("app")
    ed._choose_image("reader")
    ed._use()                                                     # Save and use this theme
    assert ctx.settings.get("theme") == tid and theme.colors()["top"] == "#123456"
    for i in range(4):                                            # applied to every page, not just the editor
        win.go(i)
        _pump(app, 0.2)
        assert win.palette().color(QtGui.QPalette.Window).name() == theme.colors()["bg"]
    ed.close()
    _pump(app, 0.2)
    assert theme.colors()["top"] == "#123456"                     # still in use after closing the editor

    # persistence: a new editor session (and the file on disk) has the colours, background and both logos
    t = themes.load(tid)
    assert t["app"]["top"] == "#123456" and t["reader"]["bg_image"] and set(t["logos"]) == {"app", "reader"}
    for rel in [t["reader"]["bg_image"]] + list(t["logos"].values()):
        assert os.path.isfile(themes.asset_path(t, rel))
    ed = ThemeEditor(ctx, win, select=tid)
    assert ed.work["id"] == tid and ed.rows["top"].value.lower() == "#123456" and ed.work["reader"]["bg_image"]
    # revert and reset restore the saved preset / the base colours
    ed._app_color("top", "#654321")
    assert ed.dirty
    ed._load(tid)                                                 # Revert changes
    assert ed.rows["top"].value.lower() == "#123456" and not ed.dirty
    ed._reset_all()
    assert ed.work["app"] == {} and ed.rows["top"].value.lower() == themes.app_colors({"base": ed.work["base"]})["top"]
    ed._load(tid)
    # duplicate, rename
    ed._dup()
    dup = ed.work["id"]
    assert dup != tid and ed.work["name"] == "GUI Test Theme (custom)" and themes.load(dup)["app"]["top"] == "#123456"
    answers.append("Renamed Copy")
    ed._rename()
    assert themes.load(dup)["name"] == "Renamed Copy"
    # export the theme and import it back as a new preset
    out = str(tmp_path / "gui-test.fagtheme")
    files.append(out)
    ed._fill_list(tid)
    ed._export()
    assert os.path.isfile(out)
    before = {x["id"] for x in themes.list_themes()}
    files.append(out)
    ed._import()
    new_ids = {x["id"] for x in themes.list_themes()} - before
    assert len(new_ids) == 1
    imp = themes.load(new_ids.pop())
    assert imp["app"]["top"] == "#123456" and imp["reader"]["bg_image"] and set(imp["logos"]) == {"app", "reader"}
    # deleting the theme in use falls back to Fimfiction Light everywhere
    ed._fill_list(tid)
    ed._delete()
    assert tid not in {x["id"] for x in themes.list_themes()}
    assert ctx.settings.get("theme") == "fimfiction-light" and theme.colors()["top"] != "#123456"
    ed.close()


def test_icon_pixmaps_have_requested_size(gui):
    """Themed icons must hand Qt a pixmap of the requested logical size. A 2x pixmap with ratio 1 is
    drawn twice as large by Qt on Windows (seen in FAG.exe on Windows and under Wine)."""
    from app.qt import QtCore
    from app.ui import theme
    for name, colour in (("download", ""), ("queue", "top_text"), ("star", "#d4a017")):
        ic = theme.icon(name, colour)
        for s in (12, 18, 22):
            pm = ic.pixmap(QtCore.QSize(s, s))
            assert not pm.isNull(), name
            assert round(pm.width() / pm.devicePixelRatio()) == s, (name, s, pm.width(), pm.devicePixelRatio())


def test_focused_top_search_stays_readable(gui):
    """Focused, the top search box turns light; its placeholder must switch to a dark muted colour."""
    from app.qt import QtGui
    from app.ui import theme
    app, win = gui["app"], gui["win"]
    top = win.top
    top._style_search(True)
    ph = top.edit.palette().color(QtGui.QPalette.PlaceholderText)
    assert ph.name() == QtGui.QColor(theme.colors()["muted"]).name()
    top._style_search(False)
    ph = top.edit.palette().color(QtGui.QPalette.PlaceholderText)
    assert ph.name() == QtGui.QColor(theme.colors()["top_text"]).name() and ph.alpha() < 255
