"""Downloader: index-then-choose workflow, statistics, professional queue."""
from __future__ import annotations

import os
import threading
from typing import Any, Dict, List

from ..qt import QtCore, QtGui, QtWidgets, Qt, QSize, QRect, Signal, exec_
from . import theme
from .widgets import StatTile, push, tool_button

SORT_ROLE = Qt.UserRole + 2
STATE_ROLE = Qt.UserRole + 1
QUEUE_COLS = ["", "Story", "Rating", "Words", "Status", "Progress", "Speed", "Details"]
DISC_COLS = ["", "", "Story", "Rating", "Tags", "Words", "Chapters", "In archive"]
STATE_LABEL = {"excluded": "Excluded", "queued": "Waiting", "downloading": "Downloading", "done": "Archived", "failed": "Failed", "stopped": "Stopped"}
QUEUE_FILTERS = [("all", "All items"), ("active", "Downloading"), ("queued", "Waiting"), ("done", "Archived"),
                 ("failed", "Failed"), ("stopped", "Stopped")]


# ============================================================== queue model
class QueueModel(QtCore.QAbstractTableModel):
    def __init__(self, db, root_fn, parent=None):
        super().__init__(parent)
        self.db = db
        self.root_fn = root_fn
        self.rows: List[int] = []
        self.items: Dict[int, Dict[str, Any]] = {}
        self.meta: Dict[int, Dict[str, Any]] = {}

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return len(QUEUE_COLS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal:
            if role == Qt.DisplayRole:
                return QUEUE_COLS[section]
            if role == Qt.TextAlignmentRole and section in (3, 6):
                return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def _meta(self, sid: int, refresh: bool = False) -> Dict[str, Any]:
        if refresh or sid not in self.meta:
            self.meta[sid] = self.db.get_story(sid) or {}
        return self.meta[sid]

    def update_item(self, it: Dict[str, Any]):
        sid = it["id"]
        refresh = it.get("state") in ("done", "failed") or (it.get("phase") == "download" and not self.meta.get(sid, {}).get("title"))
        if sid not in self.items:
            self.beginInsertRows(QtCore.QModelIndex(), len(self.rows), len(self.rows))
            self.rows.append(sid)
            self.items[sid] = dict(it)
            self._meta(sid, True)
            self.endInsertRows()
            return
        self.items[sid].update(it)
        if refresh:
            self._meta(sid, True)
        r = self.rows.index(sid)
        self.dataChanged.emit(self.index(r, 0), self.index(r, len(QUEUE_COLS) - 1))

    def remove_ids(self, ids):
        ids = set(ids)
        self.beginResetModel()
        self.rows = [s for s in self.rows if s not in ids]
        for s in ids:
            self.items.pop(s, None)
        self.endResetModel()

    def remove_finished(self):
        self.remove_ids([s for s in self.rows if self.items[s].get("state") in ("done", "skipped")])

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        sid = self.rows[idx.row()]
        it = self.items[sid]
        m = self._meta(sid)
        col = idx.column()
        c = theme.colors()
        state = it.get("state", "")
        if role == Qt.UserRole:
            return sid
        if role == STATE_ROLE:
            return state
        if role == Qt.DecorationRole and col == 0:
            cover = os.path.join(self.root_fn(), m["cover_path"]) if m.get("cover_path") else ""
            return theme.cover_pixmap(cover, m.get("title") or it.get("title") or "?", 28, 40)
        title = m.get("title") or it.get("title") or "Story %d" % sid
        if role == SORT_ROLE:
            return {1: title.lower(), 2: m.get("rating", ""), 3: int(m.get("words") or 0), 4: state,
                    5: float(it.get("percent") or 0), 6: float(it.get("speed") or 0), 7: it.get("error") or ""}.get(col, self.rows.index(sid))
        if role == Qt.DisplayRole:
            if col == 1:
                a = m.get("author") or it.get("author") or ""
                return title + ("\nby " + a if a else "")
            if col == 2:
                return m.get("rating", "")
            if col == 3:
                return "{:,}".format(m.get("words") or 0) if m.get("words") else ""
            if col == 4:
                return STATE_LABEL.get(state, state.title())
            if col == 5:
                return it.get("percent") or 0.0
            if col == 6:
                sp = it.get("speed") or 0
                return theme.human_bytes(sp) + "/s" if sp and state == "downloading" else ""
            if col == 7:
                phase = it.get("phase") or ""
                if state in ("failed", "stopped") and it.get("error"):
                    return it["error"].splitlines()[0]
                if "retry" in phase:
                    return "%s — %s" % (phase, (it.get("error") or "").splitlines()[0] if it.get("error") else "")
                return phase
        if role == Qt.ForegroundRole:
            if col == 4:
                return QtGui.QColor({"done": c["ok"], "failed": c["danger"], "downloading": c["link"]}.get(state, c["muted"]))
            if col == 7 and state == "failed":
                return QtGui.QColor(c["danger"])
            if col == 7:
                return QtGui.QColor(c["muted"])
            if col == 2 and m.get("rating"):
                return QtGui.QColor(theme.RATING_COLORS.get(m["rating"], c["text"]))
        if role == Qt.FontRole and col == 4:
            f = QtGui.QFont()
            f.setBold(True)
            return f
        if role == Qt.ToolTipRole:
            if col == 7:
                return it.get("error") or it.get("phase")
            if col == 1:
                return (m.get("description") or "")[:400]
        if role == Qt.TextAlignmentRole:
            if col in (3, 6):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None


class QueueFilter(QtCore.QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = "all"
        self.text = ""
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(True)

    def set_state(self, st):
        self.state = st
        (getattr(self, "invalidateRowsFilter", None) or self.invalidateFilter)()

    def set_text(self, t):
        self.text = t.lower().strip()
        (getattr(self, "invalidateRowsFilter", None) or self.invalidateFilter)()

    def filterAcceptsRow(self, row, parent):
        m = self.sourceModel()
        sid = m.rows[row]
        st = m.items[sid].get("state")
        want = {"active": "downloading"}.get(self.state, self.state)
        if self.state != "all" and st != want:
            return False
        if self.text:
            meta = m.meta.get(sid, {})
            hay = " ".join([meta.get("title", ""), meta.get("author", ""), m.items[sid].get("error", ""), str(sid)]).lower()
            return self.text in hay
        return True


class ProgressDelegate(QtWidgets.QStyledItemDelegate):
    def paint(self, p, option, index):
        QtWidgets.QStyledItemDelegate.paint(self, p, option, QtCore.QModelIndex())  # selection background only
        pct = float(index.data() or 0)
        state = index.data(STATE_ROLE)
        c = theme.colors()
        p.save()
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = QtCore.QRectF(option.rect.x() + 8, option.rect.center().y() - 3, option.rect.width() - 58, 7)
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(c["progress_bg"]))
        p.drawRoundedRect(r, 3.5, 3.5)
        if pct > 0:
            col = c["danger"] if state == "failed" else c["muted"] if state == "stopped" else c["ok"] if pct >= 100 else c["accent"]
            p.setBrush(QtGui.QColor(col))
            p.drawRoundedRect(QtCore.QRectF(r.x(), r.y(), max(7.0, r.width() * min(100.0, pct) / 100.0), r.height()), 3.5, 3.5)
        p.setPen(QtGui.QColor(c["muted"]))
        p.drawText(QRect(int(r.right()) + 6, option.rect.y(), 42, option.rect.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   "%d%%" % int(pct))
        p.restore()


# ========================================================= discovered model
class DiscoveredModel(QtCore.QAbstractTableModel):
    def __init__(self, db, root_fn, parent=None):
        super().__init__(parent)
        self.db = db
        self.root_fn = root_fn
        self.ids: List[int] = []
        self.meta: Dict[int, Dict[str, Any]] = {}
        self.checked: set = set()

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.ids)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return len(DISC_COLS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return DISC_COLS[section]
        return None

    blacklist_fn = None

    def _excluded(self, sid):
        return self.blacklist_fn(sid) if self.blacklist_fn else []

    def add(self, ids):
        new = [i for i in ids if i not in self.meta]
        if not new:
            return
        self.beginInsertRows(QtCore.QModelIndex(), len(self.ids), len(self.ids) + len(new) - 1)
        for sid in new:
            self.ids.append(sid)
            m = self.db.get_story(sid) or {"id": sid}
            self.meta[sid] = m
            if m.get("dl_state") != "done" and not self._excluded(sid):
                self.checked.add(sid)
        self.endInsertRows()

    def refresh(self):
        for sid in self.ids:
            self.meta[sid] = self.db.get_story(sid) or self.meta[sid]
        if self.ids:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.ids) - 1, len(DISC_COLS) - 1))

    def clear(self):
        self.beginResetModel()
        self.ids, self.meta, self.checked = [], {}, set()
        self.endResetModel()

    def set_all(self, on: bool, only_new: bool = False):
        self.checked = {s for s in self.ids if on and (not only_new or self.meta[s].get("dl_state") != "done")
                        and not (only_new and self._excluded(s))}
        if self.ids:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.ids) - 1, 0))

    def flags(self, idx):
        f = super().flags(idx)
        if idx.column() == 0:
            f |= Qt.ItemIsUserCheckable
        return f

    def setData(self, idx, value, role=Qt.EditRole):
        if role == Qt.CheckStateRole and idx.column() == 0:
            sid = self.ids[idx.row()]
            on = value in (Qt.Checked, 2, Qt.Checked.value if hasattr(Qt.Checked, "value") else 2)
            (self.checked.add if on else self.checked.discard)(sid)
            self.dataChanged.emit(idx, idx)
            return True
        return False

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        sid = self.ids[idx.row()]
        m = self.meta[sid]
        col = idx.column()
        c = theme.colors()
        if role == Qt.CheckStateRole and col == 0:
            return Qt.Checked if sid in self.checked else Qt.Unchecked
        if role == Qt.UserRole:
            return sid
        if role == Qt.DecorationRole and col == 1:
            cover = os.path.join(self.root_fn(), m["cover_path"]) if m.get("cover_path") else ""
            return theme.cover_pixmap(cover, m.get("title") or "?", 28, 40)
        if role == SORT_ROLE:
            return {2: (m.get("title") or "").lower(), 3: m.get("rating", ""), 5: int(m.get("words") or 0),
                    6: int(m.get("chapters") or 0), 7: m.get("dl_state", "")}.get(col, idx.row())
        if role == Qt.DisplayRole:
            if col == 2:
                return (m.get("title") or "Story %d" % sid) + ("\nby " + m["author"] if m.get("author") else "")
            if col == 3:
                return m.get("rating", "")
            if col == 4:
                return ", ".join((m.get("tags") or [])[:5])
            if col == 5:
                return "{:,}".format(m.get("words") or 0) if m.get("words") else ""
            if col == 6:
                return str(m.get("chapters") or "")
            if col == 7:
                ex = self._excluded(sid)
                if ex and m.get("dl_state") != "done":
                    return "Excluded: " + ", ".join(ex)
                return {"done": "Archived", "failed": "Failed before", "queued": "Queued", "downloading": "Downloading"}.get(
                    m.get("dl_state"), "Not yet")
        if role == Qt.ForegroundRole:
            if col == 3 and m.get("rating"):
                return QtGui.QColor(theme.RATING_COLORS.get(m["rating"], c["text"]))
            if col == 7:
                if self._excluded(sid) and m.get("dl_state") != "done":
                    return QtGui.QColor(c["warn"])
                return QtGui.QColor(c["ok"] if m.get("dl_state") == "done" else c["danger"] if m.get("dl_state") == "failed" else c["muted"])
        if role == Qt.ToolTipRole and col in (2, 4):
            return (m.get("description") or "")[:400] if col == 2 else ", ".join(m.get("tags") or [])
        if role == Qt.TextAlignmentRole and col in (5, 6):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None


