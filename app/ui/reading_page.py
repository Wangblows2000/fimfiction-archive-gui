"""Reading dashboard (Apple Books-inspired, in the app's navy/beige identity)."""
from __future__ import annotations

import os
from typing import Any, Dict, List

from ..qt import QtCore, QtGui, QtWidgets, Qt, QSize, Signal, exec_
from . import theme
from .widgets import elide, push, tool_button


def _ago(iso: str) -> str:
    if not iso:
        return ""
    try:
        import datetime as dt
        t = dt.datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S")
        d = dt.datetime.now() - t
        if d.days >= 30:
            return iso[:10]
        if d.days >= 1:
            return "%d day%s ago" % (d.days, "" if d.days == 1 else "s")
        h = d.seconds // 3600
        if h:
            return "%d hour%s ago" % (h, "" if h == 1 else "s")
        m = d.seconds // 60
        return "%d min ago" % m if m else "just now"
    except Exception:
        return iso[:10]


def _cover_label(story, root, w, h, shadow=True) -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel()
    path = os.path.join(root, story["cover_path"]) if story.get("cover_path") else ""
    lab.setPixmap(theme.cover_pixmap(path, story.get("title", ""), w, h))
    lab.setFixedSize(w, h)
    if shadow:
        eff = QtWidgets.QGraphicsDropShadowEffect(lab)
        eff.setBlurRadius(18)
        eff.setOffset(0, 4)
        eff.setColor(QtGui.QColor(0, 0, 0, 60))
        lab.setGraphicsEffect(eff)
    return lab


class BookTile(QtWidgets.QFrame):
    clicked = Signal(int)
    menu = Signal(int, QtCore.QPoint)

    W, H = 150, 213

    def __init__(self, story: Dict[str, Any], root: str, parent=None):
        super().__init__(parent)
        self.sid = story["id"]
        self.setObjectName("ShelfTile")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedWidth(self.W + 20)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 8)
        lay.setSpacing(3)
        lay.addWidget(_cover_label(story, root, self.W, self.H))
        lay.addSpacing(6)
        f = self.font()
        tf = QtGui.QFont(f)
        tf.setBold(True)
        title = QtWidgets.QLabel(elide(story.get("title", ""), tf, self.W))
        title.setFont(tf)
        title.setToolTip(story.get("title", ""))
        lay.addWidget(title)
        au = QtWidgets.QLabel(elide(story.get("author", ""), f, self.W))
        au.setProperty("muted", True)
        lay.addWidget(au)
        pct = float(story.get("percent") or 0)
        rs = story.get("read_status")
        if rs in ("reading", "finished") or pct > 0:
            bar = QtWidgets.QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(int(pct * 10))
            bar.setFixedHeight(4)
            if rs == "finished":
                bar.setStyleSheet("QProgressBar::chunk { background: %s; }" % theme.colors()["ok"])
            lay.addWidget(bar)
            info = "Finished" if rs == "finished" else "%d%%" % round(pct)
            if rs != "finished" and story.get("read_chapter") is not None:
                info += " · Ch. %d" % (int(story.get("read_chapter") or 0) + 1)
        else:
            info = "{} words".format(theme.human_words(story.get("words") or 0))
        il = QtWidgets.QLabel(info)
        il.setProperty("muted", True)
        lay.addWidget(il)
        lay.addStretch(1)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.sid)
        elif e.button() == Qt.RightButton:
            gp = e.globalPosition().toPoint() if hasattr(e, "globalPosition") else e.globalPos()
            self.menu.emit(self.sid, gp)


