"""Integrated HTML reader.

Primary backend: QtWebEngine (Chromium) rendering the original story.html
with injected reader CSS/JS.  Fallback backend (no WebEngine, e.g. legacy
builds): QTextBrowser with a simplified style sheet.

Position is stored as (chapter index, fraction within chapter) so it survives
font/width changes; overall percentage is stored for dashboards.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional

from ..metadata.parser import parse_export
from ..qt import (HAS_WEBENGINE, QWebEnginePage, QWebEngineScript, QWebEngineSettings, QWebEngineView,
                  QShortcut, QtCore, QtGui, QtWidgets, Qt, QSize, QUrl, Signal, exec_)
from ..ui import theme
from ..ui.widgets import tool_button
from .assets import FONTS, READER_JS, THEMES, js_set_css, reader_css, resolve_colors
from .. import themes as _themes

log = logging.getLogger(__name__)


# --------------------------------------------------------------- backends
if HAS_WEBENGINE:
    class _Page(QWebEnginePage):
        def acceptNavigationRequest(self, url, nav_type, is_main_frame):
            if url.scheme() in ("http", "https") and nav_type == QWebEnginePage.NavigationTypeLinkClicked:
                QtGui.QDesktopServices.openUrl(url)
                return False
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)

        def createWindow(self, _type):
            return None

        def javaScriptConsoleMessage(self, level, msg, line, source):
            log.debug("reader js: %s (%s:%s)", msg, source, line)


class WebBackend(QtCore.QObject):
    loaded = Signal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.view = QWebEngineView(parent)
        self.page = _Page(self.view)
        self.view.setPage(self.page)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        st = self.page.settings()
        for attr in ("LocalContentCanAccessFileUrls", "LocalContentCanAccessRemoteUrls"):
            a = getattr(QWebEngineSettings, attr, None) or getattr(getattr(QWebEngineSettings, "WebAttribute", object), attr, None)
            if a is not None:
                st.setAttribute(a, True)  # local story files may show remote images (covers, illustrations)
        sc = QWebEngineScript()
        sc.setName("ffa-reader")
        sc.setSourceCode(READER_JS)
        sc.setInjectionPoint(QWebEngineScript.DocumentReady)
        sc.setWorldId(QWebEngineScript.MainWorld)
        sc.setRunsOnSubFrames(False)
        self.page.scripts().insert(sc)
        self.view.loadFinished.connect(self.loaded)

    def widget(self):
        return self.view

    def load(self, path: str, cover: str = ""):
        self._cover = cover
        self.view.load(QUrl.fromLocalFile(path))

    def show_local_cover(self):
        """The export's cover <img> points at fimfiction.net; show the archived copy instead (works offline)."""
        if getattr(self, "_cover", ""):
            self.run("(function(){var i=document.querySelector('img.cover');if(i&&i.src!==%s)i.src=%s;})()"
                     % ((json.dumps(QUrl.fromLocalFile(self._cover).toString()),) * 2))

    def run(self, js: str, cb: Optional[Callable[[Any], None]] = None):
        if cb is None:
            self.page.runJavaScript(js, 0)
        else:
            self.page.runJavaScript(js, 0, cb)

    def set_css(self, settings):
        self.run(js_set_css(settings))

    def state(self, cb):
        def done(v):
            try:
                cb(json.loads(v) if isinstance(v, str) else None)
            except ValueError:
                cb(None)
        self.run("window.ffa ? window.ffa.state() : null", done)

    def go(self, i: int):
        self.run("window.ffa && window.ffa.go(%d)" % int(i))

    def restore(self, i: int, frac: float):
        self.run("window.ffa && window.ffa.restore(%d, %f)" % (int(i), float(frac)))

    def page_step(self, d: int):
        self.run("window.ffa && window.ffa.page(%d)" % d)

    def set_zoom(self, z: float):
        self.view.setZoomFactor(z)

    def selection(self, cb):
        def done(v):
            try:
                cb(json.loads(v) if v else None)
            except ValueError:
                cb(None)
        self.run("window.ffa ? window.ffa.selection() : ''", done)

    def mark(self, items):
        self.run("window.ffa && window.ffa.mark(%s)" % json.dumps(items))

    def goto_mark(self, mid: int):
        self.run("window.ffa && window.ffa.gotoMark(%d)" % int(mid))


