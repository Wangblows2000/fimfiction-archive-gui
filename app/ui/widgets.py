from __future__ import annotations

from ..qt import QtCore, QtGui, QtWidgets, Qt, QSize, QRect, QPoint, Signal
from . import theme


class FlowLayout(QtWidgets.QLayout):
    """Wrapping layout (Qt example port)."""

    def __init__(self, parent=None, spacing=12):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientations(0) if hasattr(Qt, "Orientations") else Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do(self, rect, test):
        x, y, line_h = rect.x(), rect.y(), 0
        for it in self._items:
            sz = it.sizeHint()
            nx = x + sz.width() + self._spacing
            if nx - self._spacing > rect.right() and line_h > 0:
                x = rect.x()
                y += line_h + self._spacing
                nx = x + sz.width() + self._spacing
                line_h = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), sz))
            x = nx
            line_h = max(line_h, sz.height())
        return y + line_h - rect.y()

    def clear(self):
        while self._items:
            it = self._items.pop()
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()


class StatTile(QtWidgets.QFrame):
    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self.setObjectName("StatTile")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(0)
        self.value = QtWidgets.QLabel("0")
        self.value.setObjectName("StatValue")
        self.label = QtWidgets.QLabel(label)
        self.label.setObjectName("StatLabel")
        lay.addWidget(self.value)
        lay.addWidget(self.label)

    def set(self, v):
        self.value.setText(str(v))


class ClickableLabel(QtWidgets.QLabel):
    clicked = Signal()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


def hline() -> QtWidgets.QFrame:
    f = QtWidgets.QFrame()
    f.setFrameShape(QtWidgets.QFrame.HLine)
    f.setStyleSheet("color: %s;" % theme.colors()["border"])
    return f


def tool_button(icon_name: str, tip: str, checkable: bool = False, text: str = "", color: str = "") -> QtWidgets.QToolButton:
    b = QtWidgets.QToolButton()
    b.setIcon(theme.icon(icon_name, color))
    b.setIconSize(QSize(18, 18))
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    if text:
        b.setText(text)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    return b


def push(text: str, icon_name: str = "", primary: bool = False, danger: bool = False) -> QtWidgets.QPushButton:
    b = QtWidgets.QPushButton(text)
    if icon_name:
        b.setIcon(theme.icon(icon_name, "accent_text" if primary else ""))
    if primary:
        b.setProperty("primary", True)
    if danger:
        b.setProperty("danger", True)
    b.setCursor(Qt.PointingHandCursor)
    return b


def draw_pill(p: QtGui.QPainter, x: int, y: int, text: str, color: str, font: QtGui.QFont, max_x: int,
              outline: bool = False) -> int:
    """Draw a Fimfiction-style tag pill; return the next x (or -1 if it did not fit)."""
    fm = QtGui.QFontMetrics(font)
    w = fm.horizontalAdvance(text) + 14 if hasattr(fm, "horizontalAdvance") else fm.width(text) + 14
    h = fm.height() + 4
    if x + w > max_x:
        return -1
    r = QtCore.QRectF(x, y, w, h)
    c = theme.colors()
    p.setFont(font)
    if color:
        col = QtGui.QColor(color)
        p.setPen(QtGui.QPen(col.darker(115), 1))
        p.setBrush(col)
        p.drawRoundedRect(r, 3, 3)
        p.setPen(QtGui.QColor("#ffffff"))
    else:
        p.setPen(QtGui.QPen(QtGui.QColor(c["border"]), 1))
        p.setBrush(QtGui.QColor(c["card_head"]))
        p.drawRoundedRect(r, 3, 3)
        p.setPen(QtGui.QColor(c["text"]))
    p.drawText(r, Qt.AlignCenter, text)
    return x + w + 5


def elide(text: str, font: QtGui.QFont, width: int) -> str:
    return QtGui.QFontMetrics(font).elidedText(text or "", Qt.ElideRight, max(10, width))


def text_width(fm: QtGui.QFontMetrics, s: str) -> int:
    return fm.horizontalAdvance(s) if hasattr(fm, "horizontalAdvance") else fm.width(s)
