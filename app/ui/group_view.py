"""Fimfiction group overview and folder header, built on the Library's own
components, theme tokens and view modes."""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

from ..qt import QtCore, QtGui, QtWidgets, Qt, QSize, QRect, QUrl, Signal, exec_
from . import theme
from .widgets import elide, push, text_width, tool_button

ROLE_FOLDER = Qt.UserRole + 11


def _local_html(html: str, root: str, max_img: int = 360, skip: str = "") -> str:
    """Description HTML for QTextBrowser using the locally cached images
    (works offline). Images keep their aspect ratio and fit the panel."""
    c = theme.colors()
    if not (html or "").strip():
        return "<i style='color:%s'>No description.</i>" % c["muted"]

    def repl(m):
        tag = m.group(0)
        lm = re.search(r'src="ffa-local:([^"]+)"', tag)
        if not lm or (skip and lm.group(1) == skip):
            return ""                      # not cached (never a broken image) or already shown beside the text
        path = os.path.join(root, lm.group(1))
        img = QtGui.QImage(path)
        if img.isNull():
            return ""
        w = min(max_img, img.width())
        return '<img src="%s" width="%d">' % (QUrl.fromLocalFile(path).toString(), w)
    html = re.sub(r"<img[^>]*>", repl, html)
    return "<div style='color:%s;'>%s</div>" % (c["text"], html)


