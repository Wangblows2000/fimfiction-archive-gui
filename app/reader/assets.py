"""CSS/JS injected into downloaded story HTML for the integrated reader."""
from __future__ import annotations

import json

THEMES = {
    "light": {"bg": "#fbfaf7", "fg": "#2b2b2b", "muted": "#7a7468", "link": "#3b68af", "rule": "#ddd6c9", "head": "#1f1f1f", "mark": "#fbe38e"},
    "sepia": {"bg": "#f4ecd8", "fg": "#433422", "muted": "#8a7656", "link": "#8a4b14", "rule": "#d9c9a6", "head": "#3a2b17", "mark": "#f0d27a"},
    "dark": {"bg": "#1b1d20", "fg": "#d6d2ca", "muted": "#8d887e", "link": "#8fb3ef", "rule": "#33363b", "head": "#ece8e0", "mark": "#6b5a1e"},
}

FONTS = ["Georgia", "Palatino Linotype", "Book Antiqua", "Cambria", "Constantia", "Times New Roman", "Segoe UI",
         "Calibri", "Verdana", "Open Sans", "Merriweather", "Literata", "Lora", "Arial"]


def resolve_colors(s: dict) -> dict:
    """Reader colours + background for the chosen reader theme ('light'/'sepia'/'dark' or a custom theme id)."""
    from .. import themes
    r, t = themes.reader_for(s.get("theme", "sepia") or "sepia")
    r = dict(r)
    r["bg_url"] = ""
    if t is not None and r.get("bg_image"):
        p = themes.asset_path(t, r["bg_image"])
        if p:
            r["bg_url"] = "file:///" + p.replace("\\", "/").lstrip("/")
    return r


def _rgba(c: str, a: float) -> str:
    c = c.lstrip("#")
    return "rgba(%d,%d,%d,%.3f)" % (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), float(a))


def background_css(r: dict, url: str = "") -> str:
    """Background image / overlay layers and the (optionally translucent) reading column."""
    url = url or r.get("bg_url") or ""
    out = []
    if url:
        size = r.get("bg_size", "cover")
        css_size = "auto" if size == "tile" else size
        rep = "repeat" if (size == "tile" or r.get("bg_repeat")) else "no-repeat"
        out.append('html::before {{ content: ""; position: fixed; left: 0; top: 0; right: 0; bottom: 0; z-index: -2;'
                   ' background: url("{u}") {pos} / {sz} {rep}; opacity: {op}; pointer-events: none; }}'
                   .format(u=url.replace('"', "%22"), pos=r.get("bg_position", "center"), sz=css_size, rep=rep,
                           op=float(r.get("bg_opacity", 1.0))))
    if float(r.get("overlay_opacity") or 0) > 0:
        out.append('html::after {{ content: ""; position: fixed; left: 0; top: 0; right: 0; bottom: 0; z-index: -1;'
                   ' background: {c}; opacity: {op}; pointer-events: none; }}'
                   .format(c=r.get("overlay", "#000000"), op=float(r["overlay_opacity"])))
    po = float(r.get("page_opacity", 1.0))
    if url or r.get("page_bg", r["bg"]) != r["bg"] or po < 1:
        out.append("body {{ background: {c} !important; min-height: 100vh; box-shadow: 0 0 0 1px {rule}; }}"
                   .format(c=_rgba(r.get("page_bg") or r["bg"], po), rule=_rgba(r["rule"], 0.6)))
    return "\n".join(out)


