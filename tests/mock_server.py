"""Local mock of the parts of Fimfiction the app uses.

Reproduces the real markup patterns (story cards, content-rating classes,
tag classes, word counts, HTML export structure) and adversarial cases:
irregular pagination (?page=, /page/N, rel=next with an opaque cursor, cycles,
sort links that must be ignored), truncated transfers, login pages served with
HTTP 200, flaky 500s, a missing </html>, and 404s.

Run standalone:  python tests/mock_server.py 8765
"""
from __future__ import annotations

import base64
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

def _png(w: int, h: int, seed: int) -> bytes:
    """Small valid gradient PNG used as cover art."""
    import struct
    import zlib
    rows = []
    for y in range(h):
        r = (seed * 53 + y) % 256
        rows.append(b"\x00" + bytes(v for x in range(w) for v in (r, (seed * 97 + x * 2) % 256, (150 + y) % 256)))
    raw = zlib.compress(b"".join(rows))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


PNG = _png(4, 4, 1)

TAGS = [
    ('tag-genre', 'Adventure'), ('tag-genre', 'Comedy'), ('tag-genre', 'Romance'), ('tag-genre', 'Human'),
    ('tag-character', 'Twilight Sparkle'), ('tag-character', 'Rainbow Dash'), ('tag-character', 'Fluttershy'),
    ('tag-character', 'Human'), ('tag-genre', 'Slice of Life'), ('tag-genre', 'Drama'),
]
RATINGS = ["everyone", "teen", "mature"]
STATUSES = ["complete", "incomplete", "hiatus"]


def story(i: int) -> dict:
    n_ch = 1 + i % 4
    return {
        "id": i, "title": "Test Story %d%s" % (i, " — Ünïcode" if i % 5 == 0 else ""),
        "author": "Author%d" % (i % 3), "author_id": 900 + i % 3,
        "rating": RATINGS[i % 3], "status": STATUSES[i % 3], "words": 1000 * i + 234,
        "tags": [TAGS[i % len(TAGS)], TAGS[(i + 4) % len(TAGS)], TAGS[(i + 2) % len(TAGS)]],
        "chapters": ["Chapter %d: Part %d" % (c + 1, c + 1) for c in range(n_ch)],
        "desc": "Description of story %d. A human arrives in Equestria." % i,
        "published": 1500000000 + i * 86400, "updated": 1600000000 + i * 86400,
    }


# folder 2 pages: story ids per page
FOLDER_PAGES = {1: [101, 102, 103, 104], 2: [105, 106, 107, 108], 3: [109, 110, 111]}
OTHER_STORY = 999  # appears only in a sidebar - must not be indexed


def card(s: dict) -> str:
    tags = "".join('<a href="/tag/%s" class="story-tag %s" title="%s">%s</a>' % (t[1].lower().replace(" ", "-"), t[0], t[1], t[1])
                   for t in s["tags"])
    return """
<li><div class="story-card-container"><div class="story-card">
  <a href="/story/{id}/slug" class="story-card__image"><img class="story-card__image" data-src="/images/story_{id}.png" src="data:image/gif;base64,R0lGOD"></a>
  <span class="story-card__title"><span class="content-rating-{rating}" title="{rt}">{r1}</span>
   <a class="story_link" href="/story/{id}/test-story-{id}" title="{title}">{title}</a></span>
  <a class="story-card__author" href="/user/{author_id}/{author}">{author}</a>
  <span class="story-card__tags">{tagshtml}</span>
  <span class="short_description">{desc}</span>
  <span class="story-card__info"><b>{words:,}</b> words &middot; <span class="completed-status-{status}">{status}</span>
    &middot; {nch} chapters</span>
</div></div></li>""".format(tagshtml=tags, rt=s["rating"].title(), r1=s["rating"][0].upper(), nch=len(s["chapters"]), **s)


def folder_page(n: int) -> str:
    stories = "".join(card(story(i)) for i in FOLDER_PAGES[n])
    # irregular pagination
    if n == 1:
        pag = ('<div class="page_list"><ul><li class="selected"><a href="?page=1">1</a></li>'
               '<li><a href="?page=2">2</a></li><li><a href="?page=2"><i class="fa fa-chevron-right"></i></a></li></ul></div>'
               '<a href="?order=views">Sort by views</a>')
    elif n == 2:
        pag = '<link rel="next" href="/group/1/folder/2/test-folder?cursor=zz9"><div class="page_list"><a href="?page=1">1</a></div>'
    else:
        pag = '<nav class="pagination"><a href="/group/1/folder/2/test-folder">first</a></nav>'
    return """<!DOCTYPE html><html><head><title>One Human Folder - FiMFiction.net</title></head><body>
<div class="sidebar"><a href="/story/{other}/popular">Popular elsewhere</a></div>
<main><h1 class="folder-title">One Human Folder</h1>
<div class="folder-description bbcode"><p>Stories where <b>one human</b> arrives.</p></div>
<ul class="story-card-list">{stories}</ul>{pag}</main></body></html>""".format(stories=stories, pag=pag, other=OTHER_STORY)


