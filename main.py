"""FAG - entry point."""
from __future__ import annotations

import logging
import os
import sys


def main(argv=None) -> int:
    argv = list(sys.argv if argv is None else argv)
    from app import APP_NAME, APP_VERSION, paths
    from app.logging_setup import setup_logging
    setup_logging()
    log = logging.getLogger("main")
    log.info("Starting %s %s (frozen=%s) base=%s", APP_NAME, APP_VERSION, getattr(sys, "frozen", False), paths.base_dir())

    if "--selftest" in argv:
        return selftest()

    from app.settings import Settings
    settings = Settings()
    if "--base-url" in argv:
        i = argv.index("--base-url")
        settings.data["base_url"] = argv[i + 1]
        settings.data["fimfetch_url"] = argv[i + 1]
        settings.data["request_delay"] = 0.0
    scale = float(settings.get("ui_scale", 1.0) or 1.0)
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu-compositing" if os.environ.get("FFA_SAFE_GPU") else "")

    from app.qt import QtCore, QtGui, QtWidgets, Qt, QT_API, HAS_WEBENGINE, exec_
    if QT_API == "pyside2":
        QtWidgets.QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        QtWidgets.QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if HAS_WEBENGINE:
        QtCore.QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)
    app = QtWidgets.QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("FAG")
    app.setStyle("Fusion")

    from app.database.db import Database
    from app.downloader.http import HttpClient
    from app.downloader.manager import DownloadManager
    from app import recovery
    from app.ui import theme
    from app.ui.main_window import AppContext, MainWindow

    try:
        from app import themes
        themes.install_examples(settings)
    except Exception:
        log.exception("Example themes not installed")
    theme.set_mode(settings.get("theme", "fimfiction-light"))
    app.setPalette(theme.palette())
    app.setStyleSheet(theme.stylesheet(scale))
    try:
        db = Database(paths.database_path())
    except Exception as e:
        log.exception("Database could not be opened")
        QtWidgets.QMessageBox.critical(None, APP_NAME, "The library database could not be opened:\n%s\n\n"
                                       "Restore a backup from the 'backups' folder or rename database/library.db." % e)
        return 2
    rep = recovery.startup(db, settings)
    client = HttpClient(settings)
    manager = DownloadManager(db, client, settings)
    ctx = AppContext(settings, db, client, manager)
    if HAS_WEBENGINE:
        try:
            from app.authentication.browser import BrowserSession
            ctx.browser = BrowserSession(client)
            client.browser = ctx.browser
        except Exception:
            log.exception("Embedded browser unavailable")
    win = MainWindow(ctx)
    win.show()
    manager.start()
    rec = manager.recover()
    msgs = []
    if rec["downloads"]:
        msgs.append("resumed %d interrupted download%s" % (rec["downloads"], "" if rec["downloads"] == 1 else "s"))
    if rec["index_jobs"]:
        msgs.append("resumed %d folder index job%s" % (rec["index_jobs"], "" if rec["index_jobs"] == 1 else "s"))
    if rep.get("missing_files"):
        msgs.append("%d stories have missing files (marked failed)" % len(rep["missing_files"]))
    if msgs:
        ctx.status("Recovery: " + "; ".join(msgs), 12000)
    if "--submit" in argv:  # e.g. FAG.exe --submit <folder url>
        i = argv.index("--submit")
        if i + 1 < len(argv):
            manager.submit_text(argv[i + 1])
    if "--base-url" in argv:  # testing against a local mock server
        pass
    if "--smoke" in argv:   # used by automated tests of the packaged build
        ms = int(os.environ.get("FFA_SMOKE_MS", "4000"))

        def finish():
            for i, name in ((0, "downloader"), (1, "library"), (2, "reading")):
                win.go(i)
                app.processEvents()
                win.grab().save(os.path.join(paths.sub("logs"), "smoke_%s.png" % name))
            win.close()
        QtCore.QTimer.singleShot(ms, finish)
    code = exec_(app)
    log.info("Exit %s", code)
    return code


def selftest() -> int:
    """Headless check used to validate a packaged build: imports, DB, parser, TLS."""
    import json
    import ssl
    import tempfile
    from app import paths
    from app.database.db import Database
    from app.metadata import parser
    out = {"python": sys.version.split()[0], "openssl": ssl.OPENSSL_VERSION}
    d = tempfile.mkdtemp()
    db = Database(os.path.join(d, "t.db"))
    db.upsert_story(1, {"title": "T", "tags": ["Adventure"]})
    out["db"] = db.query_stories(filters={"tags": ["Adventure"]})[0]["title"] == "T"
    out["json1"] = True
    html = b"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body><header><h1>T</h1></header><article class='chapter'><header><h1>C</h1></header><p>x</p></article></body></html>"
    out["validate"] = parser.validate_export(html + b" " * 100)[0]
    report = os.path.join(paths.sub("logs"), "selftest.json")
    old_home = os.environ.get("FFA_HOME")
    try:   # export pipeline inside the packaged build: archive + ISO + verify
        from app.export import archive, disc
        from app.settings import Settings
        os.environ["FFA_HOME"] = d
        st = Settings(os.path.join(d, "s.json"))
        sd = st.stories_dir()
        os.makedirs(os.path.join(sd, "T"), exist_ok=True)
        with open(os.path.join(sd, "T", "story.html"), "wb") as f:
            f.write(html + b" " * 100)
        db.upsert_story(1, {"dl_state": "done", "html_path": "T/story.html", "local_dir": "T"})
        sel = archive.select(db)
        archive.write_archive(db, st, sel, os.path.join(d, "a.fagz"), as_zip=True, readers=["html", "static", "dos"])
        out["export_zip"] = archive.verify(os.path.join(d, "a.fagz"))["ok"]
        r = disc.build(db, st, sel, os.path.join(d, "iso"), disc.CAPACITIES["CD-R (700 MB)"], readers=["html"])
        out["export_iso"] = all(x["verified"] for x in r)
        from app.export import dreamcast
        if dreamcast.available()["ok"]:
            c = dreamcast.build(db, st, sel, os.path.join(d, "t.cdi"))
            out["export_cdi"] = bool(c["verified"]) and c["stories"] == 1
        else:
            out["export_cdi"] = "unavailable: " + dreamcast.available()["why"]
    except Exception as e:
        out["export_zip"] = out["export_iso"] = "error: %s" % e
    finally:
        if old_home is None:
            os.environ.pop("FFA_HOME", None)
        else:
            os.environ["FFA_HOME"] = old_home
    try:
        import certifi
        out["certifi"] = os.path.exists(certifi.where())
    except Exception as e:
        out["certifi"] = str(e)
    from app.qt import QT_API, HAS_WEBENGINE
    out["qt"] = QT_API
    out["webengine"] = HAS_WEBENGINE
    out["assets"] = os.path.exists(paths.asset("icons", "logo.svg"))
    print(json.dumps(out))
    with open(report, "w") as f:
        json.dump(out, f)
    return 0 if all(v is True for k, v in out.items() if k in ("db", "validate", "certifi", "assets", "export_zip", "export_iso", "export_cdi")) else 1


if __name__ == "__main__":
    sys.exit(main())
