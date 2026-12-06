"""Theme presets and the portable `fag-theme` package format (see docs/THEME_FORMAT.md).

No Qt in here: the desktop UI, the exporters and the tests all use this module.  Themes live in
<data>/themes/<id>/theme.json (+ assets/).  Built-in themes are read-only.
"""
from __future__ import annotations

import copy
import io
import json
import logging
import os
import re
import shutil
import struct
import time
import zipfile
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import paths

log = logging.getLogger(__name__)

FORMAT = "fag-theme"
VERSION = 1
EXT = ".fagtheme"
MAX_ASSET = 8 * 1024 * 1024
MAX_PACKAGE = 24 * 1024 * 1024
LOGO_MAX = 512

LIGHT = {
    "bg": "#ece6db", "panel": "#f8f5ee", "card": "#fdfbf7", "card_head": "#f1ece2", "border": "#d6cdbd",
    "border_soft": "#e4ddd0", "text": "#333333", "muted": "#7d7466", "link": "#3b68af", "link_hover": "#29528f",
    "accent": "#3b68af", "accent_text": "#ffffff", "top": "#3b5480", "top_text": "#f4f1ea", "top_input": "#4d6794",
    "side": "#e2dacb", "side_hover": "#d6ccba", "side_sel": "#c9d6ea", "select": "#dde7f5", "hover": "#f3eee4",
    "danger": "#b8433b", "ok": "#4b8f3a", "warn": "#c98a1b", "progress_bg": "#e3dccf", "input": "#ffffff",
    "shadow": "#cfc6b5", "button": "#fdfbf7", "button_text": "#333333",
}
DARK = {
    "bg": "#1f2226", "panel": "#272b30", "card": "#2c3036", "card_head": "#33383f", "border": "#41474f",
    "border_soft": "#383d44", "text": "#e3e0da", "muted": "#9c978d", "link": "#7fa7e6", "link_hover": "#a3c1f0",
    "accent": "#4f7cc2", "accent_text": "#ffffff", "top": "#1b2a42", "top_text": "#eae7e0", "top_input": "#2a3c5a",
    "side": "#24272c", "side_hover": "#30343a", "side_sel": "#2f4466", "select": "#2f4466", "hover": "#32363d",
    "danger": "#e0675e", "ok": "#7cc36b", "warn": "#e3a948", "progress_bg": "#3a3f46", "input": "#1d2024",
    "shadow": "#15171a", "button": "#2c3036", "button_text": "#e3e0da",
}

READER_COLORS = {
    "light": {"bg": "#fbfaf7", "fg": "#2b2b2b", "muted": "#7a7468", "link": "#3b68af", "rule": "#ddd6c9", "head": "#1f1f1f", "mark": "#fbe38e"},
    "sepia": {"bg": "#f4ecd8", "fg": "#433422", "muted": "#8a7656", "link": "#8a4b14", "rule": "#d9c9a6", "head": "#3a2b17", "mark": "#f0d27a"},
    "dark": {"bg": "#1b1d20", "fg": "#d6d2ca", "muted": "#8d887e", "link": "#8fb3ef", "rule": "#33363b", "head": "#ece8e0", "mark": "#6b5a1e"},
}

READER_DEFAULTS = {
    "page_bg": "", "page_opacity": 1.0, "bg_image": "", "bg_opacity": 1.0, "bg_size": "cover", "bg_position": "center",
    "bg_repeat": False, "overlay": "#000000", "overlay_opacity": 0.0, "font_family": "Georgia", "font_size": 19,
    "line_height": 1.6, "paragraph_spacing": 0.9, "text_width": 760, "margin": 40, "indent": True,
}

