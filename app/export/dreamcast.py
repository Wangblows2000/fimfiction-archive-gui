"""EXPERIMENTAL — SEGA DREAMCAST export.

Builds a self-booting MIL-CD image in DiscJuggler (.cdi) format containing the FAG Reader
(KallistiOS, dreamcast/reader/) and the selected stories converted to a console-friendly form:

  /FAG/LIBRARY.TXT  /FAG/FOLDERS.TXT  /FAG/MANIFEST.JSN
  /FAG/S/nnnnn.TXT  chapter-marked plain text (UTF-8)     /FAG/S/nnnnn.IDX  chapter byte offsets
  /FAG/C/nnnnn.RAW  96x136 RGB565 cover                   /FAG/F16|F20|F26.FNT bitmap fonts
  /FAG/LICENSES.TXT font licence
  /FAG/THEMES.TXT   themes (palette per theme, default)  /FAG/T/nn.RAW 640x480 RGB565 reader background

The disc image itself is produced by mkdcdisc (bundled on Linux; on Windows place mkdcdisc.exe next
to FAG.exe or on PATH).  Original story files are only read.
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unicodedata
from typing import Any, Callable, Dict, List, Optional

from bs4 import BeautifulSoup

from .. import APP_NAME, APP_VERSION, paths
from . import archive

LABEL = "EXPERIMENTAL — SEGA DREAMCAST"
CD_CAPACITY = 650 * 1000 * 1000           # usable data on a 700 MB self-boot CD-R (MIL-CD, 2 sessions)
READER_OVERHEAD = 8 * 1000 * 1000          # reader, fonts and up to 16 theme backgrounds (614 KB each)


def asset(*p: str) -> str:
    return paths.asset("dreamcast", *p)


def find_mkdcdisc() -> Optional[str]:
    exe = "mkdcdisc.exe" if sys.platform == "win32" else "mkdcdisc"
    for cand in (os.path.join(os.path.dirname(sys.executable), exe), asset("bin", exe), shutil.which(exe) or ""):
        if cand and os.path.isfile(cand):
            if sys.platform != "win32" and not os.access(cand, os.X_OK):
                # packaged builds may unpack bundled tools without the executable bit
                tmp = os.path.join(tempfile.gettempdir(), "fag-mkdcdisc")
                shutil.copyfile(cand, tmp)
                os.chmod(tmp, 0o755)
                cand = tmp
            return cand
    return None


def available() -> Dict[str, Any]:
    elf = asset("fagread.elf")
    tool = find_mkdcdisc()
    fonts = all(os.path.isfile(asset("F%d.FNT" % s)) for s in (16, 20, 26))
    why = []
    if not os.path.isfile(elf):
        why.append("reader program (fagread.elf) is not bundled")
    if not tool:
        why.append("mkdcdisc is not available on this system")
    if not fonts:
        why.append("Dreamcast fonts are missing")
    return {"ok": not why, "why": "; ".join(why), "mkdcdisc": tool, "elf": elf}


# ------------------------------------------------------------- text conversion
def _font_cps() -> set:
    cps = set()
    p = asset("F16.FNT")
    if os.path.isfile(p):
        with open(p, "rb") as f:
            hdr = f.read(16)
            n = struct.unpack_from("<I", hdr, 10)[0]
            data = f.read(n * 16)
        for i in range(n):
            cps.add(struct.unpack_from("<I", data, i * 16)[0])
    return cps


def _fold(text: str, cps: set) -> str:
    """Keep characters the console font has; decompose others (é -> e), else keep them (drawn as a box)."""
    if not cps:
        return text
    out = []
    for ch in text:
        if ord(ch) in cps or ch in "\t":
            out.append(ch)
            continue
        if ch in "   ​":
            out.append(" ")
            continue
        base = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        out.append(base if base and all(ord(c) in cps for c in base) else ch)
    return "".join(out)


def _clean(s: str) -> str:
    return re.sub(r"[\t\r\n]+", " ", s or "").strip()


def convert_story(html_bytes: bytes, cps: set):
    """HTML export -> ('C'/'H'/'P' lines text, [(byte offset, chapter title)])."""
    soup = BeautifulSoup(html_bytes.decode("utf-8", "replace"), "html.parser")
    arts = soup.select("article.chapter") or soup.select("article") or [soup.body or soup]
    out, idx, pos = [], [], 0
    for i, art in enumerate(arts, 1):
        for bad in art.find_all(["script", "style"]):
            bad.decompose()
        for a in art.find_all("a"):          # the export's per-chapter "View Online" link is web-only
            if re.match(r"^\s*view\s+(online|on fimfiction)\s*$", a.get_text(" ", strip=True), re.I):
                par = a.find_parent(["p", "div", "header"])
                (par if par is not None and par.get_text(" ", strip=True) == a.get_text(" ", strip=True) else a).decompose()
        hd = art.find(["h1", "h2", "h3"])
        title = re.sub(r"^\d+\.\s+", "", hd.get_text(" ", strip=True)) if hd else "Chapter %d" % i
        if hd is not None:
            hd.decompose()
        title = _fold(_clean(title), cps) or "Chapter %d" % i
        idx.append((pos, title))
        chunk = ["C" + title]
        for el in art.find_all(["p", "h1", "h2", "h3", "h4", "blockquote", "li", "hr", "pre", "center"]):
            if el.find_parent(["p", "li", "blockquote"]) is not None and el.name != "blockquote":
                continue
            if el.name == "hr":
                chunk.append("P* * *")
                continue
            t = _fold(_clean(el.get_text(" ", strip=True)), cps)
            if not t:
                continue
            if el.name in ("h1", "h2", "h3", "h4"):
                chunk.append("H" + t)
            elif el.name == "li":
                chunk.append("P• " + t)
            else:
                chunk.append("P" + t)
        block = ("\n".join(chunk) + "\n").encode("utf-8")
        out.append(block)
        pos += len(block)
    return b"".join(out), idx


def _cover_raw(path: str) -> Optional[bytes]:
    """96x136 RGB565 little-endian, cropped to fill (no distortion)."""
    try:
        from ..qt import QtGui, Qt
    except Exception:
        return None
    img = QtGui.QImage(path)
    if img.isNull():
        return None
    img = img.scaled(96, 136, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    img = img.copy((img.width() - 96) // 2, (img.height() - 136) // 2, 96, 136).convertToFormat(QtGui.QImage.Format_RGB16)
    out = bytearray()
    for y in range(136):
        line = img.constScanLine(y) if hasattr(img, "constScanLine") else img.scanLine(y)
        out += bytes(line)[:96 * 2]
    return bytes(out)


# ------------------------------------------------------------------ themes
DC_KEYS = ("bg", "panel", "card", "text", "muted", "link", "top", "top_text", "select", "border")


def _raw565(img) -> bytes:
    from ..qt import QtGui
    img = img.convertToFormat(QtGui.QImage.Format_RGB16)
    out = bytearray()
    for y in range(img.height()):
        line = img.constScanLine(y) if hasattr(img, "constScanLine") else img.scanLine(y)
        out += bytes(line)[:img.width() * 2]
    return bytes(out)


def _theme_background(t: Dict[str, Any], path: str) -> Optional[bytes]:
    """640x480 RGB565 reader background: image (size/position/opacity), overlay and the semi-transparent reading
    column composited in advance - the console reader only copies it."""
    try:
        from ..qt import QtGui, QtCore, Qt
    except Exception:
        return None
    from .. import themes
    r = themes.reader_settings(t)
    src = QtGui.QImage(path)
    if src.isNull():
        return None
    W, H = 640, 480
    out = QtGui.QImage(W, H, QtGui.QImage.Format_RGB32)
    out.fill(QtGui.QColor(r["bg"]))
    p = QtGui.QPainter(out)
    p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
    p.setOpacity(float(r.get("bg_opacity", 1.0)))
    size = r.get("bg_size", "cover")
    if size == "tile" or r.get("bg_repeat"):
        p.drawTiledPixmap(0, 0, W, H, QtGui.QPixmap.fromImage(src))
    else:
        mode = {"cover": Qt.KeepAspectRatioByExpanding, "contain": Qt.KeepAspectRatio}.get(size, Qt.IgnoreAspectRatio)
        img = src.scaled(W, H, mode, Qt.SmoothTransformation)
        pos = r.get("bg_position", "center")
        x = {"left": 0, "right": W - img.width()}.get(pos, (W - img.width()) // 2)
        y = {"top": 0, "bottom": H - img.height()}.get(pos, (H - img.height()) // 2)
        p.drawImage(x, y, img)
    if float(r.get("overlay_opacity") or 0) > 0:
        p.setOpacity(float(r["overlay_opacity"]))
        p.fillRect(0, 0, W, H, QtGui.QColor(r.get("overlay", "#000000")))
    p.setOpacity(float(r.get("page_opacity", 1.0)))
    p.fillRect(QtCore.QRect(40, 42, W - 80, H - 42), QtGui.QColor(r.get("page_bg") or r["bg"]))
    p.end()
    return _raw565(out)


def write_themes(settings, fag: str) -> List[str]:
    """/FAG/THEMES.TXT + /FAG/T/nn.RAW from the installed themes (max 16); the app theme is the default."""
    from .. import themes
    from .themepack import selected_themes
    lst, default = selected_themes(settings)
    lst = lst[:16]
    if default not in [t["id"] for t in lst]:
        default = lst[0]["id"]
    lines, names = ["default\t%s" % default], []
    for n, t in enumerate(lst):
        c, r = themes.app_colors(t), themes.reader_settings(t)
        page = themes.mix(r["bg"], r.get("page_bg") or r["bg"], float(r.get("page_opacity", 1.0)))
        cols = [c[k] for k in DC_KEYS] + [page, r["fg"], c["accent"], c["accent_text"]]
        has_bg = 0
        bgp = themes.asset_path(t, r.get("bg_image", ""))
        if bgp:
            raw = _theme_background(t, bgp)
            if raw:
                os.makedirs(os.path.join(fag, "T"), exist_ok=True)
                with open(os.path.join(fag, "T", "%02d.RAW" % n), "wb") as f:
                    f.write(raw)
                has_bg = 1
        name = re.sub(r"[\t\r\n]", " ", t.get("name") or t["id"])[:46]
        lines.append("\t".join([t["id"][:39], name] + [x.lstrip("#") for x in cols] + [str(has_bg)]))
        names.append(t["id"])
    with open(os.path.join(fag, "THEMES.TXT"), "wb") as f:
        f.write(("\n".join(lines) + "\n").encode("utf-8"))
    return names


# ------------------------------------------------------------------ export
def estimate(db, settings, sel) -> int:
    return READER_OVERHEAD + int(archive.estimate(db, settings, sel) * 0.6) + 26200 * len(sel["story_ids"])


def build(db, settings, sel: Dict[str, Any], out_path: str, title: str = "FAG Reader",
          progress: Optional[Callable[[int, int, str], None]] = None, cancel=None, keep_dir: str = "") -> Dict[str, Any]:
    av = available()
    if not av["ok"]:
        raise RuntimeError("Dreamcast export unavailable: " + av["why"])
    est = estimate(db, settings, sel)
    if est > CD_CAPACITY:
        raise ValueError("Selection is about %d MB; a self-boot Dreamcast CD holds about %d MB. Select fewer stories."
                         % (est // 1000000, CD_CAPACITY // 1000000))
    root = settings.stories_dir()
    cps = _font_cps()
    work = keep_dir or tempfile.mkdtemp(prefix="fagdc-")
    fag = os.path.join(work, "FAG")
    for d in ("S", "C"):
        os.makedirs(os.path.join(fag, d), exist_ok=True)
    data = archive.library_data(db, sel)
    index_of: Dict[int, int] = {}
    lib_lines, files = [], []
    total = len(data["stories"])
    for n, st in enumerate(data["stories"], 1):
        if cancel is not None and cancel.is_set():
            raise archive.ExportCancelled()
        with open(os.path.join(root, st["html_path"]), "rb") as f:
            text, chapters = convert_story(f.read(), cps)
        if not chapters:
            continue
        i = len(index_of) + 1
        index_of[st["id"]] = i
        with open(os.path.join(fag, "S", "%05d.TXT" % i), "wb") as f:
            f.write(text)
        with open(os.path.join(fag, "S", "%05d.IDX" % i), "wb") as f:
            f.write("".join("%d\t%s\n" % (o, t) for o, t in chapters).encode("utf-8"))
        has_cover = 0
        if st.get("cover_path") and os.path.isfile(os.path.join(root, st["cover_path"])):
            raw = _cover_raw(os.path.join(root, st["cover_path"]))
            if raw:
                with open(os.path.join(fag, "C", "%05d.RAW" % i), "wb") as f:
                    f.write(raw)
                has_cover = 1
        lib_lines.append("\t".join([str(i), str(st["id"]), _fold(_clean(st.get("title") or "Untitled"), cps),
                                    _fold(_clean(st.get("author") or "Unknown"), cps), _clean(st.get("rating") or "?"),
                                    _clean(st.get("status") or ""), str(int(st.get("words") or 0)), str(len(chapters)),
                                    str(has_cover)]))
        if progress:
            progress(n, total + 2, st.get("title") or "")
    with open(os.path.join(fag, "LIBRARY.TXT"), "wb") as f:
        f.write(("\n".join(lib_lines) + "\n").encode("utf-8"))
    # folders (with group name prefix on top-level group folders), parent links kept
    groups = {g["id"]: g["name"] for g in data["groups"]}
    fidx = {f["id"]: k for k, f in enumerate(data["folders"], 1)}
    flines = []
    for f in data["folders"]:
        mem = [str(index_of[s]) for s in data["memberships"].get(str(f["id"]), []) if s in index_of]
        name = f["name"]
        if f.get("group_id") and not f.get("parent_id"):
            name = "%s › %s" % (groups.get(f["group_id"], "Group"), name)
        if f.get("kind") == "author":
            name = "Author: " + name
        flines.append("\t".join([str(fidx[f["id"]]), str(fidx.get(f.get("parent_id"), -1)),
                                 _fold(_clean(name), cps), ",".join(mem)]))
    with open(os.path.join(fag, "FOLDERS.TXT"), "wb") as f:
        f.write(("\n".join(flines) + "\n").encode("utf-8"))
    for s in (16, 20, 26):
        shutil.copyfile(asset("F%d.FNT" % s), os.path.join(fag, "F%d.FNT" % s))
    shutil.copyfile(asset("LICENSES.TXT"), os.path.join(fag, "LICENSES.TXT"))
    write_themes(settings, fag)
    # manifest with checksums of every file on the disc's /FAG tree
    for dp, _, fs in os.walk(fag):
        for fn in sorted(fs):
            p = os.path.join(dp, fn)
            files.append({"path": os.path.relpath(p, work).replace("\\", "/"), "size": os.path.getsize(p),
                          "sha256": hashlib.sha256(open(p, "rb").read()).hexdigest()})
    man = {"format": "fag-dreamcast", "version": 1, "label": LABEL, "app": "%s %s" % (APP_NAME, APP_VERSION),
           "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "stories": [{"disc_index": index_of[s["id"]], "id": s["id"],
           "title": s["title"], "author": s["author"], "url": s.get("url")} for s in data["stories"] if s["id"] in index_of],
           "files": files}
    with open(os.path.join(fag, "MANIFEST.JSN"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    if progress:
        progress(total + 1, total + 2, "Writing CDI image")
    tmp_out = out_path + ".part.cdi"
    cmd = [av["mkdcdisc"], "-q", "--no-banner", "--allow-overwrite", "-e", av["elf"], "-n", title[:32], "-a", "FAG",
           "-r", time.strftime("%Y%m%d"), "-N", "-d", fag, "-o", tmp_out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0 or not os.path.isfile(tmp_out):
        raise RuntimeError("mkdcdisc failed: %s" % (p.stderr or p.stdout)[-800:])
    os.replace(tmp_out, out_path)
    sha = hashlib.sha256(open(out_path, "rb").read()).hexdigest()
    with open(out_path + ".sha256", "w") as f:
        f.write("%s  %s\n" % (sha, os.path.basename(out_path)))
    with open(os.path.splitext(out_path)[0] + "-manifest.json", "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    if not keep_dir:
        shutil.rmtree(work, ignore_errors=True)
    if progress:
        progress(total + 2, total + 2, "Done")
    return {"path": out_path, "size": os.path.getsize(out_path), "stories": len(index_of), "sha256": sha,
            "label": LABEL, "verified": _looks_like_cdi(out_path)}


def _looks_like_cdi(path: str) -> bool:
    """DiscJuggler images end with a descriptor whose last 8 bytes are version + header offset."""
    with open(path, "rb") as f:
        f.seek(-8, os.SEEK_END)
        version, off = struct.unpack("<II", f.read(8))
    return version in (0x80000004, 0x80000005, 0x80000006) and 0 < off < os.path.getsize(path)