class TextBackend(QtCore.QObject):
    """QTextBrowser fallback when QtWebEngine is unavailable."""
    loaded = Signal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.view = QtWidgets.QTextBrowser(parent)
        self.view.setOpenExternalLinks(True)
        self.view.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.positions: List[int] = [0]
        self.titles: List[str] = []
        self._settings: Dict[str, Any] = {}

    def widget(self):
        return self.view

    def load(self, path: str, cover: str = ""):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            html = f.read()
        self.titles = parse_export(html)["chapters"] or ["Story"]
        if cover:
            url = QUrl.fromLocalFile(cover).toString()
            html = re.sub(r'(<img[^>]*class="cover"[^>]*src=")[^"]*(")', lambda m: m.group(1) + url + m.group(2), html, count=1)
        self.view.setHtml(html)
        self._index()
        QtCore.QTimer.singleShot(0, lambda: self.loaded.emit(True))

    def _index(self):
        doc = self.view.document()
        pos, out = 0, []
        for t in self.titles:
            cur = doc.find(t, pos)
            p = cur.selectionStart() if not cur.isNull() else pos
            out.append(p)
            pos = p + 1
        self.positions = out or [0]

    def set_css(self, s):
        self._settings = dict(s)
        t = resolve_colors(s)
        self.view.setStyleSheet("QTextBrowser { background: %s; color: %s; }" % (t["page_bg"] or t["bg"], t["fg"]))
        f = QtGui.QFont(s.get("font_family", "Georgia"))
        f.setPixelSize(int(s.get("font_size", 19)))
        self.view.document().setDefaultFont(f)
        self.view.document().setDefaultStyleSheet("p { margin-bottom: %dpx; } a { color: %s; } h1 { text-align: center; }"
                                                  % (int(float(s.get("paragraph_spacing", 0.9)) * int(s.get("font_size", 19))), t["link"]))
        w = max(0, (self.view.width() - int(s.get("text_width", 760))) // 2)
        self.view.setViewportMargins(w, 20, w, 20)

    def _top_pos(self) -> int:
        return self.view.cursorForPosition(QtCore.QPoint(5, 5)).position()

    def state(self, cb):
        p = self._top_pos()
        i = 0
        for k, pos in enumerate(self.positions):
            if pos <= p:
                i = k
        start = self.positions[i]
        end = self.positions[i + 1] if i + 1 < len(self.positions) else self.view.document().characterCount()
        sb = self.view.verticalScrollBar()
        pct = 100.0 * sb.value() / sb.maximum() if sb.maximum() else 100.0
        cb({"chapter": i, "count": len(self.positions), "title": self.titles[i] if i < len(self.titles) else "",
            "frac": max(0.0, min(1.0, (p - start) / max(1, end - start))), "y": sb.value(), "percent": pct, "max": sb.maximum()})

    def _scroll_to_pos(self, pos: int):
        c = self.view.textCursor()
        c.setPosition(max(0, min(pos, self.view.document().characterCount() - 1)))
        self.view.setTextCursor(c)
        rect = self.view.cursorRect(c)
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.value() + rect.top() - 10)

    def go(self, i: int):
        i = max(0, min(len(self.positions) - 1, i))
        self._scroll_to_pos(self.positions[i])

    def restore(self, i: int, frac: float):
        if i >= len(self.positions):
            return
        start = self.positions[i]
        end = self.positions[i + 1] if i + 1 < len(self.positions) else self.view.document().characterCount()
        self._scroll_to_pos(int(start + frac * (end - start)))

    def page_step(self, d: int):
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.value() + d * (self.view.viewport().height() - 60))

    def set_zoom(self, z):
        pass

    def selection(self, cb):
        cur = self.view.textCursor()
        text = cur.selectedText().replace("\u2029", " ").strip()
        if not text:
            cb(None)
            return
        p = cur.selectionStart()
        i = 0
        for k, pos in enumerate(self.positions):
            if pos <= p:
                i = k
        start = self.positions[i]
        end = self.positions[i + 1] if i + 1 < len(self.positions) else self.view.document().characterCount()
        cb({"text": text[:3000], "chapter": i, "frac": (p - start) / max(1, end - start)})

    def mark(self, items):
        pass  # highlights are listed in the notes panel; inline marks need QtWebEngine

    def goto_mark(self, mid):
        pass