# (key, label, group) - the editor shows them in this order
APP_FIELDS = [
    ("top", "Title bar (primary)", "Primary, secondary and accent"),
    ("top_text", "Title bar text", "Primary, secondary and accent"),
    ("side", "Sidebar (secondary)", "Primary, secondary and accent"),
    ("side_sel", "Sidebar - current item", "Primary, secondary and accent"),
    ("side_hover", "Sidebar - hover", "Primary, secondary and accent"),
    ("accent", "Accent (tertiary)", "Primary, secondary and accent"),
    ("accent_text", "Text on accent", "Primary, secondary and accent"),
    ("text", "Main text", "Text"),
    ("muted", "Secondary text", "Text"),
    ("bg", "Window background", "Backgrounds"),
    ("panel", "Panels", "Backgrounds"),
    ("card", "Cards", "Backgrounds"),
    ("card_head", "Card and table headers", "Backgrounds"),
    ("input", "Text fields", "Backgrounds"),
    ("border", "Borders", "Borders and separators"),
    ("border_soft", "Separators", "Borders and separators"),
    ("button", "Buttons", "Buttons, links and selection"),
    ("button_text", "Button text", "Buttons, links and selection"),
    ("link", "Links / current item", "Buttons, links and selection"),
    ("link_hover", "Links - hover", "Buttons, links and selection"),
    ("select", "Selection highlight", "Buttons, links and selection"),
    ("hover", "Hover background", "Buttons, links and selection"),
    ("progress_bg", "Progress track", "Other"),
    ("top_input", "Title bar search field", "Other"),
    ("danger", "Danger", "Other"),
    ("ok", "Success", "Other"),
    ("warn", "Warning", "Other"),
    ("shadow", "Shadow", "Other"),
]
READER_COLOR_FIELDS = [("bg", "Page background"), ("page_bg", "Reading column"), ("fg", "Text"), ("head", "Headings"),
                       ("link", "Links"), ("muted", "Secondary text"), ("rule", "Rules and borders"),
                       ("mark", "Highlights"), ("overlay", "Overlay colour")]

BUILTIN = {
    "fimfiction-light": {"name": "Fimfiction Light", "base": "light", "reader_base": "sepia",
                         "description": "The default: Fimfiction's parchment and blue."},
    "fimfiction-dark": {"name": "Fimfiction Dark", "base": "dark", "reader_base": "dark",
                        "description": "Dark panels with Fimfiction blue accents."},
}
READER_BUILTIN = {"light": "Light", "sepia": "Sepia", "dark": "Dark"}
LEGACY_IDS = {"light": "fimfiction-light", "dark": "fimfiction-dark"}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")


class ThemeError(ValueError):
    pass


# ------------------------------------------------------------------ colours
def parse_color(text: str) -> Optional[str]:
    """'#abc', '#aabbcc', 'aabbcc', 'rgb(1,2,3)' or '1,2,3' -> '#aabbcc' (None if invalid)."""
    t = (text or "").strip().lower()
    m = re.match(r"^(?:rgb\s*\()?\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*[, ]\s*(\d{1,3})\s*\)?$", t)
    if m:
        vals = [int(x) for x in m.groups()]
        if all(0 <= v <= 255 for v in vals):
            return "#%02x%02x%02x" % tuple(vals)
        return None
    t = t.lstrip("#")
    if re.match(r"^[0-9a-f]{3}$", t):
        t = "".join(c * 2 for c in t)
    if re.match(r"^[0-9a-f]{6}$", t):
        return "#" + t
    return None


def rgb(c: str) -> Tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def hexc(r: float, g: float, b: float) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(x)))) for x in (r, g, b))


def mix(a: str, b: str, t: float) -> str:
    """Blend colour a towards b by t (0..1)."""
    ra, rb = rgb(a), rgb(b)
    return hexc(*(ra[i] + (rb[i] - ra[i]) * t for i in range(3)))


