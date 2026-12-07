"""Main window: top bar, collapsible sidebar, page stack, event bridge."""
from __future__ import annotations

import logging
import threading
from typing import Any, Dict, List, Optional

from .. import APP_NAME, recovery
from ..downloader.http import FetchError
from ..qt import QtCore, QtGui, QtWidgets, Qt, QSize, Signal, exec_
from ..reader.reader_view import ReaderView
from . import theme
from .downloader_page import DownloaderPage
from .library_page import LibraryPage
from .reading_page import ReadingPage
from .settings_dialog import SettingsDialog
from .widgets import tool_button

log = logging.getLogger(__name__)


class Bridge(QtCore.QObject):
    event = Signal(str, object)


class Sidebar(QtWidgets.QFrame):
    navigate = Signal(int)
    EXPANDED, COLLAPSED = 196, 58

    def __init__(self, collapsed: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(8, 10, 8, 10)
        lay.setSpacing(4)
        self.toggle = QtWidgets.QToolButton()
        self.toggle.setIcon(theme.icon("menu"))
        self.toggle.setIconSize(QSize(20, 20))
        self.toggle.setToolTip("Collapse / expand sidebar")
        self.toggle.setCursor(Qt.PointingHandCursor)
        self.toggle.clicked.connect(self.flip)
        lay.addWidget(self.toggle)
        lay.addSpacing(8)
        self.buttons: List[QtWidgets.QToolButton] = []
        group = QtWidgets.QButtonGroup(self)
        group.setExclusive(True)
        self.group = group
        for i, (icon_name, label) in enumerate((("download", "Downloader"), ("library", "Library"), ("reading", "Reading"), ("export", "Export"))):
            b = QtWidgets.QToolButton()
            b.setIcon(theme.icon(icon_name))
            b.setIconSize(QSize(22, 22))
            b.setText("  " + label)
            b.setToolTip(label)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
            b.setFocusPolicy(Qt.StrongFocus)
            b.setMinimumHeight(42)
            b.clicked.connect(lambda _=False, i=i: self.navigate.emit(i))
            group.addButton(b)
            lay.addWidget(b)
            self.buttons.append(b)
        lay.addStretch(1)
        self.collapsed = collapsed
        self._anim = QtCore.QParallelAnimationGroup(self)
        for prop in (b"minimumWidth", b"maximumWidth"):
            a = QtCore.QPropertyAnimation(self, prop, self)
            a.setDuration(160)
            a.setEasingCurve(QtCore.QEasingCurve.InOutCubic)
            self._anim.addAnimation(a)
        self._apply(animate=False)

    def set_current(self, i: int):
        if 0 <= i < len(self.buttons):
            self.buttons[i].setChecked(True)
        else:
            self.group.setExclusive(False)
            for b in self.buttons:
                b.setChecked(False)
            self.group.setExclusive(True)

    collapsed_changed = Signal(bool)

    def flip(self):
        self.collapsed = not self.collapsed
        self._apply(True)
        self.collapsed_changed.emit(self.collapsed)

    def keyPressEvent(self, e):
        # arrow keys move between sections, Enter/Space activates
        focus = [b for b in self.buttons if b.hasFocus()]
        if focus and e.key() in (Qt.Key_Up, Qt.Key_Down):
            i = self.buttons.index(focus[0]) + (1 if e.key() == Qt.Key_Down else -1)
            self.buttons[i % len(self.buttons)].setFocus()
            return
        if focus and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            focus[0].click()
            return
        super().keyPressEvent(e)

    def _apply(self, animate: bool):
        w = self.COLLAPSED if self.collapsed else self.EXPANDED
        style = Qt.ToolButtonIconOnly if self.collapsed else Qt.ToolButtonTextBesideIcon
        for b in self.buttons:
            b.setToolButtonStyle(style)
        if animate:
            for k in range(self._anim.animationCount()):
                a = self._anim.animationAt(k)
                a.setStartValue(self.width())
                a.setEndValue(w)
            self._anim.start()
        else:
            self.setFixedWidth(w)

    def refresh_icons(self):
        self.toggle.setIcon(theme.icon("menu"))
        for b, n in zip(self.buttons, ("download", "library", "reading", "export")):
            b.setIcon(theme.icon(n))


class TopBar(QtWidgets.QFrame):
    search = Signal(str)
    settings = Signal()
    queue = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(54)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 14, 6)
        lay.setSpacing(10)
        logo = self.logo = QtWidgets.QLabel()
        logo.setPixmap(theme.logo_pixmap(30))
        lay.addWidget(logo)
        t = QtWidgets.QLabel(APP_NAME)
        t.setObjectName("AppTitle")
        lay.addWidget(t)
        lay.addSpacing(24)
        self.edit = QtWidgets.QLineEdit()
        self.edit.setPlaceholderText("Search your archive…")
        self.edit.setClearButtonEnabled(True)
        self.edit.setMaximumWidth(460)
        self.edit.setMinimumWidth(220)
        self._search_act = self.edit.addAction(theme.icon("search", "top_icon"), QtWidgets.QLineEdit.LeadingPosition)
        self.edit.installEventFilter(self)
        self._style_search(False)
        self.edit.textChanged.connect(self.search)
        lay.addWidget(self.edit, 1)
        lay.addStretch(1)
        self.count = QtWidgets.QLabel("0 stories")
        self.count.setObjectName("CountBadge")
        self.count.setToolTip("Stories archived")
        lay.addWidget(self.count)
        self.queue_btn = tool_button("queue", "Download queue", text="Queue", color="top_text")
        self.queue_btn.clicked.connect(self.queue)
        lay.addWidget(self.queue_btn)
        self.settings_btn = tool_button("settings", "Settings", color="top_text")
        self.settings_btn.clicked.connect(self.settings)
        lay.addWidget(self.settings_btn)

    def eventFilter(self, obj, ev):
        if obj is self.edit and ev.type() in (QtCore.QEvent.FocusIn, QtCore.QEvent.FocusOut):
            self._style_search(ev.type() == QtCore.QEvent.FocusIn)
        return super().eventFilter(obj, ev)

    def _style_search(self, focused: bool):
        """The focused search box switches to the light input background; its placeholder text and icon must
        follow, or they stay in the top bar's light colour and become unreadable."""
        c = theme.colors()
        pal = self.edit.palette()
        ph = QtGui.QColor(c["muted"] if focused else c["top_text"])
        if not focused:
            ph.setAlpha(170)
        pal.setColor(QtGui.QPalette.PlaceholderText, ph)
        self.edit.setPalette(pal)
        self._search_act.setIcon(theme.icon("search", "muted" if focused else "top_icon"))

    def refresh_theme(self):
        self.logo.setPixmap(theme.logo_pixmap(30))
        self._style_search(self.edit.hasFocus())

    def set_counts(self, archived: int, active: int, queued: int):
        self.count.setText("{:,} stor{} archived".format(archived, "y" if archived == 1 else "ies"))
        busy = active + queued
        self.queue_btn.setText("Queue (%d)" % busy if busy else "Queue")


