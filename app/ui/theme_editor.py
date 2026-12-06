"""Settings -> Appearance -> Custom Theme Editor.

Edits theme presets (app/themes.py): application colours, reader appearance (colours, background image,
opacity, overlay, typography) and logos.  Every change previews live across the whole app; nothing is
written until Save.  Built-in themes are read-only ("Customise" makes an editable copy).
"""
from __future__ import annotations

import copy
import hashlib
import os
from typing import Any, Dict, Optional

from .. import themes
from ..qt import HAS_WEBENGINE, QtCore, QtGui, QtWidgets, Qt, QUrl, Signal
from ..reader.assets import FONTS, background_css, reader_css
from . import theme

SAMPLE = """<header><h1>The Lantern in the Library</h1><h2>by A. Demo Author</h2></header>
<article class="chapter"><header><h1>Chapter 1: Closing Time</h1></header>
<p>The last lamp in the reading room still burned when the clock struck eleven. Quill Ink set down her pen,
stretched, and looked across the long tables at the shelves that climbed into the dark.</p>
<p>&ldquo;Five more minutes,&rdquo; she promised the empty room, and opened the book again. Somewhere above
her a page turned by itself, and she pretended not to notice.</p>
<p>Outside, the snow kept falling on <a href="#">Canterlot</a>, soft and patient, as if it had all night.</p>
<hr><p>She read until the lamp guttered, and then she read by moonlight.</p></article>"""


def _swatch(c: str, size: int = 18) -> QtGui.QIcon:
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtGui.QColor(c))
    p = QtGui.QPainter(pm)
    p.setPen(QtGui.QColor(0, 0, 0, 90))
    p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return QtGui.QIcon(pm)


def theme_icon(t: Dict[str, Any], w: int = 42, h: int = 26) -> QtGui.QIcon:
    c = themes.app_colors(t)
    r = themes.reader_settings(t)
    pm = QtGui.QPixmap(w, h)
    pm.fill(QtGui.QColor(c["bg"]))
    p = QtGui.QPainter(pm)
    p.fillRect(0, 0, w, 7, QtGui.QColor(c["top"]))
    p.fillRect(0, 7, 9, h - 7, QtGui.QColor(c["side"]))
    p.fillRect(12, 10, 14, 13, QtGui.QColor(c["card"]))
    p.fillRect(28, 10, 12, 13, QtGui.QColor(r["page_bg"] or r["bg"]))
    p.fillRect(14, 19, 9, 2, QtGui.QColor(c["accent"]))
    p.setPen(QtGui.QColor(0, 0, 0, 80))
    p.drawRect(0, 0, w - 1, h - 1)
    p.end()
    return QtGui.QIcon(pm)


def process_image(data: bytes, rel: str) -> Optional[bytes]:
    """Decode with Qt; logos -> PNG <= 512 px, backgrounds -> <= 2560 px (JPEG unless transparent).
    Returns None when the bytes are not a usable image.  Used for editor imports and .fagtheme imports."""
    img = QtGui.QImage()
    if not img.loadFromData(data) or img.isNull():
        return None
    name = rel.rsplit("/", 1)[-1].lower()
    is_logo = name.startswith("logo") or name.startswith("preview")
    limit = themes.LOGO_MAX if is_logo else 2560
    changed = False
    if img.width() > limit or img.height() > limit:
        img = img.scaled(limit, limit, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        changed = True
    kind = themes.image_kind(data)
    want_png = is_logo or img.hasAlphaChannel() or name.endswith(".png")
    if not changed and ((kind == "png" and want_png) or (kind == "jpeg" and not want_png)):
        return data
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.WriteOnly)
    img.save(buf, "PNG" if want_png else "JPEG", -1 if want_png else 88)
    return bytes(buf.data())