def reader_css(s: dict, colors: dict = None) -> str:
    """CSS for the integrated reader.  `colors` (resolved reader theme) overrides s['theme'] (editor preview)."""
    t = colors or resolve_colors(s)
    indent = "1.6em" if s.get("indent", True) else "0"
    return """
html {{ background: {bg} !important; }}
body {{ background: {bg} !important; color: {fg} !important; font-family: "{font}", Georgia, serif !important;
  font-size: {size}px !important; line-height: {lh} !important; max-width: {width}px !important;
  margin: 0 auto !important; padding: 48px 40px 30vh 40px !important; box-sizing: border-box;
  text-rendering: optimizeLegibility; -webkit-font-smoothing: antialiased; hyphens: auto; }}
body * {{ font-family: inherit; }}
p {{ margin: 0 0 {ps}em 0 !important; text-indent: {indent}; text-align: justify; }}
p.double, blockquote p, center p, p[style*="center"] {{ text-indent: 0; }}
a {{ color: {link} !important; }}
hr {{ border: none !important; border-top: 1px solid {rule} !important; margin: 2.2em 15% !important; }}
img {{ max-width: 100% !important; height: auto !important; }}
body > header {{ text-align: center; margin-bottom: 2.5em; }}
body > header h1 {{ font-size: 2.1em; line-height: 1.25; margin: 0 0 .25em 0; color: {head}; }}
body > header h1 a {{ color: {head} !important; text-decoration: none; }}
body > header h2 {{ font-size: 1.05em; font-weight: normal; color: {muted}; margin: 0; }}
article.chapter {{ margin: 0 0 4em 0; }}
article.chapter > header {{ text-align: center; margin: 3em 0 2em 0; }}
article.chapter > header h1, article.chapter h1:first-child {{ font-size: 1.55em; line-height: 1.3; color: {head}; font-weight: 600; }}
article.chapter > footer {{ border-top: 1px dashed {rule}; margin-top: 2.5em; padding-top: 1em; color: {muted}; font-size: .92em; }}
blockquote {{ border-left: 3px solid {rule}; margin: 1em 0; padding: .2em 1.2em; color: {muted}; }}
pre, code {{ white-space: pre-wrap; }}
::selection {{ background: {link}; color: {bg}; }}
mark.ffa-hl {{ background: {mark}; color: inherit; border-radius: 2px; padding: 0 1px; cursor: help; }}
::-webkit-scrollbar {{ width: 10px; }}
::-webkit-scrollbar-thumb {{ background: {rule}; border-radius: 5px; }}
""".format(font=s.get("font_family", "Georgia"), size=int(s.get("font_size", 19)), lh=float(s.get("line_height", 1.6)),
           width=int(s.get("text_width", 760)), ps=float(s.get("paragraph_spacing", 0.9)), indent=indent,
           **{k: t[k] for k in ("bg", "fg", "muted", "link", "rule", "head", "mark")}) + background_css(t)


