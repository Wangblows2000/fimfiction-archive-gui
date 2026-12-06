"""Capture genuine screenshots of the running desktop app (Linux build or source) for docs/screenshots/.

  xvfb-run -s "-screen 0 1600x1000x24" python tools/screenshots.py DEMO_HOME OUTDIR

DEMO_HOME is a copy of a library made by tools/demo_library.py (it is modified: themes switched, a queue run).
"""
from __future__ import annotations

import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
W, H = 1440, 900


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def main(home, out):
    os.environ["FFA_HOME"] = home
    os.makedirs(out, exist_ok=True)
    from app.qt import QtCore, QtWidgets, Qt, HAS_WEBENGINE
    if HAS_WEBENGINE:
        QtCore.QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
    app = QtWidgets.QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    from tools import demo_site
    from app import paths
    from app.settings import Settings
    from app.database.db import Database
    from app.downloader.http import HttpClient
    from app.downloader.manager import DownloadManager
    from app.ui import theme
    from app.ui.main_window import AppContext, MainWindow
    srv, base = demo_site.serve()
    st = Settings()
    st.data.update(base_url=base, fimfetch_url=base, request_delay=0.0, fallback_fimfetch=False, concurrency=2)
    st.data["theme"] = "fimfiction-light"
    st.data["reader"]["theme"] = "sepia"
    theme.set_mode("fimfiction-light")
    app.setStyleSheet(theme.stylesheet(1.0))
    db = Database(paths.database_path())
    client = HttpClient(st)
    mgr = DownloadManager(db, client, st)
    ctx = AppContext(st, db, client, mgr)
    if HAS_WEBENGINE:
        try:
            from app.authentication.browser import BrowserSession
            ctx.browser = BrowserSession(client)
            client.browser = ctx.browser
        except Exception:
            pass
    win = MainWindow(ctx)
    win.resize(W, H)
    win.show()
    mgr.start()
    pump(app, 1.5)
    lib = win.library

    def shot(name, w=None, secs=0.6):
        from app.ui import theme as _th
        pump(app, secs)
        for _ in range(3):                      # covers decode in the background: wait, then repaint
            _th.cover_loader().pool.waitForDone(5000)
            pump(app, 0.15)
        (w or win).grab().save(os.path.join(out, name + ".png"))
        print("saved", name)

    # --- downloader with an active queue
    demo_site.State.delay = 1.2
    win.go(0)
    mgr.submit_text(" ".join(base + "/story/%d/x" % i for i in (219, 220, 221, 222)))
    pump(app, 2.6)
    shot("desktop-downloader-queue", secs=0.2)
    demo_site.State.delay = 0.0
    end = time.time() + 60
    while time.time() < end and (mgr.queue_snapshot()["queued"] or mgr.queue_snapshot()["active"]):
        pump(app, 0.3)
    # --- library views
    win.go(1)
    lib.select_all_stories()
    for mode in ("grid", "detailed", "compact"):
        lib.set_view_mode(mode, save=False)
        shot("desktop-library-%s" % mode)
    lib.set_view_mode("grid", save=False)
    lib.select_group(9001)
    shot("desktop-group-overview", secs=1.2)
    lib.select_folder(2)
    shot("desktop-folder-mysteries", secs=1.0)
    lib.select_folder(4)
    shot("desktop-nested-folder", secs=1.0)
    lib.select_folder(7)
    shot("desktop-author-collection", secs=1.0)
    from app.ui import library_page as LP
    for it in lib._all_items():
        if it.data(0, LP.ROLE_KEY) == ("smart", "reading"):
            lib.tree.setCurrentItem(it)
    lib.set_view_mode("detailed", save=False)
    shot("desktop-automatic-collections", secs=1.0)
    lib.select_all_stories()
    lib.view.setCurrentIndex(lib.model.index(0))
    shot("desktop-story-preview", secs=0.8)
    win.go(2)
    shot("desktop-reading-dashboard", secs=1.2)
    win.open_story(207)
    shot("desktop-reader", secs=3.0)
    win.go(3)
    shot("desktop-export-centre", secs=1.5)
    # --- settings + theme editor
    from app.ui.settings_dialog import SettingsDialog
    dlg = SettingsDialog(ctx, "appearance", win)
    dlg.resize(900, 640)
    dlg.show()
    shot("desktop-settings-appearance", dlg, 0.8)
    dlg.close()
    from app.ui.theme_editor import ThemeEditor
    ed = ThemeEditor(ctx, win, select="midnight-library")
    ed.resize(1280, 820)
    ed.show()
    shot("desktop-theme-editor", ed, 2.0)
    ed.tabs.setCurrentIndex(1)
    shot("desktop-theme-editor-reader", ed, 3.0)
    ed.tabs.setCurrentIndex(2)
    shot("desktop-theme-editor-logos", ed, 0.8)
    ed._use()
    ed.dirty = False
    ed.close()
    st.set_reader(theme="midnight-library")
    ctx.reader_settings_changed()
    win.go(1)
    lib.select_group(9001)
    shot("desktop-theme-midnight-library", secs=1.5)
    win.open_story(201)
    shot("desktop-reader-midnight-library", secs=3.0)
    win.go(1)
    st.set("theme", "fimfiction-dark")
    ctx.apply_theme()
    lib.select_all_stories()
    shot("desktop-theme-dark", secs=1.0)
    st.set("theme", "fimfiction-light")
    st.set_reader(theme="sepia")
    ctx.apply_theme()
    mgr.shutdown(3)
    srv.shutdown()
    win.close()


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]))