def luminance(c: str) -> float:
    def ch(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb(c)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# ------------------------------------------------------------------- themes
def themes_dir() -> str:
    return paths.sub("themes")


def _builtin(tid: str) -> Dict[str, Any]:
    b = BUILTIN[tid]
    return {"format": FORMAT, "version": VERSION, "id": tid, "name": b["name"], "description": b["description"],
            "base": b["base"], "app": {}, "reader": dict(READER_COLORS[b["reader_base"]]), "logos": {},
            "builtin": True}


def normalize_id(tid: str) -> str:
    return LEGACY_IDS.get(tid, tid)


def list_themes() -> List[Dict[str, Any]]:
    out = [_builtin(t) for t in BUILTIN]
    d = themes_dir()
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name, "theme.json")
        if os.path.isfile(p):
            try:
                t = load(name)
                out.append(t)
            except Exception as e:
                log.warning("Theme %s unreadable: %s", name, e)
    return out


def load(tid: str) -> Dict[str, Any]:
    tid = normalize_id(tid)
    if tid in BUILTIN:
        return _builtin(tid)
    p = os.path.join(themes_dir(), tid, "theme.json")
    with open(p, "r", encoding="utf-8") as f:
        t = json.load(f)
    t = validate(t)
    t["id"] = tid
    t["builtin"] = False
    return t


def get(tid: str) -> Dict[str, Any]:
    """Load a theme, falling back to the default light theme when it is missing or broken."""
    try:
        return load(tid or "fimfiction-light")
    except Exception:
        return _builtin("fimfiction-light")


def theme_root(t: Dict[str, Any]) -> str:
    return "" if t.get("builtin") else os.path.join(themes_dir(), t["id"])


def asset_path(t: Dict[str, Any], rel: str) -> str:
    """Absolute path of a theme asset ('' when missing)."""
    if not rel or t.get("builtin"):
        return ""
    p = os.path.join(theme_root(t), *rel.split("/"))
    return p if os.path.isfile(p) else ""


def app_colors(t: Dict[str, Any]) -> Dict[str, str]:
    base = dict(DARK if t.get("base") == "dark" else LIGHT)
    over = {k: v for k, v in (t.get("app") or {}).items() if k in base and _HEX.match(str(v))}
    if "card" in over and "button" not in over:
        over["button"] = over["card"]
    if "text" in over and "button_text" not in over:
        over["button_text"] = over["text"]
    base.update({k: v.lower() for k, v in over.items()})
    return base


def reader_settings(t: Dict[str, Any]) -> Dict[str, Any]:
    """Full reader appearance for a theme (colours + background + typography)."""
    base = READER_COLORS["dark" if t.get("base") == "dark" else "sepia"]
    r = dict(READER_DEFAULTS)
    r.update(base)
    for k, v in (t.get("reader") or {}).items():
        r[k] = v
    if not r.get("page_bg"):
        r["page_bg"] = r["bg"]
    return r


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:40] or "theme"
    if not s[0].isalnum():
        s = "t" + s
    return s


def unique_id(name: str) -> str:
    base = slug(name)
    taken = set(BUILTIN) | set(READER_BUILTIN) | set(os.listdir(themes_dir()))
    tid, n = base, 2
    while tid in taken:
        tid = "%s-%d" % (base, n)
        n += 1
    return tid


