"""Colours, style sheet, icons and cover images (Fimfiction-inspired)."""
from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from typing import Dict

from .. import paths
from ..qt import QtCore, QtGui, Qt

from .. import themes as _themes

LIGHT = _themes.LIGHT
DARK = _themes.DARK

RATING_COLORS = {"Everyone": "#78ac40", "Teen": "#e8a121", "Mature": "#c03d2f"}
STATUS_COLORS = {"Complete": "#63bd40", "Incomplete": "#f7a616", "On Hiatus": "#f97d3c", "Cancelled": "#c03d2f"}
GENRE_COLORS = {
    "adventure": "#45c950", "comedy": "#f59c00", "romance": "#974bff", "dark": "#b93737", "sad": "#bd42a7",
    "tragedy": "#ffb54b", "drama": "#ec50ca", "slice of life": "#4b86ff", "random": "#3f74ce",
    "alternate universe": "#888888", "human": "#b5835a", "crossover": "#47b8a0", "sci-fi": "#5d63a5",
    "scifi": "#5d63a5", "mystery": "#444444", "horror": "#6d232f", "thriller": "#d62b2b", "anthro": "#b5695a",
    "equestria girls": "#d861a2", "second person": "#02a1db", "2nd person": "#02a1db", "action": "#e04b4b",
    "fantasy": "#7d5cc4", "war": "#6b6b47", "porn": "#992584", "gore": "#742828", "sex": "#992584",
}

# ---- design tokens (shared by QSS and painted widgets) ----
SPACE = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24}
RADIUS = {"sm": 3, "md": 5, "lg": 8}
ICON = {"sm": 16, "md": 20, "lg": 24}
CONTROL_H = 32          # buttons, inputs, combos
FONT = {"base": 13, "small": 11, "caption": 12, "h3": 15, "h2": 18, "h1": 22}
COVER_RATIO = 1.42      # height / width used for all cover thumbnails

from collections import OrderedDict
_cover_cache: "OrderedDict[tuple, QtGui.QPixmap]" = OrderedDict()   # LRU, bounded by bytes
_cover_bytes = [0]
COVER_CACHE_BYTES = 96 * 1024 * 1024
_current: Dict[str, str] = dict(LIGHT)
_theme: Dict[str, object] = {"id": "fimfiction-light", "builtin": True}


def colors() -> Dict[str, str]:
    return _current


def current_theme() -> Dict[str, object]:
    return _theme


def set_mode(mode: str) -> None:
    """Apply a theme by id ('light'/'dark' from older settings still work)."""
    apply_theme_dict(_themes.get(_themes.normalize_id(mode or "fimfiction-light")))


def apply_theme_dict(t) -> None:
    """Apply a (possibly unsaved, being-edited) theme dict to every painted widget and the style sheet."""
    _theme.clear()
    _theme.update(t)
    _current.clear()
    _current.update(_themes.app_colors(t))
    _current["top_border"] = _themes.mix(_current["top"], "#000000", 0.25)
    _current["top_input_border"] = _themes.mix(_current["top_input"], _current["top_text"], 0.25)
    _current["top_hover"] = _themes.mix(_current["top"], _current["top_text"], 0.14)
    _current["top_icon"] = _themes.mix(_current["top_text"], _current["top"], 0.15)
    _cover_cache.clear()
    _cover_bytes[0] = 0
    _logo_cache.clear()


def tag_color(tag: str, kind: str = "") -> str:
    t = tag.lower()
    if t in GENRE_COLORS and kind != "character":
        return GENRE_COLORS[t]
    if kind == "series":
        return "#5c7fa8"
    if kind == "warning":
        return "#a33a3a"
    return ""