def _table(model, proxy=None) -> QtWidgets.QTableView:
    t = QtWidgets.QTableView()
    t.setModel(proxy or model)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(48)
    t.setIconSize(QSize(28, 40))
    t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    t.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setWordWrap(True)
    t.setTextElideMode(Qt.ElideRight)
    t.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
    t.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
    t.setSortingEnabled(True)
    hh = t.horizontalHeader()
    hh.setHighlightSections(False)
    hh.setSortIndicatorShown(True)
    hh.setMinimumSectionSize(28)
    return t


class ClickTile(StatTile):
    clicked = Signal(str)

    def __init__(self, key, label, parent=None):
        super().__init__(label, parent)
        self.key = key
        self.setCursor(Qt.PointingHandCursor)
        self.setProperty("active", False)

    def set_active(self, on):
        self.setProperty("active", bool(on))
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.key)


# ===================================================================== page
class DownloaderPage(QtWidgets.QWidget):
    open_story = Signal(int)
    _meta_done = Signal(list)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Page")
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        body = QtWidgets.QWidget()
        body.setObjectName("Page")
        scroll.setWidget(body)
        lay = QtWidgets.QVBoxLayout(body)
        lay.setContentsMargins(22, 16, 22, 14)
        lay.setSpacing(10)
        t = QtWidgets.QLabel("Downloader")
        t.setObjectName("PageTitle")
        sub = QtWidgets.QLabel("Paste Fimfiction story links, group-folder links or story IDs, one per line. "
                               "Index a folder to review its stories first, or download everything at once.")
        sub.setObjectName("PageSub")
        sub.setWordWrap(True)
        lay.addWidget(t)
        lay.addWidget(sub)
        # ------------------------------------------------------ input panel
        panel = QtWidgets.QFrame()
        panel.setObjectName("Panel")
        pl = QtWidgets.QHBoxLayout(panel)
        pl.setContentsMargins(12, 12, 12, 12)
        pl.setSpacing(12)
        self.input = QtWidgets.QPlainTextEdit()
        self.input.setPlaceholderText("https://www.fimfiction.net/group/198207/folder/80431/one-human-in-equestria\n"
                                      "https://www.fimfiction.net/story/12345/story-title")
        self.input.setFixedHeight(86)
        pl.addWidget(self.input, 1)
        col = QtWidgets.QGridLayout()
        col.setHorizontalSpacing(6)
        col.setVerticalSpacing(6)
        self.index_btn = push("Index", "search")
        self.index_btn.setToolTip("Find every story in the folder(s) without downloading, so you can choose")
        self.index_btn.clicked.connect(self.index_only)
        self.go = push("Download all", "download", primary=True)
        self.go.setToolTip("Index folders and download every story found")
        self.go.clicked.connect(self.submit)
        clear = push("Clear", "close")
        clear.clicked.connect(self.input.clear)
        col.addWidget(self.index_btn, 0, 0)
        col.addWidget(self.go, 0, 1)
        col.addWidget(clear, 1, 0)
        ph = QtWidgets.QHBoxLayout()
        pll = QtWidgets.QLabel("Parallel")
        pll.setProperty("muted", True)
        ph.addWidget(pll)
        self.conc = QtWidgets.QSpinBox()
        self.conc.setRange(1, 8)
        self.conc.setValue(int(ctx.settings.get("concurrency", 2)))
        self.conc.setMinimumWidth(56)
        self.conc.setToolTip("Stories downloaded at the same time")
        self.conc.valueChanged.connect(self._conc)
        ph.addWidget(self.conc)
        col.addLayout(ph, 1, 1)
        pl.addLayout(col)
        lay.addWidget(panel)
        self.banner = QtWidgets.QLabel()
        self.banner.setObjectName("Banner")
        self.banner.setWordWrap(True)
        self.banner.setVisible(False)
        self.banner.setTextFormat(Qt.RichText)
        self.banner.linkActivated.connect(self._banner_link)
        lay.addWidget(self.banner)
        self.index_label = QtWidgets.QLabel("")
        self.index_label.setProperty("muted", True)
        self.index_label.setWordWrap(True)
        self.index_label.setVisible(False)
        lay.addWidget(self.index_label)
        # ------------------------------------------------- discovered panel
        self.disc_panel = QtWidgets.QFrame()
        self.disc_panel.setObjectName("Panel")
        dl = QtWidgets.QVBoxLayout(self.disc_panel)
        dl.setContentsMargins(12, 10, 12, 12)
        dh = QtWidgets.QHBoxLayout()
        self.disc_title = QtWidgets.QLabel("Discovered stories")
        self.disc_title.setObjectName("SectionTitle")
        dh.addWidget(self.disc_title)
        dh.addStretch(1)
        for text, fn in (("Select all", lambda: self.disc.set_all(True)), ("Only new", lambda: self.disc.set_all(True, True)),
                         ("Select none", lambda: self.disc.set_all(False))):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(fn)
            b.clicked.connect(self._update_disc_buttons)
            dh.addWidget(b)
        self.dl_selected = push("Download selected", "download", primary=True)
        self.dl_selected.clicked.connect(self.download_selected)
        dh.addWidget(self.dl_selected)
        hide = tool_button("close", "Hide list")
        hide.clicked.connect(self._clear_discovered)
        dh.addWidget(hide)
        dl.addLayout(dh)
        self.disc = DiscoveredModel(ctx.db, ctx.settings.stories_dir, self)
        self.disc_proxy = QtCore.QSortFilterProxyModel(self)
        self.disc_proxy.setSourceModel(self.disc)
        self.disc_proxy.setSortRole(SORT_ROLE)
        self.disc_table = _table(self.disc, self.disc_proxy)
        self.disc_table.setMinimumHeight(220)
        self.disc_table.setMaximumHeight(340)
        for i, w in enumerate((30, 40, 300, 76, 220, 90, 76, 110)):
            self.disc_table.setColumnWidth(i, w)
        self.disc_table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        self.disc_table.doubleClicked.connect(self._disc_dbl)
        self.disc.blacklist_fn = ctx.manager.blacklisted
        self.disc_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.disc_table.customContextMenuRequested.connect(self._disc_menu)
        self.disc.dataChanged.connect(lambda *_: self._update_disc_buttons())
        self.disc.rowsInserted.connect(lambda *_: self._update_disc_buttons())
        dl.addWidget(self.disc_table)
        self.disc_panel.setVisible(False)
        lay.addWidget(self.disc_panel)
        # ------------------------------------------------------------ stats
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(8)
        self.tiles: Dict[str, ClickTile] = {}
        specs = (("downloaded_all_time", "Downloaded all-time", "all"), ("archived", "Archived stories", "done"),
                 ("failed", "Failed", "failed"), ("success", "Success rate", "all"), ("words", "Words archived", "done"),
                 ("bytes", "Storage used", "done"), ("downloading", "Downloading now", "active"), ("queued", "Waiting in queue", "queued"))
        for i, (key, label, flt) in enumerate(specs):
            tile = ClickTile(flt, label)
            tile.setToolTip("Show “%s” in the queue below" % dict(QUEUE_FILTERS).get(flt, "All"))
            tile.clicked.connect(self.set_queue_filter)
            self.tiles[key] = tile
            grid.addWidget(tile, 0, i)
        lay.addLayout(grid)
        # ------------------------------------------------------------ queue
        tb = QtWidgets.QHBoxLayout()
        tb.setSpacing(6)
        cap = QtWidgets.QLabel("Download queue")
        cap.setObjectName("SectionTitle")
        tb.addWidget(cap)
        tb.addSpacing(10)
        self.qfilter = QtWidgets.QComboBox()
        for k, lab in QUEUE_FILTERS:
            self.qfilter.addItem(lab, k)
        self.qfilter.setMinimumWidth(130)
        self.qfilter.currentIndexChanged.connect(lambda i: self.set_queue_filter(self.qfilter.itemData(i)))
        tb.addWidget(self.qfilter)
        self.qsearch = QtWidgets.QLineEdit()
        self.qsearch.setPlaceholderText("Find in queue\u2026")
        self.qsearch.setClearButtonEnabled(True)
        self.qsearch.setMinimumWidth(170)
        self.qsearch.setMaximumWidth(280)
        tb.addWidget(self.qsearch, 1)
        tb.addStretch(1)
        self.pause_btn = push("Pause", "pause")
        self.stop_btn = push("Stop all", "stop", danger=True)
        tb.addWidget(self.pause_btn)
        tb.addWidget(self.stop_btn)
        lay.addLayout(tb)
        tb2 = QtWidgets.QHBoxLayout()
        tb2.setSpacing(6)
        self.sel_all = QtWidgets.QPushButton("Select all")
        self.retry_sel = push("Retry selected", "retry")
        self.remove_sel = push("Remove selected", "trash")
        self.clear_btn = push("Clear completed", "check")
        for b in (self.sel_all, self.retry_sel, self.remove_sel):
            tb2.addWidget(b)
        tb2.addStretch(1)
        self.queue_count = QtWidgets.QLabel("")
        self.queue_count.setProperty("muted", True)
        tb2.addWidget(self.queue_count)
        tb2.addWidget(self.clear_btn)
        lay.addLayout(tb2)
        self.model = QueueModel(ctx.db, ctx.settings.stories_dir, self)
        self.proxy = QueueFilter(self)
        self.proxy.setSourceModel(self.model)
        self.qsearch.textChanged.connect(lambda t: (self.proxy.set_text(t), self._update_queue_count()))
        self.table = _table(self.model, self.proxy)
        self.table.setItemDelegateForColumn(5, ProgressDelegate(self.table))
        for i, w in enumerate((40, 320, 76, 86, 104, 170, 86, 260)):
            self.table.setColumnWidth(i, w)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        hh.setSectionResizeMode(7, QtWidgets.QHeaderView.Interactive)
        self.table.setMinimumHeight(380)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.doubleClicked.connect(self._dbl)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._show_details())
        lay.addWidget(self.table, 1)
        # details pane (full error text, never stretches the table)
        self.details = QtWidgets.QFrame()
        self.details.setObjectName("DetailPane")
        dlay = QtWidgets.QHBoxLayout(self.details)
        dlay.setContentsMargins(12, 8, 8, 8)
        self.details_text = QtWidgets.QLabel("")
        self.details_text.setWordWrap(True)
        self.details_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        dlay.addWidget(self.details_text, 1)
        self.details_copy = QtWidgets.QPushButton("Copy")
        self.details_copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(self.details_text.text()))
        dlay.addWidget(self.details_copy, 0, Qt.AlignTop)
        self.details.setVisible(False)
        lay.addWidget(self.details)
        self.sel_all.clicked.connect(self.table.selectAll)
        self.retry_sel.clicked.connect(lambda: [ctx.manager.retry(i) for i in self._selected()])
        self.remove_sel.clicked.connect(self._remove_selected)
        self.pause_btn.clicked.connect(self._toggle_pause)
        self.stop_btn.clicked.connect(ctx.manager.stop_all)
        self.clear_btn.clicked.connect(self._clear)
        self._meta_done.connect(lambda ids: (self.disc.refresh(), self.ctx.library_changed()))
        self._update_disc_buttons()
        self.refresh_stats()

    # ------------------------------------------------------------ submit
    def _abs(self, tok: str) -> str:
        return tok if tok.startswith("http") else self.ctx.client.base_url + "/" + tok.lstrip("/")

    def submit(self):
        text = self.input.toPlainText().strip()
        if not text:
            return
        res = self.ctx.manager.submit_text(text)
        msg = []
        if res["folders"]:
            msg.append("indexing %d folder%s" % (res["folders"], "" if res["folders"] == 1 else "s"))
        if res["stories"]:
            msg.append("queued %d stor%s" % (res["stories"], "y" if res["stories"] == 1 else "ies"))
        if res["invalid"]:
            msg.append("%d unrecognised link%s ignored" % (res["invalid"], "" if res["invalid"] == 1 else "s"))
        self.ctx.status("Downloader: " + ", ".join(msg))
        if res["stories"] or res["folders"]:
            self.input.clear()

    def index_only(self):
        stories, listings, bad = self.ctx.manager.parse_input(self.input.toPlainText())
        if not (stories or listings):
            self.ctx.status("Nothing to index — paste Fimfiction folder or story links first")
            return
        self.disc_panel.setVisible(True)
        from ..metadata.parser import classify_url
        for url in listings:
            kind = classify_url(url)[0]
            if kind == "group":
                self.ctx.manager.start_group(self._abs(url), download=False)
            elif kind == "author":
                self.ctx.manager.start_author(self._abs(url), download=False)
            elif kind == "group_folder":
                self.ctx.manager.start_group_folder(self._abs(url), download=False)
            else:
                self.ctx.manager.start_index(self._abs(url), download=False)
        if stories:
            for sid in stories:
                if not self.ctx.db.story_exists(sid):
                    self.ctx.db.upsert_story(sid, {"url": self.ctx.client.base_url + "/story/%d" % sid})
            self.disc.add(stories)
            self._fetch_meta(stories)
        if bad:
            self.ctx.status("%d unrecognised link%s ignored" % (len(bad), "" if len(bad) == 1 else "s"))
        self.input.clear()

    def _fetch_meta(self, ids):
        dl = self.ctx.manager.downloader

        def run():
            for sid in ids:
                st = self.ctx.db.get_story(sid) or {}
                if st.get("dl_state") == "done" and st.get("title"):
                    continue
                try:
                    dl.refresh_metadata(sid)
                except Exception:
                    pass
            self._meta_done.emit(ids)
        threading.Thread(target=run, name="discover-meta", daemon=True).start()

    def on_discovered(self, p):
        if p.get("download"):
            return
        self.disc_panel.setVisible(True)
        self.disc.add(p.get("ids") or [])

    def _disc_menu(self, pos):
        rows = {self.disc_proxy.mapToSource(i).row() for i in self.disc_table.selectionModel().selectedRows()}
        ids = [self.disc.ids[r] for r in sorted(rows)]
        if not ids:
            return
        m = QtWidgets.QMenu(self)
        m.addAction(theme.icon("download"), "Download", lambda: [self.ctx.manager.enqueue(i) for i in ids])
        if any(self.disc._excluded(i) for i in ids):
            m.addAction(theme.icon("download"), "Download anyway (override tag blacklist)",
                        lambda: [self.ctx.manager.enqueue(i, force=True, override=True) for i in ids])
        exec_(m, self.disc_table.viewport().mapToGlobal(pos))

    def download_selected(self):
        ids = [s for s in self.disc.ids if s in self.disc.checked]
        n = ex = 0
        for sid in ids:
            if self.ctx.manager.enqueue(sid, force=self.disc.meta[sid].get("dl_state") == "failed"):
                n += 1
            elif sid in self.ctx.manager.excluded:
                ex += 1
        self.ctx.status("Queued %d stor%s%s" % (n, "y" if n == 1 else "ies",
                        ", %d excluded by the tag blacklist" % ex if ex else ""))
        self.disc.set_all(False)
        self._update_disc_buttons()

    def _update_disc_buttons(self):
        n = len(self.disc.checked)
        self.dl_selected.setText("Download selected (%d)" % n)
        self.dl_selected.setEnabled(n > 0)
        new = sum(1 for s in self.disc.ids if self.disc.meta[s].get("dl_state") != "done")
        self.disc_title.setText("Discovered stories — %d found, %d not yet archived" % (len(self.disc.ids), new))

    def _clear_discovered(self):
        self.disc.clear()
        self.disc_panel.setVisible(False)

    def _disc_dbl(self, idx):
        sid = self.disc_proxy.mapToSource(idx).data(Qt.UserRole) if idx.isValid() else None
        if sid and self.disc.meta[sid].get("dl_state") == "done":
            self.open_story.emit(sid)

    # ------------------------------------------------------------- queue
    def _update_queue_count(self):
        n, shown = self.model.rowCount(), self.proxy.rowCount()
        self.queue_count.setText("%d item%s" % (n, "" if n == 1 else "s") if n == shown else "%d of %d items shown" % (shown, n))

    def set_queue_filter(self, key: str):
        i = self.qfilter.findData(key)
        if i >= 0 and self.qfilter.currentIndex() != i:
            self.qfilter.setCurrentIndex(i)
            return
        self.proxy.set_state(key)
        self._update_queue_count()
        for t in self.tiles.values():
            t.set_active(key != "all" and t.key == key)

    def _conc(self, v):
        self.ctx.settings.set("concurrency", int(v))
        self.ctx.manager.set_concurrency(int(v))

    def _toggle_pause(self):
        m = self.ctx.manager
        m.resume() if m.paused else m.pause()

    def set_paused(self, paused: bool):
        self.pause_btn.setText("Resume" if paused else "Pause")
        self.pause_btn.setIcon(theme.icon("play" if paused else "pause"))

    def _clear(self):
        self.ctx.manager.clear_finished()
        self.model.remove_finished()
        self._show_details()
        self._update_queue_count()

    def _selected(self) -> List[int]:
        return sorted({self.proxy.mapToSource(i).data(Qt.UserRole) for i in self.table.selectionModel().selectedRows()})

    def _remove_selected(self):
        ids = self._selected()
        for sid in ids:
            self.ctx.manager.remove(sid)
        self.model.remove_ids(ids)
        self._show_details()
        self._update_queue_count()

    def _show_details(self):
        ids = self._selected()
        if len(ids) != 1:
            self.details.setVisible(False)
            return
        it = self.model.items.get(ids[0], {})
        m = self.model.meta.get(ids[0], {})
        err = it.get("error") or ""
        if not err:
            self.details.setVisible(False)
            return
        self.details_text.setText("%s (story %d)\n%s" % (m.get("title") or "", ids[0], err))
        self.details.setVisible(True)

    def _menu(self, pos):
        ids = self._selected()
        if not ids:
            return
        m = QtWidgets.QMenu(self)
        m.addAction(theme.icon("retry"), "Retry / download again", lambda: [self.ctx.manager.retry(i) for i in ids])
        if any(self.model.items[i].get("state") == "excluded" for i in ids):
            m.addAction(theme.icon("download"), "Download anyway (override tag blacklist)",
                        lambda: [self.ctx.manager.enqueue(i, force=True, override=True) for i in ids])
        m.addAction(theme.icon("stop"), "Stop", lambda: [self.ctx.manager.cancel(i) for i in ids])
        m.addAction(theme.icon("trash"), "Remove from queue", self._remove_selected)
        if len(ids) == 1 and self.model.items[ids[0]].get("state") == "done":
            m.addAction(theme.icon("reading"), "Read", lambda: self.open_story.emit(ids[0]))
        err = self.model.items[ids[0]].get("error")
        if err:
            m.addAction(theme.icon("info"), "Copy error message", lambda: QtWidgets.QApplication.clipboard().setText(err))
        exec_(m, self.table.viewport().mapToGlobal(pos))

    def _dbl(self, idx):
        sid = self.proxy.mapToSource(idx).data(Qt.UserRole)
        if self.model.items[sid].get("state") == "done":
            self.open_story.emit(sid)

    def _banner_link(self, link):
        if link == "browser":
            self.ctx.open_browser()
        elif link == "settings":
            self.ctx.open_settings("account")

    def show_banner(self, html: str):
        self.banner.setText(html)
        self.banner.setVisible(bool(html))

    # ------------------------------------------------------------ events
    def on_item(self, it: Dict[str, Any]):
        self.model.update_item(it)
        self._update_queue_count()
        if it.get("state") in ("done", "failed") and it["id"] in self.disc.meta:
            self.disc.meta[it["id"]] = self.ctx.db.get_story(it["id"]) or self.disc.meta[it["id"]]
            self._update_disc_buttons()
        if len(self._selected()) == 1 and self._selected()[0] == it["id"]:
            self._show_details()

    def on_index(self, info: Dict[str, Any]):
        parts = []
        for j in list(self.ctx.manager.index_jobs.values())[-4:]:
            name = j.get("title") or j["url"]
            if j.get("group"):
                q = self.ctx.manager.queue_snapshot()
                state = {"indexing": "Indexing group", "done": "Indexed group", "failed": "Group failed",
                         "stopped": "Group stopped", "incomplete": "Group index INCOMPLETE"}.get(j["state"], j["state"])
                line = "%s \u201c%s\u201d \u2014 folders %d/%d, %d stories found, %d already archived" % (
                    state, name, j.get("folders_done", 0), j.get("folders_found", 0), j.get("found", 0), j.get("already", 0))
                if j.get("removed_folders"):
                    line += ", %d folder(s) no longer on Fimfiction (kept)" % j["removed_folders"]
                if j.get("failed_folders"):
                    line += "; not indexed: " + ", ".join(f["name"] or str(f["id"]) for f in j["failed_folders"])
                if j.get("queued_new") is not None and j["state"] == "done":
                    line += "; queued %d new, %d excluded" % (j.get("queued_new", 0), j.get("excluded", 0))
                if j["state"] in ("failed", "incomplete") and j.get("error"):
                    line += ": " + j["error"]
                parts.append(line + "  \u00b7  queue: %d downloading, %d waiting" % (q["active"], q["queued"]))
                continue
            if j["state"] == "indexing":
                parts.append("Indexing “%s” — page %d, %d stories found…" % (name, j.get("pages", 0), j.get("found", 0)))
            elif j["state"] == "done":
                parts.append("Indexed “%s” — %d stories on %d page%s." % (name, j.get("found", 0), j.get("pages", 0),
                                                                              "" if j.get("pages") == 1 else "s"))
            elif j["state"] == "failed":
                parts.append("Indexing “%s” failed: %s" % (name, j.get("error")))
            elif j["state"] == "stopped":
                parts.append("Indexing “%s” stopped." % name)
        self.index_label.setText("\n".join(parts))
        self.index_label.setVisible(bool(parts))
        if info.get("state") == "done":
            self.disc.refresh()
            self._update_disc_buttons()

    def refresh_stats(self):
        s = self.ctx.db.download_stats()
        q = self.ctx.manager.queue_snapshot()
        self.tiles["downloaded_all_time"].set("{:,}".format(s["downloaded_all_time"]))
        self.tiles["archived"].set("{:,}".format(s["archived"]))
        self.tiles["failed"].set("{:,}".format(s["failed"]))
        done, failed = s["downloaded_all_time"], s["failures_all_time"]
        self.tiles["success"].set("%d%%" % round(100.0 * done / (done + failed)) if done + failed else "—")
        self.tiles["success"].setToolTip("%d archived vs %d failed attempts over the archive's lifetime" % (done, failed))
        self.tiles["words"].set(theme.human_words(s["words"]))
        self.tiles["words"].setToolTip("{:,} words".format(s["words"]))
        self.tiles["bytes"].set(theme.human_bytes(s["bytes"]))
        self.tiles["downloading"].set(str(q["active"]))
        self.tiles["queued"].set(str(q["queued"]))