class Shelf(QtWidgets.QWidget):
    """Titled, horizontally scrolling row of books with arrow buttons and an empty state."""

    def __init__(self, title: str, empty_title: str, empty_text: str, action_text: str, action_fn, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        head = QtWidgets.QHBoxLayout()
        self.title = QtWidgets.QLabel(title)
        self.title.setObjectName("SectionTitle")
        head.addWidget(self.title)
        self.count = QtWidgets.QLabel("")
        self.count.setProperty("muted", True)
        head.addWidget(self.count)
        head.addStretch(1)
        self.left = tool_button("chevron-left", "Scroll left")
        self.right = tool_button("chevron-right", "Scroll right")
        for b in (self.left, self.right):
            b.setObjectName("ShelfArrow")
            b.setFixedSize(30, 30)
            head.addWidget(b)
        lay.addLayout(head)
        self.area = QtWidgets.QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.area.setFixedHeight(BookTile.H + 118)
        self.area.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.strip = QtWidgets.QWidget()
        self.strip.setObjectName("Page")
        self.row = QtWidgets.QHBoxLayout(self.strip)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(6)
        self.row.addStretch(1)
        self.area.setWidget(self.strip)
        lay.addWidget(self.area)
        self.empty = QtWidgets.QFrame()
        self.empty.setObjectName("EmptyCard")
        el = QtWidgets.QHBoxLayout(self.empty)
        el.setContentsMargins(20, 16, 20, 16)
        tv = QtWidgets.QVBoxLayout()
        et = QtWidgets.QLabel(empty_title)
        et.setObjectName("EmptyTitle")
        ex = QtWidgets.QLabel(empty_text)
        ex.setProperty("muted", True)
        ex.setWordWrap(True)
        tv.addWidget(et)
        tv.addWidget(ex)
        el.addLayout(tv, 1)
        if action_text:
            b = push(action_text)
            b.clicked.connect(action_fn)
            el.addWidget(b, 0, Qt.AlignVCenter)
        lay.addWidget(self.empty)
        sb = self.area.horizontalScrollBar()
        self.left.clicked.connect(lambda: sb.setValue(sb.value() - self.area.width() + 120))
        self.right.clicked.connect(lambda: sb.setValue(sb.value() + self.area.width() - 120))

    def set_books(self, stories: List[Dict[str, Any]], root: str, on_open, on_menu):
        while self.row.count() > 1:
            it = self.row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for s in stories:
            t = BookTile(s, root)
            t.clicked.connect(on_open)
            t.menu.connect(on_menu)
            self.row.insertWidget(self.row.count() - 1, t)
        has = bool(stories)
        self.area.setVisible(has)
        self.empty.setVisible(not has)
        self.left.setVisible(has)
        self.right.setVisible(has)
        self.count.setText("  %d" % len(stories) if has else "")


class ActivityChart(QtWidgets.QWidget):
    """Monthly reading minutes (simple bar chart)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data: List[tuple] = []
        self.setMinimumHeight(150)

    def set_data(self, data):
        self.data = data
        self.update()

    def paintEvent(self, _e):
        c = theme.colors()
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = self.rect().adjusted(8, 8, -8, -24)
        if not self.data:
            p.setPen(QtGui.QColor(c["muted"]))
            p.drawText(self.rect(), Qt.AlignCenter, "Reading time per month appears here once you start reading.")
            return
        mx = max(v for _, v in self.data) or 1
        n = len(self.data)
        bw = min(46, (r.width() - (n - 1) * 10) / max(1, n))
        x = r.x()
        f = self.font()
        f.setPixelSize(11)
        p.setFont(f)
        for month, secs in self.data:
            h = max(2.0, r.height() * secs / mx)
            p.setPen(Qt.NoPen)
            p.setBrush(QtGui.QColor(c["accent"]))
            p.drawRoundedRect(QtCore.QRectF(x, r.bottom() - h, bw, h), 3, 3)
            p.setPen(QtGui.QColor(c["muted"]))
            p.drawText(QtCore.QRectF(x - 8, r.bottom() + 4, bw + 16, 16), Qt.AlignCenter, month[2:])
            mins = secs // 60
            lab = "%dh" % (mins // 60) if mins >= 120 else "%dm" % mins
            p.drawText(QtCore.QRectF(x - 8, r.bottom() - h - 16, bw + 16, 14), Qt.AlignCenter, lab)
            x += bw + 10
        p.end()


class ReadingPage(QtWidgets.QWidget):
    open_story = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Page")
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        inner = QtWidgets.QWidget()
        inner.setObjectName("Page")
        self.scroll.setWidget(inner)
        self.lay = QtWidgets.QVBoxLayout(inner)
        self.lay.setContentsMargins(28, 18, 28, 28)
        self.lay.setSpacing(16)
        head = QtWidgets.QHBoxLayout()
        t = QtWidgets.QLabel("Reading")
        t.setObjectName("PageTitle")
        head.addWidget(t)
        head.addStretch(1)
        self.totals = QtWidgets.QLabel("")
        self.totals.setObjectName("PageSub")
        head.addWidget(self.totals)
        self.lay.addLayout(head)
        # hero: Continue Reading
        self.hero = QtWidgets.QFrame()
        self.hero.setObjectName("Hero")
        hl = QtWidgets.QHBoxLayout(self.hero)
        hl.setContentsMargins(22, 20, 22, 20)
        hl.setSpacing(24)
        self.hero_cover_holder = QtWidgets.QVBoxLayout()
        hl.addLayout(self.hero_cover_holder)
        hv = QtWidgets.QVBoxLayout()
        hv.setSpacing(6)
        cap = QtWidgets.QLabel("CONTINUE READING")
        cap.setStyleSheet("font-size: 11px; font-weight: 700; letter-spacing: 1px; color: %s;" % theme.colors()["link"])
        hv.addWidget(cap)
        self.hero_title = QtWidgets.QLabel("")
        self.hero_title.setObjectName("HeroTitle")
        self.hero_title.setWordWrap(True)
        hv.addWidget(self.hero_title)
        self.hero_author = QtWidgets.QLabel("")
        self.hero_author.setProperty("muted", True)
        hv.addWidget(self.hero_author)
        hv.addSpacing(8)
        self.hero_chapter = QtWidgets.QLabel("")
        hv.addWidget(self.hero_chapter)
        self.hero_bar = QtWidgets.QProgressBar()
        self.hero_bar.setRange(0, 1000)
        self.hero_bar.setFixedHeight(8)
        self.hero_bar.setMaximumWidth(420)
        hv.addWidget(self.hero_bar)
        self.hero_meta = QtWidgets.QLabel("")
        self.hero_meta.setProperty("muted", True)
        hv.addWidget(self.hero_meta)
        self.hero_desc = QtWidgets.QLabel("")
        self.hero_desc.setWordWrap(True)
        self.hero_desc.setProperty("muted", True)
        self.hero_desc.setMaximumHeight(64)
        hv.addWidget(self.hero_desc)
        hv.addStretch(1)
        bh = QtWidgets.QHBoxLayout()
        self.hero_btn = push("Continue Reading", "reading", primary=True)
        self.hero_btn.setMinimumHeight(36)
        self.hero_btn.clicked.connect(lambda: self.hero_sid and self.open_story.emit(self.hero_sid))
        bh.addWidget(self.hero_btn)
        bh.addStretch(1)
        hv.addLayout(bh)
        hl.addLayout(hv, 1)
        self.lay.addWidget(self.hero)
        self.hero_sid = None
        go_lib = lambda: self.ctx.window and self.ctx.window.go(1)
        self.shelves = {
            "current": Shelf("Currently Reading", "Nothing in progress", "Open any story from the Library and it appears here with your place saved.",
                             "Browse the Library", go_lib),
            "want": Shelf("Want to Read", "Your reading list is empty", "Right-click a story in the Library → Reading status → Want to read.",
                          "Browse the Library", go_lib),
            "recent": Shelf("Recently Opened", "No history yet", "Stories you open are listed here, newest first.", "", None),
            "finished": Shelf("Finished", "No finished stories yet", "Stories move here automatically when you reach the end.", "", None),
        }
        for s in self.shelves.values():
            self.lay.addWidget(s)
        # statistics
        stats = QtWidgets.QFrame()
        stats.setObjectName("Panel")
        sl = QtWidgets.QGridLayout(stats)
        sl.setContentsMargins(16, 14, 16, 14)
        sl.setHorizontalSpacing(20)
        st = QtWidgets.QLabel("Reading statistics")
        st.setObjectName("SectionTitle")
        sl.addWidget(st, 0, 0, 1, 2)
        self.stat_labels = {}
        for i, (k, lab) in enumerate((("time", "Total reading time"), ("words", "Words read (estimated)"),
                                      ("finished", "Stories finished"), ("reading", "In progress"))):
            v = QtWidgets.QLabel("0")
            v.setObjectName("StatValue")
            l = QtWidgets.QLabel(lab)
            l.setObjectName("StatLabel")
            box = QtWidgets.QVBoxLayout()
            box.addWidget(v)
            box.addWidget(l)
            sl.addLayout(box, 1, i)
            self.stat_labels[k] = v
        self.chart = ActivityChart()
        sl.addWidget(self.chart, 2, 0, 1, 2)
        self.history = QtWidgets.QListWidget()
        self.history.setMinimumHeight(150)
        self.history.itemActivated.connect(lambda it: self.open_story.emit(it.data(Qt.UserRole)))
        self.history.itemClicked.connect(lambda it: self.open_story.emit(it.data(Qt.UserRole)))
        hcap = QtWidgets.QLabel("Recent reading sessions")
        hcap.setProperty("muted", True)
        hb = QtWidgets.QVBoxLayout()
        hb.addWidget(hcap)
        hb.addWidget(self.history)
        sl.addLayout(hb, 2, 2, 1, 2)
        self.lay.addWidget(stats)
        self.lay.addStretch(1)
        self.reload()

    def reload(self):
        db = self.ctx.db
        root = self.ctx.settings.stories_dir()
        current = db.reading_shelf("current", 60)
        hero = current[0] if current else None
        self.hero.setVisible(hero is not None)
        while self.hero_cover_holder.count():
            it = self.hero_cover_holder.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if hero:
            self.hero_sid = hero["id"]
            self.hero_cover_holder.addWidget(_cover_label(hero, root, 180, 256))
            self.hero_title.setText(hero.get("title", ""))
            self.hero_author.setText("by " + (hero.get("author") or ""))
            n = int(hero.get("chapters") or 0)
            ch = int(hero.get("read_chapter") or 0) + 1
            self.hero_chapter.setText("Chapter %d%s  ·  %s" % (ch, " of %d" % n if n else "", hero.get("read_chapter_title") or ""))
            self.hero_bar.setValue(int(float(hero.get("percent") or 0) * 10))
            self.hero_meta.setText("%d%% of the story read  ·  last opened %s" % (round(float(hero.get("percent") or 0)),
                                                                                    _ago(hero.get("last_opened") or "")))
            d = hero.get("short_description") or hero.get("description") or ""
            self.hero_desc.setText(d[:260] + ("…" if len(d) > 260 else ""))
        rest = current[1:] if hero else current
        self.shelves["current"].set_books(rest if rest or not hero else [], root, self.open_story.emit, self._menu)
        if hero and not rest:
            self.shelves["current"].setVisible(False)
        else:
            self.shelves["current"].setVisible(True)
        for key in ("want", "recent", "finished"):
            self.shelves[key].set_books(db.reading_shelf(key, 40 if key != "recent" else 20), root, self.open_story.emit, self._menu)
        tot = db.reading_totals()
        hrs = tot["seconds"] / 3600.0
        tstr = ("%.1f h" % hrs) if hrs >= 1 else "%d min" % (tot["seconds"] // 60)
        self.totals.setText("%d in progress  ·  %d finished  ·  %s read" % (tot["reading"], tot["finished"], tstr))
        self.stat_labels["time"].setText(tstr)
        self.stat_labels["words"].setText(theme.human_words(db.words_read()))
        self.stat_labels["finished"].setText(str(tot["finished"]))
        self.stat_labels["reading"].setText(str(tot["reading"]))
        self.chart.set_data(db.reading_activity(12))
        self.history.clear()
        for h in db.reading_history(30):
            mins = max(1, h["seconds"] // 60)
            it = QtWidgets.QListWidgetItem("%s   %s — %s   (%d min)" % (h["day"], h["title"], h["author"], mins))
            it.setData(Qt.UserRole, h["story_id"])
            self.history.addItem(it)
        if not self.history.count():
            it = QtWidgets.QListWidgetItem("No reading sessions recorded yet.")
            it.setFlags(Qt.NoItemFlags)
            self.history.addItem(it)

    def _menu(self, sid, gp):
        m = QtWidgets.QMenu(self)
        m.addAction(theme.icon("reading"), "Continue reading", lambda: self.open_story.emit(sid))
        for key, label in (("want", "Move to Want to Read"), ("reading", "Mark as Currently Reading"),
                           ("finished", "Mark as Finished"), ("unread", "Remove from shelves (reset progress)")):
            m.addAction(label, lambda k=key: self._set(sid, k))
        st = self.ctx.db.get_story(sid) or {}
        m.addSeparator()
        fav = bool(st.get("favourite"))
        m.addAction(theme.icon("star"), "Remove from favourites" if fav else "Add to favourites",
                    lambda: (self.ctx.db.set_favourite([sid], not fav), self.ctx.library_changed()))
        exec_(m, gp)

    def _set(self, sid, status):
        self.ctx.db.set_read_status(sid, status)
        if status == "unread":
            with self.ctx.db.transaction() as c:
                c.execute("UPDATE reading SET last_opened='' WHERE story_id=?", (sid,))
        self.reload()
        self.ctx.library_changed()