class AppContext:
    """Shared services handed to pages."""

    def __init__(self, settings, db, client, manager):
        self.settings = settings
        self.db = db
        self.client = client
        self.manager = manager
        self.browser = None
        self.window: Optional["MainWindow"] = None

    def status(self, text: str, ms: int = 6000):
        if self.window:
            self.window.statusBar().showMessage(text, ms)

    def library_changed(self):
        if self.window:
            self.window.schedule_refresh()

    def check_updates(self, ids):
        if self.window:
            self.window.check_updates(ids)

    def find_covers(self, ids=None):
        if self.window:
            self.window.find_covers(ids)

    def reading_changed(self):
        if self.window:
            self.window.reading.reload()

    def write_metadata_for(self, ids):
        for sid in ids or []:
            try:
                self.manager.downloader.write_metadata_json(sid)
            except Exception:
                log.exception("metadata.json update failed")

    def open_browser(self, url: str = ""):
        if self.window:
            self.window.open_browser(url)

    def open_settings(self, tab: str = "downloads"):
        if self.window:
            self.window.open_settings(tab)

    def apply_theme(self, theme_dict=None):
        if self.window:
            self.window.apply_theme(theme_dict)

    def reader_settings_changed(self):
        if self.window:
            self.window.reader.apply_reader_settings()

    def refresh_metadata(self, ids):
        if self.window:
            self.window.refresh_metadata(ids)


