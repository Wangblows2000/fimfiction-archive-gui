"""A small local site in Fimfiction's markup with ORIGINAL demonstration content (titles, prose, artwork drawn
here).  FAG archives it through its normal downloader to build the demo library used for screenshots and
sample exports, so no real author's work or private data appears in them.

  python tools/demo_site.py [port]          serve it
  python tools/demo_library.py OUTDIR       archive it into a fresh FAG data folder (see that script)
"""
from __future__ import annotations

import math
import os
import random
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tests import mock_server as M  # noqa: E402  (shared markup builders)

AUTHORS = {501: "Quill Ink", 502: "Brass Lantern", 503: "Marigold Meadow", 504: "Copper Kettle", 505: "Silver Index"}
G = ("tag-genre", )
STORIES = [
    # id, title, author id, rating, status, tags(genre/character), chapters, words, description
    (201, "The Lantern in the Library", 501, "everyone", "complete", ["Slice of Life", "Mystery", "Twilight Sparkle", "Spike"], ["Closing Time", "The Index Card", "A Page Turns", "Morning"], 28400, "Someone has been reading in the castle library after hours, and they keep putting the books back in the wrong order."),
    (202, "Seven Letters to Ponyville", 502, "everyone", "complete", ["Slice of Life", "Romance", "Fluttershy"], ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], 41200, "A week of letters between a lighthouse keeper and the pony who delivers her mail."),
    (203, "A Recipe for Thunderstorms", 503, "everyone", "complete", ["Comedy", "Rainbow Dash", "Pinkie Pie"], ["Ingredients", "Method", "Serves Twelve"], 15800, "Pinkie Pie has a cloud, a cookbook and absolutely no permission from the weather team."),
    (204, "The Cartographer's Apprentice", 501, "teen", "incomplete", ["Adventure", "Twilight Sparkle", "Starlight Glimmer"], ["North", "The Blank Margin", "Here Be Dragons", "Contour Lines", "The Last Survey"], 96300, "Every map of the Everfree ends at the same river. Starlight wants to know why."),
    (205, "Tea With the Night Princess", 504, "everyone", "complete", ["Slice of Life", "Princess Luna"], ["Milk, No Sugar", "Second Cup"], 9200, "Princess Luna keeps a standing reservation at a café that closes at sunset."),
    (206, "Starlight Over the Orchard", 503, "everyone", "complete", ["Drama", "Applejack", "Big Macintosh"], ["Harvest Moon", "Frost", "Spring Again"], 33700, "The year the trees on the north slope stopped flowering, the Apple family learned to count stars."),
    (207, "The Clockwork Gala", 505, "teen", "complete", ["Adventure", "Mystery", "Rarity"], ["Invitations", "The Ballroom", "Gears", "Midnight", "Unmasking", "The Last Waltz"], 72100, "A masquerade where every guest is a machine, and only Rarity seems to notice."),
    (208, "Small Hours", 502, "everyone", "complete", ["Sad", "Slice of Life", "Spike"], ["2 a.m.", "3 a.m.", "Dawn"], 6400, "Spike can't sleep. Neither can the castle."),
    (209, "Notes From a Traveling Bookseller", 504, "everyone", "incomplete", ["Adventure", "Slice of Life", "OC"], ["Manehattan", "Appleloosa", "The Crystal Empire", "Saddle Arabia"], 58800, "A wagon, four thousand books, and a pony who can always tell what you need to read next."),
    (210, "The Weather Factory Strike", 503, "everyone", "complete", ["Comedy", "Rainbow Dash", "Derpy"], ["Picket Lines", "Negotiations", "Sunshine Clause"], 19900, "Cloudsdale's snowflake artisans have demands, and the first snow of winter is three days away."),
    (211, "A Map of Quiet Places", 501, "everyone", "complete", ["Slice of Life", "Fluttershy", "Discord"], ["The Meadow", "The Attic", "The Pond", "Home"], 24600, "Discord asks Fluttershy for directions to somewhere peaceful. She draws him a map."),
    (212, "Lighthouse at the End of Equestria", 502, "teen", "complete", ["Drama", "Mystery", "Trixie"], ["Fog", "The Keeper", "Signal Fire", "Clear Skies"], 47700, "Trixie takes a performing job at the edge of the map. The audience is not what she expected."),
    (213, "Canterlot Underground", 505, "teen", "incomplete", ["Thriller", "Mystery", "Princess Celestia"], ["Tunnels", "The Old Palace", "Lanterns Out", "What the Walls Remember", "Descent"], 104500, "Beneath the city there is a second Canterlot, and someone has been keeping its lights on."),
    (214, "The Pie Theorem", 504, "everyone", "complete", ["Comedy", "Pinkie Pie", "Maud Pie"], ["Hypothesis", "Proof"], 7800, "Maud attempts to prove, mathematically, that her sister is happy."),
    (215, "Winter Wrap Up, Wrapped Up", 503, "everyone", "complete", ["Slice of Life", "Comedy", "Applejack", "Rainbow Dash"], ["Planning", "Chaos", "Spring"], 16100, "Everything that could go wrong with Winter Wrap Up, in order of appearance."),
    (216, "Embers in the Snow", 501, "teen", "complete", ["Romance", "Drama", "Princess Ember"], ["Cold Front", "Hearth", "Thaw"], 31200, "A dragon princess, a snowed-in village, and one very small fireplace."),
    (217, "The Archivist", 505, "teen", "complete", ["Mystery", "Dark", "OC"], ["Accession", "Provenance", "Deaccession"], 26400, "A museum archivist finds a catalogue entry for an object that does not exist yet."),
    (219, "The Bell Tower Society", 504, "everyone", "complete", ["Mystery", "Comedy", "Applejack"], ["The Bell", "The Tower", "The Society"], 18300, "Somebody rings the town hall bell at noon every day. Nobody has been up there in years."),
    (220, "Paper Lanterns", 503, "everyone", "complete", ["Slice of Life", "Fluttershy", "Rarity"], ["Folding", "Lighting", "Letting Go"], 8700, "A festival, a river, and a thousand small wishes."),
    (221, "The Long Way to Manehattan", 505, "teen", "incomplete", ["Adventure", "Rainbow Dash", "Applejack"], ["Departure", "Detour", "Another Detour", "Arrival?"], 52400, "Two friends, one train ticket, and no sense of direction between them."),
    (222, "Index of Lost Things", 502, "everyone", "complete", ["Mystery", "Sad", "Twilight Sparkle"], ["A", "B", "C"], 14100, "The library keeps a card for everything anyone has ever lost. Twilight finds one with her name on it."),
    (218, "Under the Same Moon", 502, "everyone", "complete", ["Romance", "Slice of Life", "Princess Luna", "Princess Celestia"], ["Dusk", "Night", "Dawn"], 12900, "Two sisters, one balcony, a thousand years of things left unsaid."),
]
GROUPS = {
    9001: {"name": "The Reading Lantern Society", "slug": "the-reading-lantern-society", "founder": (502, "Brass Lantern"),
           "desc": "<p>A quiet corner for long reads, cosy mysteries and stories worth staying up for.</p>"
                   "<p>Every month we light a lantern for a new favourite.</p>",
           "folders": [(301, "Lantern Picks", [201, 202, 205, 211, 218], "<p>The stories our members recommend first.</p>"),
                       (302, "Mysteries", [201, 207, 212, 213, 217], "<p>Locked doors, missing pages, lights left on.</p>"),
                       (303, "Comedy Corner", [203, 210, 214, 215], "<p>For when you need to laugh.</p>")],
           "sub": {302: [(304, "Locked-Room Mysteries", [207, 217], "<p>Nobody came in. Nobody left.</p>")]}},
    9002: {"name": "Harmony Archive", "slug": "harmony-archive", "founder": (504, "Copper Kettle"),
           "desc": "<p>Collecting warm, character-driven stories since the first season.</p>",
           "folders": [(311, "Friendship", [202, 206, 208, 211, 215], "<p>Stories about the ponies we love.</p>"),
                       (312, "Adventure", [204, 207, 209, 213], "<p>Pack a map.</p>")],
           "sub": {}},
}
SENTENCES = [
    "The lamps along the corridor flickered once, as if they were listening.",
    "She had read the same line three times before she admitted she wasn't reading it at all.",
    "Outside, the snow kept falling, soft and patient, as if it had all night.",
    "“You could have asked,” he said, and set the kettle back on the stove.",
    "Somewhere above them a page turned by itself, and everyone pretended not to notice.",
    "The map was wrong in exactly one place, which was the most interesting place on it.",
    "By morning the orchard smelled of frost and cinnamon and something that might have been hope.",
    "She folded the letter twice, then unfolded it again to read the last line once more.",
    "There is a particular quiet that only libraries have, and it was broken by a sneeze.",
    "The clock in the hall struck eleven, then, after some consideration, twelve.",
    "“It’s not a mystery,” said Twilight. “It’s just a question nobody has asked properly yet.”",
    "Rain drummed on the roof of the wagon like a reader drumming her fingers on a cover.",
    "They walked in silence for a while, which was its own kind of conversation.",
    "The ledger listed every book that had ever left the shelves, and one that had come back on its own.",
    "Even the wind seemed to slow down to see what would happen next.",
    "“We’ll need more tea,” Luna decided, “and possibly a larger table.”",
    "The lighthouse beam swept across the water, counting the waves one by one.",
    "He kept a list of quiet places in the back of his notebook; it was getting longer every year.",
    "Some stories end. The good ones just stop for a while.",
    "The first snowflake landed on the windowsill and stayed there, perfect and unhurried.",
]


