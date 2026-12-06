"""Settings: downloads, account, appearance, reader, library maintenance."""
from __future__ import annotations

import os
import time

from .. import paths
from ..authentication import auth
from ..database.db import SORT_LABELS
from ..downloader.http import FetchError
from ..qt import QtCore, QtGui, QtWidgets, Qt, exec_
from ..reader.assets import FONTS
from . import theme
from .widgets import push


class SettingsDialog(QtWidgets.QDialog):
    TABS = ("downloads", "account", "appearance", "reader", "maintenance")

    def __init__(self, ctx, tab: str = "downloads", parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.s = ctx.settings
        self.setWindowTitle("Settings")
        self.resize(720, 600)
        lay = QtWidgets.QVBoxLayout(self)
        self.tabs = QtWidgets.QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self._downloads(), "Downloads")
        self.tabs.addTab(self._account(), "Account")
        self.tabs.addTab(self._appearance(), "Appearance")
        self.tabs.addTab(self._reader(), "Reader")
        self.tabs.addTab(self._maintenance(), "Library & recovery")
        if tab in self.TABS:
            self.tabs.setCurrentIndex(self.TABS.index(tab))
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)

    def _page(self):
        w = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(w)
        f.setContentsMargins(16, 16, 16, 16)
        f.setVerticalSpacing(10)
        f.setLabelAlignment(Qt.AlignRight)
        return w, f

    def _note(self, text):
        l = QtWidgets.QLabel(text)
        l.setWordWrap(True)
        l.setProperty("muted", True)
        return l

    # ------------------------------------------------------------ downloads
    def _downloads(self):
        w, f = self._page()
        row = QtWidgets.QHBoxLayout()
        self.dir_edit = QtWidgets.QLineEdit(self.s.get("stories_dir") or "")
        self.dir_edit.setPlaceholderText(paths.default_stories_dir())
        b = push("Browse…")
        b.clicked.connect(self._browse)
        row.addWidget(self.dir_edit, 1)
        row.addWidget(b)
        f.addRow("Story folder", row)
        f.addRow("", self._note("Leave empty to use the 'stories' folder next to the program. Existing stories are not moved automatically; "
                                "move the folder yourself and then run 'Rebuild library index'."))
        self.dir_edit.editingFinished.connect(lambda: self.s.set("stories_dir", self.dir_edit.text().strip()))
        conc = QtWidgets.QSpinBox()
        conc.setRange(1, 8)
        conc.setValue(int(self.s.get("concurrency", 2)))
        conc.valueChanged.connect(lambda v: (self.s.set("concurrency", v), self.ctx.manager.set_concurrency(v)))
        f.addRow("Parallel downloads", conc)
        retry = QtWidgets.QSpinBox()
        retry.setRange(0, 10)
        retry.setValue(int(self.s.get("retry_count", 3)))
        retry.valueChanged.connect(lambda v: self.s.set("retry_count", v))
        f.addRow("Automatic retries", retry)
        delay = QtWidgets.QDoubleSpinBox()
        delay.setRange(0.0, 30.0)
        delay.setSingleStep(0.25)
        delay.setSuffix(" s")
        delay.setValue(float(self.s.get("request_delay", 1.0)))
        delay.valueChanged.connect(lambda v: (self.s.set("request_delay", v), self.ctx.client.reconfigure()))
        f.addRow("Delay between requests", delay)
        tout = QtWidgets.QSpinBox()
        tout.setRange(10, 600)
        tout.setSuffix(" s")
        tout.setValue(int(self.s.get("timeout", 60)))
        tout.valueChanged.connect(lambda v: self.s.set("timeout", v))
        f.addRow("Network timeout", tout)
        tr = QtWidgets.QComboBox()
        for k, lab in (("auto", "Automatic (direct, browser when a check is required)"), ("direct", "Direct only"),
                       ("browser", "Always through the built-in browser")):
            tr.addItem(lab, k)
        tr.setCurrentIndex(max(0, tr.findData(self.s.get("transport", "auto"))))
        tr.currentIndexChanged.connect(lambda i: (self.s.set("transport", tr.itemData(i)), self.ctx.client.reconfigure()))
        f.addRow("Connection", tr)
        bl_box = QtWidgets.QGroupBox("Tag blacklist")
        bl = QtWidgets.QVBoxLayout(bl_box)
        bl_on = QtWidgets.QCheckBox("Skip stories with these tags when downloading (folders, groups and single stories)")
        bl_on.setChecked(bool(self.s.get("tag_blacklist_enabled", False)))
        bl_on.toggled.connect(lambda v: self.s.set("tag_blacklist_enabled", bool(v)))
        bl.addWidget(bl_on)
        self.bl_list = QtWidgets.QListWidget()
        self.bl_list.setMaximumHeight(110)
        self.bl_list.addItems(self.s.get("tag_blacklist", []) or [])
        bl.addWidget(self.bl_list)
        row = QtWidgets.QHBoxLayout()
        self.bl_edit = QtWidgets.QLineEdit()
        self.bl_edit.setPlaceholderText("Tag name exactly as on Fimfiction, e.g. Gore")
        try:
            tags = self.ctx.db.distinct_values("tags")
            comp = QtWidgets.QCompleter(tags, self.bl_edit)
            comp.setCaseSensitivity(Qt.CaseInsensitive)
            comp.setFilterMode(Qt.MatchContains)
            self.bl_edit.setCompleter(comp)
        except Exception:
            pass
        add = push("Add")
        rem = push("Remove selected")

        def save_bl():
            self.s.set("tag_blacklist", [self.bl_list.item(i).text() for i in range(self.bl_list.count())])

        def do_add():
            for t in [x.strip() for x in self.bl_edit.text().split(",") if x.strip()]:
                if not self.bl_list.findItems(t, Qt.MatchFixedString):
                    self.bl_list.addItem(t)
            self.bl_edit.clear()
            save_bl()

        def do_rem():
            for it in self.bl_list.selectedItems():
                self.bl_list.takeItem(self.bl_list.row(it))
            save_bl()
        add.clicked.connect(do_add)
        self.bl_edit.returnPressed.connect(do_add)
        rem.clicked.connect(do_rem)
        row.addWidget(self.bl_edit, 1)
        row.addWidget(add)
        row.addWidget(rem)
        bl.addLayout(row)
        bl.addWidget(self._note("Excluded stories stay visible in indexed results, marked as excluded. Right-click one and choose "
                                "\u201cDownload anyway\u201d to override. Stories already archived are never changed."))
        f.addRow(bl_box)
        fb = QtWidgets.QCheckBox("Fall back to fimfetch.net when Fimfiction can't deliver a story")
        fb.setChecked(bool(self.s.get("fallback_fimfetch", True)))
        fb.toggled.connect(lambda v: self.s.set("fallback_fimfetch", bool(v)))
        f.addRow("Fallback", fb)
        fu = QtWidgets.QLineEdit(self.s.get("fimfetch_url") or "https://fimfetch.net")
        fu.editingFinished.connect(lambda: self.s.set("fimfetch_url", fu.text().strip().rstrip("/") or "https://fimfetch.net"))
        f.addRow("Fallback site", fu)
        f.addRow("", self._note("Used for stories Fimfiction refuses (deleted, hidden, login/browser check) and for downloads that "
                                "stay incomplete after all retries. fimfetch.net is a third-party archive: its copy can be older "
                                "than the live story. Fallback copies pass the same validation and are labelled in the library."))
        for key, label in (("download_covers", "Download cover images"),
                           ("fetch_story_page", "Read full metadata from each story page"),
                           ("skip_existing", "Skip stories that are already archived"),
                           ("view_mature", "Show mature stories (sets Fimfiction's view_mature cookie)")):
            cb = QtWidgets.QCheckBox(label)
            cb.setChecked(bool(self.s.get(key, True)))
            cb.toggled.connect(lambda v, k=key: (self.s.set(k, bool(v)), self.ctx.client.reconfigure()))
            f.addRow("", cb)
        return w

    def _browse(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Story folder", self.s.stories_dir())
        if d:
            self.dir_edit.setText(d)
            self.s.set("stories_dir", d)

    # -------------------------------------------------------------- account
    def _account(self):
        w, f = self._page()
        self.login_state = QtWidgets.QLabel("Not checked")
        chk = push("Check login status")
        chk.clicked.connect(self._check)
        r = QtWidgets.QHBoxLayout()
        r.addWidget(self.login_state, 1)
        r.addWidget(chk)
        f.addRow("Status", r)
        f.addRow("", self._note("A Fimfiction account is only needed for mature stories and for stories hidden from guests. "
                                "Your password is never stored; only the session cookies are kept in settings/cookies.json and in the built-in browser profile."))
        bb = push("Log in with built-in browser", "globe", primary=True)
        bb.clicked.connect(lambda: self.ctx.open_browser(self.ctx.client.base_url + "/"))
        bb.setEnabled(self.ctx.browser is not None and self.ctx.browser.available)
        f.addRow("Recommended", bb)
        f.addRow("", self._note("The built-in browser is also where you complete a Cloudflare check if Fimfiction asks for one; "
                                "downloads then continue through that browser session."))
        box = QtWidgets.QGroupBox("Username and password")
        bl = QtWidgets.QFormLayout(box)
        self.user = QtWidgets.QLineEdit()
        self.pw = QtWidgets.QLineEdit()
        self.pw.setEchoMode(QtWidgets.QLineEdit.Password)
        lb = push("Log in")
        lb.clicked.connect(self._login)
        bl.addRow("Username", self.user)
        bl.addRow("Password", self.pw)
        bl.addRow("", lb)
        f.addRow(box)
        cbox = QtWidgets.QGroupBox("Import cookies from your browser")
        cl = QtWidgets.QVBoxLayout(cbox)
        self.cookie_text = QtWidgets.QLineEdit()
        self.cookie_text.setPlaceholderText("session_token=...; other=...   (or choose a cookies.txt file)")
        h = QtWidgets.QHBoxLayout()
        imp = push("Import")
        imp.clicked.connect(self._import_cookies)
        fileb = push("cookies.txt…")
        fileb.clicked.connect(self._import_cookie_file)
        h.addWidget(self.cookie_text, 1)
        h.addWidget(imp)
        h.addWidget(fileb)
        cl.addLayout(h)
        f.addRow(cbox)
        lo = push("Log out / clear cookies", danger=True)
        lo.clicked.connect(self._logout)
        f.addRow("", lo)
        return w

    def _check(self):
        self.login_state.setText("Checking…")
        QtWidgets.QApplication.processEvents()
        try:
            user = auth.check_login(self.ctx.client)
            self.login_state.setText("Logged in as %s" % user if user else "Not logged in (guest)")
        except FetchError as e:
            self.login_state.setText(e.user_message())

    def _login(self):
        ok, msg = auth.login_with_password(self.ctx.client, self.user.text().strip(), self.pw.text())
        self.pw.clear()
        self.login_state.setText(("Logged in as " + msg) if ok else msg)

    def _import_cookies(self):
        n = self.ctx.client.import_cookies(self.cookie_text.text())
        self.cookie_text.clear()
        self.login_state.setText("Imported %d cookie%s" % (n, "" if n == 1 else "s"))

    def _import_cookie_file(self):
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "cookies.txt", "", "Cookie files (*.txt);;All files (*)")
        if fn:
            try:
                n = self.ctx.client.import_cookies(fn)
                self.login_state.setText("Imported %d Fimfiction cookie%s" % (n, "" if n == 1 else "s"))
            except Exception as e:
                self.login_state.setText("Could not read cookie file: %s" % e)

    def _logout(self):
        auth.logout(self.ctx.client)
        if self.ctx.browser is not None:
            self.ctx.browser.clear()
        self.login_state.setText("Logged out")

    # ----------------------------------------------------------- appearance
    def _appearance(self):
        w, f = self._page()
        self.app_theme = th = QtWidgets.QComboBox()
        self._fill_app_themes()
        th.currentIndexChanged.connect(lambda i: (self.s.set("theme", th.itemData(i)), self.ctx.apply_theme())
                                       if th.itemData(i) else None)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(th, 1)
        ed = QtWidgets.QPushButton("Custom Theme Editor…")
        ed.setIcon(theme.icon("edit"))
        ed.clicked.connect(self._open_editor)
        row.addWidget(ed)
        f.addRow("Application theme", row)
        f.addRow("", self._note("Create, edit, import and export themes (colours, reader backgrounds, logos) in the "
                                "Custom Theme Editor. Themes are portable .fagtheme files that also work on Android "
                                "and in exported readers."))
        sc = QtWidgets.QDoubleSpinBox()
        sc.setRange(0.8, 1.6)
        sc.setSingleStep(0.05)
        sc.setValue(float(self.s.get("ui_scale", 1.0)))
        sc.valueChanged.connect(lambda v: (self.s.set("ui_scale", round(v, 2)), self.ctx.apply_theme()))
        f.addRow("Text size", sc)
        so = QtWidgets.QComboBox()
        for k, lab in SORT_LABELS:
            so.addItem(lab, k)
        so.setCurrentIndex(max(0, so.findData(self.s.get("library_sort", "title"))))
        so.currentIndexChanged.connect(lambda i: self.s.set("library_sort", so.itemData(i)))
        f.addRow("Default library sort", so)
        desc = QtWidgets.QCheckBox("Descending")
        desc.setChecked(bool(self.s.get("library_sort_desc")))
        desc.toggled.connect(lambda v: self.s.set("library_sort_desc", bool(v)))
        f.addRow("", desc)
        f.addRow("", self._note("Each folder remembers its own sort order; change it from the sort menu while the folder is open."))
        return w

    def _fill_app_themes(self):
        from .. import themes as _themes
        from .theme_editor import theme_icon
        th = self.app_theme
        th.blockSignals(True)
        th.clear()
        th.setIconSize(QtCore.QSize(42, 26))
        for t in _themes.list_themes():
            th.addItem(theme_icon(t), t["name"], t["id"])
        th.setCurrentIndex(max(0, th.findData(_themes.normalize_id(self.s.get("theme", "fimfiction-light")))))
        th.blockSignals(False)

    def _open_editor(self):
        from .theme_editor import ThemeEditor
        dlg = ThemeEditor(self.ctx, self)
        dlg.exec() if hasattr(dlg, "exec") else dlg.exec_()
        self._fill_app_themes()
        if hasattr(self, "reader_theme"):
            from .. import themes as _themes
            cur = self.reader_theme.currentData()
            self.reader_theme.blockSignals(True)
            self.reader_theme.clear()
            for k, label in _themes.reader_choices():
                self.reader_theme.addItem(label, k)
            self.reader_theme.setCurrentIndex(max(0, self.reader_theme.findData(cur)))
            self.reader_theme.blockSignals(False)

    # --------------------------------------------------------------- reader
    def _reader(self):
        w, f = self._page()
        r = self.s.reader()
        font = QtWidgets.QComboBox()
        font.setEditable(True)
        font.addItems(FONTS)
        font.setCurrentText(r.get("font_family"))
        font.currentTextChanged.connect(lambda v: self._rset(font_family=v))
        f.addRow("Font", font)
        size = QtWidgets.QSpinBox()
        size.setRange(12, 34)
        size.setSuffix(" px")
        size.setValue(int(r.get("font_size")))
        size.valueChanged.connect(lambda v: self._rset(font_size=v))
        f.addRow("Font size", size)
        lh = QtWidgets.QDoubleSpinBox()
        lh.setRange(1.1, 2.4)
        lh.setSingleStep(0.05)
        lh.setValue(float(r.get("line_height")))
        lh.valueChanged.connect(lambda v: self._rset(line_height=round(v, 2)))
        f.addRow("Line spacing", lh)
        ps = QtWidgets.QDoubleSpinBox()
        ps.setRange(0.0, 2.5)
        ps.setSingleStep(0.1)
        ps.setSuffix(" em")
        ps.setValue(float(r.get("paragraph_spacing")))
        ps.valueChanged.connect(lambda v: self._rset(paragraph_spacing=round(v, 2)))
        f.addRow("Paragraph spacing", ps)
        tw = QtWidgets.QSpinBox()
        tw.setRange(420, 1400)
        tw.setSingleStep(20)
        tw.setSuffix(" px")
        tw.setValue(int(r.get("text_width")))
        tw.valueChanged.connect(lambda v: self._rset(text_width=v))
        f.addRow("Text width", tw)
        from .. import themes as _themes
        self.reader_theme = th = QtWidgets.QComboBox()
        for k, label in _themes.reader_choices():
            th.addItem(label, k)
        th.setCurrentIndex(max(0, th.findData(r.get("theme"))))
        th.currentIndexChanged.connect(lambda i: self._rset(theme=th.itemData(i)))
        f.addRow("Reading theme", th)
        ind = QtWidgets.QCheckBox("Indent paragraphs")
        ind.setChecked(bool(r.get("indent", True)))
        ind.toggled.connect(lambda v: self._rset(indent=bool(v)))
        f.addRow("", ind)
        f.addRow("", self._note("Shortcuts in the reader: Ctrl+←/→ chapters, Space/PgDn page, F11 full screen, Ctrl +/- font size, Esc back."))
        return w

    def _rset(self, **kw):
        self.s.set_reader(**kw)
        self.ctx.reader_settings_changed()

    # ---------------------------------------------------------- maintenance
    def _maintenance(self):
        w, f = self._page()
        self.maint_out = QtWidgets.QPlainTextEdit()
        self.maint_out.setReadOnly(True)
        self.maint_out.setMinimumHeight(120)
        grid = QtWidgets.QGridLayout()
        actions = (
            ("Back up database now", "database", self._backup),
            ("Restore database from backup…", "database", self._restore),
            ("Check library consistency", "check", self._check_consistency),
            ("Rebuild library index from disk", "retry", self._rebuild),
            ("Refresh metadata for all stories", "retry", self._refresh_all),
            ("Retry all failed downloads", "download", self._retry_failed),
            ("Check all stories for updates", "retry", lambda: (self.ctx.check_updates(self.ctx.db.all_story_ids("done")),
                                                               self._log("Update check started in the background"))),
            ("Validate all archived files", "check", self._validate_all),
            ("Find missing covers", "all", lambda: (self.ctx.find_covers(None),
                                                    self._log("Searching for missing covers in the background"))),
            ("Export library metadata\u2026", "external", self._export),
            ("Full backup (library, progress, settings)\u2026", "database", self._full_backup),
            ("Restore full backup\u2026", "database", self._full_restore),
            ("Open data folder", "folder", lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(paths.base_dir()))),
            ("Open log file", "info", lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(paths.log_path()))),
        )
        for i, (label, icon_name, fn) in enumerate(actions):
            b = push(label, icon_name)
            b.clicked.connect(fn)
            grid.addWidget(b, i // 2, i % 2)
        f.addRow(grid)
        ab = QtWidgets.QCheckBox("Back up the database automatically every day (keeps 7)")
        ab.setChecked(bool(self.s.get("auto_backup", True)))
        ab.toggled.connect(lambda v: self.s.set("auto_backup", bool(v)))
        f.addRow(ab)
        f.addRow(self.maint_out)
        return w

    def _log(self, text):
        self.maint_out.appendPlainText(time.strftime("%H:%M:%S  ") + text)
        QtWidgets.QApplication.processEvents()

    def _backup(self):
        default = os.path.join(paths.backups_dir(), "library-%s.db" % time.strftime("%Y%m%d-%H%M%S"))
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Back up database", default, "SQLite database (*.db)")
        if fn:
            self.ctx.db.backup_to(fn)
            self._log("Backup written to " + fn)

    def _restore(self):
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Restore database", paths.backups_dir(), "SQLite database (*.db)")
        if not fn:
            return
        if QtWidgets.QMessageBox.question(self, "Restore", "Replace the current library database with this backup?\n"
                                          "A safety copy of the current database is made first.") != QtWidgets.QMessageBox.Yes:
            return
        safety = os.path.join(paths.backups_dir(), "before-restore-%s.db" % time.strftime("%Y%m%d-%H%M%S"))
        self.ctx.db.backup_to(safety)
        try:
            self.ctx.db.restore_from(fn)
            self._log("Restored from %s (safety copy: %s)" % (fn, safety))
        except Exception as e:
            self._log("Restore failed: %s" % e)
        self.ctx.library_changed()

    def _check_consistency(self):
        from .. import recovery
        rep = recovery.run_checks(self.ctx.db, self.s, part_min_age=900)
        self._log("Database integrity: %s" % rep["integrity"])
        self._log("Leftover partial files removed: %d" % rep["part_files_removed"])
        self._log("Stories with missing files (marked failed, retry to re-download): %d" % len(rep["missing_files"]))
        self._log("Story folders not in the library: %d%s" % (len(rep["orphan_dirs"]), " — use 'Rebuild library index' to import them" if rep["orphan_dirs"] else ""))
        self._log("Duplicate story folders: %d" % len(rep["duplicates"]))
        for sid, a, b in rep["duplicates"][:10]:
            self._log("  story %d: %s | %s" % (sid, a, b))
        self.ctx.library_changed()

    def _rebuild(self):
        from .. import recovery
        n = recovery.rebuild_from_disk(self.ctx.db, self.s)
        self._log("Re-indexed %d story folder%s from disk" % (n, "" if n == 1 else "s"))
        self.ctx.library_changed()

    def _refresh_all(self):
        ids = self.ctx.db.all_story_ids()
        self.ctx.refresh_metadata(ids)
        self._log("Refreshing metadata for %d stories in the background" % len(ids))

    def _validate_all(self):
        from ..metadata.parser import validate_export
        bad = 0
        rows = self.ctx.db.query_stories(filters={"dl_state": "done"})
        for st in rows:
            p = os.path.join(self.s.stories_dir(), st["html_path"])
            try:
                with open(p, "rb") as f:
                    ok, reason = validate_export(f.read())
            except OSError as e:
                ok, reason = False, str(e)
            if not ok:
                bad += 1
                self.ctx.db.set_state(st["id"], "failed", "Archived file failed validation: %s \u2014 retry to re-download" % reason)
                self._log("  %s: %s" % (st["title"], reason))
        self._log("Validated %d archived files: %d problem%s" % (len(rows), bad, "" if bad == 1 else "s"))
        self.ctx.library_changed()

    def _export(self):
        import csv
        import json
        fn, flt = QtWidgets.QFileDialog.getSaveFileName(self, "Export library metadata",
                                                        os.path.join(paths.base_dir(), "library-export.json"),
                                                        "JSON (*.json);;CSV spreadsheet (*.csv)")
        if not fn:
            return
        data = self.ctx.db.export_library()
        if fn.lower().endswith(".csv"):
            cols = ["id", "title", "author", "url", "rating", "status", "words", "chapters", "published", "updated",
                    "date_downloaded", "read_status", "percent", "favourite", "source", "tags", "characters", "folders", "html_path"]
            with open(fn, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(cols)
                for st in data:
                    w.writerow(["; ".join(v) if isinstance(v, list) else v for v in (st.get(c, "") for c in cols)])
        else:
            paths.atomic_write_text(fn, json.dumps(data, indent=1, ensure_ascii=False, default=str))
        self._log("Exported %d stories to %s" % (len(data), fn))

    def _full_backup(self):
        import json
        import zipfile
        default = os.path.join(paths.backups_dir(), "full-backup-%s.zip" % time.strftime("%Y%m%d-%H%M%S"))
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Full backup", default, "Zip archive (*.zip)")
        if not fn:
            return
        tmpdb = fn + ".db.part"
        self.ctx.db.backup_to(tmpdb)
        try:
            with zipfile.ZipFile(fn + ".part", "w", zipfile.ZIP_DEFLATED) as z:
                z.write(tmpdb, "database/library.db")
                z.write(paths.settings_path(), "settings/settings.json")
                z.writestr("library-export.json", json.dumps(self.ctx.db.export_library(), ensure_ascii=False, default=str))
            os.replace(fn + ".part", fn)
        finally:
            if os.path.exists(tmpdb):
                os.unlink(tmpdb)
        self._log("Full backup written to %s (story files are not included; copy the stories folder separately)" % fn)

    def _full_restore(self):
        import zipfile
        fn, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Restore full backup", paths.backups_dir(), "Zip archive (*.zip)")
        if not fn:
            return
        if QtWidgets.QMessageBox.question(self, "Restore", "Replace the library database, reading progress and settings with this "
                                          "backup?\nA safety copy of the current database is made first.") != QtWidgets.QMessageBox.Yes:
            return
        safety = os.path.join(paths.backups_dir(), "before-restore-%s.db" % time.strftime("%Y%m%d-%H%M%S"))
        self.ctx.db.backup_to(safety)
        with zipfile.ZipFile(fn) as z:
            names = z.namelist()
            if "database/library.db" not in names:
                self._log("Not a FAG backup: database/library.db missing")
                return
            tmp = os.path.join(paths.backups_dir(), ".restore.db")
            with open(tmp, "wb") as f:
                f.write(z.read("database/library.db"))
            try:
                self.ctx.db.restore_from(tmp)
            except Exception as e:
                self._log("Restore failed: %s" % e)
                return
            finally:
                os.unlink(tmp)
            if "settings/settings.json" in names:
                paths.atomic_write_bytes(paths.settings_path(), z.read("settings/settings.json"))
                self.s.load()
        self._log("Restored from %s (safety copy: %s)" % (fn, safety))
        self.ctx.library_changed()

    def _retry_failed(self):
        n = self.ctx.manager.retry_failed()
        self._log("Re-queued %d failed download%s" % (n, "" if n == 1 else "s"))