def stylesheet(scale: float = 1.0) -> str:
    c = _current
    fs = int(round(13 * scale))
    return """
* {{ font-family: "Segoe UI", "Open Sans", "Noto Sans", "DejaVu Sans", sans-serif; font-size: {fs}px; color: {text}; }}
QMainWindow, #Page, QDialog {{ background: {bg}; }}
QToolTip {{ background: {card}; color: {text}; border: 1px solid {border}; padding: 4px; }}
#TopBar {{ background: {top}; border-bottom: 2px solid {top_border}; }}
#TopBar QLabel {{ color: {top_text}; }}
#AppTitle {{ font-size: {fs18}px; font-weight: 600; color: {top_text}; }}
#TopBar QLineEdit {{ background: {top_input}; color: {top_text}; border: 1px solid {top_input_border}; border-radius: 16px;
    padding: 5px 12px; min-height: 20px; selection-background-color: {accent}; }}
#TopBar QLineEdit:focus {{ background: {input}; color: {text}; border-color: {link}; }}
#TopBar QToolButton {{ color: {top_text}; background: transparent; border: none; border-radius: 6px; padding: 5px 8px; }}
#TopBar QToolButton:hover {{ background: {top_hover}; }}
#CountBadge {{ color: {top_text}; background: {top_hover}; border-radius: 10px; padding: 3px 10px; }}
#Sidebar {{ background: {side}; border-right: 1px solid {border}; }}
#Sidebar QToolButton {{ background: transparent; border: none; border-radius: 8px; padding: 9px 10px; text-align: left;
    color: {text}; font-weight: 500; }}
#Sidebar QToolButton:hover {{ background: {side_hover}; }}
#Sidebar QToolButton:checked {{ background: {side_sel}; color: {link}; font-weight: 600; border-left: 3px solid {link};
    border-top-left-radius: 2px; border-bottom-left-radius: 2px; }}
#Sidebar QToolButton:focus {{ outline: none; border: 1px dashed {link}; }}
#SideCaption {{ color: {muted}; font-size: {fs11}px; padding: 6px 12px; }}
#PageTitle {{ font-size: {fs22}px; font-weight: 600; color: {text}; }}
#PageSub, .muted, QLabel[muted="true"] {{ color: {muted}; }}
#Panel, QFrame[panel="true"] {{ background: {panel}; border: 1px solid {border}; border-radius: 6px; }}
#Card {{ background: {card}; border: 1px solid {border}; border-radius: 6px; }}
#SectionTitle {{ font-size: {fs16}px; font-weight: 600; color: {text}; padding: 2px 0; }}
QPushButton {{ background: {button}; color: {button_text}; border: 1px solid {border}; border-radius: 5px; padding: 5px 14px; min-height: 20px; }}
QPushButton:focus {{ border-color: {link}; }}
QPushButton:hover {{ background: {hover}; border-color: {link}; }}
QPushButton:pressed {{ background: {select}; }}
QPushButton:disabled {{ color: {muted}; background: {panel}; }}
QPushButton[primary="true"] {{ background: {accent}; color: {accent_text}; border: 1px solid {link_hover}; font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: {link_hover}; }}
QPushButton[danger="true"] {{ color: {danger}; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 5px; padding: 4px; }}
QToolButton:hover {{ background: {hover}; border-color: {border}; }}
QToolButton:checked {{ background: {select}; border-color: {link}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit {{
    background: {input}; border: 1px solid {border}; border-radius: 5px; padding: 5px 7px;
    selection-background-color: {accent}; selection-color: {accent_text}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {link}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {card}; border: 1px solid {border}; selection-background-color: {select};
    selection-color: {text}; }}
QListView, QTreeView, QTableView, QListWidget, QTreeWidget, QTableWidget {{ background: {panel}; border: 1px solid {border};
    border-radius: 6px; alternate-background-color: {card}; outline: 0; }}
QTableView {{ gridline-color: {border_soft}; selection-background-color: {select}; selection-color: {text}; }}
QHeaderView::section {{ background: {card_head}; color: {muted}; border: none; border-bottom: 1px solid {border};
    border-right: 1px solid {border_soft}; padding: 5px 16px 5px 6px; font-weight: 600; }}
#FolderList {{ background: transparent; border: none; }}
#FolderList::item {{ padding: 6px 8px; border-radius: 5px; margin: 1px 0; }}
#FolderList::item:hover {{ background: {hover}; }}
#FolderList::item:selected {{ background: {select}; color: {link}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QAbstractScrollArea {{ background: {panel}; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {border}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {muted}; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {border}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QProgressBar {{ background: {progress_bg}; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 4px; }}
QTabWidget::pane {{ border: 1px solid {border}; border-radius: 6px; background: {panel}; top: -1px; }}
QTabBar::tab {{ background: {card_head}; border: 1px solid {border}; padding: 7px 16px; margin-right: 2px;
    border-top-left-radius: 6px; border-top-right-radius: 6px; color: {muted}; }}
QTabBar::tab:selected {{ background: {panel}; color: {link}; border-bottom-color: {panel}; font-weight: 600; }}
QGroupBox {{ border: 1px solid {border}; border-radius: 6px; margin-top: 14px; padding: 10px 8px 8px 8px; background: {card}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {link}; font-weight: 600; }}
QCheckBox, QRadioButton {{ spacing: 7px; }}
QMenu {{ background: {card}; border: 1px solid {border}; padding: 4px; }}
QMenu::item {{ padding: 6px 22px 6px 22px; border-radius: 4px; }}
QMenu::item:selected {{ background: {select}; color: {text}; }}
QMenu::separator {{ height: 1px; background: {border_soft}; margin: 4px 8px; }}
QSlider::groove:horizontal {{ height: 4px; background: {progress_bg}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {accent}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
#StatTile {{ background: {card}; border: 1px solid {border}; border-radius: 6px; }}
#StatValue {{ font-size: {fs20}px; font-weight: 600; color: {link}; }}
#StatLabel {{ color: {muted}; font-size: {fs11}px; }}
#FilterBar {{ background: {panel}; border: 1px solid {border}; border-radius: 6px; }}
#ReaderBar {{ background: {panel}; border-bottom: 1px solid {border}; }}
#ReaderBar QLabel#ReaderTitle {{ font-weight: 600; }}
#ShelfTile {{ background: transparent; border-radius: 8px; }}
#ShelfTile:hover {{ background: {hover}; }}
#EmptyHint {{ color: {muted}; font-size: {fs15}px; padding: 30px; }}
#EmptyCard {{ background: {panel}; border: 1px dashed {border}; border-radius: 8px; }}
#EmptyTitle {{ font-size: {fs15}px; font-weight: 600; color: {text}; }}
#Chip {{ background: {select}; border: 1px solid {link}; border-radius: 11px; padding: 2px 4px 2px 10px; }}
#Chip QLabel {{ color: {link}; }}
#Chip QToolButton {{ border: none; padding: 0; }}
#FilterPanel {{ background: {panel}; border-left: 1px solid {border}; }}
#Hero {{ background: {card}; border: 1px solid {border}; border-radius: 8px; }}
#HeroTitle {{ font-size: {fs22}px; font-weight: 600; color: {text}; }}
#ShelfArrow {{ background: {card}; border: 1px solid {border}; border-radius: 14px; }}
#ShelfArrow:hover {{ border-color: {link}; }}
#DetailPane {{ background: {panel}; border: 1px solid {border}; border-radius: 6px; }}
QTreeWidget#FolderTree {{ background: transparent; border: none; }}
QTreeWidget#FolderTree::item {{ padding: 5px 4px; border-radius: 4px; }}
QTreeWidget#FolderTree::item:hover {{ background: {hover}; }}
QTreeWidget#FolderTree::item:selected {{ background: {select}; color: {link}; }}
QTreeView::branch {{ background: transparent; }}
QTreeView::branch:selected, QTreeView::branch:selected:active, QTreeView::branch:selected:!active {{ background: transparent; }}
QTreeWidget#FolderTree {{ show-decoration-selected: 0; selection-background-color: {select}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 16px; border: none; background: transparent; subcontrol-origin: border; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ width: 0; height: 0; border-left: 4px solid transparent;
    border-right: 4px solid transparent; border-bottom: 5px solid {muted}; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ width: 0; height: 0; border-left: 4px solid transparent;
    border-right: 4px solid transparent; border-top: 5px solid {muted}; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 18px; }}
QHeaderView::section:hover {{ color: {link}; }}
#StatTile[active="true"] {{ border: 2px solid {link}; background: {select}; }}
#StatTile:hover {{ border-color: {link}; }}
#Banner {{ background: {select}; border: 1px solid {link}; border-radius: 6px; padding: 6px 10px; }}
""".format(fs=fs, fs11=int(fs * 0.86), fs15=int(fs * 1.15), fs16=int(fs * 1.25), fs18=int(fs * 1.4),
           fs20=int(fs * 1.55), fs22=int(fs * 1.7), **c)


