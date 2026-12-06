"""Build assets/themes/midnight-library.fagtheme (the bundled example theme).

The background texture, logos and preview are drawn here with Qt, so the theme has no third-party artwork.
Run: python tools/make_example_theme.py
"""
import io
import json
import math
import os
import random
import sys
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from app.qt import QtCore, QtGui, QtWidgets, Qt  # noqa: E402

THEME = {
    "format": "fag-theme", "version": 1, "id": "midnight-library", "name": "Midnight Library",
    "description": "Deep blue shelves, brass lamplight and a starry reading room.", "author": "FAG",
    "created": "2026-12-06T12:00:00", "base": "dark",
    "app": {"bg": "#141a2b", "panel": "#1b2238", "card": "#202941", "card_head": "#28324e", "border": "#36415f",
            "border_soft": "#2b3450", "text": "#ece4d2", "muted": "#a9a08c", "link": "#e2b357", "link_hover": "#f1ca7c",
            "accent": "#c8943a", "accent_text": "#1a1405", "top": "#0f1424", "top_text": "#f1e6cc", "top_input": "#1f2740",
            "side": "#171d31", "side_hover": "#222b45", "side_sel": "#2e3654", "select": "#2e3654", "hover": "#252e49",
            "input": "#121828", "progress_bg": "#2a3350", "button": "#232c46", "button_text": "#ece4d2",
            "shadow": "#090c15"},
    "reader": {"bg": "#10162a", "page_bg": "#f3ead6", "page_opacity": 0.96, "fg": "#2e2618", "head": "#1d1810",
               "link": "#8a5a12", "muted": "#7a6c52", "rule": "#cdbb96", "mark": "#f1d488",
               "bg_image": "assets/background.jpg", "bg_opacity": 1.0, "bg_size": "cover", "bg_position": "center",
               "overlay": "#0a0f1e", "overlay_opacity": 0.25, "font_family": "Georgia", "font_size": 19,
               "line_height": 1.65, "paragraph_spacing": 0.9, "text_width": 760, "margin": 48, "indent": True},
    "logos": {"app": "assets/logo-app.png", "reader": "assets/logo-reader.png"},
    "preview": "assets/preview.png",
}


def png(img, fmt="PNG", q=-1):
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.WriteOnly)
    img.save(buf, fmt, q)
    return bytes(buf.data())


def background(w=1920, h=1200):
    r = random.Random(7)
    img = QtGui.QImage(w, h, QtGui.QImage.Format_RGB32)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    g = QtGui.QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QtGui.QColor("#0b1020"))
    g.setColorAt(0.55, QtGui.QColor("#18203a"))
    g.setColorAt(1, QtGui.QColor("#232b45"))
    p.fillRect(0, 0, w, h, g)
    for _ in range(420):                                 # stars
        x, y = r.random() * w, r.random() * h * 0.45
        a = r.randint(60, 220)
        s = r.choice((1, 1, 1, 2, 2, 3))
        p.setPen(Qt.NoPen)
        p.setBrush(QtGui.QColor(255, 244, 214, a))
        p.drawEllipse(QtCore.QPointF(x, y), s * 0.6, s * 0.6)
    moon = QtGui.QRadialGradient(w * 0.8, h * 0.16, 160)
    moon.setColorAt(0, QtGui.QColor(255, 240, 200, 120))
    moon.setColorAt(1, QtGui.QColor(255, 240, 200, 0))
    p.setBrush(moon)
    p.drawEllipse(QtCore.QPointF(w * 0.8, h * 0.16), 160, 160)
    p.setBrush(QtGui.QColor("#f6ecd2"))
    p.drawEllipse(QtCore.QPointF(w * 0.8, h * 0.16), 46, 46)
    p.setBrush(QtGui.QColor("#18203a"))
    p.drawEllipse(QtCore.QPointF(w * 0.8 + 18, h * 0.16 - 10), 42, 42)
    base = h * 0.52                                      # bookshelves
    shelf_h = 112
    cols = ["#5b2a2a", "#2f4a6b", "#6b5a2a", "#2d5a46", "#4b2f5f", "#7a4a1f", "#384a2a", "#6b2f45"]
    y = base
    while y < h:
        p.fillRect(QtCore.QRectF(0, y + shelf_h - 12, w, 14), QtGui.QColor("#3a2a1a"))
        x = 0.0
        while x < w:
            bw = r.randint(14, 34)
            bh = r.randint(int(shelf_h * 0.55), shelf_h - 16)
            c = QtGui.QColor(r.choice(cols)).darker(r.randint(110, 190))
            if r.random() < 0.06:                         # a leaning book
                p.save()
                p.translate(x + bw, y + shelf_h - 12)
                p.rotate(-12)
                p.fillRect(QtCore.QRectF(-bw, -bh, bw, bh), c)
                p.restore()
                x += bw + 10
                continue
            p.fillRect(QtCore.QRectF(x, y + shelf_h - 12 - bh, bw, bh), c)
            p.fillRect(QtCore.QRectF(x + 2, y + shelf_h - 12 - bh + 10, bw - 4, 3), QtGui.QColor(200, 160, 80, 90))
            x += bw + r.randint(1, 3)
        y += shelf_h
    glow = QtGui.QRadialGradient(w * 0.18, h * 0.62, 420)   # lamp glow
    glow.setColorAt(0, QtGui.QColor(255, 190, 90, 110))
    glow.setColorAt(1, QtGui.QColor(255, 190, 90, 0))
    p.setBrush(glow)
    p.drawRect(0, 0, w, h)
    p.end()
    return img