class MainWindow(QtWidgets.QMainWindow):
    PAGE_DOWNLOADER, PAGE_LIBRARY, PAGE_READING, PAGE_EXPORT, PAGE_READER = range(5)

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        ctx.window = self
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QtGui.QIcon(theme.logo_pixmap(64)))
        self.resize(1360, 880)
        self.setMinimumSize(1100, 680)
        central = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.top = TopBar()
        v.addWidget(self.top)
        h = QtWidgets.QHBoxLayout()
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.sidebar = Sidebar(bool(ctx.settings.get("sidebar_collapsed")))
        h.addWidget(self.sidebar)
        self.stack = QtWidgets.QStackedWidget()
        h.addWidget(self.stack, 1)
        v.addLayout(h, 1)
        self.setCentralWidget(central)
        self.downloader = DownloaderPage(ctx)
        self.library = LibraryPage(ctx)
        self.reading = ReadingPage(ctx)
        from .export_page import ExportPage
        self.export = ExportPage(ctx)
        self.reader = ReaderView(ctx)
        for w in (self.downloader, self.library, self.reading, self.export, self.reader):
            self.stack.addWidget(w)
        self.statusBar().setSizeGripEnabled(True)
        self.top.queue.connect(lambda: self.downloader.set_queue_filter("all"))
        self._prev_page = self.PAGE_LIBRARY
        # wiring
        self.sidebar.navigate.connect(self.go)
        self.top.search.connect(self._top_search)
        self.top.settings.connect(lambda: self.open_settings())
        self.top.queue.connect(lambda: self.go(self.PAGE_DOWNLOADER))
        self.library.open_story.connect(self.open_story)
        self.library.redownload.connect(lambda ids: [ctx.manager.retry(i) for i in ids])
        self.library.refresh_metadata.connect(self.refresh_metadata)
        self.library.check_updates.connect(self.check_updates)
        self.library.find_covers.connect(self.find_covers)
        # stories archived without a cover: look again shortly after start-up
        QtCore.QTimer.singleShot(4000, lambda: self.find_covers(None, quiet=True))
        self.sidebar.collapsed_changed.connect(lambda c: ctx.settings.set("sidebar_collapsed", bool(c)))
        self.library.status_message.connect(lambda t: ctx.status(t))
        self.downloader.open_story.connect(self.open_story)
        self.reading.open_story.connect(self.open_story)
        self.reader.closed.connect(self._reader_closed)
        self.reader.fullscreen_toggled.connect(self._fullscreen)
        self.bridge = Bridge()
        self.bridge.event.connect(self._on_event, Qt.QueuedConnection)
        ctx.manager.add_listener(lambda kind, payload: self.bridge.event.emit(kind, payload))
        ctx.client.challenge_listeners.append(lambda url: self.bridge.event.emit("challenge", {"url": url}))
        self._refresh_timer = QtCore.QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(600)
        self._refresh_timer.timeout.connect(self._refresh)
        self._stats_timer = QtCore.QTimer(self)
        self._stats_timer.setInterval(1500)
        self._stats_timer.timeout.connect(self._update_counts)
        self._stats_timer.start()
        self._challenge_prompted = False
        geo = ctx.settings.get("window_geometry")
        if geo:
            try:
                self.restoreGeometry(QtCore.QByteArray.fromBase64(geo.encode()))
            except Exception:
                pass
        start = self.PAGE_LIBRARY if ctx.db.count_stories(True) else self.PAGE_DOWNLOADER
        self.go(start)
        self._update_counts()
        QShortcutCompat(self)

    # ------------------------------------------------------------ navigation
    def go(self, i: int):
        if self.stack.currentIndex() == self.PAGE_READER and i != self.PAGE_READER:
            self.reader.save_now()
            self.reader.timer.stop()
            self.reader.sid = None
        self.stack.setCurrentIndex(i)
        self.sidebar.set_current(i)
        if i == self.PAGE_READING:
            self.reading.reload()
        elif i == self.PAGE_EXPORT:
            self.export.refresh()
        elif i == self.PAGE_DOWNLOADER:
            self.downloader.refresh_stats()

    def _top_search(self, text: str):
        if self.stack.currentIndex() != self.PAGE_LIBRARY:
            self.go(self.PAGE_LIBRARY)
        self.library.set_search(text)

    def open_story(self, sid: int):
        st = self.ctx.db.get_story(sid)
        if not st or st.get("dl_state") != "done":
            QtWidgets.QMessageBox.information(self, "Not downloaded", "This story has not been downloaded successfully yet.\n\n%s"
                                              % (st.get("dl_error") if st else ""))
            return
        cur = self.stack.currentIndex()
        if cur != self.PAGE_READER:
            self._prev_page = cur
        if not self.reader.open(sid):
            QtWidgets.QMessageBox.warning(self, "Missing file", "The story file is missing on disk. Use 'Download again' to restore it.")
            return
        self.stack.setCurrentIndex(self.PAGE_READER)
        self.sidebar.set_current(-1)

    def _reader_closed(self, sid: int):
        self.go(self._prev_page if self._prev_page != self.PAGE_READER else self.PAGE_LIBRARY)
        self.library.reload()

    def _fullscreen(self, on: bool):
        self.top.setVisible(not on)
        self.sidebar.setVisible(not on)
        self.statusBar().setVisible(not on)
        if on:
            self._was_max = self.isMaximized()
            self.showFullScreen()
        else:
            self.showMaximized() if getattr(self, "_was_max", False) else self.showNormal()

    # --------------------------------------------------------------- events
    def _on_event(self, kind: str, p: Dict[str, Any]):
        if kind == "item":
            self.downloader.on_item(p)
        elif kind == "index":
            self.downloader.on_index(p)
        elif kind == "discovered":
            self.downloader.on_discovered(p)
        elif kind in ("story_done", "library_changed", "cleared"):
            self.schedule_refresh()
        elif kind == "stats":
            self._update_counts()
        elif kind == "paused":
            self.downloader.set_paused(p.get("paused"))
        elif kind == "message":
            self.ctx.status(p.get("text", ""))
        elif kind == "challenge":
            self._challenge()

    def _challenge(self):
        has_browser = self.ctx.browser is not None and self.ctx.browser.available
        self.downloader.show_banner(
            "<b>Fimfiction is asking for a browser check (Cloudflare).</b> "
            + ("<a href='browser'>Open the built-in browser</a>, complete the check, press Done, then use <i>Retry failed</i>."
               if has_browser else "The built-in browser is not available in this build; import cookies under "
               "<a href='settings'>Settings → Account</a> or try again later."))
        if self.ctx.settings.get("fallback_fimfetch", True):
            self.downloader.show_banner(self.downloader.banner.text() + "<br>Affected stories are being fetched from "
                                        "fimfetch.net instead where possible.")
        if has_browser and not self._challenge_prompted and not self.ctx.settings.get("fallback_fimfetch", True):
            self._challenge_prompted = True
            if QtWidgets.QMessageBox.question(self, "Browser check required",
                                              "Fimfiction requires a one-time browser check before downloads can continue.\n\n"
                                              "Open the built-in browser now?") == QtWidgets.QMessageBox.Yes:
                self.open_browser()

    def schedule_refresh(self):
        self._refresh_timer.start()

    def _refresh(self):
        self.library.library_changed()
        self.library.reload_folders()
        self.library.reload()
        if self.stack.currentIndex() == self.PAGE_READING:
            self.reading.reload()
        self._update_counts()

    def _update_counts(self):
        s = self.ctx.db.download_stats()
        q = self.ctx.manager.queue_snapshot()
        self.top.set_counts(s["archived"], q["active"], q["queued"])
        if self.stack.currentIndex() == self.PAGE_DOWNLOADER:
            self.downloader.refresh_stats()

    # -------------------------------------------------------------- dialogs
    def open_settings(self, tab: str = "downloads"):
        d = SettingsDialog(self.ctx, tab, self)
        exec_(d)
        self.ctx.client.reconfigure()
        self.schedule_refresh()

    def open_browser(self, url: str = ""):
        b = self.ctx.browser
        if b is None or not b.available:
            QtWidgets.QMessageBox.information(self, "Browser unavailable", "The embedded browser (QtWebEngine) is not available in this build.")
            return
        from ..authentication.browser import BrowserDialog
        d = BrowserDialog(b, url or self.ctx.client.base_url + "/", self)
        exec_(d)
        self.downloader.show_banner("")
        self.ctx.client.save_cookies()
        self.ctx.status("Browser session updated. Use “Retry failed” to resume blocked downloads.")

    def refresh_metadata(self, ids: List[int]):
        dl = self.ctx.manager.downloader

        def run():
            ok = 0
            for sid in ids:
                try:
                    dl.refresh_metadata(sid)
                    dl.write_metadata_json(sid)
                    ok += 1
                except FetchError as e:
                    log.info("metadata refresh %d failed: %s", sid, e)
                    if e.code == "challenge":
                        self.bridge.event.emit("challenge", {})
                        break
            self.bridge.event.emit("message", {"text": "Metadata refreshed for %d of %d stories" % (ok, len(ids))})
            self.bridge.event.emit("library_changed", {})
        threading.Thread(target=run, name="metadata-refresh", daemon=True).start()
        self.ctx.status("Refreshing metadata for %d stor%s…" % (len(ids), "y" if len(ids) == 1 else "ies"))

    def find_covers(self, ids: Optional[List[int]] = None, quiet: bool = False):
        """Search again for covers of archived stories that have none (background)."""
        dl = self.ctx.manager.downloader
        if ids is not None:
            ids = list(ids)
        elif quiet:      # automatic search at start-up: a few recent stories not searched this week
            ids = self.ctx.db.stories_without_cover(recheck_days=7, limit=25)
        else:
            ids = self.ctx.db.stories_without_cover()
        if not ids:
            if not quiet:
                self.ctx.status("Every archived story already has a cover")
            return

        def run():
            found = 0
            for sid in ids:
                try:
                    if dl.find_cover(sid):
                        found += 1
                except FetchError as e:
                    if e.code == "challenge":
                        break
                except Exception:
                    log.exception("cover search failed for %d", sid)
            theme._cover_cache.clear()
            self.bridge.event.emit("message", {"text": "Cover search: found %d of %d missing cover%s" % (found, len(ids), "" if len(ids) == 1 else "s")})
            self.bridge.event.emit("library_changed", {})
        threading.Thread(target=run, name="cover-search", daemon=True).start()
        if not quiet:
            self.ctx.status("Searching covers for %d stor%s\u2026" % (len(ids), "y" if len(ids) == 1 else "ies"))

    def check_updates(self, ids: List[int]):
        dl = self.ctx.manager.downloader

        def run():
            found, checked = [], 0
            for sid in ids:
                st = self.ctx.db.get_story(sid) or {}
                if st.get("dl_state") != "done":
                    continue
                try:
                    dl.refresh_metadata(sid)
                    checked += 1
                    if (self.ctx.db.get_story(sid) or {}).get("update_available"):
                        found.append(sid)
                except FetchError as e:
                    log.info("update check %d failed: %s", sid, e)
                    if e.code == "challenge":
                        self.bridge.event.emit("challenge", {})
                        break
            msg = "Checked %d stor%s: %s" % (checked, "y" if checked == 1 else "ies",
                                             "%d with new chapters (see Automatic Collections \u2192 Updates available)" % len(found)
                                             if found else "no updates found")
            self.bridge.event.emit("message", {"text": msg})
            self.bridge.event.emit("library_changed", {})
        threading.Thread(target=run, name="update-check", daemon=True).start()
        self.ctx.status("Checking %d stor%s for updates\u2026" % (len(ids), "y" if len(ids) == 1 else "ies"))

    def apply_theme(self, theme_dict=None):
        """Re-apply the saved theme, or preview `theme_dict` live (Custom Theme Editor)."""
        if theme_dict is None:
            theme.set_mode(self.ctx.settings.get("theme", "fimfiction-light"))
        else:
            theme.apply_theme_dict(theme_dict)
        app = QtWidgets.QApplication.instance()
        app.setPalette(theme.palette())
        app.setStyleSheet(theme.stylesheet(float(self.ctx.settings.get("ui_scale", 1.0))))
        self.setWindowIcon(QtGui.QIcon(theme.logo_pixmap(64)))
        self.top.refresh_theme()
        self.sidebar.refresh_icons()
        self.library.reload_folders()
        self.library.view.viewport().update()

    # ---------------------------------------------------------------- close
    def closeEvent(self, e):
        try:
            self.reader.save_now()
            self.ctx.settings.set("sidebar_collapsed", self.sidebar.collapsed, save=False)
            self.ctx.settings.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode(), save=False)
            self.ctx.settings.save()
            self.ctx.manager.shutdown(3)
            self.ctx.client.save_cookies()
        except Exception:
            log.exception("Error during shutdown")
        super().closeEvent(e)


def QShortcutCompat(win: MainWindow):
    from ..qt import QShortcut
    for seq, fn in (("Ctrl+1", lambda: win.go(0)), ("Ctrl+2", lambda: win.go(1)), ("Ctrl+3", lambda: win.go(2)),
                    ("Ctrl+F", lambda: win.top.edit.setFocus()), ("Ctrl+,", lambda: win.open_settings())):
        QShortcut(QtGui.QKeySequence(seq), win).activated.connect(fn)