# ----------------------------------------------------------------- icons
_svg_cache: Dict[str, str] = {}
_render_cache: Dict[tuple, QtGui.QPixmap] = {}


def _svg(name: str) -> str:
    if name not in _svg_cache:
        p = paths.asset("icons", name + ".svg")
        try:
            with open(p, "r", encoding="utf-8") as f:
                _svg_cache[name] = f.read()
        except OSError:
            _svg_cache[name] = ""
    return _svg_cache[name]


def _render(name: str, col: str, w: int, h: int) -> QtGui.QPixmap:
    key = (name, col, w, h)
    pm = _render_cache.get(key)
    if pm is None:
        pm = QtGui.QPixmap()
        pm.loadFromData(QtCore.QByteArray(_svg(name).replace("currentColor", col).encode("utf-8")), "SVG")
        if not pm.isNull():
            pm = pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if len(_render_cache) > 2000:
            _render_cache.clear()
        _render_cache[key] = pm
    return pm


class _ThemedIconEngine(QtGui.QIconEngine):
    """Renders an SVG icon in a theme colour looked up at paint time, so every icon follows live theme
    changes (including Custom Theme Editor previews) without each widget having to be updated."""

    def __init__(self, name: str, key: str):
        super().__init__()
        self.name, self.key = name, key

    def _color(self, mode) -> str:
        if mode == QtGui.QIcon.Disabled:
            return _current.get("muted", "#888888")
        return _current.get(self.key) or _current["text"]

    # The pixmap must be exactly the size Qt asks for (or carry a matching device pixel ratio): Qt on
    # Windows draws a 2x pixmap with ratio 1 at twice the size, which made every button icon too big.
    def pixmap(self, size, mode, state):
        w, h = max(1, size.width()), max(1, size.height())
        return _render(self.name, self._color(mode), w, h)

    def scaledPixmap(self, size, mode, state, scale):    # Qt 6: sharp on high-DPI screens
        scale = max(1.0, float(scale or 1.0))
        w, h = max(1, size.width()), max(1, size.height())
        pm = QtGui.QPixmap(_render(self.name, self._color(mode), int(round(w * scale)), int(round(h * scale))))
        pm.setDevicePixelRatio(scale)
        return pm

    def paint(self, painter, rect, mode, state):
        pm = _render(self.name, self._color(mode), rect.width() * 2, rect.height() * 2)
        if not pm.isNull():
            painter.drawPixmap(rect, pm)

    def clone(self):
        return _ThemedIconEngine(self.name, self.key)


