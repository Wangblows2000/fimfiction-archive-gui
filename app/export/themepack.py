"""Themes inside exported archives (portable HTML reader, legacy reader, theme packages for other devices).

Writes, once per export:
  themes/themes.js          window.FAG_THEMES = [{id, name}], FAG_DEFAULT_THEME   (file:// friendly, no XHR)
  themes/theme.js           ES3 bootstrap: applies the remembered theme (localStorage, cookie fallback)
  themes/<id>.css           CSS for the library page, the story pages and the legacy pages
  themes/<id>/bg.jpg        background image with opacity and overlay baked in (old browsers lack opacity)
  themes/<id>/logo.png      reader logo
  themes/packages/<id>.fagtheme   the theme itself, importable on desktop or Android
Story files are never modified; themes only style the reader pages and read.html copies.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional

from .. import themes

log = logging.getLogger(__name__)

THEME_JS = r"""/* FAG theme bootstrap - ES3, works from IE4/Netscape 4 to current browsers. */
var FAG_THEME = (function () {
  var id = null, m;
  try { if (window.localStorage) { id = window.localStorage.getItem('fag-theme'); } } catch (e) {}
  if (!id && document.cookie) { m = document.cookie.match(/(^|; )fagtheme=([^;]*)/); if (m) { id = unescape(m[2]); } }
  var ok = false, i;
  if (window.FAG_THEMES) { for (i = 0; i < FAG_THEMES.length; i++) { if (FAG_THEMES[i].id == id) { ok = true; } } }
  return ok ? id : (window.FAG_DEFAULT_THEME || 'fimfiction-light');
})();
function fagThemeLink() { return document.getElementById ? document.getElementById('fagtheme') : (document.all ? document.all.fagtheme : null); }
function fagApplyTheme(id) {
  var l = fagThemeLink();
  if (l) { l.href = (window.FAG_ROOT || '') + 'themes/' + id + '.css'; }
}
function fagSetTheme(id) {
  FAG_THEME = id;
  try { if (window.localStorage) { window.localStorage.setItem('fag-theme', id); } } catch (e) {}
  var d = new Date(); d.setTime(d.getTime() + 400 * 86400000);
  document.cookie = 'fagtheme=' + escape(id) + '; expires=' + d.toGMTString() + '; path=/';
  fagApplyTheme(id);
}
function fagThemeSelect(cls) {
  var s = '<select class="' + (cls || '') + '" onchange="fagSetTheme(this.options[this.selectedIndex].value)" title="Theme">', i, t;
  if (!window.FAG_THEMES) { return ''; }
  for (i = 0; i < FAG_THEMES.length; i++) {
    t = FAG_THEMES[i];
    s += '<option value="' + t.id + '"' + (t.id == FAG_THEME ? ' selected' : '') + '>' + t.name + '</option>';
  }
  return s + '</select>';
}
if (window.FAG_ID && document.documentElement && (' ' + document.documentElement.className + ' ').indexOf(' fagstory ') < 0) { document.documentElement.className += ' fagstory'; }
fagApplyTheme(FAG_THEME);
"""


def _rgba(c: str, a: float) -> str:
    r, g, b = themes.rgb(c)
    return "rgba(%d,%d,%d,%.2f)" % (r, g, b, a)


def theme_css(t: Dict[str, Any], has_bg: bool, has_logo: bool) -> str:
    c = themes.app_colors(t)
    r = themes.reader_settings(t)
    tid = t["id"]
    bar_border = themes.mix(c["top"], c["top_text"], 0.35)
    page = r.get("page_bg") or r["bg"]
    po = float(r.get("page_opacity", 1.0))
    size = r.get("bg_size", "cover")
    bgpos = r.get("bg_position", "center")
    rep = "repeat" if (size == "tile" or r.get("bg_repeat")) else "no-repeat"
    css_size = "auto" if size == "tile" else size
    pos = {"center": "center center", "top": "center top", "bottom": "center bottom", "left": "left center",
           "right": "right center"}.get(bgpos, "center center")
    # longhand properties only: old browsers drop a whole shorthand they do not understand
    bg_decl = ("background-color:%s;background-image:url(%s/bg.jpg);background-repeat:%s;background-position:%s;"
               "background-attachment:fixed;background-size:%s;" % (r["bg"], tid, rep, pos, css_size)) if has_bg \
        else "background-color:%s;" % r["bg"]
    out = [
        "/* FAG theme: %s */" % t.get("name", tid).replace("*/", ""),
        # library page
        "body.lib{background:%s;color:%s}" % (c["bg"], c["text"]),
        "#top{background:%s;color:%s}#top input,#top select{background:%s;color:%s;border:1px solid %s}"
        % (c["top"], c["top_text"], c["input"], c["text"], c["border"]),
        "#side{background:%s;border-right-color:%s}#side a{color:%s}#side a.sel{background:%s}#side .h{color:%s}"
        % (c["panel"], c["border"], c["link"], c["select"], c["muted"]),
        ".card{background:%s;border-color:%s}.card .hd{background:%s;border-bottom-color:%s}.card .hd a{color:%s}"
        % (c["card"], c["border"], c["card_head"], c["border_soft"], c["link"]),
        ".card .by,.meta,#side .h{color:%s}.card img{border-color:%s}.tag{background:%s;border-color:%s;color:%s}"
        % (c["muted"], c["border"], c["card_head"], c["border"], c["text"]),
        ".bar{background:%s}.bar i{background:%s}#list a{color:%s}" % (c["progress_bg"], c["accent"], c["link"]),
        "#logo{display:inline-block;width:28px;height:28px;vertical-align:middle;margin-right:8px;%s}"
        % (("background:url(%s/logo.png) no-repeat center;background-size:contain" % tid) if has_logo else "display:none"),
        # story pages (read.html copies carry <html class="fagstory">)
        "#fagbar{background:%s;color:%s;border-bottom:1px solid %s}" % (c["top"], c["top_text"], bar_border),
        "#fagbar a,#fagbar button,#fagbar select{color:%s;background:%s;border:1px solid %s}"
        % (c["top_text"], c["top"], bar_border),
        "html.fagstory{%s}" % bg_decl,
        "html.fagstory body{background:%s;background:%s;color:%s!important;font-family:\"%s\",Georgia,serif;"
        "font-size:%dpx;line-height:%s;max-width:%dpx;margin:0 auto!important;padding-left:%dpx!important;padding-right:%dpx!important;"
        "min-height:100%%}"
        % (page, _rgba(page, po), r["fg"], r.get("font_family", "Georgia").replace('"', ""), int(r.get("font_size", 19)),
           r.get("line_height", 1.6),
           int(r.get("text_width", 760)), int(r.get("margin", 40)), int(r.get("margin", 40))),
        "html.fagstory body a{color:%s}html.fagstory body h1,html.fagstory body h2,"
        "html.fagstory body h3{color:%s}html.fagstory body hr{border:0;border-top:1px solid %s}"
        % (r["link"], r["head"], r["rule"]),
        "html.fagstory body img.cover{max-width:300px;height:auto}"
        "html.fagstory body p{margin:0 0 %sem 0;text-indent:%s}"
        % (r.get("paragraph_spacing", 0.9), "1.6em" if r.get("indent", True) else "0"),
        # legacy pages (no JavaScript needed for colours)
        "body.legacy{background:%s;color:%s}body.legacy a{color:%s}body.legacy th{background:%s;color:%s}"
        "body.legacy td{border-color:%s}" % (c["bg"], c["text"], c["link"], c["card_head"], c["text"], c["border"]),
    ]
    return "\n".join(out) + "\n"


def _bake(t: Dict[str, Any], path: str, max_px: int = 1920) -> Optional[bytes]:
    """Background with opacity and overlay applied, as a JPEG (needs Qt; returns None without it)."""
    try:
        from ..qt import QtCore, QtGui, Qt
    except Exception:
        return None
    r = themes.reader_settings(t)
    img = QtGui.QImage(path)
    if img.isNull():
        return None
    if img.width() > max_px or img.height() > max_px:
        img = img.scaled(max_px, max_px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    out = QtGui.QImage(img.size(), QtGui.QImage.Format_RGB32)
    out.fill(QtGui.QColor(r["bg"]))
    p = QtGui.QPainter(out)
    p.setOpacity(float(r.get("bg_opacity", 1.0)))
    p.drawImage(0, 0, img)
    if float(r.get("overlay_opacity") or 0) > 0:
        p.setOpacity(float(r["overlay_opacity"]))
        p.fillRect(out.rect(), QtGui.QColor(r.get("overlay", "#000000")))
    p.end()
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.WriteOnly)
    out.save(buf, "JPEG", 85)
    return bytes(buf.data())


def selected_themes(settings) -> (List[Dict[str, Any]], str):
    """Every installed theme (built-ins first); the default is the app theme in use."""
    lst = themes.list_themes()
    default = themes.normalize_id((settings.get("theme") if settings is not None else "") or "fimfiction-light")
    if default not in [t["id"] for t in lst]:
        default = "fimfiction-light"
    return lst, default


def write_themes(sink, settings) -> str:
    """Write the theme files once per export; returns the default theme id."""
    if getattr(sink, "_fag_themes", None):
        return sink._fag_themes
    lst, default = selected_themes(settings)
    entries = []
    for t in lst:
        tid = t["id"]
        r = themes.reader_settings(t)
        has_bg = has_logo = False
        bgp = themes.asset_path(t, r.get("bg_image", ""))
        if bgp:
            data = _bake(t, bgp)
            if data is None:
                with open(bgp, "rb") as f:
                    data = f.read()
            sink.add_bytes(data, "themes/%s/bg.jpg" % tid)
            has_bg = True
        lg = themes.asset_path(t, (t.get("logos") or {}).get("reader", ""))
        if lg:
            sink.add_file(lg, "themes/%s/logo.png" % tid)
            has_logo = True
        sink.add_bytes(theme_css(t, has_bg, has_logo).encode("utf-8"), "themes/%s.css" % tid)
        try:
            import tempfile
            tmp = os.path.join(tempfile.mkdtemp(prefix="fagtheme-"), tid + themes.EXT)
            themes.export_package(tid, tmp)
            sink.add_file(tmp, "themes/packages/%s%s" % (tid, themes.EXT))
        except Exception as e:
            log.warning("theme package %s not exported: %s", tid, e)
        c = themes.app_colors(t)
        entries.append({"id": tid, "name": t.get("name", tid), "bg": c["bg"], "text": c["text"], "link": c["link"],
                        "legacy_bg": "%s/bg.jpg" % tid if has_bg else ""})
    import json
    js = ("window.FAG_THEMES = %s;\nwindow.FAG_DEFAULT_THEME = %s;\n"
          % (json.dumps([{"id": e["id"], "name": e["name"]} for e in entries], ensure_ascii=True), json.dumps(default)))
    sink.add_bytes(js.encode("ascii"), "themes/themes.js")
    sink.add_bytes(THEME_JS.encode("ascii"), "themes/theme.js")
    sink._fag_themes = default
    sink._fag_theme_entries = {e["id"]: e for e in entries}
    return default