def story_page(s: dict) -> str:
    tags = "".join('<li><a class="%s" title="%s" href="/tag/x">%s</a></li>' % (t[0], t[1], t[1]) for t in s["tags"])
    chs = "".join('<li><a class="chapter-title" href="/story/%d/%d/x">%s</a></li>' % (s["id"], k + 1, c) for k, c in enumerate(s["chapters"]))
    return """<!DOCTYPE html><html><head><title>{title} - FiMFiction.net</title>
<meta property="og:image" content="/images/story_{id}.png"></head><body>
<article class="story_container"><div class="story_content_box">
<span class="content-rating-{rating}">{r}</span><a class="story_name" href="/story/{id}/slug">{title}</a>
<span class="author">by <a href="/user/{author_id}/{author}">{author}</a></span>
<img class="story_image" data-fullsize="/images/story_{id}.png">
<ul class="story-tags">{tagshtml}</ul>
<div class="description-text bbcode">{desc}</div>
<ul class="chapters">{chs}</ul>
<span class="completed-status-{status}">{status}</span>
<div class="word_count"><b>{words:,}</b> words</div>
<span class="likes">{likes}</span><span class="dislikes">3</span>
<span data-time="{published}">p</span><span data-time="{updated}">u</span>
</div></article></body></html>""".format(tagshtml=tags, chs=chs, r=s["rating"][0].upper(), likes=s["id"] * 2, **s)


def export(s: dict) -> str:
    body = "".join("""<article class="chapter"><header><h1>{c}</h1></header>
<p>{text}</p><p><i>Italic</i> and <b>bold</b>. <a href="https://example.com">link</a></p>
<p class="double">Second paragraph of chapter {k}.</p>
<footer><p>Author's note {k}</p></footer></article>
""".format(c=c, k=k + 1, text=("Words of chapter %d. " % (k + 1)) * 400) for k, c in enumerate(s["chapters"]))
    return """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{title}</title><style>body{{margin:0}}</style></head>
<body><header><h1><a href="https://www.fimfiction.net/story/{id}">{title}</a></h1>
<h2>by <a href="https://www.fimfiction.net/user/{author_id}/{author}">{author}</a></h2>
<img class="cover" src="__BASE__/images/story_{id}.png" /></header>
<hr>{body}</body></html>
""".format(body=body, **s)


def fimfetch_page(s: dict) -> str:
    """Imitates fimfetch.net's /story/<id> markup."""
    import time as _t
    def day(ts):
        t = _t.gmtime(ts)
        return "%s %dth, %d" % (_t.strftime("%b", t), t.tm_mday, t.tm_year)
    genres = "".join('<div class="ftag x">%s</div>' % t[1] for t in s["tags"] if t[0] == "tag-genre")
    chars = "".join('<img class="character" src="/img/c.png" title="%s">' % t[1] for t in s["tags"] if t[0] == "tag-character")
    chs = "".join('<li><span class="chapter_title">%s</span></li>' % c for c in s["chapters"])
    return """<!DOCTYPE html><html><head><title>{title} - FiMFetch</title></head><body class="story">
<section class="fic-cell large"><header>
<a href="https://cdn-img.fimfiction.net/story/ab12-1500000000-{id}-medium"><img src="/cache/{id}.jpg"></a>
<div class="details"><h2><a href="https://www.fimfiction.net/story/{id}/x">{title}</a></h2>
<span class="author"> by <a href="/?q=&amp;a={author}">{author}</a></span></div>
<div class="desc_short">Short {id}</div><span class="popular"><span class="likes">1,{id} Likes,</span>
<span class="dislikes">{id} Dislikes,</span><span class="views"> 9,{id} Views</span></span></header>
<section class="description" id="desc"><p>{desc}</p></section>
<section><div class="rating"><img class="ficsrc" src="/img/fim.png"><div class="frating">{rt}</div>
<div class="fstatus">{st}</div>{genres}</div><div class="characters">{chars}</div>
<div class="ficstats"><span class="words">{words:,} words:</span></div></section>
<div class="chapterlist"><ol>{chs}</ol></div>
<footer><div class="published">Published <span>{pub}</span></div><div class="updated">Last Update <span>{upd}</span></div></footer>
</section></body></html>""".format(rt=s["rating"].title(), st={"hiatus": "On Hiatus"}.get(s["status"], s["status"].title()),
                                   genres=genres, chars=chars, chs=chs, pub=day(s["published"]), upd=day(s["updated"]), **s)