def validate(t: Any) -> Dict[str, Any]:
    if not isinstance(t, dict) or t.get("format") != FORMAT:
        raise ThemeError("Not a FAG theme (format must be 'fag-theme')")
    try:
        ver = int(t.get("version", 0))
    except (TypeError, ValueError):
        raise ThemeError("Theme version is not a number")
    if ver < 1:
        raise ThemeError("Theme version is missing")
    if ver > VERSION:
        raise ThemeError("This theme needs a newer FAG (theme format version %d)" % ver)
    out = {"format": FORMAT, "version": VERSION}
    out["name"] = str(t.get("name") or "Untitled theme")[:80]
    out["description"] = str(t.get("description") or "")[:500]
    out["author"] = str(t.get("author") or "")[:80]
    out["created"] = str(t.get("created") or "")[:32]
    out["base"] = "dark" if t.get("base") == "dark" else "light"
    out["id"] = str(t.get("id") or "")
    app = {}
    for k, v in (t.get("app") or {}).items() if isinstance(t.get("app"), dict) else []:
        c = parse_color(str(v))
        if c and k in LIGHT:
            app[k] = c
    out["app"] = app
    rd: Dict[str, Any] = {}
    src = t.get("reader") if isinstance(t.get("reader"), dict) else {}
    for k, v in src.items():
        if k in ("bg", "fg", "head", "link", "muted", "rule", "mark", "page_bg", "overlay"):
            c = parse_color(str(v))
            if c:
                rd[k] = c
        elif k in ("page_opacity", "bg_opacity", "overlay_opacity"):
            rd[k] = _num(v, 0.0, 1.0, READER_DEFAULTS[k])
        elif k == "font_size":
            rd[k] = int(_num(v, 10, 40, 19))
        elif k == "line_height":
            rd[k] = _num(v, 1.0, 3.0, 1.6)
        elif k == "paragraph_spacing":
            rd[k] = _num(v, 0.0, 3.0, 0.9)
        elif k == "text_width":
            rd[k] = int(_num(v, 360, 1600, 760))
        elif k == "margin":
            rd[k] = int(_num(v, 0, 200, 40))
        elif k in ("indent", "bg_repeat"):
            rd[k] = bool(v)
        elif k == "bg_size" and v in ("cover", "contain", "auto", "tile"):
            rd[k] = v
        elif k == "bg_position" and v in ("center", "top", "bottom", "left", "right"):
            rd[k] = v
        elif k == "font_family":
            rd[k] = re.sub(r"[^\w \-]", "", str(v))[:60] or "Georgia"
        elif k == "bg_image" and _asset_ref(v):
            rd[k] = _asset_ref(v)
    out["reader"] = rd
    logos = t.get("logos") if isinstance(t.get("logos"), dict) else {}
    out["logos"] = {k: _asset_ref(v) for k, v in logos.items() if k in ("app", "reader") and _asset_ref(v)}
    if _asset_ref(t.get("preview")):
        out["preview"] = _asset_ref(t.get("preview"))
    return out


def _num(v, lo, hi, default):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, f))


def _asset_ref(v) -> str:
    v = str(v or "").replace("\\", "/")
    if not v.startswith("assets/") or ".." in v.split("/") or ":" in v or len(v) > 120:
        return ""
    if not re.match(r"^assets/[A-Za-z0-9._-]+$", v):
        return ""
    return v


def save(t: Dict[str, Any], assets: Optional[Dict[str, bytes]] = None) -> str:
    """Create or update a user theme.  `assets` maps 'assets/<name>' -> bytes to add/replace (b'' removes)."""
    t = dict(t)
    tid = t.get("id") or ""
    if not tid or tid in BUILTIN or not _ID.match(tid):
        tid = unique_id(t.get("name") or "theme")
    clean = validate(dict(t, format=FORMAT, version=VERSION))
    clean["id"] = tid
    if not clean["created"]:
        clean["created"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    root = os.path.join(themes_dir(), tid)
    os.makedirs(os.path.join(root, "assets"), exist_ok=True)
    for rel, data in (assets or {}).items():
        rel = _asset_ref(rel)
        if not rel:
            continue
        p = os.path.join(root, *rel.split("/"))
        if not data:
            if os.path.isfile(p):
                os.remove(p)
            continue
        _write(p, data)
    # drop references to assets that do not exist
    rd = clean["reader"]
    if "bg_image" in rd and not os.path.isfile(os.path.join(root, *rd["bg_image"].split("/"))):
        rd.pop("bg_image")
    for k in list(clean["logos"]):
        if not os.path.isfile(os.path.join(root, *clean["logos"][k].split("/"))):
            clean["logos"].pop(k)
    paths.atomic_write_text(os.path.join(root, "theme.json"), json.dumps(clean, indent=2))
    return tid


def _write(p: str, data: bytes) -> None:
    tmp = p + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, p)


