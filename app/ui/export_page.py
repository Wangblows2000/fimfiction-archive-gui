"""Export Centre: choose content, format, readers and destination; runs in the background."""
from __future__ import annotations

import http.server
import os
import shutil
import socket
import socketserver
import threading
import time
from typing import Any, Dict, Optional

from ..export import archive, disc, readers as rd, runner
from ..qt import QtCore, QtWidgets, Qt, Signal
from . import theme
from .widgets import push


class ExportPage(QtWidgets.QWidget):
    _prog = Signal(int, int, str)
    _done = Signal(object)
    _imported = Signal(object)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Page")
        self.cancel: Optional[threading.Event] = None
        self.last_result: Dict[str, Any] = {}
        self.httpd = None
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sa = QtWidgets.QScrollArea()
        sa.setWidgetResizable(True)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(sa)
        body = QtWidgets.QWidget()
        body.setObjectName("Page")
        sa.setWidget(body)
        lay = QtWidgets.QVBoxLayout(body)
        lay.setContentsMargins(22, 16, 22, 16)
        lay.setSpacing(10)
        t = QtWidgets.QLabel("Export")
        t.setObjectName("PageTitle")
        sub = QtWidgets.QLabel("Copy stories out of the archive: ZIP, portable HTML library, EPUB, original HTML, structured "
                               "archives for the Android app, or disc images. Original story files are never modified.")
        sub.setObjectName("PageSub")
        sub.setWordWrap(True)
        lay.addWidget(t)
        lay.addWidget(sub)
        grid = QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        # ---------------------------------------------------- what
        what = QtWidgets.QGroupBox("1. Content")
        wl = QtWidgets.QFormLayout(what)
        self.scope = QtWidgets.QComboBox()
        for k, lab in (("all", "Entire archive"), ("stories", "Stories selected in the Library"), ("group", "A group"),
                       ("folder", "A folder / sub-folder / collection"), ("author", "An author")):
            self.scope.addItem(lab, k)
        self.scope.currentIndexChanged.connect(self._scope_changed)
        wl.addRow("Export", self.scope)
        self.target = QtWidgets.QComboBox()
        self.target.setMinimumContentsLength(28)
        self.target.currentIndexChanged.connect(lambda *_: self.refresh_estimate())
        wl.addRow("Which", self.target)
        grid.addWidget(what, 0, 0)
        # ---------------------------------------------------- format
        fmt = QtWidgets.QGroupBox("2. Format")
        fl = QtWidgets.QFormLayout(fmt)
        self.kind = QtWidgets.QComboBox()
        for k, lab in runner.FORMATS.items():
            self.kind.addItem(lab, k)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        fl.addRow("Format", self.kind)
        self.cap = QtWidgets.QComboBox()
        for lab, b in disc.CAPACITIES.items():
            self.cap.addItem(lab, b)
        self.cap.addItem("Custom size", 0)
        self.cap.currentIndexChanged.connect(self._kind_changed)
        self.cap_mb = QtWidgets.QSpinBox()
        self.cap_mb.setRange(10, 10_000_000)
        self.cap_mb.setValue(700)
        self.cap_mb.setSuffix(" MB")
        self.cap_mb.valueChanged.connect(lambda *_: self.refresh_estimate())
        caprow = QtWidgets.QHBoxLayout()
        caprow.addWidget(self.cap, 1)
        caprow.addWidget(self.cap_mb)
        self.cap_w = QtWidgets.QWidget()
        self.cap_w.setLayout(caprow)
        caprow.setContentsMargins(0, 0, 0, 0)
        self.cap_lbl = QtWidgets.QLabel("Disc")
        fl.addRow(self.cap_lbl, self.cap_w)
        self.reader_boxes = {}
        rbox = QtWidgets.QVBoxLayout()
        short = {"html": "Modern HTML reader (any current browser)", "static": "Legacy HTML (Windows 9x, no JavaScript)",
                 "dos": "DOS text reader", "android": "Android reader app (APK)"}
        for k, lab in rd.READERS.items():
            cb = QtWidgets.QCheckBox(short.get(k, lab))
            cb.setToolTip(lab)
            cb.toggled.connect(lambda *_: self.refresh_estimate())
            self.reader_boxes[k] = cb
            rbox.addWidget(cb)
        self.theme_note = QtWidgets.QLabel()
        self.theme_note.setObjectName("Muted")
        self.theme_note.setWordWrap(True)
        rbox.addWidget(self.theme_note)
        self._update_theme_note()
        rw = QtWidgets.QWidget()
        rw.setLayout(rbox)
        rbox.setContentsMargins(0, 0, 0, 0)
        fl.addRow("Readers", rw)
        grid.addWidget(fmt, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        # ---------------------------------------------------- where
        where = QtWidgets.QGroupBox("3. Destination")
        dl = QtWidgets.QHBoxLayout(where)
        self.dest = QtWidgets.QLineEdit(os.path.join(os.path.expanduser("~"), "FAG export"))
        self.dest.editingFinished.connect(self.refresh_estimate)
        b = push("Browse…")
        b.clicked.connect(self._browse)
        dl.addWidget(self.dest, 1)
        dl.addWidget(b)
        lay.addWidget(where)
        self.summary = QtWidgets.QLabel("")
        self.summary.setObjectName("Banner")
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        row = QtWidgets.QHBoxLayout()
        self.go = push("Export", "export", primary=True)
        self.go.clicked.connect(self.start)
        self.stop = push("Cancel", "stop", danger=True)
        self.stop.setEnabled(False)
        self.stop.clicked.connect(lambda: self.cancel and self.cancel.set())
        self.burn = push("Burn disc image…", "disc")
        self.burn.setEnabled(False)
        self.burn.clicked.connect(self._burn)
        self.serve = push("Send to Android over Wi-Fi", "globe")
        self.serve.setEnabled(False)
        self.serve.clicked.connect(self._serve)
        self.imp = push("Import archive…", "download")
        self.imp.clicked.connect(self._import)
        for w in (self.go, self.stop, self.burn, self.serve):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(self.imp)
        lay.addLayout(row)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(8)
        lay.addWidget(self.bar)
        self.status = QtWidgets.QLabel("")
        self.status.setProperty("muted", True)
        lay.addWidget(self.status)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(160)
        lay.addWidget(self.log, 1)
        self._prog.connect(self._on_prog)
        self._done.connect(self._on_done)
        self._imported.connect(self._on_imported)
        self._kind_changed()
        self._scope_changed()

    # ------------------------------------------------------------- helpers
    def refresh(self):
        self._scope_changed()

    def showEvent(self, e):
        super().showEvent(e)
        self._update_theme_note()                   # themes may have changed in the editor
        if getattr(self, "_stale", True):
            QtCore.QTimer.singleShot(0, self.refresh_estimate)

    def _scope_changed(self, *_):
        sc = self.scope.currentData()
        db = self.ctx.db
        self.target.blockSignals(True)
        self.target.clear()
        if sc == "group":
            for g in db.list_groups():
                self.target.addItem(g["name"], g["id"])
        elif sc == "author":
            for a in db.list_authors():
                self.target.addItem(a["name"], a["id"])
        elif sc == "folder":
            fs = db.list_folders()
            names = {f["id"]: f["name"] for f in fs}
            for f in fs:
                path = f["name"]
                p = f.get("parent_id")
                while p in names:
                    path = names[p] + " › " + path
                    p = next((x.get("parent_id") for x in fs if x["id"] == p), None)
                if f.get("group_id"):
                    g = db.get_group(f["group_id"])
                    path = (g["name"] if g else "Group") + " › " + path
                self.target.addItem(path, f["id"])
        self.target.setEnabled(sc in ("group", "author", "folder"))
        self.target.blockSignals(False)
        self.refresh_estimate()

    def _kind_changed(self, *_):
        k = self.kind.currentData()
        self.cap_w.setVisible(k == "disc")
        self.cap_lbl.setVisible(k == "disc")
        self.cap_mb.setVisible(self.cap.currentData() == 0)
        defaults = runner.DEFAULT_READERS.get(k)
        for name, cb in self.reader_boxes.items():
            cb.setEnabled(defaults is not None)
            cb.blockSignals(True)
            cb.setChecked(bool(defaults) and name in defaults)
            cb.blockSignals(False)
        self.refresh_estimate()

    def selection(self):
        sc = self.scope.currentData()
        if sc == "stories":
            return archive.select(self.ctx.db, "stories", self.ctx.window.library.selected_ids() if self.ctx.window else [])
        if sc == "all":
            return archive.select(self.ctx.db, "all")
        tid = self.target.currentData()
        return archive.select(self.ctx.db, sc, [tid] if tid is not None else [])

    def capacity(self) -> int:
        b = self.cap.currentData()
        return int(b) if b else self.cap_mb.value() * 1000 * 1000

    def _free(self, path):
        p = os.path.abspath(path)
        while p and not os.path.exists(p):
            p = os.path.dirname(p)
        try:
            return shutil.disk_usage(p or "/").free
        except OSError:
            return -1

    def _update_theme_note(self):
        """HTML readers carry every installed theme (themes/), with the current app theme as the default."""
        try:
            from ...export.themepack import selected_themes
            lst, default = selected_themes(self.ctx.settings)
            name = next((t.get("name") for t in lst if t["id"] == default), default)
            self.theme_note.setText("HTML readers include %d theme%s (default: %s), switchable in the reader; "
                                    "Dreamcast discs include them too." % (len(lst), "" if len(lst) == 1 else "s", name))
        except Exception:
            self.theme_note.setText("")

    def refresh_estimate(self):
        if not self.isVisible():        # computed when the page is opened, not at start-up
            self._stale = True
            return
        self._stale = False
        try:
            sel = self.selection()
        except Exception:
            return
        est = archive.estimate(self.ctx.db, self.ctx.settings, sel)
        readers = [k for k, cb in self.reader_boxes.items() if cb.isChecked()]
        if "html" in readers:
            est *= 2
        free = self._free(self.dest.text())
        msg = "<b>%d stories</b> selected · estimated size <b>%s</b> · free space at destination %s" % (
            len(sel["story_ids"]), theme.human_bytes(est), theme.human_bytes(free) if free >= 0 else "unknown")
        if self.kind.currentData() == "dreamcast":
            from ..export import dreamcast
            av = dreamcast.available()
            est = dreamcast.estimate(self.ctx.db, self.ctx.settings, sel)
            msg = ("<b>EXPERIMENTAL \u2014 SEGA DREAMCAST.</b> %d stories \u00b7 estimated %s of %d MB on a self-boot CD-R"
                   % (len(sel["story_ids"]), theme.human_bytes(est), dreamcast.CD_CAPACITY // 1000000))
            if est > dreamcast.CD_CAPACITY:
                msg += " \u00b7 <span style='color:%s'>too large for one disc - select fewer stories</span>" % theme.colors()["danger"]
            if not av["ok"]:
                msg += " \u00b7 <span style='color:%s'>unavailable: %s</span>" % (theme.colors()["danger"], av["why"])
            msg += "<br>Creates a bootable .cdi for Flycast or a burned CD-R (untested on real hardware)."
            self.summary.setText(msg)
            return
        if self.kind.currentData() == "disc" and sel["story_ids"]:
            try:
                vols = disc.plan(self.ctx.db, self.ctx.settings, sel, self.capacity(), readers)
                msg += " · <b>%d disc%s</b> of %s" % (len(vols), "" if len(vols) == 1 else "s", theme.human_bytes(self.capacity()))
            except ValueError as e:
                msg += " · <span style='color:%s'>%s</span>" % (theme.colors()["danger"], e)
        if free >= 0 and est > free:
            msg += " · <span style='color:%s'>not enough free space</span>" % theme.colors()["danger"]
        self.summary.setText(msg)

    def _browse(self):
        k = self.kind.currentData()
        if k in ("zip", "android"):
            fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export to", self.dest.text(),
                                                          "Archive (*.%s)" % ("fagz" if k == "android" else "zip"))
        else:
            fn = QtWidgets.QFileDialog.getExistingDirectory(self, "Export to folder", self.dest.text())
        if fn:
            self.dest.setText(fn)
            self.refresh_estimate()

    # ------------------------------------------------------------- run
    def start(self):
        sel = self.selection()
        if not sel["story_ids"]:
            self.status.setText("Nothing to export — the selection has no archived stories.")
            return
        k = self.kind.currentData()
        dest = self.dest.text().strip()
        if k == "dreamcast" and not dest.lower().endswith(".cdi"):
            dest += ".cdi"
        if k in ("zip", "android") and not dest.lower().endswith((".zip", ".fagz")):
            dest += ".fagz" if k == "android" else ".zip"
        readers = [n for n, cb in self.reader_boxes.items() if cb.isChecked()] if runner.DEFAULT_READERS.get(k) is not None else None
        self.cancel = threading.Event()
        self.go.setEnabled(False)
        self.stop.setEnabled(True)
        self.log.appendPlainText("%s  %s: %d stories → %s" % (time.strftime("%H:%M:%S"), runner.FORMATS[k], len(sel["story_ids"]), dest))

        def work():
            try:
                res = runner.run(self.ctx.db, self.ctx.settings, k, sel, dest, readers=readers, capacity=self.capacity(),
                                 progress=lambda n, t, s: self._prog.emit(n, t, s), cancel=self.cancel)
            except archive.ExportCancelled:
                res = {"error": "Cancelled"}
            except Exception as e:
                res = {"error": str(e)}
            self._done.emit(res)
        threading.Thread(target=work, name="export", daemon=True).start()

    def _on_prog(self, n, t, s):
        self.bar.setValue(int(1000 * n / max(1, t)))
        self.status.setText("%d / %d — %s" % (n, t, s))

    def _on_done(self, res):
        self.go.setEnabled(True)
        self.stop.setEnabled(False)
        self.last_result = res
        if res.get("error"):
            self.log.appendPlainText("  failed: " + res["error"])
            self.status.setText("Export failed: " + res["error"])
            return
        self.bar.setValue(1000)
        self.log.appendPlainText("  done: %d stories, %s, verification %s (%.1fs)" % (
            res["stories"], theme.human_bytes(res["size"]), "passed" if res["verified"] else "FAILED " + ", ".join(res.get("bad", [])[:5]),
            res["seconds"]))
        for v in res.get("volumes") or []:
            self.log.appendPlainText("  disc %d/%d: %s  %s  %s  verified=%s" % (v["number"], v["of"], os.path.basename(v["path"]),
                                     theme.human_bytes(v["size"]), "fits" if v["fits"] else "TOO LARGE", v["verified"]))
        self.status.setText("Export finished — %s" % ("verified" if res["verified"] else "verification FAILED"))
        self.burn.setEnabled(res.get("kind") == "disc")
        self.serve.setEnabled(res.get("kind") in ("android", "zip"))

    def _burn(self):
        vols = self.last_result.get("volumes") or []
        if not vols:
            return
        try:
            tool = disc.burn_image(vols[0]["path"])
            self.log.appendPlainText("  opened %s with %s. Burning is done by that program; FAG cannot confirm the disc "
                                     "was written. Verify the burned disc by importing it." % (os.path.basename(vols[0]["path"]), tool))
        except Exception as e:
            self.log.appendPlainText("  " + str(e))

    def _serve(self):
        """Serve the last archive on the local network for the Android app's 'Import from desktop'."""
        path = self.last_result.get("path")
        if not path or not os.path.isfile(path):
            return
        if self.httpd:
            self.httpd.shutdown()
        d, name = os.path.dirname(path), os.path.basename(path)

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(s, *a, **k):
                super().__init__(*a, directory=d, **k)

            def log_message(s, *a):
                pass
        self.httpd = socketserver.ThreadingTCPServer(("0.0.0.0", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        port = self.httpd.server_address[1]
        try:
            ip = socket.gethostbyname(socket.gethostname())
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            s.close()
        except Exception:
            pass
        url = "http://%s:%d/%s" % (ip, port, name)
        self.log.appendPlainText("  Serving on your local network. In the Android app choose 'Import from desktop' and enter:\n  " + url)
        QtWidgets.QApplication.clipboard().setText(url)

    def _import(self):
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import FAG archive", "", "FAG archive (*.fagz *.zip fag-archive.json)")
        if not fn:
            return
        path = os.path.dirname(fn) if fn.endswith("fag-archive.json") else fn
        self.log.appendPlainText("%s  Checking and importing %s …" % (time.strftime("%H:%M:%S"), path))
        self.imp.setEnabled(False)

        def work():
            try:
                r = archive.import_archive(self.ctx.db, self.ctx.settings, path)
            except Exception as e:
                r = {"error": str(e) or e.__class__.__name__}
            self._imported.emit(r)
        threading.Thread(target=work, name="import", daemon=True).start()

    def _on_imported(self, r):
        self.imp.setEnabled(True)
        if r.get("error"):
            self.log.appendPlainText("  Import failed: %s" % r["error"])
            return
        self.log.appendPlainText("  Imported %(added)d stories (%(skipped_existing)d already in the library), %(folders)d folders" % r)
        self.ctx.library_changed()