class ColorRow(QtWidgets.QWidget):
    changed = Signal(str, str)
    picked = Signal(str)

    def __init__(self, key: str, label: str, value: str, default: str, parent=None):
        super().__init__(parent)
        self.key, self.default = key, default
        h = QtWidgets.QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        self.lab = QtWidgets.QLabel(label)
        self.lab.setMinimumWidth(170)
        h.addWidget(self.lab, 1)
        self.sw = QtWidgets.QToolButton()
        self.sw.setToolTip("Pick a colour")
        self.sw.setAutoRaise(False)
        self.sw.setIconSize(QtCore.QSize(22, 16))
        self.sw.clicked.connect(self._pick)
        self.sw.setAccessibleName(label + " colour")
        h.addWidget(self.sw)
        self.edit = QtWidgets.QLineEdit()
        self.edit.setFixedWidth(108)
        self.edit.setToolTip("HEX (#3b68af) or RGB (59, 104, 175)")
        self.edit.setAccessibleName(label + " value")
        self.edit.editingFinished.connect(self._typed)
        h.addWidget(self.edit)
        self.reset = QtWidgets.QToolButton()
        self.reset.setText("↺")
        self.reset.setToolTip("Reset to the base theme's colour")
        self.reset.clicked.connect(lambda: self.set_value(self.default, emit=True))
        h.addWidget(self.reset)
        self.set_value(value)

    def set_value(self, v: str, emit: bool = False):
        self.value = v
        self.sw.setIcon(QtGui.QIcon(self._wide(v)))
        self.edit.setText(v)
        self.reset.setEnabled(v != self.default)
        if emit:
            self.changed.emit(self.key, v)

    @staticmethod
    def _wide(c):
        pm = QtGui.QPixmap(22, 16)
        pm.fill(QtGui.QColor(c))
        p = QtGui.QPainter(pm)
        p.setPen(QtGui.QColor(0, 0, 0, 100))
        p.drawRect(0, 0, 21, 15)
        p.end()
        return pm

    def _typed(self):
        c = themes.parse_color(self.edit.text())
        if c is None:
            self.edit.setText(self.value)
            return
        if c != self.value:
            self.set_value(c, emit=True)
        self.picked.emit(self.key)

    def _pick(self):
        self.picked.emit(self.key)
        col = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.value), self, self.lab.text())
        if col.isValid():
            self.set_value(col.name(), emit=True)

    def mousePressEvent(self, e):
        self.picked.emit(self.key)
        super().mousePressEvent(e)


class RgbPanel(QtWidgets.QGroupBox):
    """R/G/B sliders for the colour selected in the list."""
    changed = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__("Selected colour", parent)
        g = QtWidgets.QGridLayout(self)
        self.name = QtWidgets.QLabel("Click a colour to adjust it")
        self.name.setWordWrap(True)
        g.addWidget(self.name, 0, 0, 1, 3)
        self.big = QtWidgets.QLabel()
        self.big.setFixedHeight(34)
        g.addWidget(self.big, 1, 0, 1, 3)
        self.sl, self.sp = {}, {}
        for i, ch in enumerate("RGB"):
            g.addWidget(QtWidgets.QLabel(ch), 2 + i, 0)
            s = QtWidgets.QSlider(Qt.Horizontal)
            s.setRange(0, 255)
            s.setAccessibleName("%s channel" % ch)
            sp = QtWidgets.QSpinBox()
            sp.setRange(0, 255)
            s.valueChanged.connect(sp.setValue)
            sp.valueChanged.connect(s.setValue)
            sp.valueChanged.connect(self._moved)
            g.addWidget(s, 2 + i, 1)
            g.addWidget(sp, 2 + i, 2)
            self.sl[ch], self.sp[ch] = s, sp
        self.key = None
        self.setEnabled(False)

    def show_color(self, key: str, label: str, value: str):
        self.key = None
        self.name.setText(label)
        r, g, b = themes.rgb(value)
        for ch, v in zip("RGB", (r, g, b)):
            self.sp[ch].setValue(v)
        self._paint(value)
        self.key = key
        self.setEnabled(True)

    def _paint(self, c):
        self.big.setStyleSheet("background: %s; border: 1px solid rgba(0,0,0,0.25); border-radius: 4px;" % c)

    def _moved(self, *_):
        c = themes.hexc(self.sp["R"].value(), self.sp["G"].value(), self.sp["B"].value())
        self._paint(c)
        if self.key:
            self.changed.emit(self.key, c)