def duplicate(tid: str, name: Optional[str] = None) -> str:
    src = load(tid)
    new = dict(src)
    new["name"] = name or (src["name"] + " copy")
    new["id"] = unique_id(new["name"])
    new["created"] = ""
    assets = {}
    if not src.get("builtin"):
        adir = os.path.join(theme_root(src), "assets")
        if os.path.isdir(adir):
            for f in os.listdir(adir):
                with open(os.path.join(adir, f), "rb") as fh:
                    assets["assets/" + f] = fh.read()
    return save(new, assets)


def rename(tid: str, name: str) -> None:
    t = load(tid)
    if t.get("builtin"):
        raise ThemeError("Built-in themes cannot be renamed; duplicate it first")
    t["name"] = name.strip()[:80] or t["name"]
    save(t)


def delete(tid: str) -> None:
    if tid in BUILTIN:
        raise ThemeError("Built-in themes cannot be deleted")
    root = os.path.join(themes_dir(), tid)
    if os.path.isdir(root) and os.path.dirname(os.path.abspath(root)) == os.path.abspath(themes_dir()):
        shutil.rmtree(root)


# ----------------------------------------------------------------- packages
def export_package(tid: str, dest: str) -> str:
    t = load(tid)
    data = {k: v for k, v in t.items() if k != "builtin"}
    if t.get("builtin"):            # export the built-in as an explicit, editable theme
        data["app"] = app_colors(t)
        data["reader"] = {k: v for k, v in reader_settings(t).items() if k != "bg_image"}
    tmp = dest + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("theme.json", json.dumps(data, indent=2))
        root = theme_root(t)
        adir = os.path.join(root, "assets") if root else ""
        if adir and os.path.isdir(adir):
            for f in sorted(os.listdir(adir)):
                z.write(os.path.join(adir, f), "assets/" + f)
    os.replace(tmp, dest)
    return dest