LOGIN_PAGE = """<!DOCTYPE html><html><head><title>Log In - FiMFiction.net</title></head><body>
<form action="/ajax/login"><input name="username"><input type="password" name="password"></form></body></html>"""


class State:
    flaky_hits: dict = {}
    fimfetch_hits: list = []
    requests: list = []
    lock = threading.Lock()
    delay = 0.0


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body: bytes, ctype="text/html; charset=utf-8", length=None, close=False):
        body = body.replace(b"__BASE__", ("http://" + self.headers.get("Host", "127.0.0.1")).encode())
        if length is not None and close:
            pass
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body) if length is None else length))
        if close:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        if close:
            self.wfile.flush()
            self.close_connection = True

    def do_GET(self):
        u = urlsplit(self.path)
        q = parse_qs(u.query)
        with State.lock:
            State.requests.append(self.path)
        if State.delay:
            time.sleep(State.delay)
        if re.match(r"^/group/1(?:/test-group)?/?$", u.path) or re.match(r"^/group/1/test-group/folders/?$", u.path):
            page2 = "page" in q
            folders = ('<a href="/group/1/folder/4/empty-folder">Empty Folder</a>' if page2 else
                       '<a href="/group/1/folder/2/test-folder">One Human Folder</a>'
                       '<a href="/group/1/folder/3/second-folder">Second Folder</a>'
                       '<div class="page_list"><a href="/group/1/test-group/folders?page=2">2</a></div>')
            html = """<!DOCTYPE html><html><head><title>Test Group - FiMFiction.net</title></head><body>
<div class="group-banner" style="background-image:url('/images/group-bg/abcd-1-full')"></div>
<img class="group-avatar" src="/images/group/cfyb-1-128"><h1>Test Group</h1>
<div>Founder: <a href="/user/5/Boss">Boss</a></div><span>1,234 members</span>
<div class="group-description bbcode"><p>A <a href="https://example.com">group</a> about humans.</p>
<p><img src="/camo/xyz?url=https%3A%2F%2Fderpicdn.net%2Fa.png"></p></div>
<div class="group-folders">FOLDERS</div>
<div class="similar-groups"><h2>Similar Groups</h2><img src="/images/group/zzzz-2-128">
<a href="/group/2/other-group">Other Group</a><a href="/group/2/folder/9/foreign">Foreign folder</a></div>
<link rel="canonical" href="/group/1/test-group"></body></html>""".replace("FOLDERS", folders)
            return self._send(200, html.encode())
        m = re.match(r"^/group/1/folder/3/[^/]+/?$", u.path)
        if m:
            cards = "".join(card(story(i)) for i in (101, 102, 111))
            return self._send(200, ("""<!DOCTYPE html><html><head><title>Second Folder - FiMFiction.net</title></head><body>
<main><h1 class="folder-title">Second Folder</h1><div class="folder-description bbcode"><p>Shared picks.</p>
<img src="/camo/EDe7?url=https%%3A%%2F%%2Fderpicdn.net%%2Fimg%%2Flarge.png"></div>
<div class="subfolders"><a href="/group/1/folder/5/sub-folder">Sub Folder</a></div>
<ul class="story-card-list">%s</ul></main></body></html>""" % cards).encode())
        if re.match(r"^/group/1/folder/5/[^/]+/?$", u.path):
            return self._send(200, ("""<!DOCTYPE html><html><head><title>Sub Folder - FiMFiction.net</title></head><body>
<div class="breadcrumbs"><a href="/group/1/test-group">Test Group</a> <a href="/group/1/folder/3/second-folder">Second Folder</a></div>
<main><h1 class="folder-title">Sub Folder</h1><div class="folder-description bbcode"><p>Sub Folder</p><p>Nested picks.</p></div>
<ul class="story-card-list">%s</ul></main></body></html>""" % card(story(103))).encode())
        if re.match(r"^/group/1/folder/4/[^/]+/?$", u.path):
            return self._send(200, b"<!DOCTYPE html><html><head><title>Empty Folder</title></head><body><main><h1 class='folder-title'>Empty Folder</h1><ul class='story-card-list'></ul></main></body></html>")
        if re.match(r"^/user/900(?:/Author0)?/?$", u.path):
            return self._send(200, b"""<!DOCTYPE html><html><head><title>Author0 - FiMFiction.net</title></head><body>
<a href="/user/900/Author0">Author0</a><img src="/images/user/av-900-256"><div class="bio"><p>I write.</p></div></body></html>""")
        if re.match(r"^/user/900/Author0/stories/?$", u.path):
            page = int(q.get("page", ["1"])[0])
            ids = [102, 105, 101] if page == 1 else [108, 111]
            pag = '<div class="page_list"><a href="?page=2">2</a></div>' if page == 1 else '<div class="page_list"><a href="?page=1">1</a></div>'
            return self._send(200, ("""<!DOCTYPE html><html><head><title>Author0's stories</title></head><body><main>
<ul class="story-card-list">%s</ul>%s</main></body></html>""" % ("".join(card(story(i)) for i in ids), pag)).encode())
        if u.path.startswith("/images/group") or u.path.startswith("/camo") or u.path.startswith("/images/user"):
            return self._send(200, _png(200, 120, len(u.path)), "image/png")
        m = re.match(r"^/group/1/folder/2/[^/]+(?:/page/(\d+))?/?$", u.path)
        if m:
            if "cursor" in q:
                n = 3
            else:
                n = int(m.group(1) or q.get("page", ["1"])[0])
            if n not in FOLDER_PAGES:
                return self._send(404, b"nope")
            return self._send(200, folder_page(n).encode())
        m = re.match(r"^/ff/story/(\d+)(?:/.*)?$", u.path)
        if m:                                   # fimfetch.net story page (served under /ff)
            sid = int(m.group(1))
            if sid not in range(101, 112) or sid == 108:
                return self._send(404, b"<html><body>404</body></html>")
            return self._send(200, fimfetch_page(story(sid)).encode("utf-8"))
        if u.path in ("/download_story.php", "/ff/download_story.php"):
            sid = int(q.get("story", ["0"])[0])
            with State.lock:
                State.fimfetch_hits.append(sid)
            if sid in (108,) or sid not in range(101, 112):   # 108 not archived there either
                return self._send(404, b"<!DOCTYPE HTML><html><head><title>Derp</title></head><body>404</body></html>")
            s = story(sid)
            body = export(s).replace("<!DOCTYPE html>\n", "")   # fimfetch serves no doctype
            if sid == 104:
                body = body.replace("Words of chapter", "Truncated")[: len(body) // 2]
            return self._send(200, body.encode("utf-8"), "application/octet-stream")
        m = re.match(r"^/story/download/(\d+)/html$", u.path)
        if m:
            sid = int(m.group(1))
            s = story(sid)
            body = export(s).encode("utf-8")
            if sid == 105:  # truncated: promises full length, sends 60%
                self._send(200, body[: int(len(body) * 0.6)], length=len(body), close=True)
                return
            if sid == 106:
                return self._send(200, LOGIN_PAGE.encode())
            if sid == 107:
                with State.lock:
                    State.flaky_hits[sid] = State.flaky_hits.get(sid, 0) + 1
                    hits = State.flaky_hits[sid]
                if hits <= 2:
                    return self._send(500, b"<html><body>Internal Server Error</body></html>")
            if sid == 108:
                body = body.replace(b"</html>", b"")
            if sid == 109:
                return self._send(404, b"<html><body>Not found</body></html>")
            if sid == 110:
                time.sleep(0.6)
            return self._send(200, body)
        m = re.match(r"^/story/(\d+)(?:/.*)?$", u.path)
        if m:
            sid = int(m.group(1))
            if sid == 109:
                return self._send(404, b"<html><body>Story not found</body></html>")
            return self._send(200, story_page(story(sid)).encode("utf-8"))
        m = re.match(r"^/images/story_(\d+)\.png$", u.path)
        if m:
            return self._send(200, _png(120, 160, int(m.group(1))), "image/png")
        if u.path in ("/", "/login"):
            return self._send(200, LOGIN_PAGE.encode())
        self._send(404, b"not found")


def serve(port: int = 0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


if __name__ == "__main__":
    srv, url = serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
    print("Mock Fimfiction at", url + "/group/1/folder/2/test-folder")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