def logo(size, bg=True):
    img = QtGui.QImage(size, size, QtGui.QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    s = size / 100.0
    if bg:
        p.setBrush(QtGui.QColor("#0f1424"))
        p.setPen(QtGui.QPen(QtGui.QColor("#c8943a"), 4 * s))
        p.drawRoundedRect(QtCore.QRectF(3 * s, 3 * s, 94 * s, 94 * s), 20 * s, 20 * s)
    glow = QtGui.QRadialGradient(50 * s, 44 * s, 34 * s)
    glow.setColorAt(0, QtGui.QColor(255, 205, 110, 170))
    glow.setColorAt(1, QtGui.QColor(255, 205, 110, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QtCore.QPointF(50 * s, 44 * s), 34 * s, 34 * s)
    # open book
    p.setBrush(QtGui.QColor("#f3ead6"))
    p.setPen(QtGui.QPen(QtGui.QColor("#8a5a12"), 2.2 * s))
    for side in (-1, 1):
        path = QtGui.QPainterPath()
        path.moveTo(50 * s, 72 * s)
        path.cubicTo((50 + side * 14) * s, 66 * s, (50 + side * 28) * s, 66 * s, (50 + side * 36) * s, 70 * s)
        path.lineTo((50 + side * 36) * s, 48 * s)
        path.cubicTo((50 + side * 28) * s, 44 * s, (50 + side * 14) * s, 44 * s, 50 * s, 50 * s)
        path.closeSubpath()
        p.drawPath(path)
    # flame / star above the book
    p.setPen(Qt.NoPen)
    p.setBrush(QtGui.QColor("#e2b357"))
    star = QtGui.QPolygonF()
    for i in range(10):
        a = math.pi / 2 + i * math.pi / 5
        rad = (13 if i % 2 == 0 else 5.5) * s
        star.append(QtCore.QPointF(50 * s + rad * math.cos(a), 30 * s - rad * math.sin(a)))
    p.drawPolygon(star)
    p.end()
    return img


def preview(bgimg):
    img = bgimg.scaled(480, 300, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation).copy(0, 0, 480, 300)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setBrush(QtGui.QColor(243, 234, 214, 245))
    p.setPen(Qt.NoPen)
    p.drawRect(150, 30, 180, 270)
    p.setPen(QtGui.QColor("#1d1810"))
    f = QtGui.QFont("Georgia")
    f.setPixelSize(16)
    p.setFont(f)
    p.drawText(QtCore.QRectF(150, 44, 180, 24), Qt.AlignCenter, "Midnight Library")
    p.setPen(QtGui.QPen(QtGui.QColor("#7a6c52"), 2))
    for i in range(10):
        p.drawLine(168, 90 + i * 18, 312 - (i % 3) * 18, 90 + i * 18)
    p.end()
    return img


def main():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    bg = background()
    out = os.path.join(ROOT, "assets", "themes", "midnight-library.fagtheme")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("theme.json", json.dumps(THEME, indent=2))
        z.writestr("assets/background.jpg", png(bg, "JPEG", 86))
        z.writestr("assets/logo-app.png", png(logo(256)))
        z.writestr("assets/logo-reader.png", png(logo(256, bg=False)))
        z.writestr("assets/preview.png", png(preview(bg)))
    print(out, os.path.getsize(out))


if __name__ == "__main__":
    main()
