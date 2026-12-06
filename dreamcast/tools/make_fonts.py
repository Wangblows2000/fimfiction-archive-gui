"""Render the Dreamcast reader's bitmap fonts (F16/F20/F26.FNT) from DejaVu Sans.

FNT layout (little endian): "FAGF" u16 size u16 line u16 ascent u32 count u16 pad
then count * {u32 codepoint, u32 bitmap offset, u8 w, u8 h, s8 xoff, s8 yoff, u8 advance, u8 pad[3]} (16 bytes,
sorted by code point), then 8-bit coverage bitmaps.  Run: python dreamcast/tools/make_fonts.py <ttf> <outdir>
"""
import os
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtGui  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

RANGES = [(0x20, 0x7E), (0xA0, 0x17F), (0x2010, 0x2027), (0x2030, 0x2030), (0x2032, 0x2033), (0x2039, 0x203A),
          (0x20AC, 0x20AC), (0x2122, 0x2122), (0x2190, 0x2193), (0x25A0, 0x25A1), (0x2605, 0x2606), (0x2665, 0x2665),
          (0x370, 0x3FF), (0x400, 0x45F)]


def build(ttf, px, out):
    fid = QtGui.QFontDatabase.addApplicationFont(ttf)
    fam = QtGui.QFontDatabase.applicationFontFamilies(fid)[0]
    font = QtGui.QFont(fam)
    font.setPixelSize(px)
    font.setHintingPreference(QtGui.QFont.PreferFullHinting)
    fm = QtGui.QFontMetrics(font)
    raw = QtGui.QRawFont.fromFont(font)
    recs, bits = [], bytearray()
    for a, b in RANGES:
        for cp in range(a, b + 1):
            ch = chr(cp)
            if not fm.inFont(ch):
                continue
            adv = fm.horizontalAdvance(ch)
            r = fm.boundingRect(ch)
            w, h = max(1, r.width() + 2), max(1, r.height() + 2)
            img = QtGui.QImage(w, h, QtGui.QImage.Format_Grayscale8)
            img.fill(0)
            p = QtGui.QPainter(img)
            p.setRenderHint(QtGui.QPainter.TextAntialiasing)
            p.setFont(font)
            p.setPen(QtGui.QColor(255, 255, 255))
            p.drawText(1 - r.x(), 1 - r.y(), ch)
            p.end()
            data = bytearray()
            for y in range(h):
                data += bytes(img.constScanLine(y))[:w]
            if not any(data):
                w = h = 0
                data = bytearray()
            recs.append((cp, len(bits), w, h, r.x() - 1, r.y() - 1 + 0, adv))
            bits += data
    recs.sort(key=lambda r: r[0])
    asc = fm.ascent()
    hdr = b"FAGF" + struct.pack("<HHHIH", px, fm.lineSpacing() + 2, asc, len(recs), 0)
    body = b"".join(struct.pack("<IIBBbbB3x", cp, off, w, h, max(-128, min(127, xo)), max(-128, min(127, yo + 0)), adv)
                    for cp, off, w, h, xo, yo, adv in recs)
    # yoff is relative to the baseline; the reader adds the ascent, so store (yo) as-is
    with open(out, "wb") as f:
        f.write(hdr + body + bytes(bits))
    return len(recs)


if __name__ == "__main__":
    app = QtGui.QGuiApplication(sys.argv[:1])
    ttf, outdir = sys.argv[1], sys.argv[2]
    for px in (16, 20, 26):
        n = build(ttf, px, os.path.join(outdir, "F%d.FNT" % px))
        print("F%d.FNT: %d glyphs" % (px, n))