def _plain(html: str) -> str:
    t = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", html or "", flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"&nbsp;", " ", t)
    t = re.sub(r"&amp;", "&", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _pix(path: str, w: int, h: int, crop: bool = True) -> Optional[QtGui.QPixmap]:
    if not path or not os.path.isfile(path):
        return None
    src = QtGui.QPixmap(path)
    if src.isNull():
        return None
    mode = Qt.KeepAspectRatioByExpanding if crop else Qt.KeepAspectRatio
    sc = src.scaled(w * 2, h * 2, mode, Qt.SmoothTransformation)
    if crop:
        sc = sc.copy((sc.width() - w * 2) // 2, (sc.height() - h * 2) // 2, w * 2, h * 2)
    sc.setDevicePixelRatio(2.0)
    return sc


class AutoBrowser(QtWidgets.QTextBrowser):
    """Height follows the document up to max_h; beyond that it scrolls. Wraps, never scrolls sideways."""

    def __init__(self, max_h: int):
        super().__init__()
        self.max_h = max_h
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setLineWrapMode(QtWidgets.QTextEdit.WidgetWidth)
        self.document().documentLayout().documentSizeChanged.connect(lambda *_: self.updateGeometry())

    def content_height(self) -> int:
        self.document().setTextWidth(max(100, self.viewport().width()))
        return int(self.document().size().height()) + 8

    def sizeHint(self):
        return QSize(400, min(self.max_h, self.content_height()))

    def minimumSizeHint(self):
        return QSize(100, min(60, self.content_height()))


def _browser(max_h: int) -> QtWidgets.QTextBrowser:
    b = AutoBrowser(max_h)
    b.setOpenExternalLinks(True)
    b.setFrameShape(QtWidgets.QFrame.NoFrame)
    b.setStyleSheet("QTextBrowser { background: transparent; }")
    return b


# ===================================================================== folder header
class FolderHeader(QtWidgets.QFrame):
    """Bounded header above a Fimfiction folder's stories: image + description."""
    open_group = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Panel")
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(14)
        self.img = QtWidgets.QLabel()
        self.img.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.img.setMaximumWidth(320)
        h.addWidget(self.img)
        v = QtWidgets.QVBoxLayout()
        v.setSpacing(2)
        self.parent_lbl = QtWidgets.QLabel()
        self.parent_lbl.setProperty("muted", True)
        self.parent_lbl.linkActivated.connect(lambda l: self.open_group.emit(int(l)))
        v.addWidget(self.parent_lbl)
        self.desc = _browser(10000)          # the splitter bounds it; it scrolls when shorter than its text
        v.addWidget(self.desc, 1)
        h.addLayout(v, 1)

    def show_folder(self, f: Optional[Dict[str, Any]]):
        if not f or f.get("kind") != "fimfiction" or not (f.get("group_id") or f.get("description_html")):
            self.setVisible(False)
            return
        root = self.ctx.settings.stories_dir()
        pm = _pix(os.path.join(root, f["image_path"]), 320, 240, crop=False) if f.get("image_path") else None
        self.img.setVisible(pm is not None)
        self._img_h = 0
        if pm is not None:
            self.img.setPixmap(pm)
            self._img_h = int(pm.height() / pm.devicePixelRatio())
        g = self.ctx.db.get_group(f["group_id"]) if f.get("group_id") else None
        c = theme.colors()
        crumbs = []                          # breadcrumb: group > parent folders (the name itself is the page title)
        if g:
            crumbs.append("<a href='%d' style='color:%s'>%s</a>" % (g["id"], c["link"], g["name"]))
        chain, p = [], f.get("parent_id")
        while p:
            pf = self.ctx.db.get_folder(p)
            if not pf:
                break
            chain.insert(0, pf["name"])
            p = pf.get("parent_id")
        crumbs.extend(chain)
        bits = [" \u203a ".join(crumbs)] if crumbs else []
        bits.append("%d stories" % (f.get("total") or 0))
        if f.get("removed"):
            bits.append("<span style='color:%s'>no longer on Fimfiction</span>" % c["danger"])
        self.parent_lbl.setText("  \u00b7  ".join(bits))
        self.desc.setHtml(_local_html(f.get("description_html"), root, skip=f.get("image_path") if pm is not None else ""))
        self.setVisible(True)

    def preferred_height(self) -> int:
        """Grow with the content up to a sensible limit (the user can drag the splitter further)."""
        return max(90, min(380, max(self.desc.content_height() + 40, getattr(self, "_img_h", 0) + 24)))


# ===================================================================== folder cards
class FolderModel(QtCore.QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.folders: List[Dict[str, Any]] = []

    def set_folders(self, f):
        self.beginResetModel()
        self.folders = f
        self.endResetModel()

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.folders)

    def data(self, idx, role=Qt.DisplayRole):
        if not idx.isValid():
            return None
        f = self.folders[idx.row()]
        if role == ROLE_FOLDER:
            return f
        if role == Qt.DisplayRole:
            return f["name"]
        if role == Qt.ToolTipRole:
            return _plain(f.get("description_html"))[:400] or f["name"]
        return None


class FolderCardDelegate(QtWidgets.QStyledItemDelegate):
    """Folder cards in the Library's three layouts. Artwork when the folder
    description has an image, otherwise a formatted description excerpt."""

    def __init__(self, root_fn, parent=None):
        super().__init__(parent)
        self.root_fn = root_fn
        self.mode = "grid"

    def sizeHint(self, option, index):
        return {"grid": QSize(236, 250), "compact": QSize(400, 54)}.get(self.mode, QSize(400, 150))

    def _visual(self, p, r: QRect, f, base):
        """Image (no distortion) or a description excerpt - never an empty box."""
        c = theme.colors()
        pm = _pix(os.path.join(self.root_fn(), f["image_path"]), r.width(), r.height()) if f.get("image_path") else None
        path = QtGui.QPainterPath()
        path.addRoundedRect(QtCore.QRectF(r), 5, 5)
        p.save()
        p.setClipPath(path)
        if pm is not None:
            p.drawPixmap(r, pm)
        else:
            p.fillRect(r, QtGui.QColor(c["card_head"]))
            text = _plain(f.get("description_html")) or f["name"]
            ff = QtGui.QFont("Georgia")
            ff.setPixelSize(max(11, min(15, r.height() // 9)))
            ff.setItalic(not _plain(f.get("description_html")))
            p.setFont(ff)
            p.setPen(QtGui.QColor(c["muted"]))
            p.drawText(r.adjusted(12, 10, -12, -10), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, text[:600])
            g = QtGui.QLinearGradient(0, r.bottom() - 30, 0, r.bottom())
            g.setColorAt(0, QtGui.QColor(0, 0, 0, 0))
            g.setColorAt(1, QtGui.QColor(c["card_head"]))
            p.fillRect(QRect(r.x(), r.bottom() - 30, r.width(), 31), g)
        p.restore()
        p.setPen(QtGui.QPen(QtGui.QColor(c["border"]), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QtCore.QRectF(r), 5, 5)

    def paint(self, p, option, index):
        f = index.data(ROLE_FOLDER)
        c = theme.colors()
        p.save()
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        base = QtGui.QFont(option.font)
        if base.pixelSize() <= 0:
            base.setPixelSize(13)
        sel = bool(option.state & QtWidgets.QStyle.State_Selected)
        hov = bool(option.state & QtWidgets.QStyle.State_MouseOver)
        r = option.rect.adjusted(6, 5, -8, -5)
        p.setPen(QtGui.QPen(QtGui.QColor(c["link"] if sel else c["shadow"] if hov else c["border"]), 1.2))
        p.setBrush(QtGui.QColor(c["select"] if sel else c["card"]))
        p.drawRoundedRect(QtCore.QRectF(r), 6, 6)
        tf = QtGui.QFont(base)
        tf.setBold(True)
        tf.setPixelSize(14)
        mf = QtGui.QFont(base)
        mf.setPixelSize(12)
        count = "%d stor%s" % (f.get("total") or 0, "y" if f.get("total") == 1 else "ies")
        if f.get("removed"):
            count += " · removed on Fimfiction"
        if self.mode == "grid":
            self._visual(p, QRect(r.x() + 8, r.y() + 8, r.width() - 16, r.height() - 66), f, base)
            p.setFont(tf)
            p.setPen(QtGui.QColor(c["link"]))
            p.drawText(QRect(r.x() + 10, r.bottom() - 54, r.width() - 20, 22), Qt.AlignVCenter, elide(f["name"], tf, r.width() - 20))
            p.setFont(mf)
            p.setPen(QtGui.QColor(c["muted"]))
            p.drawText(QRect(r.x() + 10, r.bottom() - 30, r.width() - 20, 20), Qt.AlignVCenter, count)
        elif self.mode == "compact":
            self._visual(p, QRect(r.x() + 6, r.y() + 5, 64, r.height() - 10), f, base)
            p.setFont(tf)
            p.setPen(QtGui.QColor(c["link"]))
            w = r.width() - 260
            p.drawText(QRect(r.x() + 82, r.y(), w, r.height()), Qt.AlignVCenter, elide(f["name"], tf, w))
            p.setFont(mf)
            p.setPen(QtGui.QColor(c["muted"]))
            p.drawText(QRect(r.right() - 170, r.y(), 160, r.height()), Qt.AlignVCenter | Qt.AlignRight, count)
        else:
            vw = 200
            self._visual(p, QRect(r.x() + 8, r.y() + 8, vw, r.height() - 16), f, base)
            x = r.x() + vw + 22
            w = r.right() - x - 12
            p.setFont(tf)
            p.setPen(QtGui.QColor(c["link"]))
            p.drawText(QRect(x, r.y() + 8, w, 22), Qt.AlignVCenter, elide(f["name"], tf, w))
            p.setFont(mf)
            p.setPen(QtGui.QColor(c["muted"]))
            p.drawText(QRect(x, r.y() + 30, w, 18), Qt.AlignVCenter, count)
            p.setFont(base)
            p.setPen(QtGui.QColor(c["text"]))
            p.drawText(QRect(x, r.y() + 54, w, r.height() - 64), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap,
                       _plain(f.get("description_html"))[:700] or "No description.")
        p.restore()


class GroupOverview(QtWidgets.QWidget):
    open_folder = Signal(int)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.gid: Optional[int] = None
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 14, 6)
        lay.setSpacing(10)
        self.banner = QtWidgets.QLabel()
        self.banner.setFixedHeight(150)
        self.banner.setMinimumWidth(10)
        self.banner.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Fixed)
        self.banner.setAlignment(Qt.AlignCenter)
        self.banner.setObjectName("Hero")
        lay.addWidget(self.banner)
        head = QtWidgets.QHBoxLayout()
        head.setSpacing(14)
        self.icon = QtWidgets.QLabel()
        self.icon.setFixedSize(88, 88)
        self.icon.setStyleSheet("border: 3px solid %s; border-radius: 6px; background: %s;" % (theme.colors()["card"], theme.colors()["card"]))
        head.addWidget(self.icon, 0, Qt.AlignTop)
        tv = QtWidgets.QVBoxLayout()
        tv.setSpacing(2)
        self.name = QtWidgets.QLabel()
        self.name.setObjectName("PageTitle")
        self.meta = QtWidgets.QLabel()
        self.meta.setProperty("muted", True)
        self.meta.setOpenExternalLinks(True)
        tv.addWidget(self.name)
        tv.addWidget(self.meta)
        tv.addStretch(1)
        head.addLayout(tv, 1)
        bv = QtWidgets.QVBoxLayout()
        self.dl_btn = push("Download entire group", "download", primary=True)
        self.dl_btn.clicked.connect(self._download_all)
        self.refresh_btn = push("Refresh group", "retry")
        self.refresh_btn.clicked.connect(self._refresh)
        self.web_btn = push("Open on Fimfiction", "external")
        self.web_btn.clicked.connect(lambda: self.gid and QtGui.QDesktopServices.openUrl(QUrl(self.ctx.db.get_group(self.gid)["url"])))
        for b in (self.dl_btn, self.refresh_btn, self.web_btn):
            bv.addWidget(b)
        head.addLayout(bv)
        lay.addLayout(head)
        self.desc = _browser(10000)                       # scrolls on its own inside the splitter
        self.desc_frame = desc_frame = QtWidgets.QFrame()
        desc_frame.setObjectName("Panel")
        dl = QtWidgets.QVBoxLayout(desc_frame)
        dl.setContentsMargins(12, 8, 12, 8)
        dl.addWidget(self.desc)
        self.split = QtWidgets.QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(desc_frame)
        lower = QtWidgets.QWidget()
        lay2 = QtWidgets.QVBoxLayout(lower)
        lay2.setContentsMargins(0, 6, 0, 0)
        self.split.addWidget(lower)
        self.split.setStretchFactor(1, 1)
        lay.addWidget(self.split, 1)
        bar = QtWidgets.QHBoxLayout()
        cap = QtWidgets.QLabel("Folders")
        cap.setObjectName("SectionTitle")
        bar.addWidget(cap)
        self.count = QtWidgets.QLabel()
        self.count.setProperty("muted", True)
        bar.addWidget(self.count)
        bar.addStretch(1)
        self.view_btns = {}
        grp = QtWidgets.QButtonGroup(self)
        for mode, icon_name, tip in (("detailed", "list", "Detailed list"), ("grid", "all", "Grid"), ("compact", "queue", "Compact list")):
            b = tool_button(icon_name, tip, checkable=True)
            grp.addButton(b)
            b.clicked.connect(lambda _=False, m=mode: self.set_mode(m))
            bar.addWidget(b)
            self.view_btns[mode] = b
        lay2.addLayout(bar)
        self.model = FolderModel(self)
        self.view = QtWidgets.QListView()                 # scrolls independently of the description
        self.delegate = FolderCardDelegate(ctx.settings.stories_dir, self.view)
        self.view.setItemDelegate(self.delegate)
        self.view.setModel(self.model)
        self.view.setMouseTracking(True)
        self.view.setUniformItemSizes(True)
        self.view.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setStyleSheet("QListView { background: transparent; border: none; }")
        self.view.clicked.connect(lambda i: self.open_folder.emit(i.data(ROLE_FOLDER)["id"]))
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._menu)
        lay2.addWidget(self.view, 1)
        self.set_mode(ctx.settings.get("library_view", "detailed"), save=False)

    def set_mode(self, mode, save=True):
        mode = mode if mode in ("detailed", "grid", "compact") else "detailed"
        self.view_btns[mode].setChecked(True)
        self.delegate.mode = mode
        grid = mode == "grid"
        self.view.setViewMode(QtWidgets.QListView.IconMode if grid else QtWidgets.QListView.ListMode)
        self.view.setFlow(QtWidgets.QListView.LeftToRight if grid else QtWidgets.QListView.TopToBottom)
        self.view.setWrapping(grid)
        self.view.setResizeMode(QtWidgets.QListView.Adjust)
        self.view.setMovement(QtWidgets.QListView.Static)
        if save:
            self.ctx.settings.set("library_view", mode)
        self.view.doItemsLayout()

    def show_group(self, gid: int):
        self.gid = gid
        g = self.ctx.db.get_group(gid) or {"name": "Group %d" % gid, "stats": {}}
        root = self.ctx.settings.stories_dir()
        w = max(600, self.banner.width())
        bp = _pix(os.path.join(root, g["banner_path"]), w, 150) if g.get("banner_path") else None
        self.banner.setVisible(bp is not None)
        if bp is not None:
            self.banner.setPixmap(bp)
        ip = _pix(os.path.join(root, g["icon_path"]), 82, 82, crop=False) if g.get("icon_path") else None
        self.icon.setVisible(ip is not None)
        if ip is not None:
            self.icon.setPixmap(ip)
        self.name.setText(g.get("name", ""))
        allf = self.ctx.db.group_folders(gid)
        ids = {f["id"] for f in allf}
        folders = [f for f in allf if f.get("parent_id") not in ids]
        st = g.get("stats") or {}
        c = theme.colors()
        bits = []
        if g.get("founder"):
            bits.append("Founded by <a href='%s' style='color:%s'>%s</a>" % (g.get("founder_url", ""), c["link"], g["founder"]))
        for k in ("members", "stories"):
            if st.get(k):
                bits.append("{:,} {}".format(st[k], k))
        archived = sum(1 for sid in {s for f in allf for s in self.ctx.db.folder_story_ids(f["id"])}
                       if (self.ctx.db.get_story(sid) or {}).get("dl_state") == "done")
        bits.append("%d folders" % len(allf))
        bits.append("%d stories archived" % archived)
        if g.get("date_indexed"):
            bits.append("indexed " + g["date_indexed"][:10])
        self.meta.setText("  ·  ".join(bits))
        self.desc.setHtml(_local_html(g.get("description_html"), root))
        QtCore.QTimer.singleShot(0, lambda: self.split.setSizes([min(320, self.desc.content_height() + 24),
                                                                  max(200, self.split.height() - 320)]))
        QtCore.QTimer.singleShot(0, lambda: self.resizeEvent(QtGui.QResizeEvent(self.size(), self.size())))
        self.model.set_folders(sorted(folders, key=lambda f: (f.get("removed") or 0, f["name"].lower())))
        self.count.setText("  %d" % len(folders))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.gid is not None and self.banner.isVisible():
            g = self.ctx.db.get_group(self.gid) or {}
            bp = _pix(os.path.join(self.ctx.settings.stories_dir(), g.get("banner_path") or ""), self.banner.width(), 150)
            if bp is not None:
                self.banner.setPixmap(bp)

    def _download_all(self):
        g = self.ctx.db.get_group(self.gid)
        if g:
            self.ctx.manager.start_group(g["url"], download=True)
            self.ctx.status("Downloading every folder of “%s” — progress is in the Downloader" % g["name"])

    def _refresh(self):
        g = self.ctx.db.get_group(self.gid)
        if g:
            self.ctx.manager.start_group(g["url"], download=False)
            self.ctx.status("Refreshing “%s” (folders, descriptions, images, new stories)…" % g["name"])

    def _menu(self, pos):
        idx = self.view.indexAt(pos)
        if not idx.isValid():
            return
        f = idx.data(ROLE_FOLDER)
        m = QtWidgets.QMenu(self)
        m.addAction(theme.icon("folder"), "Open folder", lambda: self.open_folder.emit(f["id"]))
        m.addAction(theme.icon("download"), "Download this folder (and sub-folders)",
                    lambda: self.ctx.status("Queued %d stories" % self.ctx.manager.download_folder(f["id"])))
        m.addAction(theme.icon("retry"), "Refresh metadata",
                    lambda: self.ctx.manager.start_group(self.ctx.db.get_group(self.gid)["url"], download=False,
                                                         only_folders=[f["ff_folder_id"]]))
        if f.get("source_url"):
            m.addAction(theme.icon("external"), "Open on Fimfiction", lambda: QtGui.QDesktopServices.openUrl(QUrl(f["source_url"])))
        exec_(m, self.view.viewport().mapToGlobal(pos))
