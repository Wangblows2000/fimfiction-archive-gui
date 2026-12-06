"""Library: Fimfiction-style story browsing with three view modes, folder tree,
automatic collections, right-hand filter panel with active-filter chips."""
from __future__ import annotations

import json
import os
import random
from typing import Any, Dict, List, Optional

from ..database.db import SMART, SORT_LABELS
from ..qt import QtCore, QtGui, QtWidgets, Qt, QSize, QRect, Signal, exec_
from . import theme
from .widgets import FlowLayout, draw_pill, elide, push, text_width, tool_button

MIME = "application/x-ffa-story-ids"
ROLE_STORY = Qt.UserRole + 1
ROLE_KEY = Qt.UserRole + 2          # folder tree: ("all"|"smart"|"folder", value)
VIEW_MODES = ("detailed", "grid", "compact")
READ_LABELS = {"unread": "Unread", "want": "Want to read", "reading": "Reading", "finished": "Finished"}


# ===================================================================== model
class StoryModel(QtCore.QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.stories: List[Dict[str, Any]] = []
        self._n = 0

    def set_stories(self, stories):
        self.beginResetModel()
        self.stories = stories
        self._n = len(stories)          # Qt asks for rowCount once per item while laying out a view
        self.endResetModel()

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else self._n

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        s = self.stories[idx.row()]
        if role == ROLE_STORY:
            return s
        if role == Qt.DisplayRole:
            return s.get("title", "")
        if role == Qt.ToolTipRole:
            d = (s.get("short_description") or s.get("description") or "")[:300]
            return "<b>%s</b><br>by %s<br><br>%s" % (_esc(s.get("title", "")), _esc(s.get("author", "")), _esc(d))
        return None

    def flags(self, idx):
        f = super().flags(idx)
        return f | Qt.ItemIsDragEnabled if idx.isValid() else f

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, idxs):
        md = QtCore.QMimeData()
        ids = sorted({self.stories[i.row()]["id"] for i in idxs})
        md.setData(MIME, QtCore.QByteArray(json.dumps(ids).encode()))
        md.setText("\n".join(self.stories[i.row()].get("title", "") for i in idxs))
        return md

    def supportedDragActions(self):
        return Qt.CopyAction | Qt.MoveAction


def _esc(t: str) -> str:
    return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ================================================================== delegate