# ------------------------------------------------------------- settings UI
class ReaderSettingsPopup(QtWidgets.QFrame):
    changed = Signal(dict)

    def __init__(self, settings: dict, parent=None):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("Card")
        self.s = dict(settings)
        lay = QtWidgets.QFormLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setVerticalSpacing(10)
        themes = QtWidgets.QHBoxLayout()
        self.theme_btns = {}
        for key, label in (("light", "Light"), ("sepia", "Sepia"), ("dark", "Dark")):
            b = QtWidgets.QPushButton(label)
            b.setCheckable(True)
            t = THEMES[key]
            b.setStyleSheet("QPushButton { background: %s; color: %s; border: 1px solid %s; border-radius: 5px; padding: 6px 14px; }"
                            "QPushButton:checked { border: 2px solid #3b68af; font-weight: 600; }" % (t["bg"], t["fg"], t["rule"]))
            b.setChecked(self.s.get("theme") == key)
            b.clicked.connect(lambda _=False, k=key: self._theme(k))
            themes.addWidget(b)
            self.theme_btns[key] = b
        lay.addRow("Theme", themes)
        self.custom = QtWidgets.QComboBox()
        self.custom.addItem("Built-in look (above)", "")
        for tid, name in _themes.reader_choices():
            if tid not in THEMES:
                self.custom.addItem(name, tid)
        self.custom.setCurrentIndex(max(0, self.custom.findData(self.s.get("theme"))))
        self.custom.currentIndexChanged.connect(self._custom)
        if self.custom.count() > 1:
            lay.addRow("Custom theme", self.custom)
        self.font = QtWidgets.QComboBox()
        self.font.setEditable(True)
        try:
            fams = set(QtGui.QFontDatabase.families())
        except TypeError:
            fams = set(QtGui.QFontDatabase().families())
        items = [f for f in FONTS if not fams or f in fams] or FONTS
        self.font.addItems(items)
        self.font.setCurrentText(self.s.get("font_family", "Georgia"))
        self.font.currentTextChanged.connect(lambda v: self._set("font_family", v))
        lay.addRow("Font", self.font)
        self.size = self._slider(12, 34, int(self.s.get("font_size", 19)), "font_size", 1, "%d px")
        lay.addRow("Font size", self.size)
        self.lh = self._slider(110, 240, int(float(self.s.get("line_height", 1.6)) * 100), "line_height", 100, "%.2f")
        lay.addRow("Line spacing", self.lh)
        self.ps = self._slider(0, 250, int(float(self.s.get("paragraph_spacing", 0.9)) * 100), "paragraph_spacing", 100, "%.2f em")
        lay.addRow("Paragraph spacing", self.ps)
        self.tw = self._slider(420, 1400, int(self.s.get("text_width", 760)), "text_width", 1, "%d px")
        lay.addRow("Text width", self.tw)
        ind = QtWidgets.QCheckBox("Indent paragraphs")
        ind.setChecked(bool(self.s.get("indent", True)))
        ind.toggled.connect(lambda v: self._set("indent", bool(v)))
        lay.addRow("", ind)

    def _slider(self, lo, hi, val, key, div, fmt):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        sl = QtWidgets.QSlider(Qt.Horizontal)
        sl.setRange(lo, hi)
        sl.setValue(val)
        sl.setMinimumWidth(180)
        lab = QtWidgets.QLabel(fmt % (val / div if div != 1 else val))
        lab.setMinimumWidth(64)

        def ch(v):
            vv = v / float(div) if div != 1 else v
            lab.setText(fmt % vv)
            self._set(key, vv)
        sl.valueChanged.connect(ch)
        h.addWidget(sl, 1)
        h.addWidget(lab)
        return w

    def _theme(self, k):
        for key, b in self.theme_btns.items():
            b.setChecked(key == k)
        self.custom.blockSignals(True)
        self.custom.setCurrentIndex(0)
        self.custom.blockSignals(False)
        self._set("theme", k)

    def _custom(self, i):
        tid = self.custom.itemData(i)
        if not tid:
            return
        for b in self.theme_btns.values():
            b.setChecked(False)
        r = _themes.reader_settings(_themes.get(tid))     # the theme's own typography becomes the starting point
        for k in ("font_family", "font_size", "line_height", "paragraph_spacing", "text_width", "indent"):
            if k in r:
                self.s[k] = r[k]
        self._set("theme", tid)

    def _set(self, k, v):
        self.s[k] = v
        self.changed.emit(dict(self.s))