_engines = []


@lru_cache(maxsize=1024)
def icon(name: str, color: str = "", size: int = 20) -> QtGui.QIcon:
    """Icon `name` from assets/icons.  `color` is a theme key ('top_text', 'accent_text', ...) or empty for
    the text colour - both follow the theme live - or a fixed '#rrggbb'."""
    if not _svg(name):
        return QtGui.QIcon()
    if color.startswith("#"):
        pm = _render(name, color, size * 2, size * 2)
        pm.setDevicePixelRatio(2.0)
        return QtGui.QIcon(pm)
    eng = _ThemedIconEngine(name, color or "text")
    _engines.append(eng)
    return QtGui.QIcon(eng)


def palette() -> QtGui.QPalette:
    """Qt palette matching the theme (covers widgets the style sheet does not reach: viewports, selections)."""
    c = _current
    pal = QtGui.QPalette()
    for role, key in ((QtGui.QPalette.Window, "bg"), (QtGui.QPalette.WindowText, "text"), (QtGui.QPalette.Base, "panel"),
                      (QtGui.QPalette.AlternateBase, "card"), (QtGui.QPalette.Text, "text"), (QtGui.QPalette.Button, "button"),
                      (QtGui.QPalette.ButtonText, "button_text"), (QtGui.QPalette.Highlight, "select"),
                      (QtGui.QPalette.HighlightedText, "text"), (QtGui.QPalette.ToolTipBase, "card"),
                      (QtGui.QPalette.ToolTipText, "text"), (QtGui.QPalette.Link, "link"),
                      (QtGui.QPalette.PlaceholderText, "muted"), (QtGui.QPalette.Mid, "border"),
                      (QtGui.QPalette.Midlight, "border_soft"), (QtGui.QPalette.Shadow, "shadow")):
        pal.setColor(role, QtGui.QColor(c[key]))
    pal.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.Text, QtGui.QColor(c["muted"]))
    pal.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.ButtonText, QtGui.QColor(c["muted"]))
    pal.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.WindowText, QtGui.QColor(c["muted"]))
    return pal