def image_kind(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return ""


def import_package(path: str, image_check: Optional[Callable[[bytes, str], Optional[bytes]]] = None
                   ) -> Tuple[str, List[str]]:
    """Install a .fagtheme.  Never overwrites an existing theme (the id gets a suffix instead).

    image_check(data, rel) may return converted bytes (e.g. GIF -> PNG, logo downscaled) or None to drop
    an image that does not decode.  Returns (new theme id, warnings)."""
    warnings: List[str] = []
    if os.path.getsize(path) > MAX_PACKAGE + 1024 * 1024:
        raise ThemeError("Theme package is too large (limit %d MB)" % (MAX_PACKAGE // 1048576))
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ThemeError("Not a theme package (not a ZIP file)")
    with z:
        names = z.namelist()
        if "theme.json" not in names:
            raise ThemeError("theme.json is missing from the package")
        total = 0
        for info in z.infolist():
            total += info.file_size
            if total > MAX_PACKAGE:
                raise ThemeError("Theme package expands to more than %d MB" % (MAX_PACKAGE // 1048576))
        try:
            raw = json.loads(z.read("theme.json").decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ThemeError("theme.json is not valid JSON")
        t = validate(raw)
        assets: Dict[str, bytes] = {}
        for info in z.infolist():
            n = info.filename
            if n == "theme.json" or n.endswith("/"):
                continue
            ref = _asset_ref(n)
            mode = (info.external_attr >> 16) & 0o170000
            if not ref or mode == 0o120000:
                warnings.append("Ignored unexpected file %r" % n)
                continue
            if info.file_size > MAX_ASSET:
                warnings.append("Skipped %s: larger than %d MB" % (n, MAX_ASSET // 1048576))
                continue
            data = z.read(info)
            kind = image_kind(data)
            if not kind:
                warnings.append("Skipped %s: not a PNG or JPEG image" % n)
                continue
            if image_check is not None:
                conv = image_check(data, ref)
                if conv is None:
                    warnings.append("Skipped %s: the image could not be decoded" % n)
                    continue
                data = conv
            assets[ref] = data
    used = [t["reader"].get("bg_image", "")] + list(t["logos"].values()) + [t.get("preview", "")]
    for ref in used:
        if ref and ref not in assets:
            warnings.append("Missing asset %s (ignored)" % ref)
    tid = t.get("id") or ""
    if (not _ID.match(tid) or tid in BUILTIN or tid in READER_BUILTIN
            or os.path.exists(os.path.join(themes_dir(), tid))):
        tid = unique_id(t["name"] if not _ID.match(tid) else tid)
    t["id"] = tid
    t["created"] = t.get("created") or time.strftime("%Y-%m-%dT%H:%M:%S")
    tid = save(t, assets)
    return tid, warnings


def install_examples(settings) -> List[str]:
    """Install the bundled example themes once (never over a theme the user already has)."""
    done = set(settings.get("examples_installed") or [])
    out = []
    d = paths.asset("themes")
    if not os.path.isdir(d):
        return out
    for f in sorted(os.listdir(d)):
        if f.endswith(EXT) and f not in done:
            try:
                tid, _ = import_package(os.path.join(d, f))
                out.append(tid)
            except Exception as e:
                log.warning("Example theme %s not installed: %s", f, e)
            done.add(f)
    settings.set("examples_installed", sorted(done))
    return out


# ------------------------------------------------------------------ warnings
def warnings_for(t: Dict[str, Any]) -> List[str]:
    """Readability warnings (WCAG contrast; 4.5:1 for text, 3:1 for large text and controls)."""
    c = app_colors(t)
    r = reader_settings(t)
    out = []
    checks = [
        ("Main text on the window background", c["text"], c["bg"], 4.5),
        ("Main text on panels", c["text"], c["panel"], 4.5),
        ("Main text on cards", c["text"], c["card"], 4.5),
        ("Secondary text on cards", c["muted"], c["card"], 3.0),
        ("Title bar text", c["top_text"], c["top"], 4.5),
        ("Text on accent buttons", c["accent_text"], c["accent"], 4.5),
        ("Button text", c["button_text"], c["button"], 4.5),
        ("Links on panels", c["link"], c["panel"], 3.0),
        ("Sidebar text", c["text"], c["side"], 4.5),
        ("Selected sidebar item", c["link"], c["side_sel"], 3.0),
        ("Reader text", r["fg"], r["page_bg"], 4.5),
        ("Reader headings", r["head"], r["page_bg"], 3.0),
        ("Reader links", r["link"], r["page_bg"], 3.0),
    ]
    for label, fg, bg, need in checks:
        ratio = contrast(fg, bg)
        if ratio < need:
            out.append("%s: contrast %.1f:1 (needs %.1f:1)" % (label, ratio, need))
    if r.get("bg_image") and float(r.get("page_opacity", 1)) < 0.8:
        out.append("Reader: the reading column is %d%% opaque over a background image; text may be hard to read"
                   % int(float(r["page_opacity"]) * 100))
    return out


def reader_choices() -> List[Tuple[str, str]]:
    """(id, label) pairs for reader appearance pickers: built-in reader looks + every theme."""
    out = [(k, v) for k, v in READER_BUILTIN.items()]
    for t in list_themes():
        if not t.get("builtin"):
            out.append((t["id"], t["name"]))
    return out


def reader_for(choice: str) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Reader settings for a reader-theme choice ('light'/'sepia'/'dark' or a theme id) -> (settings, theme)."""
    if choice in READER_BUILTIN:
        r = dict(READER_DEFAULTS)
        r.update(READER_COLORS[choice])
        r["page_bg"] = r["bg"]
        return r, None
    t = get(choice)
    return reader_settings(t), t