def story(i: int) -> dict:
    for sid, title, aid, rating, status, tags, chs, words, desc in STORIES:
        if sid == i:
            tagl = [("tag-genre" if t in ("Slice of Life", "Mystery", "Romance", "Comedy", "Adventure", "Drama", "Sad",
                                          "Thriller", "Dark") else "tag-character", t) for t in tags]
            return {"id": sid, "title": title, "author": AUTHORS[aid], "author_id": aid, "rating": rating,
                    "status": status, "words": words, "tags": tagl,
                    "chapters": ["Chapter %d: %s" % (k + 1, c) for k, c in enumerate(chs)], "desc": desc,
                    "published": 1420070400 + sid * 86400 * 23, "updated": 1700000000 + sid * 86400 * 5}
    raise KeyError(i)


def prose(seed: int, n: int = 14) -> str:
    r = random.Random(seed)
    out = []
    for _ in range(n):
        out.append("<p>%s</p>" % " ".join(r.sample(SENTENCES, r.randint(3, 5))))
    return "".join(out)


def export(s: dict) -> str:
    body = "".join("""<article class="chapter"><header><h1>{c}</h1></header>{p}
<footer><p>Thank you for reading!</p></footer></article>""".format(c=c, p=prose(s["id"] * 100 + k)) for k, c in enumerate(s["chapters"]))
    return """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{title}</title></head>
<body><header><h1><a href="https://www.fimfiction.net/story/{id}">{title}</a></h1>
<h2>by <a href="https://www.fimfiction.net/user/{author_id}/{author}">{author}</a></h2>
<img class="cover" src="__BASE__/images/story_{id}.png" /></header>
<hr>{body}</body></html>
""".format(body=body, **s)