_logo_cache: Dict[int, QtGui.QPixmap] = {}


def logo_pixmap(size: int = 28) -> QtGui.QPixmap:
    """The current theme's application logo, or FAG's own (the bundled asset is never modified)."""
    hit = _logo_cache.get(size)
    if hit is not None:
        return hit
    pm = QtGui.QPixmap()
    custom = _themes.asset_path(_theme, ((_theme.get("logos") or {}).get("app") or "")) if _theme else ""
    if custom:
        pm.load(custom)
    if pm.isNull():
        with open(paths.asset("icons", "logo.svg"), "rb") as f:
            pm.loadFromData(f.read(), "SVG")
    if pm.isNull():
        pm = QtGui.QPixmap(size, size)
        pm.fill(QtGui.QColor(_current["accent"]))
    out = pm.scaled(size * 2, size * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    out.setDevicePixelRatio(2.0)
    _logo_cache[size] = out
    return out


# ---------------------------------------------------------------- covers


def placeholder_cover(title: str, w: int, h: int) -> QtGui.QPixmap:
    """Neutral, consistent fallback cover: parchment card with the title set in serif."""
    c = _current
    pm = QtGui.QPixmap(w * 2, h * 2)
    pm.fill(Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setRenderHint(QtGui.QPainter.TextAntialiasing)
    r = QtCore.QRectF(1, 1, w * 2 - 2, h * 2 - 2)
    p.setBrush(QtGui.QColor(c["card_head"]))
    p.setPen(QtGui.QPen(QtGui.QColor(c["border"]), 2))
    p.drawRoundedRect(r, 6, 6)
    inner = r.adjusted(w * 0.12, h * 0.12, -w * 0.12, -h * 0.12)
    p.setPen(QtGui.QPen(QtGui.QColor(c["border"]), 1.5))
    p.setBrush(Qt.NoBrush)
    p.drawRect(inner)
    f = QtGui.QFont("Georgia")
    f.setPixelSize(max(10, int(min(w, h) * 0.2)))
    p.setFont(f)
    p.setPen(QtGui.QColor(c["muted"]))
    text = (title or "Untitled").strip()
    fm = QtGui.QFontMetrics(f)
    tr = inner.adjusted(8, 8, -8, -8).toRect()
    # shrink until the title fits
    while f.pixelSize() > 9 and fm.boundingRect(tr, Qt.AlignCenter | Qt.TextWordWrap, text).height() > tr.height():
        f.setPixelSize(f.pixelSize() - 1)
        fm = QtGui.QFontMetrics(f)
        p.setFont(f)
    p.drawText(tr, Qt.AlignCenter | Qt.TextWordWrap, text)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


def _cover_image(path: str, w: int, h: int, crop: bool) -> QtGui.QImage:
    """Decode a cover at (about) the size it is shown, crop it and round the corners.  Thread-safe (QImage only),
    and fast for big JPEGs: QImageReader decodes straight to the reduced size."""
    W, H = w * 2, h * 2
    rd = QtGui.QImageReader(path)
    rd.setAutoTransform(True)
    sz = rd.size()
    if sz.isValid() and sz.width() > 0 and sz.height() > 0:
        f = (max if crop else min)(W / sz.width(), H / sz.height())
        if f < 1.0:
            rd.setScaledSize(QtCore.QSize(max(1, round(sz.width() * f)), max(1, round(sz.height() * f))))
    img = rd.read()
    if img.isNull():
        return img
    mode = Qt.KeepAspectRatioByExpanding if crop else Qt.KeepAspectRatio
    sc = img.scaled(W, H, mode, Qt.SmoothTransformation)
    out = QtGui.QImage(W, H, QtGui.QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QtGui.QPainter(out)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    clip = QtGui.QPainterPath()
    clip.addRoundedRect(QtCore.QRectF(0, 0, W, H), 8, 8)
    p.setClipPath(clip)
    p.drawImage((W - sc.width()) // 2, (H - sc.height()) // 2, sc)
    p.end()
    return out


def _cache_put(key, pm: QtGui.QPixmap) -> None:
    old = _cover_cache.pop(key, None)
    if old is not None:
        _cover_bytes[0] -= old.width() * old.height() * 4
    _cover_cache[key] = pm
    _cover_bytes[0] += pm.width() * pm.height() * 4
    while _cover_bytes[0] > COVER_CACHE_BYTES and len(_cover_cache) > 1:
        _, ev = _cover_cache.popitem(last=False)
        _cover_bytes[0] -= ev.width() * ev.height() * 4


class _CoverLoader(QtCore.QObject):
    """Decodes covers on a small thread pool; `ready` fires (throttled) so views repaint."""
    ready = QtCore.Signal()
    _done = QtCore.Signal(object, object)

    def __init__(self):
        super().__init__()
        self.pool = QtCore.QThreadPool()
        self.pool.setMaxThreadCount(max(1, min(4, QtCore.QThread.idealThreadCount() - 1)))
        self.pending = set()
        self._done.connect(self._finish)
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self.ready.emit)

    def request(self, key, path, w, h, crop):
        if key in self.pending:
            return
        self.pending.add(key)
        loader = self

        class Job(QtCore.QRunnable):
            def run(self):
                try:
                    img = _cover_image(path, w, h, crop)
                except Exception:
                    img = QtGui.QImage()
                loader._done.emit(key, img)
        self.pool.start(Job())

    def _finish(self, key, img):
        self.pending.discard(key)
        if img.isNull():
            pm = placeholder_cover(key[4] or "", key[2], key[3])
        else:
            pm = QtGui.QPixmap.fromImage(img)
            pm.setDevicePixelRatio(2.0)
        _cache_put(key[:4] + (key[5],), pm)
        if not self._timer.isActive():
            self._timer.start()


_loader = []


def cover_loader() -> _CoverLoader:
    if not _loader:
        _loader.append(_CoverLoader())
    return _loader[0]


def cover_pixmap(path: str, title: str, w: int, h: int, crop: bool = True, async_: bool = False) -> QtGui.QPixmap:
    """Rounded, cropped cover thumbnail (cached).  With async_=True a missing cover is decoded in the background:
    the title placeholder is returned now and cover_loader().ready fires when the real one is in the cache."""
    key = (path, title if not path else "", w, h, crop)
    pm = _cover_cache.get(key)
    if pm is not None:
        _cover_cache.move_to_end(key)
        return pm
    if not path or not os.path.isfile(path):
        pm = placeholder_cover(title, w, h)
        _cache_put(key, pm)
        return pm
    if async_:
        cover_loader().request((path, "", w, h, title, crop), path, w, h, crop)
        ph = ("", title, w, h, crop)
        pm = _cover_cache.get(ph)
        if pm is None:
            pm = placeholder_cover(title, w, h)
            _cache_put(ph, pm)
        return pm
    img = _cover_image(path, w, h, crop)
    if img.isNull():
        pm = placeholder_cover(title, w, h)
    else:
        pm = QtGui.QPixmap.fromImage(img)
        pm.setDevicePixelRatio(2.0)
    _cache_put(key, pm)
    return pm


def invalidate_cover(path: str) -> None:
    for k in [k for k in _cover_cache if k[0] == path]:
        pm = _cover_cache.pop(k)
        _cover_bytes[0] -= pm.width() * pm.height() * 4


def human_words(n: int) -> str:
    n = int(n or 0)
    if n >= 1000000:
        return "%.1fM" % (n / 1e6)
    if n >= 10000:
        return "%dk" % (n // 1000)
    return "{:,}".format(n)


def human_bytes(n: float) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%.0f %s" if unit == "B" else "%.1f %s") % (n, unit)
        n /= 1024
    return "%.1f TB" % n


def human_date(iso: str) -> str:
    if not iso:
        return ""
    return iso[:10]


apply_theme_dict(_themes._builtin("fimfiction-light"))