class CardDelegate(QtWidgets.QStyledItemDelegate):
    """Paints stories in three modes: detailed (Fimfiction story box), grid, compact."""
    DETAIL_H = 196
    COMPACT_H = 58
    GRID_W, GRID_H = 172, 318

    def __init__(self, root_fn, parent=None):
        super().__init__(parent)
        self.root_fn = root_fn
        self.mode = "detailed"

    def sizeHint(self, option, index):
        if self.mode == "grid":
            return QSize(self.GRID_W, self.GRID_H)
        return QSize(400, self.COMPACT_H if self.mode == "compact" else self.DETAIL_H)

    # ------------------------------------------------------------ helpers
    def _cover(self, s, w, h):
        cover = os.path.join(self.root_fn(), s["cover_path"]) if s.get("cover_path") else ""
        return theme.cover_pixmap(cover, s.get("title", ""), w, h, async_=True)

    @staticmethod
    def _font(base, px=None, bold=False, family=None):
        f = QtGui.QFont(base)
        if family:
            f.setFamily(family)
        if px:
            f.setPixelSize(px)
        f.setBold(bold)
        return f

    def _rating_badge(self, p, x, y, rating, base, size=18):
        if not rating:
            return x
        col = QtGui.QColor(theme.RATING_COLORS.get(rating, "#888"))
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QtCore.QRectF(x, y, size, size), 3, 3)
        p.setFont(self._font(base, int(size * 0.62), True))
        p.setPen(QtGui.QColor("#fff"))
        p.drawText(QRect(int(x), int(y), size, size), Qt.AlignCenter, rating[:1])
        return x + size + 8

    def _pill(self, p, right, y, text, color, base, h=18):
        f = self._font(base, 11, True)
        w = text_width(QtGui.QFontMetrics(f), text) + 16
        p.setBrush(QtGui.QColor(color))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QtCore.QRectF(right - w, y, w, h), h / 2, h / 2)
        p.setFont(f)
        p.setPen(QtGui.QColor("#fff"))
        p.drawText(QRect(int(right - w), int(y), int(w), h), Qt.AlignCenter, text)
        return right - w - 6

    def _progress(self, p, x, y, w, pct, finished, h=6):
        c = theme.colors()
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(c["progress_bg"]))
        p.drawRoundedRect(QtCore.QRectF(x, y, w, h), h / 2, h / 2)
        if pct > 0:
            p.setBrush(QtGui.QColor(c["ok"] if finished else c["accent"]))
            p.drawRoundedRect(QtCore.QRectF(x, y, max(h, w * min(100.0, pct) / 100.0), h), h / 2, h / 2)

    def _bg(self, p, r, option, radius=5):
        c = theme.colors()
        selected = bool(option.state & QtWidgets.QStyle.State_Selected)
        hover = bool(option.state & QtWidgets.QStyle.State_MouseOver)
        p.setPen(QtGui.QPen(QtGui.QColor(c["link"] if selected else (c["shadow"] if hover else c["border"])), 1.5 if selected else 1))
        p.setBrush(QtGui.QColor(c["select"] if selected else c["card"]))
        p.drawRoundedRect(QtCore.QRectF(r), radius, radius)
        return selected, hover

    # -------------------------------------------------------------- paint
    def paint(self, p: QtGui.QPainter, option, index):
        s = index.data(ROLE_STORY)
        if not s:
            return
        p.save()
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setRenderHint(QtGui.QPainter.TextAntialiasing)
        base = QtGui.QFont(option.font)
        if base.pixelSize() <= 0:
            base.setPixelSize(13)
        {"grid": self._paint_grid, "compact": self._paint_compact}.get(self.mode, self._paint_detailed)(p, option, s, base)
        p.restore()

    def _paint_detailed(self, p, option, s, base):
        c = theme.colors()
        r = option.rect.adjusted(8, 5, -12, -5)
        selected, _ = self._bg(p, r, option)
        # header band (title row) like Fimfiction's story box
        hb = QtCore.QRectF(r.x() + 1, r.y() + 1, r.width() - 2, 36)
        path = QtGui.QPainterPath()
        path.addRoundedRect(hb, 4, 4)
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(c["select"] if selected else c["card_head"]))
        p.drawPath(path)
        p.fillRect(QtCore.QRectF(hb.x(), hb.bottom() - 4, hb.width(), 4), QtGui.QColor(c["select"] if selected else c["card_head"]))
        p.setPen(QtGui.QPen(QtGui.QColor(c["border_soft"]), 1))
        p.drawLine(int(hb.left()), int(hb.bottom()), int(hb.right()), int(hb.bottom()))
        x = self._rating_badge(p, r.x() + 12, r.y() + 10, s.get("rating"), base)
        right = r.right() - 12
        if s.get("status"):
            right = self._pill(p, right, r.y() + 10, s["status"], theme.STATUS_COLORS.get(s["status"], "#888"), base)
        if s.get("update_available"):
            right = self._pill(p, right, r.y() + 10, "New chapters", c["link"], base)
        if s.get("source") == "fimfetch":
            right = self._pill(p, right, r.y() + 10, "fimfetch copy", c["muted"], base)
        dl = s.get("dl_state")
        if dl and dl != "done":
            lab = {"failed": "download failed", "queued": "queued", "downloading": "downloading",
                   "pending": "not downloaded", "stopped": "stopped"}.get(dl, dl)
            right = self._pill(p, right, r.y() + 10, lab, c["danger"] if dl == "failed" else c["muted"], base)
        if s.get("favourite"):
            p.setFont(self._font(base, 16, True))
            p.setPen(QtGui.QColor("#e0a526"))
            p.drawText(QRect(int(right - 20), r.y() + 1, 20, 36), Qt.AlignCenter, "★")
            right -= 26
        tf = self._font(base, 17, True)
        af = self._font(base, 13)
        author = "by " + (s.get("author") or "unknown author")
        aw = min(text_width(QtGui.QFontMetrics(af), author) + 4, 240)
        title = elide(s.get("title", ""), tf, max(60, right - x - aw - 16))
        tw = text_width(QtGui.QFontMetrics(tf), title) + 2
        p.setFont(tf)
        p.setPen(QtGui.QColor(c["link"]))
        p.drawText(QRect(x, r.y() + 1, tw + 2, 36), Qt.AlignVCenter | Qt.AlignLeft, title)
        p.setFont(af)
        p.setPen(QtGui.QColor(c["muted"]))
        p.drawText(QRect(x + tw + 10, r.y() + 1, aw + 8, 36), Qt.AlignVCenter | Qt.AlignLeft, elide(author, af, aw + 6))
        # cover
        top = r.y() + 48
        ch = r.bottom() - top - 11
        cw = int(ch / theme.COVER_RATIO)
        p.drawPixmap(QRect(r.x() + 12, top, cw, ch), self._cover(s, cw, ch))
        # body: description -> tags -> stats -> reading status
        bx = r.x() + 12 + cw + 16
        maxx = r.right() - 14
        df = self._font(base, 13)
        fm = QtGui.QFontMetrics(df)
        desc = s.get("short_description") or s.get("description") or "No description."
        p.setFont(df)
        p.setPen(QtGui.QColor(c["text"]))
        p.drawText(QRect(bx, top - 2, maxx - bx, fm.lineSpacing() * 3 + 2), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap,
                   _wrap(desc, df, maxx - bx, 3))
        y = top + fm.lineSpacing() * 3 + 8
        pf = self._font(base, 11, True)
        tx = bx
        chars, series, warnings = set(s.get("characters") or []), set(s.get("series") or []), set(s.get("warnings") or [])
        genres = s.get("genres") or []
        tags = genres + [t for t in (s.get("tags") or []) if t not in set(genres)]
        for t in tags:
            kind = "character" if t in chars else "series" if t in series else "warning" if t in warnings else "genre"
            nx = draw_pill(p, tx, y, t, theme.tag_color(t, kind), pf, maxx)
            if nx < 0:
                break
            tx = nx
        # stats line
        sy = r.bottom() - 46
        mf = self._font(base, 12)
        p.setFont(mf)
        p.setPen(QtGui.QColor(c["muted"]))
        bits = ["{:,} words".format(int(s.get("words") or 0))]
        if s.get("chapters"):
            bits.append("%d chapter%s" % (s["chapters"], "" if s["chapters"] == 1 else "s"))
        if s.get("updated") and s.get("updated")[:10] != (s.get("published") or "")[:10]:
            bits.append("updated " + theme.human_date(s["updated"]))
        elif s.get("published"):
            bits.append("published " + theme.human_date(s["published"]))
        if s.get("likes"):
            bits.append("▲ {:,}".format(s["likes"]))
        if s.get("date_downloaded"):
            bits.append("archived " + theme.human_date(s["date_downloaded"]))
        p.drawText(QRect(bx, sy, maxx - bx, 18), Qt.AlignLeft | Qt.AlignVCenter, elide("   ·   ".join(bits), mf, maxx - bx))
        # reading status
        py_ = r.bottom() - 24
        pct = float(s.get("percent") or 0)
        rs = s.get("read_status") or "unread"
        bw = min(240, max(80, maxx - bx - 260))
        if pct > 0 or rs in ("reading", "finished"):
            self._progress(p, bx, py_ + 6, bw, pct, rs == "finished")
        else:
            bw = -12
        lab = READER_STATUS(rs, pct, s)
        p.setFont(self._font(base, 12, rs in ("reading", "finished")))
        p.setPen(QtGui.QColor(c["ok"] if rs == "finished" else c["link"] if rs == "reading" else c["muted"]))
        p.drawText(QRect(bx + bw + 12, py_, maxx - bx - bw - 12, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   elide(lab, p.font(), maxx - bx - bw - 12))

    def _paint_grid(self, p, option, s, base):
        c = theme.colors()
        r = option.rect.adjusted(6, 6, -6, -6)
        selected = bool(option.state & QtWidgets.QStyle.State_Selected)
        hover = bool(option.state & QtWidgets.QStyle.State_MouseOver)
        if selected or hover:
            p.setPen(QtGui.QPen(QtGui.QColor(c["link"] if selected else c["border"]), 1.2))
            p.setBrush(QtGui.QColor(c["select"] if selected else c["hover"]))
            p.drawRoundedRect(QtCore.QRectF(r), 6, 6)
        cw = r.width() - 16
        ch = int(cw * theme.COVER_RATIO)
        cx, cy = r.x() + 8, r.y() + 8
        # soft shadow
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(0, 0, 0, 28))
        p.drawRoundedRect(QtCore.QRectF(cx + 2, cy + 3, cw, ch), 5, 5)
        p.drawPixmap(QRect(cx, cy, cw, ch), self._cover(s, cw, ch))
        if s.get("rating"):
            self._rating_badge(p, cx + 6, cy + 6, s["rating"], base, 18)
        if s.get("favourite"):
            p.setFont(self._font(base, 16, True))
            p.setPen(QtGui.QColor("#e0a526"))
            p.drawText(QRect(cx + cw - 24, cy + 2, 22, 22), Qt.AlignCenter, "★")
        if s.get("update_available"):
            self._pill(p, cx + cw - 4, cy + ch - 24, "New", c["link"], base)
        y = cy + ch + 8
        tf = self._font(base, 13, True)
        p.setFont(tf)
        p.setPen(QtGui.QColor(c["link"]))
        p.drawText(QRect(cx, y, cw, 36), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, _wrap(s.get("title", ""), tf, cw, 2))
        y += 38
        mf = self._font(base, 12)
        p.setFont(mf)
        p.setPen(QtGui.QColor(c["muted"]))
        p.drawText(QRect(cx, y, cw, 16), Qt.AlignLeft | Qt.AlignVCenter, elide(s.get("author", ""), mf, cw))
        y += 18
        meta = "%s words" % theme.human_words(s.get("words") or 0)
        if s.get("status"):
            meta += " · " + s["status"]
        p.drawText(QRect(cx, y, cw, 16), Qt.AlignLeft | Qt.AlignVCenter, elide(meta, mf, cw))
        pct = float(s.get("percent") or 0)
        if pct > 0 or s.get("read_status") in ("reading", "finished"):
            self._progress(p, cx, y + 22, cw, pct, s.get("read_status") == "finished", 4)

    def _paint_compact(self, p, option, s, base):
        c = theme.colors()
        r = option.rect.adjusted(8, 2, -12, -2)
        selected = bool(option.state & QtWidgets.QStyle.State_Selected)
        hover = bool(option.state & QtWidgets.QStyle.State_MouseOver)
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(c["select"] if selected else c["hover"] if hover else c["card"]))
        p.drawRoundedRect(QtCore.QRectF(r), 4, 4)
        p.setPen(QtGui.QPen(QtGui.QColor(c["border_soft"]), 1))
        p.drawLine(r.left() + 4, r.bottom(), r.right() - 4, r.bottom())
        th = r.height() - 10
        tw_ = int(th / theme.COVER_RATIO)
        p.drawPixmap(QRect(r.x() + 6, r.y() + 5, tw_, th), self._cover(s, tw_, th))
        x = r.x() + 6 + tw_ + 12
        x = self._rating_badge(p, x, r.center().y() - 8, s.get("rating"), base, 16)
        # right-hand columns (fixed widths so rows line up)
        cols = [(70, theme.human_words(s.get("words") or 0) + " w"), (60, "%d ch" % (s.get("chapters") or 0)),
                (86, s.get("status") or "")]
        right = r.right() - 10
        pct = float(s.get("percent") or 0)
        self._progress(p, right - 90, r.center().y() - 2, 60, pct, s.get("read_status") == "finished", 4)
        mf = self._font(base, 12)
        p.setFont(mf)
        p.setPen(QtGui.QColor(c["muted"]))
        p.drawText(QRect(right - 26, r.y(), 30, r.height()), Qt.AlignVCenter | Qt.AlignRight, "%d%%" % round(pct))
        right -= 104
        for w, txt in reversed(cols):
            col = QtGui.QColor(theme.STATUS_COLORS.get(txt, c["muted"])) if w == 86 else QtGui.QColor(c["muted"])
            p.setPen(col)
            p.drawText(QRect(right - w, r.y(), w, r.height()), Qt.AlignVCenter | Qt.AlignRight, txt)
            right -= w + 8
        avail = right - x - 10
        tf = self._font(base, 13, True)
        title = elide(s.get("title", ""), tf, int(avail * 0.62))
        p.setFont(tf)
        p.setPen(QtGui.QColor(c["link"]))
        tw = text_width(QtGui.QFontMetrics(tf), title)
        p.drawText(QRect(x, r.y(), tw + 4, r.height()), Qt.AlignVCenter | Qt.AlignLeft, title)
        p.setFont(mf)
        p.setPen(QtGui.QColor(c["muted"]))
        extra = ("  ★" if s.get("favourite") else "")
        p.drawText(QRect(x + tw + 10, r.y(), max(10, avail - tw - 10), r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   elide("by " + (s.get("author") or "") + extra, mf, max(10, avail - tw - 10)))


def READER_STATUS(rs: str, pct: float, s: Dict[str, Any]) -> str:
    if rs == "finished":
        return "Finished"
    if rs == "reading" or pct > 0:
        ch = s.get("read_chapter_title") or ""
        return "%d%% read" % round(pct) + (" · " + ch if ch else "")
    if rs == "want":
        return "Want to read"
    return "Unread"


def _wrap(text: str, font, width: int, lines: int) -> str:
    fm = QtGui.QFontMetrics(font)
    words = (text or "").split()
    out, cur, i = [], "", 0
    while i < len(words):
        t = (cur + " " + words[i]).strip()
        if text_width(fm, t) <= width or not cur:
            cur = t
            i += 1
            continue
        out.append(cur)
        cur = ""
        if len(out) == lines:
            break
    if cur and len(out) < lines:
        out.append(cur)
    if i < len(words) and out:
        out[-1] = fm.elidedText(out[-1] + " " + " ".join(words[i:i + 3]), Qt.ElideRight, width)
    return "\n".join(fm.elidedText(l, Qt.ElideRight, width) for l in out)


# ================================================================ folder tree
class FolderTree(QtWidgets.QTreeWidget):
    stories_dropped = Signal(int, list, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("FolderTree")
        self.setHeaderHidden(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DropOnly)
        self.setIndentation(14)
        self.setIconSize(QSize(17, 17))
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.setAnimated(True)

    def _folder_at(self, pos):
        it = self.itemAt(pos)
        if it is None:
            return None
        key = it.data(0, ROLE_KEY)
        return key[1] if key and key[0] == "folder" else None

    def dragEnterEvent(self, e):
        e.acceptProposedAction() if e.mimeData().hasFormat(MIME) else e.ignore()

    def dragMoveEvent(self, e):
        pos = e.position().toPoint() if hasattr(e, "position") else e.pos()
        if e.mimeData().hasFormat(MIME) and self._folder_at(pos):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        pos = e.position().toPoint() if hasattr(e, "position") else e.pos()
        fid = self._folder_at(pos)
        if not fid:
            e.ignore()
            return
        ids = json.loads(bytes(e.mimeData().data(MIME)).decode())
        mods = e.modifiers() if hasattr(e, "modifiers") else e.keyboardModifiers()
        self.stories_dropped.emit(fid, ids, bool(mods & Qt.ShiftModifier))
        e.acceptProposedAction()


# ================================================================ filter panel
class FilterPanel(QtWidgets.QFrame):
    changed = Signal()
    close_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("FilterPanel")
        self.setFixedWidth(300)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        head = QtWidgets.QHBoxLayout()
        head.setContentsMargins(14, 12, 8, 6)
        t = QtWidgets.QLabel("Filters")
        t.setObjectName("SectionTitle")
        head.addWidget(t)
        head.addStretch(1)
        clr = QtWidgets.QPushButton("Clear all")
        clr.clicked.connect(self.clear)
        head.addWidget(clr)
        x = tool_button("close", "Close filters")
        x.clicked.connect(self.close_requested)
        head.addWidget(x)
        outer.addLayout(head)
        sa = QtWidgets.QScrollArea()
        sa.setWidgetResizable(True)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(sa, 1)
        body = QtWidgets.QWidget()
        sa.setWidget(body)
        self.lay = QtWidgets.QVBoxLayout(body)
        self.lay.setContentsMargins(14, 4, 14, 14)
        self.lay.setSpacing(6)
        self.rating = self._checks("Rating", [("Everyone", "Everyone"), ("Teen", "Teen"), ("Mature", "Mature")], cols=3)
        self.completion = self._checks("Completion", [("Complete", "Complete"), ("Incomplete", "Incomplete"),
                                                      ("On Hiatus", "On hiatus"), ("Cancelled", "Cancelled")], cols=2)
        self.read = self._checks("Reading status", [("unread", "Unread"), ("reading", "In progress"),
                                                   ("finished", "Finished"), ("want", "Want to read")], cols=2)
        self.genre = self._combo("Genre", "Any genre")
        self.tag = self._combo("Tag", "Any tag")
        self.character = self._combo("Character", "Any character")
        self._cap("Author")
        self.author = QtWidgets.QLineEdit()
        self.author.setPlaceholderText("Any author")
        self.author.setClearButtonEnabled(True)
        self.author.textChanged.connect(self.changed)
        self.lay.addWidget(self.author)
        self.min_words, self.max_words = self._range("Word count", 10000000, 5000, "words")
        self.min_ch, self.max_ch = self._range("Chapter count", 5000, 1, "chapters")
        self._cap("Downloaded")
        h = QtWidgets.QHBoxLayout()
        self.after = self._date()
        self.before = self._date()
        h.addWidget(self.after)
        h.addWidget(QtWidgets.QLabel("to"))
        h.addWidget(self.before)
        self.lay.addLayout(h)
        self._cap("Other")
        self.fav = QtWidgets.QCheckBox("Favourites only")
        self.updates = QtWidgets.QCheckBox("Updates available")
        self.include_pending = QtWidgets.QCheckBox("Include stories not downloaded yet")
        for cb in (self.fav, self.updates, self.include_pending):
            cb.toggled.connect(self.changed)
            self.lay.addWidget(cb)
        self.lay.addStretch(1)

    def _cap(self, text):
        l = QtWidgets.QLabel(text.upper())
        l.setStyleSheet("font-size: 11px; font-weight: 600; color: %s; padding-top: 8px;" % theme.colors()["muted"])
        self.lay.addWidget(l)

    def _checks(self, title, items, cols=2):
        self._cap(title)
        g = QtWidgets.QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(4)
        out = {}
        for i, (k, lab) in enumerate(items):
            cb = QtWidgets.QCheckBox(lab)
            cb.toggled.connect(self.changed)
            g.addWidget(cb, i // cols, i % cols)
            out[k] = cb
        self.lay.addLayout(g)
        return out

    def _combo(self, title, placeholder):
        self._cap(title)
        cb = QtWidgets.QComboBox()
        cb.setEditable(True)
        cb.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        cb.lineEdit().setPlaceholderText(placeholder)
        cb.lineEdit().setClearButtonEnabled(True)
        cb.completer().setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        cb.completer().setFilterMode(Qt.MatchContains)
        cb.currentTextChanged.connect(lambda *_: self.changed.emit())
        self.lay.addWidget(cb)
        return cb

    def _range(self, title, hi, step, suffix):
        self._cap(title)
        h = QtWidgets.QHBoxLayout()
        a, b = QtWidgets.QSpinBox(), QtWidgets.QSpinBox()
        for sb, special in ((a, "Min"), (b, "Max")):
            sb.setRange(0, hi)
            sb.setSingleStep(step)
            sb.setGroupSeparatorShown(True)
            sb.setSpecialValueText(special)
            sb.valueChanged.connect(self.changed)
            h.addWidget(sb, 1)
        self.lay.addLayout(h)
        return a, b

    def _date(self):
        d = QtWidgets.QDateEdit()
        d.setCalendarPopup(True)
        d.setDisplayFormat("yyyy-MM-dd")
        d.setMinimumDate(QtCore.QDate(2000, 1, 1))
        d.setSpecialValueText("Any")
        d.setDate(d.minimumDate())
        d.dateChanged.connect(self.changed)
        return d

    def set_choices(self, genres, tags, characters):
        for cb, vals in ((self.genre, genres), (self.tag, tags), (self.character, characters)):
            cur = cb.currentText()
            cb.blockSignals(True)
            cb.clear()
            cb.addItem("")
            cb.addItems(vals)
            cb.setEditText(cur)
            cb.blockSignals(False)

    # ------------------------------------------------------------- state
    def filters(self) -> Dict[str, Any]:
        f: Dict[str, Any] = {}
        sel = lambda d: [k for k, b in d.items() if b.isChecked()]
        if sel(self.rating):
            f["ratings"] = sel(self.rating)
        if sel(self.completion):
            f["completion"] = sel(self.completion)
        if sel(self.read):
            f["read_status"] = sel(self.read)
        if self.genre.currentText().strip():
            f["genres"] = [self.genre.currentText().strip()]
        if self.tag.currentText().strip():
            f["tags"] = [self.tag.currentText().strip()]
        if self.character.currentText().strip():
            f["characters"] = [self.character.currentText().strip()]
        if self.author.text().strip():
            f["author"] = self.author.text().strip()
        for key, sb in (("min_words", self.min_words), ("max_words", self.max_words),
                        ("min_chapters", self.min_ch), ("max_chapters", self.max_ch)):
            if sb.value():
                f[key] = sb.value()
        if self.after.date() > self.after.minimumDate():
            f["downloaded_after"] = self.after.date().toString("yyyy-MM-dd")
        if self.before.date() > self.before.minimumDate():
            f["downloaded_before"] = self.before.date().toString("yyyy-MM-dd")
        if self.fav.isChecked():
            f["favourite"] = True
        if self.updates.isChecked():
            f["update_available"] = True
        return f

    def chips(self) -> List[tuple]:
        """(label, clear-callback) for every active filter."""
        out = []
        for name, d in (("Rating", self.rating), ("Status", self.completion), ("Reading", self.read)):
            for k, b in d.items():
                if b.isChecked():
                    out.append(("%s: %s" % (name, b.text()), lambda b=b: b.setChecked(False)))
        for name, cb in (("Genre", self.genre), ("Tag", self.tag), ("Character", self.character)):
            if cb.currentText().strip():
                out.append(("%s: %s" % (name, cb.currentText().strip()), lambda cb=cb: cb.setEditText("")))
        if self.author.text().strip():
            out.append(("Author: " + self.author.text().strip(), self.author.clear))
        for lab, a, b in (("words", self.min_words, self.max_words), ("chapters", self.min_ch, self.max_ch)):
            if a.value() or b.value():
                txt = "%s %s–%s" % (lab.title(), "{:,}".format(a.value()) if a.value() else "0",
                                         "{:,}".format(b.value()) if b.value() else "∞")
                out.append((txt, lambda a=a, b=b: (a.setValue(0), b.setValue(0))))
        if self.after.date() > self.after.minimumDate() or self.before.date() > self.before.minimumDate():
            out.append(("Downloaded %s – %s" % (
                self.after.date().toString("yyyy-MM-dd") if self.after.date() > self.after.minimumDate() else "…",
                self.before.date().toString("yyyy-MM-dd") if self.before.date() > self.before.minimumDate() else "…"),
                lambda: (self.after.setDate(self.after.minimumDate()), self.before.setDate(self.before.minimumDate()))))
        for cb, lab in ((self.fav, "Favourites"), (self.updates, "Updates available"), (self.include_pending, "Incl. not downloaded")):
            if cb.isChecked():
                out.append((lab, lambda cb=cb: cb.setChecked(False)))
        return out

    def clear(self):
        self.blockSignals(True)
        for d in (self.rating, self.completion, self.read):
            for b in d.values():
                b.setChecked(False)
        for cb in (self.genre, self.tag, self.character):
            cb.setEditText("")
        self.author.clear()
        for sb in (self.min_words, self.max_words, self.min_ch, self.max_ch):
            sb.setValue(0)
        for d in (self.after, self.before):
            d.setDate(d.minimumDate())
        for cb in (self.fav, self.updates, self.include_pending):
            cb.setChecked(False)
        self.blockSignals(False)
        self.changed.emit()


class Chip(QtWidgets.QFrame):
    def __init__(self, text, on_close, parent=None):
        super().__init__(parent)
        self.setObjectName("Chip")
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(10, 1, 4, 1)
        h.setSpacing(2)
        h.addWidget(QtWidgets.QLabel(text))
        b = QtWidgets.QToolButton()
        b.setIcon(theme.icon("close", "link", 14))
        b.setIconSize(QSize(12, 12))
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip("Remove this filter")
        b.clicked.connect(on_close)
        h.addWidget(b)


# ================================================================= list view
class StoryListView(QtWidgets.QListView):
    story_clicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.setDragEnabled(True)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragOnly)
        self.setDefaultDropAction(Qt.CopyAction)
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(28)
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet("QListView { background: transparent; border: none; }")
        self._press = None
        theme.cover_loader().ready.connect(self.viewport().update)     # covers decoded in the background

    def set_mode(self, mode: str):
        if mode == "grid":
            self.setViewMode(QtWidgets.QListView.IconMode)
            self.setFlow(QtWidgets.QListView.LeftToRight)
            self.setWrapping(True)
            self.setResizeMode(QtWidgets.QListView.Adjust)
            self.setMovement(QtWidgets.QListView.Static)
            self.setSpacing(4)
        else:
            self.setViewMode(QtWidgets.QListView.ListMode)
            self.setFlow(QtWidgets.QListView.TopToBottom)
            self.setWrapping(False)
            self.setResizeMode(QtWidgets.QListView.Adjust)
            self.setSpacing(0)
        self.setDragEnabled(True)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragOnly)
        self.doItemsLayout()

    # single click opens a story (Ctrl/Shift clicks only select; drags do not open)
    def mousePressEvent(self, e):
        self._press = (e.position().toPoint() if hasattr(e, "position") else e.pos(), e.modifiers())
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() != Qt.LeftButton or self._press is None:
            return
        pos = e.position().toPoint() if hasattr(e, "position") else e.pos()
        start, mods = self._press
        self._press = None
        if mods & (Qt.ControlModifier | Qt.ShiftModifier) or (pos - start).manhattanLength() > 6:
            return
        idx = self.indexAt(pos)
        if idx.isValid():
            self.story_clicked.emit(idx.data(ROLE_STORY)["id"])

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.currentIndex().isValid():
            self.story_clicked.emit(self.currentIndex().data(ROLE_STORY)["id"])
            return
        super().keyPressEvent(e)


# ================================================================= the page
class LibraryPage(QtWidgets.QWidget):
    open_story = Signal(int)
    redownload = Signal(list)
    refresh_metadata = Signal(list)
    check_updates = Signal(list)
    find_covers = Signal(list)
    status_message = Signal(str)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.db = ctx.db
        self.settings = ctx.settings
        self.setObjectName("Page")
        self.current_folder: Optional[int] = None
        self.current_smart: Optional[str] = None
        outer = QtWidgets.QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # ---------------------------------------------------- folder column
        left = QtWidgets.QFrame()
        left.setObjectName("Panel")
        left.setStyleSheet("#Panel { border-radius: 0; border-top: none; border-bottom: none; border-left: none; }")
        left.setFixedWidth(250)
        ll = QtWidgets.QVBoxLayout(left)
        ll.setContentsMargins(10, 14, 8, 10)
        ll.setSpacing(6)
        hl = QtWidgets.QHBoxLayout()
        cap = QtWidgets.QLabel("Collections")
        cap.setObjectName("SectionTitle")
        hl.addWidget(cap)
        hl.addStretch(1)
        nb = tool_button("folder-plus", "New folder")
        nb.clicked.connect(lambda: self.create_folder())
        hl.addWidget(nb)
        ll.addLayout(hl)
        self.tree = FolderTree()
        self.tree.currentItemChanged.connect(self._tree_changed)
        self.tree.stories_dropped.connect(self._dropped)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._folder_menu)
        ll.addWidget(self.tree, 1)
        tip = QtWidgets.QLabel("Drag stories onto a folder to add them (Shift = move). A story can be in several folders.")
        tip.setProperty("muted", True)
        tip.setWordWrap(True)
        tip.setStyleSheet("font-size: 11px;")
        ll.addWidget(tip)
        outer.addWidget(left)
        # ------------------------------------------------------ main column
        main = QtWidgets.QWidget()
        ml = QtWidgets.QVBoxLayout(main)
        ml.setContentsMargins(18, 14, 14, 6)
        ml.setSpacing(8)
        head = QtWidgets.QHBoxLayout()
        head.setSpacing(8)
        tv = QtWidgets.QVBoxLayout()
        tv.setSpacing(0)
        self.title = QtWidgets.QLabel("Library")
        self.title.setObjectName("PageTitle")
        self.count = QtWidgets.QLabel("")
        self.count.setObjectName("PageSub")
        tv.addWidget(self.title)
        tv.addWidget(self.count)
        head.addLayout(tv, 1)
        self.random_btn = push("Random story", "star")
        self.random_btn.setToolTip("Open a random story from the current view (respects search and filters)")
        self.random_btn.clicked.connect(self.random_story)
        head.addWidget(self.random_btn, 0, Qt.AlignBottom)
        nf = push("New folder", "folder-plus")
        nf.clicked.connect(lambda: self.create_folder())
        head.addWidget(nf, 0, Qt.AlignBottom)
        ml.addLayout(head)
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search this collection: titles, authors, descriptions, tags, characters…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(theme.icon("search", "muted"), QtWidgets.QLineEdit.LeadingPosition)
        self.search.setMinimumWidth(160)
        self.search.textChanged.connect(lambda *_: self._debounce.start())
        bar.addWidget(self.search, 1)
        self.sort = QtWidgets.QComboBox()
        for key, label in SORT_LABELS:
            self.sort.addItem("Sort: " + label, key)
        self.sort.addItem("Sort: Folder order", "position")
        self.sort.setMinimumContentsLength(14)
        self.sort.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.sort.currentIndexChanged.connect(self._sort_changed)
        bar.addWidget(self.sort)
        self.sort_dir = tool_button("sort", "Ascending", checkable=True)
        self.sort_dir.toggled.connect(self._sort_changed)
        bar.addWidget(self.sort_dir)
        self.filter_btn = tool_button("filter", "Show filters", checkable=True, text="Filters")
        self.filter_btn.toggled.connect(self._toggle_filters)
        bar.addWidget(self.filter_btn)
        seg = QtWidgets.QFrame()
        sl = QtWidgets.QHBoxLayout(seg)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        self.view_btns = {}
        grp = QtWidgets.QButtonGroup(self)
        for mode, icon_name, tip in (("detailed", "list", "Detailed list"), ("grid", "all", "Grid of covers"),
                                     ("compact", "queue", "Compact list")):
            b = tool_button(icon_name, tip, checkable=True)
            grp.addButton(b)
            b.clicked.connect(lambda _=False, m=mode: self.set_view_mode(m))
            sl.addWidget(b)
            self.view_btns[mode] = b
        bar.addWidget(seg)
        ml.addLayout(bar)
        self.chip_host = QtWidgets.QWidget()
        self.chip_flow = FlowLayout(self.chip_host, spacing=6)
        self.chip_host.setVisible(False)
        ml.addWidget(self.chip_host)
        from .group_view import FolderHeader, GroupOverview
        self.folder_header = FolderHeader(ctx)
        self.folder_header.setVisible(False)
        self.folder_header.open_group.connect(self.select_group)
        self.group_page = GroupOverview(ctx)
        self.group_page.open_folder.connect(self.select_folder)
        self.model = StoryModel(self)
        self.view = StoryListView()
        self.delegate = CardDelegate(self.settings.stories_dir, self.view)
        self.view.setItemDelegate(self.delegate)
        self.view.setModel(self.model)
        self.view.story_clicked.connect(self.open_story)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._story_menu)
        # folder header and story list share a splitter: the header can be resized by hand
        self.split = QtWidgets.QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.folder_header)
        self.split.addWidget(self.view)
        self.split.setStretchFactor(1, 1)
        ml.addWidget(self.split, 1)
        self.empty = QtWidgets.QFrame()
        self.empty.setObjectName("EmptyCard")
        el = QtWidgets.QVBoxLayout(self.empty)
        el.setContentsMargins(30, 30, 30, 30)
        self.empty_title = QtWidgets.QLabel("No stories here yet")
        self.empty_title.setObjectName("EmptyTitle")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_text = QtWidgets.QLabel("")
        self.empty_text.setProperty("muted", True)
        self.empty_text.setAlignment(Qt.AlignCenter)
        self.empty_text.setWordWrap(True)
        self.empty_btn = push("Open the Downloader", "download", primary=True)
        self._empty_action = None
        self.empty_btn.clicked.connect(lambda: self._empty_action and self._empty_action())
        el.addStretch(1)
        el.addWidget(self.empty_title)
        el.addWidget(self.empty_text)
        el.addWidget(self.empty_btn, 0, Qt.AlignCenter)
        el.addStretch(1)
        self.empty.setVisible(False)
        ml.addWidget(self.empty, 1)
        self.center = QtWidgets.QStackedWidget()
        self.center.addWidget(main)
        self.center.addWidget(self.group_page)
        outer.addWidget(self.center, 1)
        self.current_group: Optional[int] = None
        self.filters = FilterPanel()
        self.filters.setVisible(False)
        self.filters.changed.connect(lambda: self._debounce.start())
        self.filters.close_requested.connect(lambda: self.filter_btn.setChecked(False))
        outer.addWidget(self.filters)
        self._debounce = QtCore.QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(160)
        self._debounce.timeout.connect(self.reload)
        self._loading = False
        self.set_view_mode(self.settings.get("library_view", "detailed"), save=False)
        self.reload_folders()
        self._apply_sort_widgets()
        self.reload()

    # ------------------------------------------------------------- view mode
    def set_view_mode(self, mode: str, save: bool = True):
        if mode not in VIEW_MODES:
            mode = "detailed"
        self.view_btns[mode].setChecked(True)
        self.delegate.mode = mode
        self.view.set_mode(mode)
        if save:
            self.settings.set("library_view", mode)
        self.view.viewport().update()

    def _toggle_filters(self, on):
        self.filters.setVisible(on)
        if on:
            self._load_choices()

    # ----------------------------------------------------------- folder tree
    def reload_folders(self):
        c = theme.colors()
        key = ("fgroup", self.current_group) if getattr(self, "current_group", None) else ("folder", self.current_folder) if self.current_folder else ("smart", self.current_smart) if self.current_smart else ("all", None)
        self.tree.blockSignals(True)
        expanded = {it.data(0, ROLE_KEY) for it in self._all_items() if it.isExpanded()}
        self.tree.clear()

        def item(parent, label, k, icon_name, count=None, color=None):
            it = QtWidgets.QTreeWidgetItem(parent, [label + ("  %d" % count if count is not None else "")])
            it.setData(0, ROLE_KEY, k)
            it.setIcon(0, theme.icon(icon_name, color or "muted"))
            return it

        def group(label):
            it = QtWidgets.QTreeWidgetItem(self.tree, [label.upper()])
            it.setFlags(Qt.ItemIsEnabled)
            f = it.font(0)
            f.setPixelSize(11)
            f.setBold(True)
            it.setFont(0, f)
            it.setForeground(0, QtGui.QColor(c["muted"]))
            it.setData(0, ROLE_KEY, ("group", label))
            it.setExpanded(True)
            return it
        item(self.tree, "All stories", ("all", None), "all", self.db.count_stories(True), c["link"])
        sm = group("Automatic Collections")
        counts = self.db.smart_counts()
        icons = {"favourites": "star", "unread": "bookmark", "reading": "reading", "completed": "check",
                 "recent": "download", "long": "library", "updates": "retry"}
        for k, (label, _) in SMART.items():
            if k == "updates" and not counts.get(k):
                continue
            item(sm, label, ("smart", k), icons.get(k, "folder"), counts.get(k, 0))
        folders = self.db.list_folders()
        ff = [f for f in folders if f["kind"] == "fimfiction"]
        groups = self.db.list_groups()
        if ff or groups:
            g = group("Fimfiction folders")
            root = self.settings.stories_dir()
            for gr in groups:                     # group -> its original folders
                gi = item(g, gr["name"] or "Group %d" % gr["id"], ("fgroup", gr["id"]), "library", None, c["link"])
                if gr.get("icon_path") and os.path.isfile(os.path.join(root, gr["icon_path"])):
                    gi.setIcon(0, QtGui.QIcon(QtGui.QPixmap(os.path.join(root, gr["icon_path"]))))
                gf = [f for f in ff if f.get("group_id") == gr["id"]]
                ids_in = {f["id"] for f in gf}

                def add_sub(parent_item, pid, gf=gf, ids_in=ids_in):   # original folder -> sub-folder nesting
                    for f in sorted([x for x in gf if (x.get("parent_id") if x.get("parent_id") in ids_in else None) == pid],
                                    key=lambda x: x["name"].lower()):
                        fi = item(parent_item, f["name"], ("folder", f["id"]), "cloud-folder", f["count"],
                                  c["muted"] if f.get("removed") else c["link"])
                        fi.setToolTip(0, "No longer listed on Fimfiction; archived stories are kept" if f.get("removed") else f["name"])
                        add_sub(fi, f["id"])
                        fi.setExpanded(("folder", f["id"]) in expanded)
                add_sub(gi, None)
                gi.setExpanded(("fgroup", gr["id"]) in expanded)
            gids = {gr["id"] for gr in groups}
            for f in ff:
                if f.get("group_id") not in gids:
                    item(g, f["name"], ("folder", f["id"]), "cloud-folder", f["count"], c["link"])
        g = group("My folders")
        af = [f for f in folders if f["kind"] == "author"]
        if af:
            ga = group("Authors")
            root_ = self.settings.stories_dir()
            for f in af:
                ai = item(ga, f["name"], ("folder", f["id"]), "user", f["count"], c["link"])
                au = self.db.get_author(f["author_id"]) if f.get("author_id") else None
                if au and au.get("avatar_path") and os.path.isfile(os.path.join(root_, au["avatar_path"])):
                    ai.setIcon(0, QtGui.QIcon(QtGui.QPixmap(os.path.join(root_, au["avatar_path"]))))
        uf = [f for f in folders if f["kind"] not in ("fimfiction", "author") and not f.get("group_id")]
        by_parent: Dict[Optional[int], List[dict]] = {}
        ids = {f["id"] for f in uf}
        for f in uf:
            by_parent.setdefault(f.get("parent_id") if f.get("parent_id") in ids else None, []).append(f)

        def add_children(parent_item, pid):
            for f in sorted(by_parent.get(pid, []), key=lambda x: x["name"].lower()):
                it = item(parent_item, f["name"], ("folder", f["id"]), "folder", f["count"], c["link"])
                add_children(it, f["id"])
                it.setExpanded(("folder", f["id"]) in expanded or not expanded)
        add_children(g, None)
        if not uf:
            it = QtWidgets.QTreeWidgetItem(g, ["Right-click or use New folder"])
            it.setFlags(Qt.NoItemFlags)
            it.setForeground(0, QtGui.QColor(c["muted"]))
        for it in self._all_items():
            if it.data(0, ROLE_KEY) == key:
                self.tree.setCurrentItem(it)
                break
        self.tree.blockSignals(False)

    def _all_items(self):
        out = []
        it = QtWidgets.QTreeWidgetItemIterator(self.tree)
        while it.value():
            out.append(it.value())
            it += 1
        return out

    def _tree_changed(self, item, _prev=None):
        if item is None:
            return
        key = item.data(0, ROLE_KEY)
        if not key or key[0] == "group":
            return
        if key[0] == "fgroup":
            self.current_group = key[1]
            self.current_folder = self.current_smart = None
            self.group_page.show_group(key[1])
            self.center.setCurrentIndex(1)
            return
        self.current_group = None
        self.center.setCurrentIndex(0)
        self.current_folder = key[1] if key[0] == "folder" else None
        self.current_smart = key[1] if key[0] == "smart" else None
        self._apply_sort_widgets()
        self.reload()

    def select_group(self, gid: int):
        for it in self._all_items():
            if it.data(0, ROLE_KEY) == ("fgroup", gid):
                self.tree.setCurrentItem(it)
                return

    def select_folder(self, fid: int):
        for it in self._all_items():
            if it.data(0, ROLE_KEY) == ("folder", fid):
                if it.parent() is not None:
                    it.parent().setExpanded(True)
                self.tree.setCurrentItem(it)
                return

    def select_all_stories(self):
        self.current_folder = None
        self.current_smart = None
        self.current_group = None
        self.center.setCurrentIndex(0)
        self.reload_folders()
        self._apply_sort_widgets()
        self.reload()

    # ----------------------------------------------------------------- sort
    def _apply_sort_widgets(self):
        key, desc = self.settings.get("library_sort", "title"), self.settings.get("library_sort_desc", False)
        if self.current_folder:
            f = self.db.get_folder(self.current_folder)
            if f and f.get("sort_key"):
                key, desc = f["sort_key"], bool(f["sort_desc"])
        self._loading = True
        self.sort.setCurrentIndex(max(0, self.sort.findData(key)))
        self.sort_dir.setChecked(bool(desc))
        self.sort_dir.setToolTip("Descending" if desc else "Ascending")
        self._loading = False

    def _sort_changed(self, *_):
        if self._loading:
            return
        key, desc = self.sort.currentData(), self.sort_dir.isChecked()
        self.sort_dir.setToolTip("Descending" if desc else "Ascending")
        if self.current_folder:
            self.db.set_folder_sort(self.current_folder, key, desc)
        else:
            self.settings.set("library_sort", key if key != "position" else "title")
            self.settings.set("library_sort_desc", desc)
        self.reload()

    def set_search(self, text: str):
        if self.search.text() != text:
            self.search.setText(text)

    # ----------------------------------------------------------------- data
    def current_filters(self) -> Dict[str, Any]:
        f = self.filters.filters()
        if self.current_smart:
            f["smart"] = self.current_smart
        return f

    def query(self, limit=None, sort=None):
        return self.db.query_story_list(search=self.search.text(), folder_id=self.current_folder,
                                     sort=sort or self.sort.currentData() or "title", desc=self.sort_dir.isChecked(),
                                     filters=self.current_filters(),
                                     only_downloaded=not self.filters.include_pending.isChecked(), limit=limit)

    def reload(self):
        if getattr(self, "current_group", None):
            self.group_page.show_group(self.current_group)
        self.folder_header.show_folder(self.db.get_folder(self.current_folder) if self.current_folder else None)
        if self.current_folder and self.folder_header.isVisible():
            fo = self.db.get_folder(self.current_folder)
            fo["total"] = len(self.db.folder_story_ids(self.current_folder))
            self.folder_header.show_folder(fo)
        stories = self.query()
        sel = {i.data(ROLE_STORY)["id"] for i in self.view.selectionModel().selectedIndexes()} if self.view.selectionModel() else set()
        scroll = self.view.verticalScrollBar().value()
        self.model.set_stories(stories)
        if sel:
            for row, sid in enumerate(stories.ids):
                if sid in sel:
                    self.view.selectionModel().select(self.model.index(row), QtCore.QItemSelectionModel.Select)
        self.view.verticalScrollBar().setValue(scroll)
        name = "Library"
        if self.current_folder:
            fo = self.db.get_folder(self.current_folder)
            name = fo["name"] if fo else name
        elif self.current_smart:
            name = SMART[self.current_smart][0]
        self.title.setText(name)
        total = self.db.count_stories(True)
        n_f = len(self.filters.filters())
        self.filter_btn.setText("Filters (%d)" % n_f if n_f else "Filters")
        shown = "{:,} stor{}".format(len(stories), "y" if len(stories) == 1 else "ies")
        self.count.setText(shown + ("  ·  {:,} archived in total".format(total) if (self.current_folder or self.current_smart or n_f or self.search.text()) else " archived"))
        self._rebuild_chips()
        has = bool(stories)
        self.empty.setVisible(not has and not self.folder_header.isVisible())
        self.view.setVisible(has or self.folder_header.isVisible())
        if self.folder_header.isVisible():
            want = self.folder_header.preferred_height()
            total = max(300, self.split.height())
            self.split.setSizes([want, max(120, total - want)])
        self.random_btn.setEnabled(has)
        if not has:
            if total == 0:
                self.empty_title.setText("Your archive is empty")
                self.empty_text.setText("Paste a Fimfiction story or group-folder link into the Downloader to start archiving.")
                self.empty_btn.setText("Open the Downloader")
                self._empty_action = (lambda: self.ctx.window and self.ctx.window.go(0))
                self.empty_btn.setVisible(True)
            elif n_f or self.search.text():
                self.empty_title.setText("No stories match")
                self.empty_text.setText("Nothing in “%s” matches the current search and filters." % name)
                self.empty_btn.setText("Clear search and filters")
                self._empty_action = (self._clear_all)
                self.empty_btn.setVisible(True)
            else:
                self.empty_title.setText("This collection is empty")
                self.empty_text.setText("Drag stories from “All stories” onto this folder, or right-click a story → Add to folder.")
                self.empty_btn.setText("Show all stories")
                self._empty_action = (self.select_all_stories)
                self.empty_btn.setVisible(True)
        if self.filters.isVisible() and not getattr(self, "_choices_loaded", False):
            self._load_choices()

    def _load_choices(self):
        self._choices_loaded = True
        chars = self.db.distinct_values("characters")
        genres = self.db.distinct_values("genres")
        tags = [t for t in self.db.distinct_values("tags") if t not in set(chars) and t not in set(genres)]
        self.filters.set_choices(genres, tags, chars)

    def library_changed(self):
        self._choices_loaded = False

    def _rebuild_chips(self):
        self.chip_flow.clear()
        chips = self.filters.chips()
        if self.search.text().strip():
            chips.insert(0, ("Search: “%s”" % self.search.text().strip(), self.search.clear))
        for text, cb in chips:
            self.chip_flow.addWidget(Chip(text, cb))
        if chips:
            clr = QtWidgets.QPushButton("Clear all")
            clr.setFlat(True)
            clr.setCursor(Qt.PointingHandCursor)
            clr.setStyleSheet("QPushButton { border: none; color: %s; padding: 2px 6px; } QPushButton:hover { text-decoration: underline; }"
                              % theme.colors()["link"])
            clr.clicked.connect(self._clear_all)
            self.chip_flow.addWidget(clr)
        self.chip_host.setVisible(bool(chips))
        self.chip_host.updateGeometry()

    def _clear_all(self):
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        if self.ctx.window:
            self.ctx.window.top.edit.blockSignals(True)
            self.ctx.window.top.edit.clear()
            self.ctx.window.top.edit.blockSignals(False)
        self.filters.clear()

    def selected_ids(self) -> List[int]:
        return [i.data(ROLE_STORY)["id"] for i in self.view.selectionModel().selectedIndexes()]

    def random_story(self):
        stories = self.model.stories
        if stories:
            s = random.choice(stories)
            self.status_message.emit("Random pick: %s by %s" % (s.get("title"), s.get("author")))
            self.open_story.emit(s["id"])

    # -------------------------------------------------------------- folders
    def create_folder(self, parent_id: Optional[int] = None):
        name, ok = QtWidgets.QInputDialog.getText(self, "New folder", "Folder name:")
        if not (ok and name.strip()):
            return
        fid = self.db.create_folder(name.strip(), parent_id=parent_id)
        ids = self.selected_ids()
        if ids and QtWidgets.QMessageBox.question(
                self, "New folder", "Add the %d selected stor%s to “%s”?" % (len(ids), "y" if len(ids) == 1 else "ies", name.strip())
        ) == QtWidgets.QMessageBox.Yes:
            self.db.add_to_folder(fid, ids)
            self.ctx.write_metadata_for(ids)
        self.reload_folders()

    def _dropped(self, fid: int, ids: list, move: bool):
        if move and self.current_folder and self.current_folder != fid:
            self.db.move_to_folder(self.current_folder, fid, ids)
            verb = "Moved"
        else:
            self.db.add_to_folder(fid, ids)
            verb = "Added"
        f = self.db.get_folder(fid)
        self.status_message.emit("%s %d stor%s to “%s”" % (verb, len(ids), "y" if len(ids) == 1 else "ies", f["name"] if f else ""))
        self.reload_folders()
        self.reload()
        self.ctx.write_metadata_for(ids)

    def _folder_menu(self, pos):
        it = self.tree.itemAt(pos)
        key = it.data(0, ROLE_KEY) if it else None
        m = QtWidgets.QMenu(self)
        if not key or key[0] != "folder":
            m.addAction(theme.icon("folder-plus"), "New folder…", lambda: self.create_folder())
            exec_(m, self.tree.viewport().mapToGlobal(pos))
            return
        fid = key[1]
        f = self.db.get_folder(fid)
        if f["kind"] != "fimfiction":
            m.addAction(theme.icon("folder-plus"), "New subfolder…", lambda: self.create_folder(fid))
        m.addAction(theme.icon("edit"), "Rename…", lambda: self.rename_folder(fid))
        if f["kind"] != "fimfiction":
            mv = m.addMenu(theme.icon("folder"), "Move into")
            mv.addAction("(top level)", lambda: self._reparent(fid, None))
            for other in self.db.list_folders():
                if other["id"] != fid and other["kind"] != "fimfiction":
                    mv.addAction(other["name"], lambda o=other["id"]: self._reparent(fid, o))
        m.addSeparator()
        if f["kind"] == "author" and f.get("author_id"):
            m.addAction(theme.icon("retry"), "Refresh author (find new stories)",
                        lambda: self.ctx.manager.start_author(self.ctx.client.base_url + "/user/%d" % f["author_id"], download=False))
            m.addAction(theme.icon("download"), "Download new stories by this author",
                        lambda: self.ctx.manager.start_author(self.ctx.client.base_url + "/user/%d" % f["author_id"], new_only=True))
        elif f.get("source_url"):
            m.addAction(theme.icon("retry"), "Check Fimfiction folder for new stories", lambda: self.ctx.manager.start_index(f["source_url"]))
            m.addAction(theme.icon("external"), "Open on Fimfiction", lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(f["source_url"])))
            m.addSeparator()
        m.addAction(theme.icon("trash", "danger"), "Delete folder (keeps stories)", lambda: self.delete_folder(fid))
        exec_(m, self.tree.viewport().mapToGlobal(pos))

    def _reparent(self, fid, parent):
        try:
            self.db.set_folder_parent(fid, parent)
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Move folder", str(e))
        self.reload_folders()

    def rename_folder(self, fid):
        f = self.db.get_folder(fid)
        name, ok = QtWidgets.QInputDialog.getText(self, "Rename folder", "New name:", text=f["name"])
        if ok and name.strip():
            self.db.rename_folder(fid, name.strip())
            self.reload_folders()
            self.reload()

    def delete_folder(self, fid):
        f = self.db.get_folder(fid)
        if QtWidgets.QMessageBox.question(self, "Delete folder", "Delete the folder “%s”?\n\nThe stories stay in your library; "
                                          "sub-folders move up one level." % f["name"]) == QtWidgets.QMessageBox.Yes:
            ids = [s["id"] for s in self.db.query_stories(folder_id=fid)]
            self.db.delete_folder(fid)
            if self.current_folder == fid:
                self.current_folder = None
            self.reload_folders()
            self.reload()
            self.ctx.write_metadata_for(ids)

    # ---------------------------------------------------------- story menu
    def _story_menu(self, pos):
        idx = self.view.indexAt(pos)
        if not idx.isValid():
            return
        if not self.view.selectionModel().isSelected(idx):
            self.view.selectionModel().select(idx, QtCore.QItemSelectionModel.ClearAndSelect)
        ids = self.selected_ids()
        s = idx.data(ROLE_STORY)
        m = QtWidgets.QMenu(self)
        if len(ids) == 1 and s.get("dl_state") == "done":
            started = float(s.get("percent") or 0) > 0 and s.get("read_status") != "finished"
            m.addAction(theme.icon("reading"), "Continue reading" if started else "Open", lambda: self.open_story.emit(s["id"]))
        fav = bool(s.get("favourite"))
        m.addAction(theme.icon("star"), "Remove from favourites" if fav else "Add to favourites",
                    lambda: self._favourite(ids, not fav))
        add = m.addMenu(theme.icon("folder"), "Add to folder")
        move = m.addMenu(theme.icon("folder"), "Move to folder")
        for f in self.db.list_folders():
            add.addAction(f["name"], lambda fid=f["id"]: self._dropped(fid, ids, False))
            if self.current_folder and f["id"] != self.current_folder:
                move.addAction(f["name"], lambda fid=f["id"]: self._dropped(fid, ids, True))
        add.addSeparator()
        add.addAction(theme.icon("folder-plus"), "New folder…", lambda: self.create_folder())
        move.setEnabled(bool(self.current_folder) and not move.isEmpty())
        if self.current_folder:
            m.addAction(theme.icon("close"), "Remove from this folder", lambda: self._remove_from_folder(ids))
        st = m.addMenu(theme.icon("bookmark"), "Reading status")
        for key, label in (("want", "Want to read"), ("reading", "Currently reading"), ("finished", "Finished"),
                           ("unread", "Unread (reset progress)")):
            st.addAction(label, lambda k=key: self._set_status(ids, k))
        m.addSeparator()
        m.addAction(theme.icon("retry"), "Check for updates", lambda: self.check_updates.emit(ids))
        m.addAction(theme.icon("retry"), "Refresh metadata", lambda: self.refresh_metadata.emit(ids))
        m.addAction(theme.icon("all"), "Find cover again", lambda: self.find_covers.emit(ids))
        upd = "Download update" if s.get("update_available") else "Download again"
        m.addAction(theme.icon("download"), upd, lambda: self.redownload.emit(ids))
        if s.get("dl_state") == "excluded":
            m.addAction(theme.icon("download"), "Download anyway (override tag blacklist)",
                        lambda: [self.ctx.manager.enqueue(i, force=True, override=True) for i in ids])
        if len(ids) == 1:
            if s.get("url"):
                m.addAction(theme.icon("external"), "Open story on Fimfiction", lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(s["url"])))
            if s.get("local_dir"):
                m.addAction(theme.icon("folder"), "Show files", lambda: QtGui.QDesktopServices.openUrl(
                    QtCore.QUrl.fromLocalFile(os.path.join(self.settings.stories_dir(), s["local_dir"]))))
        m.addSeparator()
        m.addAction(theme.icon("trash", "danger"), "Remove from library…", lambda: self._delete(ids))
        exec_(m, self.view.viewport().mapToGlobal(pos))

    def _favourite(self, ids, fav):
        self.db.set_favourite(ids, fav)
        self.reload_folders()
        self.reload()

    def _remove_from_folder(self, ids):
        self.db.remove_from_folder(self.current_folder, ids)
        self.reload_folders()
        self.reload()
        self.ctx.write_metadata_for(ids)

    def _set_status(self, ids, status):
        for sid in ids:
            self.db.set_read_status(sid, status)
        self.reload_folders()
        self.reload()
        self.ctx.reading_changed()

    def _delete(self, ids):
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("Remove from library")
        box.setText("Remove %d stor%s from the library?" % (len(ids), "y" if len(ids) == 1 else "ies"))
        box.setInformativeText("Reading progress, bookmarks and folder membership are removed too.")
        cb = QtWidgets.QCheckBox("Also delete the downloaded files from disk")
        box.setCheckBox(cb)
        box.setStandardButtons(QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.Cancel)
        if exec_(box) != QtWidgets.QMessageBox.Yes:
            return
        import shutil
        root = os.path.abspath(self.settings.stories_dir())
        for sid in ids:
            st = self.db.get_story(sid)
            if cb.isChecked() and st and st.get("local_dir"):
                d = os.path.abspath(os.path.join(root, st["local_dir"]))
                if os.path.isdir(d) and d.startswith(root + os.sep):
                    shutil.rmtree(d, ignore_errors=True)
            self.db.delete_story(sid)
        self.reload_folders()
        self.reload()
        self.ctx.library_changed()