# ------------------------------------------------------------------ artwork
PALETTES = [("#2b3a67", "#e2b357"), ("#6b2f45", "#f3c6a5"), ("#2d5a46", "#f1e6c0"), ("#4b2f5f", "#f0c4e0"),
            ("#7a4a1f", "#ffe3a3"), ("#1f4e6b", "#bfe6ff"), ("#5b2a2a", "#ffd0a0"), ("#384a2a", "#e6f0b0")]


def cover_png(sid: int, w: int = 400, h: int = 568) -> bytes:
    from PySide6 import QtCore, QtGui
    from PySide6.QtCore import Qt
    s = story(sid)
    r = random.Random(sid)
    bg, fg = PALETTES[sid % len(PALETTES)]
    img = QtGui.QImage(w, h, QtGui.QImage.Format_RGB32)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    g = QtGui.QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QtGui.QColor(bg).lighter(130))
    g.setColorAt(1, QtGui.QColor(bg).darker(160))
    p.fillRect(0, 0, w, h, g)
    p.setPen(Qt.NoPen)
    for _ in range(18):                                   # soft circles
        c = QtGui.QColor(fg)
        c.setAlpha(r.randint(18, 60))
        p.setBrush(c)
        rad = r.randint(20, 140)
        p.drawEllipse(QtCore.QPointF(r.random() * w, r.random() * h * 0.7), rad, rad)
    # motif: crescent / star / hills
    p.setBrush(QtGui.QColor(fg))
    if sid % 3 == 0:
        p.drawEllipse(QtCore.QPointF(w * 0.68, h * 0.25), 54, 54)
        p.setBrush(QtGui.QColor(bg).lighter(115))
        p.drawEllipse(QtCore.QPointF(w * 0.68 + 22, h * 0.25 - 12), 50, 50)
    elif sid % 3 == 1:
        star = QtGui.QPolygonF()
        for i in range(10):
            a = math.pi / 2 + i * math.pi / 5
            rad = 58 if i % 2 == 0 else 24
            star.append(QtCore.QPointF(w / 2 + rad * math.cos(a), h * 0.28 - rad * math.sin(a)))
        p.drawPolygon(star)
    else:
        path = QtGui.QPainterPath()
        path.moveTo(0, h * 0.62)
        path.cubicTo(w * 0.3, h * 0.48, w * 0.6, h * 0.7, w, h * 0.55)
        path.lineTo(w, h)
        path.lineTo(0, h)
        c = QtGui.QColor(fg)
        c.setAlpha(140)
        p.setBrush(c)
        p.drawPath(path)
    p.fillRect(QtCore.QRectF(0, h * 0.64, w, h * 0.36), QtGui.QColor(0, 0, 0, 110))
    p.setPen(QtGui.QColor("#fffaf0"))
    f = QtGui.QFont("DejaVu Serif")
    f.setPixelSize(40)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QtCore.QRectF(24, h * 0.66, w - 48, h * 0.24), Qt.AlignCenter | Qt.TextWordWrap, s["title"])
    f.setPixelSize(22)
    f.setBold(False)
    p.setFont(f)
    p.setPen(QtGui.QColor(fg))
    p.drawText(QtCore.QRectF(24, h * 0.9, w - 48, 40), Qt.AlignCenter, s["author"])
    p.end()
    return _encode(img)


