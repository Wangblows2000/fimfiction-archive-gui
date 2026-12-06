"""EPUB 3 (with EPUB 2 NCX fallback) from an archived Fimfiction HTML export.
The source story.html is only read; each chapter becomes one XHTML file."""
from __future__ import annotations

import html as _h
import os
import re
import uuid
import zipfile
from typing import Any, Dict

from bs4 import BeautifulSoup

CSS = "body{font-family:serif;line-height:1.5;margin:0 4%}h1{text-align:center}p{text-indent:1.4em;margin:0 0 .5em}" \
      "p.double,blockquote p{text-indent:0}footer{border-top:1px dashed #999;margin-top:2em;font-size:.9em}"


def _xhtml(title: str, body: str) -> str:
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops"><head><meta charset="utf-8"/><title>%s</title>'
            '<link rel="stylesheet" type="text/css" href="style.css"/></head><body>%s</body></html>' % (_h.escape(title), body))


def _clean(tag) -> str:
    for t in tag.find_all(True):
        if t.name in ("script", "iframe", "object", "embed", "form"):
            t.decompose()
            continue
        for a in list(t.attrs):
            if a.startswith("on") or a in ("style",) and "expression" in str(t.get(a)):
                del t[a]
        if t.name == "img":                  # remote images are not embedded; keep alt text
            t.replace_with(t.get("alt") or "")
    return tag.decode_contents(formatter="minimal")


def build_epub(story: Dict[str, Any], html_path: str, cover_path: str, out_path: str) -> str:
    with open(html_path, "rb") as f:
        soup = BeautifulSoup(f.read().decode("utf-8", "replace"), "html.parser")
    arts = soup.select("article.chapter") or soup.select("article") or [soup.body or soup]
    chapters = []
    for i, art in enumerate(arts, 1):
        h = art.find(["h1", "h2", "h3"])
        title = re.sub(r"^\d+\.\s+", "", h.get_text(" ", strip=True)) if h else "Chapter %d" % i
        chapters.append((title, _clean(art)))
    uid = "urn:fimfiction:story:%s" % story.get("id") if story.get("id") else "urn:uuid:" + str(uuid.uuid4())
    title = story.get("title") or "Untitled"
    author = story.get("author") or "Unknown"
    tmp = out_path + ".part"
    with zipfile.ZipFile(tmp, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zd = zipfile.ZIP_DEFLATED
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:'
                   'tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type='
                   '"application/oebps-package+xml"/></rootfiles></container>', zd)
        z.writestr("OEBPS/style.css", CSS, zd)
        manifest, spine, nav, ncx = [], [], [], []
        cover_item = ""
        if cover_path and os.path.isfile(cover_path):
            ext = os.path.splitext(cover_path)[1].lower().lstrip(".") or "jpg"
            mt = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}.get(ext, "image/jpeg")
            z.write(cover_path, "OEBPS/cover.%s" % ext, zd)
            manifest.append('<item id="cover-img" href="cover.%s" media-type="%s" properties="cover-image"/>' % (ext, mt))
            z.writestr("OEBPS/cover.xhtml", _xhtml(title, '<div style="text-align:center"><img src="cover.%s" alt="cover" '
                                                          'style="max-width:100%%"/></div>' % ext), zd)
            manifest.append('<item id="cover" href="cover.xhtml" media-type="application/xhtml+xml"/>')
            spine.append('<itemref idref="cover"/>')
            cover_item = '<meta name="cover" content="cover-img"/>'
        info = "<h1>%s</h1><p style=\"text-align:center\">by %s</p><p>%s</p><p>%s</p>" % (
            _h.escape(title), _h.escape(author), _h.escape(story.get("description") or ""),
            _h.escape(story.get("url") or ""))
        z.writestr("OEBPS/title.xhtml", _xhtml(title, info), zd)
        manifest.append('<item id="title" href="title.xhtml" media-type="application/xhtml+xml"/>')
        spine.append('<itemref idref="title"/>')
        for i, (ct, body) in enumerate(chapters, 1):
            z.writestr("OEBPS/ch%04d.xhtml" % i, _xhtml(ct, body), zd)
            manifest.append('<item id="ch%d" href="ch%04d.xhtml" media-type="application/xhtml+xml"/>' % (i, i))
            spine.append('<itemref idref="ch%d"/>' % i)
            nav.append('<li><a href="ch%04d.xhtml">%s</a></li>' % (i, _h.escape(ct)))
            ncx.append('<navPoint id="n%d" playOrder="%d"><navLabel><text>%s</text></navLabel><content src="ch%04d.xhtml"/></navPoint>'
                       % (i, i, _h.escape(ct), i))
        z.writestr("OEBPS/nav.xhtml", _xhtml("Contents", '<nav epub:type="toc"><h1>Contents</h1><ol>%s</ol></nav>' % "".join(nav)), zd)
        z.writestr("OEBPS/toc.ncx", '<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" '
                   'version="2005-1"><head><meta name="dtb:uid" content="%s"/></head><docTitle><text>%s</text></docTitle>'
                   '<navMap>%s</navMap></ncx>' % (_h.escape(uid), _h.escape(title), "".join(ncx)), zd)
        subjects = "".join("<dc:subject>%s</dc:subject>" % _h.escape(t) for t in story.get("tags") or [])
        opf = ('<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
               'unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">%s'
               '</dc:identifier><dc:title>%s</dc:title><dc:creator>%s</dc:creator><dc:language>en</dc:language>'
               '<dc:description>%s</dc:description><dc:source>%s</dc:source>%s%s'
               '<meta property="dcterms:modified">2000-01-01T00:00:00Z</meta></metadata><manifest>'
               '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
               '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
               '<item id="css" href="style.css" media-type="text/css"/>%s</manifest><spine toc="ncx">%s</spine></package>'
               % (_h.escape(uid), _h.escape(title), _h.escape(author), _h.escape(story.get("description") or ""),
                  _h.escape(story.get("url") or ""), subjects, cover_item, "".join(manifest), "".join(spine)))
        z.writestr("OEBPS/content.opf", opf, zd)
    os.replace(tmp, out_path)
    return out_path