READER_JS = r"""
(function () {
  if (window.ffa) return;
  var style = document.createElement('style');
  style.id = 'ffa-style';
  (document.head || document.documentElement).appendChild(style);
  var cache = null;
  function chapters() {
    if (cache && cache.length && document.body.contains(cache[0])) return cache;
    var c = Array.prototype.slice.call(document.querySelectorAll('article.chapter'));
    if (!c.length) c = Array.prototype.slice.call(document.querySelectorAll('article'));
    if (!c.length) {
      var hs = Array.prototype.slice.call(document.querySelectorAll('body > h1, body > h2, body h1'));
      var top = document.querySelector('body > header');
      c = hs.filter(function (h) { return !top || !top.contains(h); });
    }
    if (!c.length) c = [document.body];
    cache = c;
    return c;
  }
  function absTop(el) { return el.getBoundingClientRect().top + window.pageYOffset; }
  function titleOf(el) {
    var h = el.matches && el.matches('h1,h2,h3') ? el : el.querySelector('h1,h2,h3');
    return (h ? h.textContent : '').replace(/\s+/g, ' ').trim().slice(0, 200);
  }
  window.ffa = {
    setCss: function (css) { style.textContent = css; cache = null; },
    count: function () { return chapters().length; },
    titles: function () { return chapters().map(titleOf); },
    index: function () {
      var cs = chapters(), y = window.pageYOffset + 90, i = 0;
      for (var k = 0; k < cs.length; k++) { if (absTop(cs[k]) <= y) i = k; else break; }
      return i;
    },
    state: function () {
      var cs = chapters(), i = this.index(), el = cs[i];
      var top = absTop(el), next = (i + 1 < cs.length) ? absTop(cs[i + 1]) : document.documentElement.scrollHeight;
      var h = Math.max(1, next - top);
      var frac = Math.min(1, Math.max(0, (window.pageYOffset - top) / h));
      var max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      var pct = Math.min(100, Math.max(0, window.pageYOffset / max * 100));
      if (window.pageYOffset >= max - 4) pct = 100;
      return JSON.stringify({chapter: i, count: cs.length, title: titleOf(el), frac: frac, y: window.pageYOffset,
                             percent: pct, max: max});
    },
    go: function (i) {
      var cs = chapters(); i = Math.max(0, Math.min(cs.length - 1, i));
      window.scrollTo(0, Math.max(0, absTop(cs[i]) - 16));
      return i;
    },
    restore: function (i, frac) {
      var cs = chapters(); if (!cs[i]) return false;
      var top = absTop(cs[i]), next = (i + 1 < cs.length) ? absTop(cs[i + 1]) : document.documentElement.scrollHeight;
      window.scrollTo(0, top + frac * Math.max(1, next - top));
      return true;
    },
    page: function (dir) { window.scrollBy({top: dir * (window.innerHeight - 80), behavior: 'smooth'}); },
    selection: function () {
      var sel = window.getSelection();
      if (!sel || sel.isCollapsed) return '';
      var text = sel.toString().replace(/\s+/g, ' ').trim();
      if (!text) return '';
      var node = sel.anchorNode, cs = chapters(), ci = 0;
      for (var k = 0; k < cs.length; k++) { if (cs[k].contains(node)) { ci = k; break; } }
      var r = sel.getRangeAt(0).getBoundingClientRect();
      var top = absTop(cs[ci]), next = (ci + 1 < cs.length) ? absTop(cs[ci + 1]) : document.documentElement.scrollHeight;
      var frac = Math.min(1, Math.max(0, (r.top + window.pageYOffset - top) / Math.max(1, next - top)));
      return JSON.stringify({text: text.slice(0, 3000), chapter: ci, frac: frac});
    },
    clearMarks: function () {
      var ms = document.querySelectorAll('mark.ffa-hl');
      for (var i = 0; i < ms.length; i++) {
        var m = ms[i], p = m.parentNode;
        while (m.firstChild) p.insertBefore(m.firstChild, m);
        p.removeChild(m); p.normalize();
      }
    },
    mark: function (list) {
      this.clearMarks();
      var cs = chapters(), done = 0;
      list.forEach(function (h) {
        var root = cs[h.chapter] || document.body, needle = h.text.replace(/\s+/g, ' ');
        var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null), nodes = [], full = '', n;
        while ((n = walker.nextNode())) { nodes.push([n, full.length]); full += n.nodeValue.replace(/\s+/g, ' '); }
        var at = full.indexOf(needle);
        if (at < 0) return;
        var end = at + needle.length;
        for (var i = nodes.length - 1; i >= 0; i--) {
          var node = nodes[i][0], s0 = nodes[i][1], s1 = s0 + node.nodeValue.length;
          if (s1 <= at || s0 >= end) continue;
          var a = Math.max(0, at - s0), b = Math.min(node.nodeValue.length, end - s0);
          var range = document.createRange();
          range.setStart(node, a); range.setEnd(node, b);
          var m = document.createElement('mark'); m.className = 'ffa-hl'; m.setAttribute('data-id', h.id);
          if (h.note) m.title = h.note;
          try { range.surroundContents(m); } catch (e) {}
        }
        done++;
      });
      return done;
    },
    gotoMark: function (id) {
      var m = document.querySelector('mark.ffa-hl[data-id="' + id + '"]');
      if (m) { window.scrollTo(0, absTop(m) - window.innerHeight / 3); return true; }
      return false;
    }
  };
})();
"""


def js_set_css(settings: dict) -> str:
    return "window.ffa && window.ffa.setCss(%s);" % json.dumps(reader_css(settings))