# ------------------------------------------------------------------ reader
class ReaderView(QtWidgets.QWidget):
    closed = Signal(int)
    fullscreen_toggled = Signal(bool)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.sid: Optional[int] = None
        self.story: Dict[str, Any] = {}
        self.state: Dict[str, Any] = {}
        self._last_saved: Optional[tuple] = None
        self._last_activity = time.monotonic()
        self._unsaved_seconds = 0
        self._last_save_time = 0.0
        self._restoring = False
        self.fullscreen = False
        self.distraction_free = False
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        # ---------------------------------------------------------- toolbar
        self.bar = QtWidgets.QFrame()
        self.bar.setObjectName("ReaderBar")
        bl = QtWidgets.QHBoxLayout(self.bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(4)
        self.back = tool_button("back", "Back to the previous page (Esc)", text="Library")
        self.back.clicked.connect(self.close_reader)
        bl.addWidget(self.back)
        self.toc_btn = tool_button("list", "Contents, bookmarks and notes (Ctrl+T)", checkable=True)
        self.toc_btn.toggled.connect(self._toggle_side)
        bl.addWidget(self.toc_btn)
        bl.addSpacing(6)
        tv = QtWidgets.QVBoxLayout()
        tv.setSpacing(0)
        self.title = QtWidgets.QLabel("")
        self.title.setObjectName("ReaderTitle")
        self.author = QtWidgets.QLabel("")
        self.author.setProperty("muted", True)
        self.author.setStyleSheet("font-size: 11px;")
        tv.addWidget(self.title)
        tv.addWidget(self.author)
        bl.addLayout(tv, 1)
        self.prev = tool_button("chevron-left", "Previous chapter (Ctrl+Left)")
        self.prev.clicked.connect(lambda: self.goto(self.state.get("chapter", 0) - 1))
        bl.addWidget(self.prev)
        self.chapter_box = QtWidgets.QComboBox()
        self.chapter_box.setMinimumContentsLength(18)
        self.chapter_box.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.chapter_box.setMaximumWidth(360)
        self.chapter_box.activated.connect(self.goto)
        bl.addWidget(self.chapter_box)
        self.next = tool_button("chevron-right", "Next chapter (Ctrl+Right)")
        self.next.clicked.connect(lambda: self.goto(self.state.get("chapter", 0) + 1))
        bl.addWidget(self.next)
        bl.addSpacing(10)
        self.bm_btn = tool_button("bookmark", "Bookmark this place (Ctrl+B)")
        self.bm_btn.clicked.connect(self.add_bookmark)
        bl.addWidget(self.bm_btn)
        self.hl_btn = tool_button("edit", "Highlight the selected text, with an optional note (Ctrl+H)")
        self.hl_btn.clicked.connect(self.add_highlight)
        bl.addWidget(self.hl_btn)
        self.aa = tool_button("text", "Typography and theme", text="Aa")
        self.aa.clicked.connect(self._show_settings)
        bl.addWidget(self.aa)
        self.df_btn = tool_button("close", "Distraction-free mode (F10, Esc to leave)")
        self.df_btn.setIcon(theme.icon("reading"))
        self.df_btn.clicked.connect(lambda: self.set_distraction_free(True))
        bl.addWidget(self.df_btn)
        self.fs = tool_button("fullscreen", "Full screen (F11)", checkable=True)
        self.fs.toggled.connect(self.set_fullscreen)
        bl.addWidget(self.fs)
        lay.addWidget(self.bar)
        # ------------------------------------------------------------- body
        body = QtWidgets.QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.side = QtWidgets.QTabWidget()
        self.side.setFixedWidth(300)
        self.side.setVisible(False)
        self.side.setDocumentMode(True)
        self.toc = QtWidgets.QListWidget()
        self.toc.itemClicked.connect(lambda it: self.goto(self.toc.row(it)))
        self.toc.setStyleSheet("QListWidget { border: none; border-radius: 0; } QListWidget::item { padding: 6px; }")
        self.side.addTab(self.toc, "Contents")
        self.notes = QtWidgets.QListWidget()
        self.notes.setWordWrap(True)
        self.notes.setStyleSheet("QListWidget { border: none; border-radius: 0; } QListWidget::item { padding: 6px; border-bottom: 1px solid %s; }"
                                 % theme.colors()["border_soft"])
        self.notes.itemClicked.connect(self._jump_note)
        self.notes.setContextMenuPolicy(Qt.CustomContextMenu)
        self.notes.customContextMenuRequested.connect(self._note_menu)
        self.side.addTab(self.notes, "Bookmarks && notes")
        body.addWidget(self.side)
        self.backend = WebBackend(self) if HAS_WEBENGINE else TextBackend(self)
        self.backend.loaded.connect(self._on_loaded)
        body.addWidget(self.backend.widget(), 1)
        lay.addLayout(body, 1)
        # ----------------------------------------------------------- footer
        self.footer = QtWidgets.QFrame()
        self.footer.setObjectName("ReaderBar")
        fl = QtWidgets.QHBoxLayout(self.footer)
        fl.setContentsMargins(14, 5, 14, 5)
        fl.setSpacing(10)
        self.pos_label = QtWidgets.QLabel("")
        self.pos_label.setProperty("muted", True)
        fl.addWidget(self.pos_label)
        self.ch_progress = QtWidgets.QProgressBar()
        self.ch_progress.setRange(0, 1000)
        self.ch_progress.setFixedWidth(120)
        self.ch_progress.setFixedHeight(5)
        self.ch_progress.setToolTip("Progress through this chapter")
        fl.addWidget(self.ch_progress)
        fl.addStretch(1)
        self.time_label = QtWidgets.QLabel("")
        self.time_label.setProperty("muted", True)
        fl.addWidget(self.time_label)
        fl.addSpacing(16)
        sl = QtWidgets.QLabel("Story")
        sl.setProperty("muted", True)
        fl.addWidget(sl)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFixedWidth(220)
        self.progress.setFixedHeight(6)
        self.progress.setToolTip("Progress through the whole story")
        fl.addWidget(self.progress)
        self.pct_label = QtWidgets.QLabel("0%")
        self.pct_label.setProperty("muted", True)
        self.pct_label.setMinimumWidth(40)
        fl.addWidget(self.pct_label)
        lay.addWidget(self.footer)
        self.df_hint = QtWidgets.QLabel("Distraction-free — press Esc or F10 to show controls", self)
        self.df_hint.setStyleSheet("background: rgba(0,0,0,150); color: white; padding: 6px 12px; border-radius: 6px;")
        self.df_hint.setVisible(False)
        # ---------------------------------------------------------- timers
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)
        for seq, fn in (("Ctrl+Right", lambda: self.goto(self.state.get("chapter", 0) + 1)),
                        ("Ctrl+Left", lambda: self.goto(self.state.get("chapter", 0) - 1)),
                        ("F11", lambda: self.fs.toggle()),
                        ("F10", lambda: self.set_distraction_free(not self.distraction_free)),
                        ("Escape", self._escape),
                        ("Ctrl+T", lambda: self.toc_btn.toggle()),
                        ("Ctrl+B", self.add_bookmark), ("Ctrl+H", self.add_highlight),
                        ("Ctrl+=", lambda: self._bump_font(1)), ("Ctrl++", lambda: self._bump_font(1)),
                        ("Ctrl+-", lambda: self._bump_font(-1)),
                        ("Space", lambda: self.backend.page_step(1)), ("Shift+Space", lambda: self.backend.page_step(-1)),
                        ("PgDown", lambda: self.backend.page_step(1)), ("PgUp", lambda: self.backend.page_step(-1))):
            sc = QShortcut(QtGui.QKeySequence(seq), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

    # ------------------------------------------------------------------ open
    def open(self, sid: int) -> bool:
        self.save_now(force=True)
        st = self.ctx.db.get_story(sid)
        if not st or not st.get("html_path"):
            return False
        path = os.path.join(self.ctx.settings.stories_dir(), st["html_path"])
        if not os.path.isfile(path):
            return False
        self.sid = sid
        self.story = st
        self.state = {}
        self._last_saved = None
        self._unsaved_seconds = 0
        self.ctx.db.mark_opened(sid)
        self.title.setText(elide_label(st.get("title", ""), self.title, 520))
        self.title.setToolTip(st.get("title", ""))
        self.author.setText("by " + (st.get("author") or ""))
        self._fill_chapters(st.get("chapter_titles") or [])
        self.reading = self.ctx.db.get_reading(sid)
        self._restoring = True
        self._session_start = time.monotonic()
        cover = ""
        cp = st.get("cover_path") or ""
        if cp and os.path.dirname(cp) == os.path.dirname(st["html_path"]):
            cover = os.path.join(self.ctx.settings.stories_dir(), cp)
            cover = cover if os.path.isfile(cover) else ""
        self.backend.load(path, cover)
        self.timer.start()
        self._last_activity = time.monotonic()
        self._reload_notes()
        return True

    def _fill_chapters(self, titles):
        self.chapter_box.clear()
        self.toc.clear()
        for i, t in enumerate(titles or ["Story"]):
            self.chapter_box.addItem("%d. %s" % (i + 1, t))
            self.toc.addItem("%d.  %s" % (i + 1, t))

    def _on_loaded(self, ok):
        if not ok or self.sid is None:
            return
        self.backend.set_css(self.ctx.settings.reader())
        if hasattr(self.backend, "show_local_cover"):
            self.backend.show_local_cover()
        r = self.reading
        if r.get("chapter") or r.get("chapter_frac"):
            ch, frac = int(r.get("chapter") or 0), float(r.get("chapter_frac") or 0)
            # restore twice: once immediately, once after fonts/layout settle
            QtCore.QTimer.singleShot(60, lambda: self.backend.restore(ch, frac))
            QtCore.QTimer.singleShot(450, lambda: self.backend.restore(ch, frac))
            QtCore.QTimer.singleShot(700, self._restored)
        else:
            QtCore.QTimer.singleShot(300, self._restored)
        QtCore.QTimer.singleShot(200, self._apply_marks)
        self.backend.widget().setFocus()

    def _restored(self):
        self._restoring = False

    # --------------------------------------------------------------- polling
    def _tick(self):
        if self.sid is None or not self.isVisible():
            return
        self.backend.state(self._on_state)

    def _on_state(self, st):
        if not st or self.sid is None:
            return
        prev = (self.state.get("y"), self.state.get("chapter"))
        self.state = st
        if prev != (st.get("y"), st.get("chapter")):
            self._last_activity = time.monotonic()
        win = self.window()
        if win is not None and win.isActiveWindow() and time.monotonic() - self._last_activity < 120:
            self._unsaved_seconds += 1
        i = int(st.get("chapter", 0))
        if 0 <= i < self.chapter_box.count() and self.chapter_box.currentIndex() != i:
            self.chapter_box.setCurrentIndex(i)
            self.toc.setCurrentRow(i)
        pct = float(st.get("percent", 0))
        frac = float(st.get("frac", 0))
        self.progress.setValue(int(pct * 10))
        self.ch_progress.setValue(int(frac * 1000))
        self.pct_label.setText("%d%%" % int(pct))
        n = max(1, self.chapter_box.count())
        self.pos_label.setText("Chapter %d of %d  ·  %d%% of chapter" % (i + 1, n, int(frac * 100)))
        mins = int((self.reading.get("seconds") or 0) + self._unsaved_seconds) // 60
        self.time_label.setText("%d min read so far" % mins if mins else "")
        self.prev.setEnabled(i > 0)
        self.next.setEnabled(i < n - 1)
        if not self._restoring:
            key = (i, round(frac, 3))
            # write at most every 5 s while scrolling, at once after a jump, and every 30 s for reading time
            now = time.monotonic()
            if (key != self._last_saved and now - self._last_save_time >= 5) or now - self._last_save_time >= 30:
                self.save_now()

    def save_now(self, force: bool = False):
        if self.sid is None or not self.state or (self._restoring and not force):
            return
        if self._restoring:
            return
        st = self.state
        try:
            self.ctx.db.save_progress(self.sid, int(st.get("chapter", 0)), st.get("title", ""), float(st.get("frac", 0)),
                                      float(st.get("percent", 0)), float(st.get("y", 0)), self._unsaved_seconds)
            self.reading["seconds"] = int(self.reading.get("seconds") or 0) + self._unsaved_seconds
            self._last_saved = (int(st.get("chapter", 0)), round(float(st.get("frac", 0)), 3))
            self._unsaved_seconds = 0
            self._last_save_time = time.monotonic()
        except Exception:
            log.exception("Could not save reading progress")

    # ------------------------------------------------------ bookmarks/notes
    def add_bookmark(self):
        if self.sid is None or not self.state:
            return
        st = self.state
        label = "%s — %d%%" % (st.get("title") or "Chapter %d" % (st.get("chapter", 0) + 1), int(float(st.get("frac", 0)) * 100))
        self.ctx.db.add_bookmark(self.sid, "bookmark", int(st.get("chapter", 0)), float(st.get("frac", 0)), text=label)
        self._reload_notes()
        self.ctx.status("Bookmark added: " + label)
        self.side.setCurrentIndex(1)

    def add_highlight(self):
        if self.sid is None:
            return

        def got(sel):
            if not sel or not sel.get("text"):
                self.ctx.status("Select some text in the story first, then press Highlight (Ctrl+H).")
                return
            note, ok = QtWidgets.QInputDialog.getMultiLineText(self, "Highlight", "Optional note for:\n\u201c%s\u201d"
                                                               % sel["text"][:200], "")
            if not ok:
                return
            self.ctx.db.add_bookmark(self.sid, "highlight", int(sel.get("chapter", 0)), float(sel.get("frac", 0)),
                                     text=sel["text"], note=note.strip())
            self._reload_notes()
            self._apply_marks()
            self.side.setCurrentIndex(1)
        self.backend.selection(got)

    def _reload_notes(self):
        self.notes.clear()
        if self.sid is None:
            return
        items = self.ctx.db.bookmarks(self.sid)
        for b in items:
            if b["kind"] == "highlight":
                txt = "\u201c%s\u201d" % (b["text"][:220] + ("\u2026" if len(b["text"]) > 220 else ""))
                head = "Highlight \u00b7 Chapter %d" % (b["chapter"] + 1)
            else:
                txt = b["text"]
                head = "Bookmark"
            body = "%s\n%s" % (head, txt) + ("\n\u270e " + b["note"] if b.get("note") else "")
            it = QtWidgets.QListWidgetItem(theme.icon("edit" if b["kind"] == "highlight" else "bookmark", "link"), body)
            it.setData(Qt.UserRole, b)
            self.notes.addItem(it)
        if not items:
            it = QtWidgets.QListWidgetItem("No bookmarks or notes yet.\n\nCtrl+B bookmarks this place.\nSelect text and press Ctrl+H to highlight it.")
            it.setFlags(Qt.NoItemFlags)
            self.notes.addItem(it)
        self.side.setTabText(1, "Bookmarks && notes (%d)" % len(items) if items else "Bookmarks && notes")

    def _apply_marks(self):
        if self.sid is None:
            return
        hs = [{"id": b["id"], "chapter": b["chapter"], "text": b["text"], "note": b.get("note", "")}
              for b in self.ctx.db.bookmarks(self.sid, "highlight")]
        self.backend.mark(hs)

    def _jump_note(self, it):
        b = it.data(Qt.UserRole)
        if not b:
            return
        if b["kind"] == "highlight" and HAS_WEBENGINE:
            self.backend.goto_mark(b["id"])
        else:
            self.backend.restore(int(b["chapter"]), float(b["chapter_frac"]))
        self._last_activity = time.monotonic()

    def _note_menu(self, pos):
        it = self.notes.itemAt(pos)
        b = it.data(Qt.UserRole) if it else None
        if not b:
            return
        m = QtWidgets.QMenu(self)
        m.addAction("Go to", lambda: self._jump_note(it))
        m.addAction(theme.icon("edit"), "Edit note\u2026", lambda: self._edit_note(b))
        if b["kind"] == "highlight":
            m.addAction("Copy text", lambda: QtWidgets.QApplication.clipboard().setText(b["text"]))
        m.addSeparator()
        m.addAction(theme.icon("trash", "danger"), "Delete", lambda: self._delete_note(b))
        exec_(m, self.notes.viewport().mapToGlobal(pos))

    def _edit_note(self, b):
        note, ok = QtWidgets.QInputDialog.getMultiLineText(self, "Note", "Note:", b.get("note") or "")
        if ok:
            self.ctx.db.update_bookmark_note(b["id"], note.strip())
            self._reload_notes()
            self._apply_marks()

    def _delete_note(self, b):
        self.ctx.db.delete_bookmark(b["id"])
        self._reload_notes()
        self._apply_marks()

    # --------------------------------------------------------------- actions
    def goto(self, i: int):
        n = self.chapter_box.count()
        if n == 0:
            return
        i = max(0, min(n - 1, int(i)))
        self.backend.go(i)
        self.chapter_box.setCurrentIndex(i)
        self._last_activity = time.monotonic()
        self._last_save_time = 0.0       # save promptly after a deliberate jump
        QtCore.QTimer.singleShot(150, self._tick)

    def close_reader(self):
        self.save_now(force=True)
        self.timer.stop()
        if self.distraction_free:
            self.set_distraction_free(False)
        if self.fullscreen:
            self.fs.setChecked(False)
        sid = self.sid
        self.sid = None
        self.closed.emit(sid or 0)

    def _escape(self):
        if self.distraction_free:
            self.set_distraction_free(False)
        elif self.fullscreen:
            self.fs.setChecked(False)
        else:
            self.close_reader()

    def _toggle_side(self, on):
        self.side.setVisible(on and not self.distraction_free)

    def set_fullscreen(self, on: bool):
        self.fullscreen = on
        self.fullscreen_toggled.emit(on)

    def set_distraction_free(self, on: bool):
        self.distraction_free = on
        self.bar.setVisible(not on)
        self.footer.setVisible(not on)
        self.side.setVisible(self.toc_btn.isChecked() and not on)
        if on and not self.fullscreen:
            self.fs.setChecked(True)
        elif not on and self.fullscreen:
            self.fs.setChecked(False)
        if on:
            self.df_hint.adjustSize()
            self.df_hint.move((self.width() - self.df_hint.width()) // 2, 16)
            self.df_hint.raise_()
            self.df_hint.setVisible(True)
            QtCore.QTimer.singleShot(2500, lambda: self.df_hint.setVisible(False))
        else:
            self.df_hint.setVisible(False)
        self.backend.widget().setFocus()

    def _show_settings(self):
        pop = ReaderSettingsPopup(self.ctx.settings.reader(), self)
        pop.changed.connect(self._apply_settings)
        pos = self.aa.mapToGlobal(QtCore.QPoint(0, self.aa.height() + 4))
        pop.adjustSize()
        pop.move(pos.x() - pop.width() + self.aa.width(), pos.y())
        pop.show()

    def _apply_settings(self, s: dict):
        keep = (int(self.state.get("chapter", 0)), float(self.state.get("frac", 0)))
        self.ctx.settings.set_reader(**s)
        self.backend.set_css(self.ctx.settings.reader())
        QtCore.QTimer.singleShot(80, lambda: self.backend.restore(*keep))

    def _bump_font(self, d):
        r = self.ctx.settings.reader()
        r["font_size"] = max(12, min(34, int(r.get("font_size", 19)) + d))
        self._apply_settings(r)

    def apply_reader_settings(self):
        if self.sid is not None:
            self._apply_settings(self.ctx.settings.reader())


def elide_label(text: str, label: QtWidgets.QLabel, width: int) -> str:
    return QtGui.QFontMetrics(label.font()).elidedText(text or "", Qt.ElideRight, width)