class ThemeEditor(QtWidgets.QDialog):
    def __init__(self, ctx, parent=None, select: Optional[str] = None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Custom Theme Editor")
        self.resize(1180, 780)
        self.saved_id = ctx.settings.get("theme", "fimfiction-light")
        self.work: Dict[str, Any] = {}
        self.dirty = False
        self._loading = False
        self.rows: Dict[str, ColorRow] = {}
        self.rrows: Dict[str, ColorRow] = {}
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._preview)

        root = QtWidgets.QHBoxLayout(self)
        # ---- presets
        left = QtWidgets.QVBoxLayout()
        cap = QtWidgets.QLabel("Theme presets")
        cap.setObjectName("SectionTitle")
        left.addWidget(cap)
        self.list = QtWidgets.QListWidget()
        self.list.setIconSize(QtCore.QSize(42, 26))
        self.list.setMinimumWidth(230)
        self.list.currentItemChanged.connect(self._selected)
        left.addWidget(self.list, 1)
        grid = QtWidgets.QGridLayout()
        self.btn = {}
        for i, (k, label, fn) in enumerate((("new", "New", self._new), ("dup", "Duplicate", self._dup),
                                            ("ren", "Rename", self._rename), ("del", "Delete", self._delete),
                                            ("imp", "Import…", self._import), ("exp", "Export…", self._export))):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(fn)
            grid.addWidget(b, i // 2, i % 2)
            self.btn[k] = b
        left.addLayout(grid)
        root.addLayout(left)

        # ---- editor
        right = QtWidgets.QVBoxLayout()
        head = QtWidgets.QFormLayout()
        self.name = QtWidgets.QLineEdit()
        self.name.textEdited.connect(lambda v: self._set_top("name", v))
        head.addRow("Name", self.name)
        self.desc = QtWidgets.QLineEdit()
        self.desc.textEdited.connect(lambda v: self._set_top("description", v))
        head.addRow("Description", self.desc)
        self.base = QtWidgets.QComboBox()
        self.base.addItem("Light", "light")
        self.base.addItem("Dark", "dark")
        self.base.currentIndexChanged.connect(lambda i: self._set_top("base", self.base.itemData(i)))
        head.addRow("Base theme", self.base)
        right.addLayout(head)
        self.locked = QtWidgets.QFrame()
        self.locked.setObjectName("Banner")
        lh = QtWidgets.QHBoxLayout(self.locked)
        lh.addWidget(QtWidgets.QLabel("Built-in themes are read-only."), 1)
        cust = QtWidgets.QPushButton("Customise (make an editable copy)")
        cust.setProperty("primary", True)
        cust.clicked.connect(self._dup)
        lh.addWidget(cust)
        right.addWidget(self.locked)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._app_tab(), "Application colours")
        self.tabs.addTab(self._reader_tab(), "Reader appearance")
        self.tabs.addTab(self._logo_tab(), "Logos")
        right.addWidget(self.tabs, 1)
        self.warn = QtWidgets.QLabel()
        self.warn.setWordWrap(True)
        self.warn.setTextFormat(Qt.RichText)
        right.addWidget(self.warn)
        bar = QtWidgets.QHBoxLayout()
        self.reset_all = QtWidgets.QPushButton("Reset all colours")
        self.reset_all.clicked.connect(self._reset_all)
        bar.addWidget(self.reset_all)
        bar.addStretch(1)
        self.revert = QtWidgets.QPushButton("Revert changes")
        self.revert.clicked.connect(lambda: self._load(self.work.get("id")))
        bar.addWidget(self.revert)
        self.save_btn = QtWidgets.QPushButton("Save")
        self.save_btn.clicked.connect(self._save)
        bar.addWidget(self.save_btn)
        self.use_btn = QtWidgets.QPushButton("Save and use this theme")
        self.use_btn.setProperty("primary", True)
        self.use_btn.clicked.connect(self._use)
        bar.addWidget(self.use_btn)
        close = QtWidgets.QPushButton("Close")
        close.clicked.connect(self.close)
        bar.addWidget(close)
        right.addLayout(bar)
        root.addLayout(right, 1)
        self._fill_list(select or self.saved_id)

    # ------------------------------------------------------------- tabs
    def _app_tab(self):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        sc = QtWidgets.QScrollArea()
        sc.setWidgetResizable(True)
        inner = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(inner)
        groups: Dict[str, QtWidgets.QVBoxLayout] = {}
        for key, label, group in themes.APP_FIELDS:
            if group not in groups:
                gb = QtWidgets.QGroupBox(group)
                groups[group] = QtWidgets.QVBoxLayout(gb)
                v.addWidget(gb)
            row = ColorRow(key, label, "#000000", "#000000")
            row.changed.connect(self._app_color)
            row.picked.connect(lambda k, l=label: self._pick_app(k))
            groups[group].addWidget(row)
            self.rows[key] = row
        v.addStretch(1)
        sc.setWidget(inner)
        h.addWidget(sc, 3)
        side = QtWidgets.QVBoxLayout()
        self.rgb = RgbPanel()
        self.rgb.changed.connect(self._rgb_changed)
        side.addWidget(self.rgb)
        self.mini = QtWidgets.QLabel()
        self.mini.setWordWrap(True)
        self.mini.setTextFormat(Qt.RichText)
        side.addWidget(self.mini)
        side.addStretch(1)
        h.addLayout(side, 2)
        return w

    def _reader_tab(self):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        sc = QtWidgets.QScrollArea()
        sc.setWidgetResizable(True)
        inner = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(inner)
        gb = QtWidgets.QGroupBox("Colours")
        gv = QtWidgets.QVBoxLayout(gb)
        for key, label in themes.READER_COLOR_FIELDS:
            row = ColorRow(key, label, "#000000", "#000000")
            row.changed.connect(self._reader_color)
            gv.addWidget(row)
            self.rrows[key] = row
        v.addWidget(gb)
        gb = QtWidgets.QGroupBox("Background image or texture")
        f = QtWidgets.QFormLayout(gb)
        hb = QtWidgets.QHBoxLayout()
        self.bg_thumb = QtWidgets.QLabel()
        self.bg_thumb.setFixedSize(96, 60)
        self.bg_thumb.setStyleSheet("border: 1px solid rgba(0,0,0,0.2);")
        hb.addWidget(self.bg_thumb)
        b = QtWidgets.QPushButton("Choose…")
        b.clicked.connect(lambda: self._choose_image("bg"))
        hb.addWidget(b)
        b = QtWidgets.QPushButton("Remove")
        b.clicked.connect(lambda: self._set_reader("bg_image", ""))
        hb.addWidget(b)
        hb.addStretch(1)
        f.addRow("Image", hb)
        self.bg_size = QtWidgets.QComboBox()
        for k, lab in (("cover", "Fill the window (crop)"), ("contain", "Fit inside the window"),
                       ("auto", "Original size"), ("tile", "Tile (repeat)")):
            self.bg_size.addItem(lab, k)
        self.bg_size.currentIndexChanged.connect(lambda i: self._set_reader("bg_size", self.bg_size.itemData(i)))
        f.addRow("Scaling", self.bg_size)
        self.bg_pos = QtWidgets.QComboBox()
        for k in ("center", "top", "bottom", "left", "right"):
            self.bg_pos.addItem(k.title(), k)
        self.bg_pos.currentIndexChanged.connect(lambda i: self._set_reader("bg_position", self.bg_pos.itemData(i)))
        f.addRow("Position", self.bg_pos)
        self.bg_rep = QtWidgets.QCheckBox("Repeat the image")
        self.bg_rep.toggled.connect(lambda v: self._set_reader("bg_repeat", bool(v)))
        f.addRow("", self.bg_rep)
        self.sliders = {}
        for key, label in (("bg_opacity", "Image opacity"), ("overlay_opacity", "Overlay opacity"),
                           ("page_opacity", "Reading-area opacity")):
            s = QtWidgets.QSlider(Qt.Horizontal)
            s.setRange(0, 100)
            s.setAccessibleName(label)
            lab = QtWidgets.QLabel("100%")
            lab.setMinimumWidth(40)
            s.valueChanged.connect(lambda val, k=key, l=lab: (l.setText("%d%%" % val), self._set_reader(k, val / 100.0)))
            row = QtWidgets.QHBoxLayout()
            row.addWidget(s, 1)
            row.addWidget(lab)
            f.addRow(label, row)
            self.sliders[key] = s
        v.addWidget(gb)
        gb = QtWidgets.QGroupBox("Typography and layout")
        f = QtWidgets.QFormLayout(gb)
        self.font = QtWidgets.QComboBox()
        self.font.setEditable(True)
        self.font.addItems(FONTS)
        self.font.currentTextChanged.connect(lambda t: self._set_reader("font_family", t))
        f.addRow("Font", self.font)
        self.spins = {}
        for key, label, lo, hi, step, suf, dec in (("font_size", "Text size", 12, 34, 1, " px", 0),
                                                   ("line_height", "Line spacing", 1.1, 2.4, 0.05, "", 2),
                                                   ("paragraph_spacing", "Paragraph spacing", 0, 2.5, 0.1, " em", 1),
                                                   ("text_width", "Page width", 420, 1400, 20, " px", 0),
                                                   ("margin", "Side margins", 0, 160, 4, " px", 0)):
            sp = QtWidgets.QDoubleSpinBox() if dec else QtWidgets.QSpinBox()
            if dec:
                sp.setDecimals(dec)
            sp.setRange(lo, hi)
            sp.setSingleStep(step)
            sp.setSuffix(suf)
            sp.valueChanged.connect(lambda val, k=key, d=dec: self._set_reader(k, round(val, 2) if d else int(val)))
            f.addRow(label, sp)
            self.spins[key] = sp
        self.indent = QtWidgets.QCheckBox("Indent paragraphs")
        self.indent.toggled.connect(lambda val: self._set_reader("indent", bool(val)))
        f.addRow("", self.indent)
        v.addWidget(gb)
        v.addStretch(1)
        sc.setWidget(inner)
        h.addWidget(sc, 2)
        if HAS_WEBENGINE:
            from ..qt import QWebEngineView
            self.preview = QWebEngineView()
        else:
            self.preview = QtWidgets.QTextBrowser()
        self.preview.setMinimumWidth(380)
        h.addWidget(self.preview, 3)
        return w

    def _logo_tab(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        note = QtWidgets.QLabel("PNG, JPEG or GIF; transparency is kept. Logos are scaled to at most 512×512 and "
                                "stored inside the theme, so they travel with exported themes. FAG's own logo files "
                                "are never changed.")
        note.setWordWrap(True)
        v.addWidget(note)
        self.logo_prev = {}
        for key, label in (("app", "Application logo (title bar and window icon)"),
                           ("reader", "HTML reader logo (exported readers)")):
            gb = QtWidgets.QGroupBox(label)
            h = QtWidgets.QHBoxLayout(gb)
            lab = QtWidgets.QLabel()
            lab.setFixedSize(112, 112)
            lab.setAlignment(Qt.AlignCenter)
            lab.setStyleSheet("border: 1px dashed rgba(0,0,0,0.25); border-radius: 6px;")
            h.addWidget(lab)
            b = QtWidgets.QPushButton("Import…")
            b.clicked.connect(lambda _=False, k=key: self._choose_image(k))
            h.addWidget(b)
            b = QtWidgets.QPushButton("Reset to FAG logo")
            b.clicked.connect(lambda _=False, k=key: self._set_logo(k, ""))
            h.addWidget(b)
            h.addStretch(1)
            v.addWidget(gb)
            self.logo_prev[key] = lab
        v.addStretch(1)
        return w

    # ------------------------------------------------------------ presets
    def _fill_list(self, select: Optional[str] = None):
        self.list.blockSignals(True)
        self.list.clear()
        sel_row = 0
        for i, t in enumerate(themes.list_themes()):
            it = QtWidgets.QListWidgetItem(theme_icon(t), t["name"] + ("  (built-in)" if t.get("builtin") else ""))
            it.setData(Qt.UserRole, t["id"])
            it.setToolTip(t.get("description") or "")
            if t["id"] == self.saved_id:
                f = it.font()
                f.setBold(True)
                it.setFont(f)
            self.list.addItem(it)
            if t["id"] == themes.normalize_id(select or ""):
                sel_row = i
        self.list.blockSignals(False)
        self.list.setCurrentRow(sel_row)

    def _selected(self, cur, prev):
        if cur is None:
            return
        if self.dirty and prev is not None and not self._confirm_discard():
            self.list.blockSignals(True)
            self.list.setCurrentItem(prev)
            self.list.blockSignals(False)
            return
        self._load(cur.data(Qt.UserRole))

    def _confirm_discard(self) -> bool:
        r = QtWidgets.QMessageBox.question(self, "Unsaved changes", "Discard the changes to “%s”?"
                                           % self.work.get("name", ""),
                                           QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel)
        return r == QtWidgets.QMessageBox.Discard

    def _load(self, tid: str):
        self._loading = True
        t = themes.get(tid)
        self.work = copy.deepcopy(t)
        self.work.setdefault("app", {})
        self.work.setdefault("reader", {})
        self.work.setdefault("logos", {})
        ro = bool(t.get("builtin"))
        self.locked.setVisible(ro)
        for wdg in (self.name, self.desc, self.base, self.tabs.widget(0), self.tabs.widget(1).layout().itemAt(0).widget(),
                    self.tabs.widget(2), self.reset_all, self.save_btn, self.revert):
            wdg.setEnabled(not ro)
        for k in ("ren", "del"):
            self.btn[k].setEnabled(not ro)
        self.use_btn.setText("Use this theme" if ro else "Save and use this theme")
        self.name.setText(t["name"])
        self.desc.setText(t.get("description", ""))
        self.base.setCurrentIndex(1 if t.get("base") == "dark" else 0)
        self._sync_rows()
        self._loading = False
        self.dirty = False
        self._preview()

    def _sync_rows(self):
        self._loading, was = True, self._loading
        c = themes.app_colors(self.work)
        base = themes.app_colors({"base": self.work.get("base")})
        for k, row in self.rows.items():
            row.default = base[k]
            row.set_value(c[k])
        r = themes.reader_settings(self.work)
        rbase = themes.reader_settings({"base": self.work.get("base")})
        for k, row in self.rrows.items():
            row.default = rbase.get(k) or rbase["bg"]
            row.set_value(r.get(k) or r["bg"])
        self.bg_size.setCurrentIndex(max(0, self.bg_size.findData(r.get("bg_size", "cover"))))
        self.bg_pos.setCurrentIndex(max(0, self.bg_pos.findData(r.get("bg_position", "center"))))
        self.bg_rep.setChecked(bool(r.get("bg_repeat")))
        for k, s in self.sliders.items():
            s.setValue(int(round(float(r.get(k, 1.0 if k != "overlay_opacity" else 0.0)) * 100)))
        self.font.setCurrentText(r.get("font_family", "Georgia"))
        for k, sp in self.spins.items():
            sp.setValue(r.get(k, themes.READER_DEFAULTS[k]))
        self.indent.setChecked(bool(r.get("indent", True)))
        self._loading = was

    # ------------------------------------------------------------- edits
    def _changed(self):
        if self._loading:
            return
        self.dirty = True
        self._timer.start()

    def _set_top(self, k, v):
        if self._loading:
            return
        self.work[k] = v
        if k == "base":
            self._sync_rows()
        self._changed()

    def _app_color(self, k, v):
        if self._loading:
            return
        self.work["app"][k] = v
        if self.rgb.key == k:
            self.rgb.show_color(k, self.rows[k].lab.text(), v)
        self._changed()

    def _pick_app(self, k):
        self.rgb.show_color(k, self.rows[k].lab.text(), self.rows[k].value)

    def _rgb_changed(self, k, v):
        self.rows[k].set_value(v)
        self.work["app"][k] = v
        self._changed()

    def _reader_color(self, k, v):
        if self._loading:
            return
        self.work["reader"][k] = v
        self._changed()

    def _set_reader(self, k, v):
        if self._loading:
            return
        if k == "bg_image" and not v:
            self.work["reader"].pop("bg_image", None)
        else:
            self.work["reader"][k] = v
        self._changed()

    def _set_logo(self, k, rel):
        if rel:
            self.work["logos"][k] = rel
        else:
            self.work["logos"].pop(k, None)
        self._changed()

    def _reset_all(self):
        self.work["app"] = {}
        self.work["reader"] = {k: v for k, v in self.work.get("reader", {}).items()
                               if k not in dict(themes.READER_COLOR_FIELDS)}
        self._sync_rows()
        self._changed()

    def _choose_image(self, kind: str):
        if self.work.get("builtin"):
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Choose an image", "", "Images (*.png *.jpg *.jpeg *.gif)")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                data = f.read(themes.MAX_ASSET + 1)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "Image", str(e))
            return
        if len(data) > themes.MAX_ASSET:
            QtWidgets.QMessageBox.warning(self, "Image", "The image is larger than %d MB." % (themes.MAX_ASSET // 1048576))
            return
        stem = "background" if kind == "bg" else "logo-" + kind
        out = process_image(data, "assets/%s.x" % stem)
        if out is None:
            QtWidgets.QMessageBox.warning(self, "Image", "This file is not an image FAG can read.")
            return
        ext = "png" if themes.image_kind(out) == "png" else "jpg"
        rel = "assets/%s-%s.%s" % (stem, hashlib.sha1(out).hexdigest()[:8], ext)
        dest = os.path.join(themes.themes_dir(), self.work["id"], *rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as f:     # stored in the theme now; referenced by theme.json only after Save
            f.write(out)
        if kind == "bg":
            self.work["reader"]["bg_image"] = rel
        else:
            self._set_logo(kind, rel)
        self._changed()

    # ----------------------------------------------------------- preview
    def _preview(self):
        if not self.work:
            return
        self.ctx.apply_theme(self.work)
        self.list.setStyleSheet("")
        r = themes.reader_settings(self.work)
        bg = themes.asset_path(self.work, r.get("bg_image", "")) if not self.work.get("builtin") else ""
        if bg:
            pm = QtGui.QPixmap(bg).scaled(96, 60, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self.bg_thumb.setPixmap(pm)
        else:
            self.bg_thumb.setText("  none")
        s = dict(r)
        s["theme"] = "__preview__"
        css = self._reader_css(r, bg)
        logo = themes.asset_path(self.work, (self.work.get("logos") or {}).get("reader", ""))
        logo_html = ('<div style="text-align:center;margin:0 0 12px"><img src="%s" style="max-height:56px"></div>'
                     % QUrl.fromLocalFile(logo).toString()) if logo else ""
        html = ("<!DOCTYPE html><html><head><meta charset='utf-8'><style>%s</style></head><body>%s%s</body></html>"
                % (css, logo_html, SAMPLE))
        if HAS_WEBENGINE:
            self.preview.setHtml(html, QUrl.fromLocalFile(os.path.join(themes.themes_dir(), "") or "/"))
        else:
            self.preview.setHtml(html)
        for key, lab in self.logo_prev.items():
            p = themes.asset_path(self.work, (self.work.get("logos") or {}).get(key, ""))
            pm = QtGui.QPixmap(p) if p else theme.logo_pixmap(96)
            if p:
                pm = pm.scaled(104, 104, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            lab.setPixmap(pm)
        warns = themes.warnings_for(self.work)
        c = theme.colors()
        if warns:
            self.warn.setText("<span style='color:%s'><b>Readability:</b> %s</span>"
                              % (c["warn"], " · ".join(warns[:4]) + (" …" if len(warns) > 4 else "")))
        else:
            self.warn.setText("<span style='color:%s'>✓ All checked colour pairs meet WCAG contrast guidance.</span>" % c["ok"])
        self.mini.setText("<b>Contrast checks</b><br>" + ("<br>".join(warns) if warns else "No problems found."))

    @staticmethod
    def _reader_css(r, bg_path):
        s = {"theme": "sepia", "font_family": r["font_family"], "font_size": r["font_size"],
             "line_height": r["line_height"], "paragraph_spacing": r["paragraph_spacing"],
             "text_width": r["text_width"], "indent": r["indent"]}
        url = QUrl.fromLocalFile(bg_path).toString() if bg_path else ""
        css = reader_css(s, colors=dict(r, bg_url=url))
        css += "body { padding-left: %dpx !important; padding-right: %dpx !important; }" % (r["margin"], r["margin"])
        return css

    # -------------------------------------------------------------- save
    def _save(self) -> Optional[str]:
        if self.work.get("builtin"):
            return self.work["id"]
        if not self.work.get("name", "").strip():
            QtWidgets.QMessageBox.warning(self, "Theme", "Give the theme a name first.")
            return None
        tid = themes.save(self.work)
        self.dirty = False
        self._cleanup(tid)
        cur = self.work["id"]
        self._fill_list(cur)
        if self.saved_id == tid:
            self.ctx.apply_theme()
        self.ctx.reader_settings_changed()
        return tid

    def _cleanup(self, tid):
        """Remove images in the theme folder that the saved theme no longer uses."""
        try:
            t = themes.load(tid)
        except Exception:
            return
        used = {t["reader"].get("bg_image")} | set(t["logos"].values()) | {t.get("preview")}
        adir = os.path.join(themes.themes_dir(), tid, "assets")
        if os.path.isdir(adir):
            for f in os.listdir(adir):
                if "assets/" + f not in used:
                    try:
                        os.remove(os.path.join(adir, f))
                    except OSError:
                        pass

    def _use(self):
        tid = self._save()
        if not tid:
            return
        self.saved_id = tid
        self.ctx.settings.set("theme", tid)
        self.ctx.apply_theme()
        self._fill_list(tid)

    def _new(self):
        name, ok = QtWidgets.QInputDialog.getText(self, "New theme", "Name:", text="My theme")
        if not (ok and name.strip()):
            return
        base = self.work if self.work else themes.get("fimfiction-light")
        t = {"format": themes.FORMAT, "version": themes.VERSION, "name": name.strip(), "base": base.get("base", "light"),
             "app": dict(themes.app_colors(base)), "reader": {k: v for k, v in themes.reader_settings(base).items()
                                                               if k != "bg_image"}, "logos": {}}
        tid = themes.save(t)
        self.dirty = False
        self._fill_list(tid)

    def _dup(self):
        tid = self.work.get("id")
        if not tid:
            return
        if self.dirty and not self.work.get("builtin"):
            self._save()
        new = themes.duplicate(tid, (self.work.get("name") or "Theme") + " (custom)")
        self.dirty = False
        self._fill_list(new)

    def _rename(self):
        if self.work.get("builtin"):
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Rename theme", "Name:", text=self.work.get("name", ""))
        if ok and name.strip():
            self.work["name"] = name.strip()
            self.name.setText(name.strip())
            themes.rename(self.work["id"], name.strip())
            self._fill_list(self.work["id"])

    def _delete(self):
        tid = self.work.get("id")
        if not tid or self.work.get("builtin"):
            return
        if QtWidgets.QMessageBox.question(self, "Delete theme", "Delete the theme “%s”? Stories and settings are not "
                                          "affected." % self.work.get("name")) != QtWidgets.QMessageBox.Yes:
            return
        themes.delete(tid)
        if self.saved_id == tid:
            self.saved_id = "fimfiction-light"
            self.ctx.settings.set("theme", self.saved_id)
        r = self.ctx.settings.reader()
        if r.get("theme") == tid:
            self.ctx.settings.set_reader(theme="sepia")
        self.dirty = False
        self.ctx.apply_theme()
        self.ctx.reader_settings_changed()
        self._fill_list(self.saved_id)

    def _import(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Import theme", "", "FAG themes (*.fagtheme *.zip)")
        if not path:
            return
        try:
            tid, warns = themes.import_package(path, process_image)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Import theme", "This theme could not be imported:\n%s" % e)
            return
        self._fill_list(tid)
        if warns:
            QtWidgets.QMessageBox.information(self, "Import theme", "Imported with notes:\n\n" + "\n".join(warns[:12]))

    def _export(self):
        tid = self.work.get("id")
        if not tid:
            return
        if self.dirty:
            self._save()
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export theme", themes.slug(self.work.get("name", "theme"))
                                                        + themes.EXT, "FAG theme (*.fagtheme)")
        if not path:
            return
        if not path.endswith(themes.EXT):
            path += themes.EXT
        try:
            themes.export_package(tid, path)
            self.ctx.status("Theme exported to %s" % path) if hasattr(self.ctx, "status") else None
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Export theme", str(e))

    def closeEvent(self, e):
        if self.dirty and not self.work.get("builtin"):
            r = QtWidgets.QMessageBox.question(self, "Unsaved changes", "Save the changes to “%s”?"
                                               % self.work.get("name", ""),
                                               QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard
                                               | QtWidgets.QMessageBox.Cancel)
            if r == QtWidgets.QMessageBox.Cancel:
                e.ignore()
                return
            if r == QtWidgets.QMessageBox.Save:
                self._save()
            else:
                self._cleanup(self.work["id"])
        self.ctx.apply_theme()       # back to the theme in use
        super().closeEvent(e)

    def reject(self):
        self.close()