def art_png(seed: int, w: int, h: int, label: str = "") -> bytes:
    from PySide6 import QtCore, QtGui
    from PySide6.QtCore import Qt
    bg, fg = PALETTES[seed % len(PALETTES)]
    img = QtGui.QImage(w, h, QtGui.QImage.Format_RGB32)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    g = QtGui.QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QtGui.QColor(bg).lighter(140))
    g.setColorAt(1, QtGui.QColor(bg).darker(140))
    p.fillRect(0, 0, w, h, g)
    r = random.Random(seed)
    p.setPen(Qt.NoPen)
    for _ in range(int(w * h / 4000) + 6):
        c = QtGui.QColor(fg)
        c.setAlpha(r.randint(20, 80))
        p.setBrush(c)
        rad = r.randint(4, max(6, min(w, h) // 5))
        p.drawEllipse(QtCore.QPointF(r.random() * w, r.random() * h), rad, rad)
    if label:
        p.setPen(QtGui.QColor("#fffaf0"))
        f = QtGui.QFont("DejaVu Serif")
        f.setPixelSize(max(14, min(h // 3, w // max(4, len(label) // 2 + 2))))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QtCore.QRectF(0, 0, w, h), Qt.AlignCenter | Qt.TextWordWrap, label)
    p.end()
    return _encode(img)


def _encode(img) -> bytes:
    from PySide6 import QtCore
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


_img_cache = {}
_img_lock = threading.Lock()


def image(path: str) -> bytes:
    with _img_lock:
        if path not in _img_cache:
            m = re.match(r"^/images/story_(\d+)\.png$", path)
            if m:
                _img_cache[path] = cover_png(int(m.group(1)))
            elif path.startswith("/images/group-bg/"):
                gid = int(re.search(r"-(\d+)-full", path).group(1))
                _img_cache[path] = art_png(gid, 1200, 300, GROUPS[gid]["name"])
            elif path.startswith("/images/group/"):
                gid = int(re.search(r"-(\d+)-\d+$", path).group(1))
                _img_cache[path] = art_png(gid + 3, 128, 128, "".join(w[0] for w in GROUPS[gid]["name"].split()[:3]))
            elif path.startswith("/camo/"):
                fid = int(re.search(r"f(\d+)", path).group(1))
                _img_cache[path] = art_png(fid, 640, 260, _folder(fid)[1])
            elif path.startswith("/images/user/"):
                uid = int(re.search(r"av-(\d+)", path).group(1))
                _img_cache[path] = art_png(uid, 256, 256, "".join(w[0] for w in AUTHORS[uid].split()))
            else:
                raise KeyError(path)
        return _img_cache[path]


def _folder(fid):
    for gid, g in GROUPS.items():
        for f in g["folders"]:
            if f[0] == fid:
                return gid, f[1], f[2], f[3], None
        for parent, subs in g["sub"].items():
            for f in subs:
                if f[0] == fid:
                    return gid, f[1], f[2], f[3], parent
    raise KeyError(fid)


def _slug(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")


class Handler(M.Handler):
    def do_GET(self):
        u = urlsplit(self.path)
        q = parse_qs(u.query)
        try:
            return self._route(u, q)
        except KeyError:
            return self._send(404, b"not found")

    def _route(self, u, q):
        m = re.match(r"^/group/(\d+)(?:/[^/]+)?(?:/folders)?/?$", u.path)
        if m and int(m.group(1)) in GROUPS:
            gid = int(m.group(1))
            g = GROUPS[gid]
            links = "".join('<a href="/group/%d/folder/%d/%s">%s</a>' % (gid, f[0], _slug(f[1]), f[1]) for f in g["folders"])
            html = """<!DOCTYPE html><html><head><title>{name} - FiMFiction.net</title></head><body>
<div class="group-banner" style="background-image:url('/images/group-bg/lant-{gid}-full')"></div>
<img class="group-avatar" src="/images/group/icon-{gid}-128"><h1>{name}</h1>
<div>Founder: <a href="/user/{fid}/{fname}">{fname}</a></div><span>{members:,} members</span>
<div class="group-description bbcode">{desc}</div>
<div class="group-folders">{links}</div>
<link rel="canonical" href="/group/{gid}/{slug}"></body></html>""".format(
                name=g["name"], gid=gid, fid=g["founder"][0], fname=g["founder"][1], members=1200 + gid % 997,
                desc=g["desc"], links=links, slug=g["slug"])
            return self._send(200, html.encode())
        m = re.match(r"^/group/(\d+)/folder/(\d+)/[^/]+/?$", u.path)
        if m:
            gid, name, ids, desc, parent = _folder(int(m.group(2)))
            subs = GROUPS[gid]["sub"].get(int(m.group(2)), [])
            sub_html = ('<div class="subfolders">%s</div>' % "".join(
                '<a href="/group/%d/folder/%d/%s">%s</a>' % (gid, f[0], _slug(f[1]), f[1]) for f in subs)) if subs else ""
            crumbs = ""
            if parent:
                pn = _folder(parent)[1]
                crumbs = ('<div class="breadcrumbs"><a href="/group/%d/%s">%s</a> <a href="/group/%d/folder/%d/%s">%s</a></div>'
                          % (gid, GROUPS[gid]["slug"], GROUPS[gid]["name"], gid, parent, _slug(pn), pn))
            html = """<!DOCTYPE html><html><head><title>{name} - FiMFiction.net</title></head><body>{crumbs}
<main><h1 class="folder-title">{name}</h1><div class="folder-description bbcode">{desc}
<p><img src="/camo/f{fid}?url=x"></p></div>{subs}
<ul class="story-card-list">{cards}</ul></main></body></html>""".format(
                name=name, crumbs=crumbs, desc=desc, fid=int(m.group(2)), subs=sub_html,
                cards="".join(M.card(story(i)) for i in ids))
            return self._send(200, html.encode())
        m = re.match(r"^/user/(\d+)(?:/[^/]+)?/?$", u.path)
        if m and int(m.group(1)) in AUTHORS:
            uid = int(m.group(1))
            return self._send(200, ("""<!DOCTYPE html><html><head><title>{n} - FiMFiction.net</title></head><body>
<a href="/user/{u}/{n}">{n}</a><img src="/images/user/av-{u}-256"><div class="bio"><p>Writes by lamplight.</p></div>
</body></html>""".format(u=uid, n=AUTHORS[uid])).encode())
        m = re.match(r"^/user/(\d+)/[^/]+/stories/?$", u.path)
        if m and int(m.group(1)) in AUTHORS:
            uid = int(m.group(1))
            mine = [s[0] for s in STORIES if s[2] == uid]
            page = int(q.get("page", ["1"])[0])
            half = (len(mine) + 1) // 2
            ids = mine[:half] if page == 1 else mine[half:]
            pag = ('<div class="page_list"><a href="?page=2">2</a></div>' if page == 1 else
                   '<div class="page_list"><a href="?page=1">1</a></div>')
            return self._send(200, ("<!DOCTYPE html><html><head><title>Stories</title></head><body><main>"
                                    "<ul class='story-card-list'>%s</ul>%s</main></body></html>"
                                    % ("".join(M.card(story(i)) for i in ids), pag)).encode())
        if u.path.startswith(("/images/", "/camo/")):
            return self._send(200, image(u.path), "image/png")
        m = re.match(r"^/story/download/(\d+)/html$", u.path)
        if m:
            s = story(int(m.group(1)))
            if State.delay:
                time.sleep(State.delay)
            return self._send(200, export(s).encode("utf-8"))
        m = re.match(r"^/story/(\d+)(?:/.*)?$", u.path)
        if m:
            return self._send(200, M.story_page(story(int(m.group(1)))).encode("utf-8"))
        return self._send(404, b"not found")


class State:
    delay = 0.0


def serve(port: int = 0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


if __name__ == "__main__":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtGui
    _app = QtGui.QGuiApplication(sys.argv[:1])
    srv, url = serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8766)
    print("Demo site at", url + "/group/9001/the-reading-lantern-society")
    while True:
        time.sleep(3600)
