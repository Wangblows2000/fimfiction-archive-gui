"""HTML parsing for Fimfiction pages.

Fimfiction has several listing layouts (story cards, full story boxes, compact
lists) and the markup changes over time, so extraction is heuristic: story ids
come from any ``/story/<id>`` link inside the main listing, and each field is
read with a list of selector fallbacks.  Pagination is discovered from the
links actually present on the page instead of assuming ``?page=N``.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

STORY_HREF = re.compile(r"/story/(\d+)(?:/|$|\?|#)")
GROUP = re.compile(r"^/group/(\d+)(?:/[^/]+)?(?:/(?:folders|stories|about))?/?$")
GROUP_FOLDER = re.compile(r"/group/(\d+)(?:/[^/]*)?/folder/(\d+)")
USER_FOLDER = re.compile(r"/user/(\d+)/[^/]+/(?:library|bookshelf|stories|favourites)")
BOOKSHELF = re.compile(r"/bookshelf/(\d+)")

RATING_WORDS = {"everyone": "Everyone", "teen": "Teen", "mature": "Mature", "e": "Everyone", "t": "Teen", "m": "Mature"}
STATUS_WORDS = {"complete": "Complete", "incomplete": "Incomplete", "hiatus": "On Hiatus", "on-hiatus": "On Hiatus",
                "cancelled": "Cancelled", "canceled": "Cancelled"}

KNOWN_GENRES = {
    "2nd person", "adventure", "alternate universe", "anthro", "comedy", "crossover", "dark", "drama", "equestria girls",
    "horror", "human", "mystery", "random", "romance", "sad", "scifi", "sci-fi", "slice of life", "thriller", "tragedy",
    "action", "fantasy", "war", "porn", "science fiction", "slice-of-life", "isekai",
}


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def _text(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el is not None else ""


def _int(s: Any) -> int:
    if s is None:
        return 0
    s = str(s).strip().lower().replace(",", "").replace(" ", " ")
    m = re.search(r"(\d+(?:\.\d+)?)\s*([km])?", s)
    if not m:
        return 0
    v = float(m.group(1))
    if m.group(2) == "k":
        v *= 1000
    elif m.group(2) == "m":
        v *= 1000000
    return int(v)


def _classes(el) -> List[str]:
    c = el.get("class") or []
    return c if isinstance(c, list) else str(c).split()


def best_cover_url(url: str) -> str:
    """Prefer the large rendition of Fimfiction CDN story images
    (e.g. .../story/2qgw-1432587102-221016-medium -> ...-large)."""
    if not url:
        return ""
    return re.sub(r"(cdn-img\.fimfiction\.net/story/[^/?#]+-)(thumbnail|small|medium)(?=$|[?#])", r"\1large", url)


def story_id_from_url(url: str) -> Optional[int]:
    m = STORY_HREF.search(urlsplit(url).path + "/")
    return int(m.group(1)) if m else None


def classify_url(url: str) -> Tuple[str, Optional[int]]:
    """Return (kind, id) for a user-supplied URL or bare story id."""
    u = url.strip()
    if re.fullmatch(r"\d+", u):
        return "story", int(u)
    path = urlsplit(u).path
    if "/story/download/" in path:
        m = re.search(r"/story/download/(\d+)", path)
        return ("story", int(m.group(1))) if m else ("unknown", None)
    sid = story_id_from_url(u)
    if sid:
        return "story", sid
    m = GROUP_FOLDER.search(path)
    if m:
        return "group_folder", int(m.group(2))
    m = GROUP.search(path)
    if m:
        return "group", int(m.group(1))
    m = re.match(r"^/user/(\d+)(?:/[^/]+)?(?:/(?:stories|profile|about))?/?$", path)
    if m:
        return "author", int(m.group(1))
    m = BOOKSHELF.search(path)
    if m:
        return "bookshelf", int(m.group(1))
    if re.search(r"/stories(?:/|$)", path) or "/group/" in path or "/user/" in path or "search" in path:
        return "listing", None
    return "unknown", None


def normalize_url(url: str, drop: Tuple[str, ...] = ()) -> str:
    p = urlsplit(url)
    q = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
               if k not in drop and not (k.lower() in ("page", "p") and v == "1"))
    path = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), path, urlencode(q), ""))


# --------------------------------------------------------------- detection
def detect_problem_page(html: str, status: int = 200) -> Optional[str]:
    """Classify non-content responses.  Returns a reason code or None."""
    head = html[:20000].lower()
    if ("just a moment" in head and ("cf-chl" in head or "challenge-platform" in head or "cloudflare" in head)) \
            or "cf-browser-verification" in head or "challenges.cloudflare.com" in head and "<title>just a moment" in head:
        return "challenge"
    if "attention required! | cloudflare" in head:
        return "blocked"
    if status in (401, 403):
        return "forbidden"
    if status == 404:
        return "not_found"
    if status == 429:
        return "rate_limited"
    if status >= 500:
        return "server_error"
    low = html[:60000].lower()
    if re.search(r"<title>[^<]*(log ?in|sign ?in)[^<]*</title>", low) and ("password" in low):
        return "login_required"
    if "you must be logged in" in low or "please log in to" in low or "must be logged in to" in low:
        return "login_required"
    if re.search(r"this story (?:is not available|is not accessible|has been deleted|could not be found|does not exist)", low):
        return "unavailable"
    if "mature content warning" in low and "view_mature" in low and "<article class=\"chapter" not in low:
        return "mature_gate"
    return None


def is_logged_in(html: str) -> Optional[str]:
    """Return logged-in username when the page shows a session, else None."""
    s = soup_of(html[:300000])
    for sel in ('a.user_drop_down_menu', '.user_toolbar a[href*="/user/"]', 'a[href*="/user/"][class*="username"]',
                '.user-avatar-container a[href*="/user/"]', 'a.user-button[href*="/user/"]'):
        el = s.select_one(sel)
        if el is not None:
            m = re.search(r"/user/\d+/([^/?#]+)", el.get("href", ""))
            return (m.group(1) if m else _text(el)) or "user"
    if s.find("a", href=re.compile(r"/logout|ajax/logout")) or s.find(attrs={"data-click": "logout"}):
        return "user"
    m = re.search(r'"logged_in"\s*:\s*true|data-logged-in="1"', html[:300000])
    if m:
        return "user"
    return None


# ----------------------------------------------------------------- listings
_CONTAINER_HINTS = ("story-card", "story_content_box", "story-container", "story_container", "story-list",
                    "story_list", "story-item", "story-listing", "story_item")


def _find_card(anchor, sid: int):
    """Climb from a story link to the element that holds that story's card."""
    best = None
    el = anchor
    for _ in range(12):
        el = el.parent
        if el is None or el.name in ("body", "html", "[document]"):
            break
        ids = {int(m.group(1)) for a in el.find_all("a", href=True) for m in [STORY_HREF.search(a["href"])] if m}
        if ids and ids != {sid}:
            break
        best = el
        cls = " ".join(_classes(el)).lower()
        if el.name in ("article", "li") or any(h in cls for h in _CONTAINER_HINTS) or (el.get("id") or "").startswith("story_"):
            if el.name in ("article", "li") or "card" in cls or "box" in cls or "item" in cls or "container" in cls:
                return el
    return best


def _main_area(s: BeautifulSoup):
    for sel in (".story-card-list", "ul.story-list", ".story-listing", "#folder-stories", ".folder-stories",
                ".group-folder-stories", "main", ".content_box_wide", ".content"):
        els = s.select(sel)
        if els:
            if len(els) > 1 and sel in (".story-card-list", "ul.story-list"):
                return els
            return [els[0]]
    return [s]


def parse_listing(html: str, page_url: str) -> Dict[str, Any]:
    """Parse a listing page (group folder, bookshelf, search...).

    Returns {"title": str, "stories": [metadata dicts with 'id'], "pages": [urls]}.
    """
    s = soup_of(html)
    areas = _main_area(s)
    seen: Dict[int, Dict[str, Any]] = {}
    order: List[int] = []
    for area in areas:
        for a in area.find_all("a", href=True):
            href = a["href"]
            if "/story/download/" in href or "#comment" in href or "/story/" not in href:
                continue
            m = STORY_HREF.search(urlsplit(urljoin(page_url, href)).path + "/")
            if not m:
                continue
            sid = int(m.group(1))
            if sid in seen:
                continue
            card = _find_card(a, sid)
            meta = extract_story_fields(card if card is not None else a.parent, page_url)
            meta["id"] = sid
            meta["url"] = meta.get("url") or urljoin(page_url, "/story/%d" % sid)
            if not meta.get("title"):
                meta["title"] = _text(a)
            seen[sid] = meta
            order.append(sid)
    # Fallback when the heuristics found the main area empty
    if not order and areas != [s]:
        return parse_listing_all(s, page_url)
    return {"title": page_title(s), "stories": [seen[i] for i in order], "pages": find_pagination(s, page_url)}


def parse_listing_all(s: BeautifulSoup, page_url: str) -> Dict[str, Any]:
    seen, order = {}, []
    for a in s.find_all("a", href=True):
        href = a["href"]
        if "/story/download/" in href or "#comment" in href:
            continue
        m = STORY_HREF.search(urlsplit(urljoin(page_url, href)).path + "/")
        if m and int(m.group(1)) not in seen:
            sid = int(m.group(1))
            card = _find_card(a, sid)
            meta = extract_story_fields(card if card is not None else a.parent, page_url)
            meta["id"] = sid
            meta["title"] = meta.get("title") or _text(a)
            meta["url"] = urljoin(page_url, "/story/%d" % sid)
            seen[sid] = meta
            order.append(sid)
    return {"title": page_title(s), "stories": [seen[i] for i in order], "pages": find_pagination(s, page_url)}


def page_title(s: BeautifulSoup) -> str:
    for sel in (".folder-title", "h1.folder_name", ".group-folder-title", "h1", "title"):
        el = s.select_one(sel)
        t = _text(el)
        if t:
            t = re.sub(r"\s*[-|]\s*FiMFiction\.net\s*$", "", t, flags=re.I)
            return t
    return ""


_PAGE_PARAM = re.compile(r"^(page|p|pg|offset|start|cursor|after)$", re.I)


def find_pagination(s: BeautifulSoup, page_url: str) -> List[str]:
    """Collect links to other pages of the same listing.

    Accepts links that are (a) inside a pagination container, (b) marked
    rel=next/prev, or (c) differ from the current URL only by a page-like
    parameter or a trailing /page/N path segment.  Links must stay on the same
    host and listing path.
    """
    base = urlsplit(page_url)
    base_path = base.path.rstrip("/")
    root_path = re.sub(r"/page/\d+$", "", base_path)
    base_q = {k: v for k, v in parse_qsl(base.query) if not _PAGE_PARAM.match(k)}
    out: List[str] = []
    seen = set()

    def accept(href: str, strong: bool) -> None:
        if not href or href.startswith(("javascript:", "#", "mailto:")):
            return
        full = urljoin(page_url, href)
        p = urlsplit(full)
        if p.netloc and p.netloc.lower() != base.netloc.lower():
            return
        path = p.path.rstrip("/")
        q = dict(parse_qsl(p.query))
        other_q = {k: v for k, v in q.items() if not _PAGE_PARAM.match(k)}
        same_listing = re.sub(r"/page/\d+$", "", path) == root_path or \
            (GROUP_FOLDER.search(path) and GROUP_FOLDER.search(base_path) and
             GROUP_FOLDER.search(path).group(2) == GROUP_FOLDER.search(base_path).group(2))
        if not same_listing:
            return
        has_page = any(_PAGE_PARAM.match(k) for k in q) or re.search(r"/page/\d+$", path)
        if not strong and not has_page:
            return
        if not strong and other_q != base_q:
            return  # e.g. a different sort order link
        n = normalize_url(full)
        if n not in seen and n != normalize_url(page_url):
            seen.add(n)
            out.append(full.split("#")[0])

    for link in s.find_all(["a", "link"], href=True):
        rel = [r.lower() for r in (link.get("rel") or [])]
        if "next" in rel or "prev" in rel or "previous" in rel:
            accept(link["href"], True)
    for el in s.find_all(True, class_=re.compile(r"pag(e|ination|inator)|page_list|page-list", re.I)):
        for a in el.find_all("a", href=True):
            accept(a["href"], True)
    for a in s.find_all("a", href=True):
        accept(a["href"], False)
    return out


# ------------------------------------------------------------ story fields
def _first(el, selectors: List[str]):
    for sel in selectors:
        try:
            r = el.select_one(sel)
        except Exception:
            r = None
        if r is not None:
            return r
    return None


def _img_src(img) -> str:
    for k in ("data-fullsize", "data-src", "data-lightbox", "src"):
        v = img.get(k)
        if v and not v.startswith("data:"):
            return v
    srcset = img.get("data-srcset") or img.get("srcset")
    if srcset:
        return srcset.split(",")[-1].strip().split(" ")[0]
    return ""


def extract_story_fields(el, page_url: str) -> Dict[str, Any]:
    """Extract whatever metadata a story card/box/page element contains."""
    d: Dict[str, Any] = {}
    if el is None:
        return d
    t = _first(el, ["a.story_name", "a.story_link", ".story-card__title a", "a.story-card__title", ".title a[href*='/story/']",
                    "h1 a[href*='/story/']", "h2 a[href*='/story/']", "a.title"])
    if t is not None:
        d["title"] = _text(t)
        d["url"] = urljoin(page_url, t.get("href", ""))
    a = _first(el, ["a.story-card__author", ".author a[href*='/user/']", "span.author a", ".by a[href*='/user/']",
                    "a[href*='/user/'][class*='author']", "a[href*='/user/']"])
    if a is not None:
        d["author"] = _text(a)
        d["author_url"] = urljoin(page_url, a.get("href", ""))
    # tags
    tags, genres, chars, series, warnings = [], [], [], [], []
    for tag in el.select("a[class*='tag-'], span[class*='tag-'], li.tag a, a.story-tag, a[href*='/tag/'], a[data-tag-id]"):
        name = (tag.get("title") or _text(tag)).strip()
        if not name or len(name) > 60:
            continue
        cls = " ".join(_classes(tag)).lower()
        if name not in tags:
            tags.append(name)
        if "tag-character" in cls:
            chars.append(name)
        elif "tag-series" in cls:
            series.append(name)
        elif "tag-warning" in cls:
            warnings.append(name)
        elif "tag-genre" in cls or "tag-content" in cls or name.lower() in KNOWN_GENRES:
            genres.append(name)
        elif "character" in (tag.get("href") or ""):
            chars.append(name)
    if tags:
        d["tags"] = tags
        d["genres"] = list(dict.fromkeys(genres))
        d["characters"] = list(dict.fromkeys(chars))
        d["series"] = list(dict.fromkeys(series))
        d["warnings"] = list(dict.fromkeys(warnings))
    # rating
    for r in el.select("[class*='content-rating-'], [class*='content_rating_']"):
        for c in _classes(r):
            m = re.match(r"content[-_]rating[-_](\w+)", c.lower())
            if m and m.group(1) in RATING_WORDS:
                d["rating"] = RATING_WORDS[m.group(1)]
                break
        if "rating" in d:
            break
    if "rating" not in d:
        r = el.find(attrs={"title": re.compile(r"^(Everyone|Teen|Mature)$", re.I)})
        if r is not None:
            d["rating"] = RATING_WORDS[r["title"].lower()]
    # status
    for st in el.select("[class*='completed-status-'], [class*='status-']"):
        for c in _classes(st):
            m = re.match(r"(?:completed-)?status-([\w-]+)", c.lower())
            if m and m.group(1) in STATUS_WORDS:
                d["status"] = STATUS_WORDS[m.group(1)]
                break
        if "status" in d:
            break
    if "status" not in d:
        txt = _text(el).lower()
        for k, v in (("on hiatus", "On Hiatus"), ("incomplete", "Incomplete"), ("cancelled", "Cancelled"), ("complete", "Complete")):
            if re.search(r"\b%s\b" % k, txt):
                d["status"] = v
                break
    # words
    w = _first(el, [".word_count b", ".word_count", "[class*='word-count']", "[class*='words']"])
    if w is not None and _int(_text(w)):
        d["words"] = _int(_text(w))
    else:
        m = re.search(r"([\d,\.]+\s*[km]?)\s*words", _text(el), re.I)
        if m:
            d["words"] = _int(m.group(1))
    # description
    desc = _first(el, [".description-text", ".story-card__description", ".description", ".short_description", "span.description"])
    if desc is not None:
        d["description"] = _text(desc)
    sd = _first(el, [".short_description", ".story-card__short-description"])
    if sd is not None:
        d["short_description"] = _text(sd)
    # cover
    img = _first(el, ["img.story_image", ".story_image img", ".story-card__image img", "img.story-card__image",
                      ".story_container__story_image img", "img[data-fullsize]", "img[src*='story']"])
    if img is not None:
        src = _img_src(img)
        if src:
            d["cover_url"] = best_cover_url(urljoin(page_url, src))
    # likes / dislikes / views
    lk = _first(el, [".likes", "[class*='likes']", "[title*='like']"])
    if lk is not None and _int(_text(lk)):
        d["likes"] = _int(_text(lk))
    dk = _first(el, [".dislikes", "[class*='dislikes']"])
    if dk is not None and _int(_text(dk)):
        d["dislikes"] = _int(_text(dk))
    vw = el.find(attrs={"title": re.compile(r"views", re.I)})
    if vw is not None:
        d["views"] = _int(vw["title"])
    # chapters
    chs = el.select(".chapters li .chapter-title, ul.chapters .chapter_link, a.chapter-title, .chapter-title")
    if chs:
        titles = [_text(c) for c in chs if _text(c)]
        if titles:
            d["chapter_titles"] = titles
            d["chapters"] = len(titles)
    else:
        m = re.search(r"(\d+)\s+chapters?", _text(el), re.I)
        if m:
            d["chapters"] = int(m.group(1))
    # dates
    times = el.select("[data-time]")
    if times:
        stamps = sorted(int(x["data-time"]) for x in times if str(x.get("data-time", "")).isdigit())
        if stamps:
            import time as _t
            d["published"] = _t.strftime("%Y-%m-%dT%H:%M:%S", _t.gmtime(stamps[0]))
            d["updated"] = _t.strftime("%Y-%m-%dT%H:%M:%S", _t.gmtime(stamps[-1]))
    else:
        pub = _first(el, [".date_approved", ".published", "[class*='publish']"])
        if pub is not None:
            m = re.search(r"\d{4}-\d{2}-\d{2}", _text(pub))
            if m:
                d["published"] = m.group(0)
    return d


def parse_story_page(html: str, page_url: str) -> Dict[str, Any]:
    s = soup_of(html)
    box = _first(s, [".story_content_box", "article.story_container", "#story_container", ".story-page", "main"]) or s
    d = extract_story_fields(box, page_url)
    # OpenGraph / JSON-LD fallbacks
    def meta(prop):
        m = s.find("meta", attrs={"property": prop}) or s.find("meta", attrs={"name": prop})
        return (m.get("content") or "").strip() if m else ""
    if not d.get("title"):
        d["title"] = meta("og:title") or page_title(s)
    if not d.get("cover_url") and meta("og:image"):
        d["cover_url"] = best_cover_url(urljoin(page_url, meta("og:image")))
    if not d.get("description") and meta("og:description"):
        d["description"] = meta("og:description")
    for sc in s.find_all("script", type="application/ld+json"):
        try:
            j = json.loads(sc.string or "")
        except Exception:
            continue
        if isinstance(j, dict):
            d.setdefault("published", j.get("datePublished", "") or "")
            if j.get("dateModified"):
                d["updated"] = j["dateModified"]
            au = j.get("author")
            if isinstance(au, dict) and not d.get("author"):
                d["author"] = au.get("name", "")
    if d.get("cover_url", "").endswith(("/logo.png", "favicon.ico")):
        d.pop("cover_url")
    return d


_MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}


def _fimfetch_date(txt: str) -> str:
    """'Oct 25th, 2011' -> '2011-10-25' ('' when unrecognised)."""
    m = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", txt or "")
    if not m or m.group(1).lower() not in _MONTHS:
        return ""
    return "%s-%02d-%02d" % (m.group(3), _MONTHS[m.group(1).lower()], int(m.group(2)))


def parse_fimfetch_story_page(html: str, page_url: str) -> Dict[str, Any]:
    """Metadata from a fimfetch.net story page (``/story/<id>``).

    Used only when Fimfiction's own story page cannot be read, so archived copies
    still get their rating, status, genres, characters, counts, dates and cover.
    fimfetch keeps a snapshot, so this is a fallback and never preferred."""
    s = soup_of(html)
    cell = s.select_one("section.fic-cell") or s
    d: Dict[str, Any] = {}
    h = cell.select_one(".details h2 a")
    if h is not None and _text(h):
        d["title"] = _text(h)
    au = cell.select_one(".details .author a")
    if au is not None and _text(au):
        d["author"] = _text(au)
    cv = cell.select_one("header > a[href*='cdn-img.fimfiction.net/story/']")
    if cv is not None:
        d["cover_url"] = best_cover_url(cv.get("href", ""))
    sd = cell.select_one(".desc_short")
    if sd is not None and _text(sd):
        d["short_description"] = _text(sd)
    desc = cell.select_one("section.description")
    if desc is not None and _text(desc):
        d["description"] = _text(desc)
    for key, sel in (("likes", ".popular .likes"), ("dislikes", ".popular .dislikes"), ("views", ".popular .views"),
                     ("words", ".ficstats .words")):
        el = cell.select_one(sel)
        if el is not None and _int(_text(el)):
            d[key] = _int(_text(el))
    r = cell.select_one(".rating .frating")
    if r is not None and _text(r).lower() in RATING_WORDS:
        d["rating"] = RATING_WORDS[_text(r).lower()]
    st = cell.select_one(".rating .fstatus")
    if st is not None:
        w = _text(st).lower().replace(" ", "-")
        d["status"] = STATUS_WORDS.get(w) or STATUS_WORDS.get(w.replace("on-", ""), "")
        if not d["status"]:
            d.pop("status")
    genres = [_text(g) for g in cell.select(".rating .ftag") if _text(g)]
    chars = [c.get("title", "").strip() for c in cell.select(".characters img.character") if c.get("title", "").strip()]
    if genres or chars:
        d["genres"] = list(dict.fromkeys(genres))
        d["characters"] = list(dict.fromkeys(chars))
        d["tags"] = list(dict.fromkeys(genres + chars))
    titles = [_text(t) for t in cell.select(".chapterlist .chapter_title") if _text(t)]
    if titles:
        d["chapter_titles"], d["chapters"] = titles, len(titles)
    for key, sel in (("published", "footer .published span"), ("updated", "footer .updated span")):
        el = cell.select_one(sel)
        v = _fimfetch_date(_text(el)) if el is not None else ""
        if v:
            d[key] = v
    return d


# ---------------------------------------------------------- export (story)
_ARTICLE_RE = re.compile(r"<article\b[^>]*>", re.I)
_HEADER_END_RE = re.compile(r"</header\s*>", re.I)
_DESC_RISK_RE = re.compile(r"<[^>]*description|<details", re.I)
_COVER_RISK_RE = re.compile(r"<img[^>]*cover", re.I)


def _export_outline(html: str) -> Optional[Tuple[str, str]]:
    """(outline, dropped): the document up to the first <article>, plus every <article> cut after its <header>.

    Chapter text is most of an export and parse_export never looks at it, so parsing the outline is several
    times faster. Returns None when the shortcut might not give the same answer (an article without a leading
    <header>), in which case the caller parses the whole document."""
    arts = list(_ARTICLE_RE.finditer(html))
    if not arts:
        return None
    parts, dropped = [html[:arts[0].start()]], []
    for i, a in enumerate(arts):
        seg = html[a.end():arts[i + 1].start() if i + 1 < len(arts) else len(html)]
        if not seg.lstrip()[:7].lower() == "<header":
            return None
        h = _HEADER_END_RE.search(seg)
        if h is None:
            return None
        parts.append(a.group(0) + seg[:h.end()] + "</article>")
        dropped.append(seg[h.end():])
    return "".join(parts) + "</body></html>", "".join(dropped)


def parse_export(html: str) -> Dict[str, Any]:
    """Parse Fimfiction's HTML export: title, author, chapter list."""
    outline = _export_outline(html)
    if outline is not None:
        info, found = _parse_export_soup(soup_of(outline[0]))
        dropped = outline[1]
        # A description, cover or date that is not in the story header could, in theory, sit in chapter text
        # that the outline left out. Only then is the whole document parsed (same result as before).
        risky = {"description": bool(_DESC_RISK_RE.search(dropped)),
                 "cover": bool(_COVER_RISK_RE.search(dropped)) or ("<img" in dropped.lower() and "<header" in dropped.lower()),
                 "published": "<time" in dropped.lower() and "<header" in dropped.lower()}
        if not any(risky[k] and (found[k] is None or found[k].find_parent("article") is not None) for k in risky):
            return info
    return _parse_export_soup(soup_of(html))[0]


EXPORT_EXTRA_SELECTORS = ("section.description, .description, .story-description, header details, body > details",
                          "img.cover, header img", "header time[datetime]")


def _export_extras(s) -> Tuple[Any, Any, Any]:
    """The first element matching each of EXPORT_EXTRA_SELECTORS (description, cover, date), in one pass.
    Same result as three soupsieve select_one() calls, which were a third of parse_export's time."""
    desc = cov = tm = None
    for el in s.find_all(True):
        n = el.name
        cls = el.get("class") or ()
        if isinstance(cls, str):
            cls = cls.split()
        if desc is None and ("description" in cls or "story-description" in cls or (n == "details" and (
                (el.parent is not None and el.parent.name == "body") or el.find_parent("header") is not None))):
            desc = el
        if cov is None and n == "img" and ("cover" in cls or el.find_parent("header") is not None):
            cov = el
        if tm is None and n == "time" and el.has_attr("datetime") and el.find_parent("header") is not None:
            tm = el
        if desc is not None and cov is not None and tm is not None:
            break
    return desc, cov, tm


def _parse_export_soup(s) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    info: Dict[str, Any] = {"title": "", "author": "", "chapters": []}
    head = s.find("header")
    if head is not None:
        h1 = head.find("h1")
        info["title"] = _text(h1)
        h2 = head.find("h2")
        if h2 is not None:
            a = h2.find("a")
            info["author"] = _text(a) if a is not None else re.sub(r"^by\s+", "", _text(h2), flags=re.I)
            if a is not None:
                info["author_url"] = a.get("href", "")
        a = h1.find("a") if h1 is not None else None
        if a is not None:
            info["url"] = a.get("href", "")
    if not info["title"] and s.title:
        info["title"] = _text(s.title)
    chapters = []
    arts = s.find_all("article", class_="chapter") or s.find_all("article")
    for art in arts:
        hdr = art.find("header")
        h = (hdr or art).find(["h1", "h2", "h3"])
        t = re.sub(r"^\d+\.\s+", "", _text(h)) if h is not None else ""
        chapters.append(t or "Chapter %d" % (len(chapters) + 1))
    if not chapters:
        body = s.body or s
        hs = body.find_all("h1")[1:] if head is not None else body.find_all("h1")
        chapters = [_text(h) for h in hs] or [_text(h) for h in body.find_all("h2")]
    info["chapters"] = chapters
    desc, cov, tm = _export_extras(s)
    if desc is not None:
        info["description"] = _text(desc)
    if cov is not None and cov.get("src", "").startswith("http"):
        info["cover_url"] = best_cover_url(cov["src"])
    if tm is not None:
        info["published"] = tm["datetime"][:19]
    return info, {"description": desc, "cover": cov, "published": tm}


def validate_export(data: bytes, expected_len: Optional[int] = None, expected_chapters: int = 0,
                    content_type: str = "") -> Tuple[bool, str]:
    """Strict validation of a downloaded HTML export.  Returns (ok, reason)."""
    if expected_len is not None and expected_len >= 0 and len(data) != expected_len:
        return False, "incomplete download: received %d of %d bytes" % (len(data), expected_len)
    if content_type and "html" not in content_type.lower() and "octet-stream" not in content_type.lower():
        return False, "unexpected content type %r" % content_type
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as e:
        # a cut inside a multi-byte sequence is a strong truncation signal
        if e.start >= len(data) - 4:
            return False, "incomplete download: truncated inside a UTF-8 sequence"
        text = data.decode("utf-8", "replace")
    problem = detect_problem_page(text)
    if problem:
        return False, "server returned a %s page instead of the story" % problem.replace("_", " ")
    if len(data) < 200:
        return False, "response too small (%d bytes)" % len(data)
    low = text.lower()
    head = low[:2000].lstrip("﻿ \r\n\t")
    if not (head.startswith("<!doctype html") or head.startswith("<html") or head.startswith("<?xml")):
        return False, "not an HTML document"
    tail = low[-512:].rstrip()
    if not tail.endswith("</html>"):
        return False, "incomplete download: document is not terminated by </html>"
    if low.count("<body") != 1 or "</body>" not in low:
        return False, "malformed HTML: body element missing or duplicated"
    n_articles = low.count("<article")
    if n_articles and low.count("</article>") != n_articles:
        return False, "incomplete download: unbalanced chapter elements"
    if expected_chapters and n_articles and n_articles < expected_chapters:
        return False, "incomplete export: %d of %d chapters" % (n_articles, expected_chapters)
    if not n_articles and "<h1" not in low and "<h2" not in low and "<p" not in low:
        return False, "document contains no story text"
    return True, "ok"


# ------------------------------------------------------------------ groups
_SAFE_TAGS = {"p", "br", "a", "b", "i", "u", "s", "strong", "em", "img", "blockquote", "ul", "ol", "li", "h1", "h2",
              "h3", "h4", "h5", "span", "div", "center", "hr", "sup", "sub", "small", "big", "pre", "code", "table",
              "tr", "td", "th", "tbody", "thead", "font"}
_SAFE_ATTRS = {"href", "src", "alt", "title", "width", "height"}


def sanitize_html(el, base_url: str) -> str:
    """Keep formatting, links and images; drop scripts, styles and event handlers."""
    if el is None:
        return ""
    frag = soup_of(str(el))
    for bad in frag.find_all(["script", "style", "iframe", "object", "embed", "form", "input", "button", "noscript"]):
        bad.decompose()
    for t in frag.find_all(True):
        if t.name not in _SAFE_TAGS:
            t.unwrap()
            continue
        for a in list(t.attrs):
            if a not in _SAFE_ATTRS and not (t.name == "img" and a in ("data-src", "data-fullsize")):
                del t[a]
        for a in ("href", "src", "data-src"):
            v = t.get(a)
            if v:
                if v.strip().lower().startswith(("javascript:", "data:text")):
                    del t[a]
                else:
                    t[a] = urljoin(base_url, v)
        if t.name == "img" and not t.get("src") and t.get("data-src"):
            t["src"] = t["data-src"]
    return str(frag).strip()


def image_urls(html: str, base_url: str = "") -> List[str]:
    """Image URLs embedded in a description (Fimfiction, CDN and camo-proxied)."""
    out = []
    for img in soup_of(html or "").find_all("img"):
        src = _img_src(img)
        if src:
            src = urljoin(base_url, src)
            if src.startswith("http") and src not in out and not re.search(r"emoticon|smil(ey|ie)|/images/icons/", src, re.I):
                out.append(src)
    return out


def _first_bbcode(s, selectors):
    for sel in selectors:
        try:
            el = s.select_one(sel)
        except Exception:
            el = None
        if el is not None and _text(el):
            return el
    return None


def _style_url(el) -> str:
    m = re.search(r"url\(['\"]?([^'\")]+)", el.get("style", "")) if el is not None else None
    return m.group(1) if m else ""


_FOREIGN = re.compile(r"similar|related|recommend|other-groups|suggest", re.I)


def _in_foreign_box(el) -> bool:
    """True when an element sits inside a 'Similar groups'-style box."""
    p = el
    for _ in range(12):
        p = p.parent
        if p is None or getattr(p, "name", None) in (None, "[document]", "body"):
            return False
        ident = " ".join(p.get("class") or []) + " " + (p.get("id") or "")
        if _FOREIGN.search(ident):
            return True
        h = p.find(["h1", "h2", "h3", "h4"], recursive=False)
        if h is not None and _FOREIGN.search(_text(h)):
            return True
    return False


def parse_group(html: str, page_url: str) -> Dict[str, Any]:
    """Group page: name, founder, description, icon, banner, stats, folder links."""
    s = soup_of(html)
    m = re.search(r"/group/(\d+)", urlsplit(page_url).path)
    gid = int(m.group(1)) if m else 0
    g: Dict[str, Any] = {"id": gid, "url": page_url.split("?")[0].split("#")[0]}
    # name: <title>/og:title belong to this page; an <h1> may sit in a "Similar groups" box
    name = ""
    mt = s.find("meta", attrs={"property": "og:title"})
    if mt and (mt.get("content") or "").strip():
        name = mt["content"].strip()
    if not name and s.title:
        name = _text(s.title)
    if not name:
        for sel in (".group-name", ".group_name", ".group-header h1", "h1"):
            for el in s.select(sel):
                if not _in_foreign_box(el) and _text(el):
                    name = _text(el)
                    break
            if name:
                break
    g["name"] = re.sub(r"\s*[-|\u2013]\s*(FiMFiction(\.net)?|Fimfiction)\s*$", "", name, flags=re.I).strip()
    # canonical id check: the page must say it is the requested group
    canon = s.find("link", rel="canonical") or s.find("meta", attrs={"property": "og:url"})
    cu = (canon.get("href") or canon.get("content") or "") if canon else ""
    cm = re.search(r"/group/(\d+)", cu)
    g["canonical_id"] = int(cm.group(1)) if cm else gid
    # founder: a user link near the word "Founder"/"Founded by"
    founder = None
    for lab in s.find_all(string=re.compile(r"Found(er|ed by)", re.I)):
        par = lab.parent
        for _ in range(4):
            if par is None:
                break
            a = par.find("a", href=re.compile(r"/user/\d+"))
            if a is not None:
                founder = a
                break
            par = par.parent
        if founder is not None:
            break
    if founder is not None:
        g["founder"] = _text(founder)
        g["founder_url"] = urljoin(page_url, founder["href"])
    # images: only URLs carrying THIS group's id (never a similar/related group's artwork)
    raw = html.replace("\\/", "/")
    bm = re.search(r"(?:https?:)?//[\w.-]*fimfiction\.net/group-bg/[^\s\"'()<>]*-%d-[A-Za-z0-9]+" % gid, raw)
    if bm:
        g["banner_url"] = urljoin(page_url, bm.group(0))
    im = re.findall(r"(?:https?:)?//[\w.-]*fimfiction\.net/group/[^\s\"'()<>/]*-%d-(\d+)" % gid, raw)
    for mm in re.finditer(r"(?:https?:)?//[\w.-]*fimfiction\.net/group/[^\s\"'()<>/]*-%d-\d+" % gid, raw):
        g["icon_url"] = urljoin(page_url, mm.group(0))
        if mm.group(0).endswith(("-128", "-256", "-full")):
            break
    for img in s.find_all("img"):                    # local/mock hosts without the CDN domain
        src = urljoin(page_url, _img_src(img))
        if _in_foreign_box(img):
            continue
        if "group-bg" in src and "-%d-" % gid in src:
            g.setdefault("banner_url", src)
        elif re.search(r"/group/[^/]*-%d-\d+$" % gid, src):
            g.setdefault("icon_url", src)
    for el in s.find_all(style=re.compile(r"url\(")):
        u = urljoin(page_url, _style_url(el))
        if "group-bg" in u and "-%d-" % gid in u:
            g.setdefault("banner_url", u)
    if g.get("icon_url"):
        g["icon_url"] = re.sub(r"-(32|64)$", "-128", g["icon_url"])
    desc = _first_bbcode(s, [".group-description", ".group_description", ".group-about", "#group_description",
                             ".description .bbcode", ".bbcode", ".description"])
    g["description_html"] = sanitize_html(desc, page_url)
    # statistics shown on the page ("1,234 members", "Stories: 567" ...)
    stats = {}
    txt = _text(s.body or s)
    for key, pat in (("members", r"([\d,]+)\s+members?"), ("stories", r"([\d,]+)\s+stor(?:y|ies)"),
                     ("folders", r"([\d,]+)\s+folders?")):
        mm = re.search(pat, txt, re.I)
        if mm:
            stats[key] = _int(mm.group(1))
    g["stats"] = stats
    # folders
    folders, seen = [], set()
    for a in s.find_all("a", href=True):
        full = urljoin(page_url, a["href"])
        fm = GROUP_FOLDER.search(urlsplit(full).path)
        if not fm or int(fm.group(1)) != gid or _in_foreign_box(a):
            continue
        fid = int(fm.group(2))
        nm = _text(a)
        if fid in seen:
            if nm and not any(f["name"] for f in folders if f["id"] == fid):
                for f in folders:
                    if f["id"] == fid:
                        f["name"] = nm
            continue
        seen.add(fid)
        folders.append({"id": fid, "name": nm, "url": full.split("?")[0].split("#")[0]})
    g["folders"] = folders
    # other folder-list pages (pagination or the dedicated /folders page)
    pages = []
    for a in s.find_all("a", href=True):
        full = urljoin(page_url, a["href"])
        p = urlsplit(full)
        if p.netloc and p.netloc != urlsplit(page_url).netloc:
            continue
        if re.match(r"^/group/%d(?:/[^/]+)?/folders/?$" % gid, p.path) or \
                (GROUP.search(p.path) and int(GROUP.search(p.path).group(1)) == gid and
                 any(_PAGE_PARAM.match(k) for k, _ in parse_qsl(p.query))):
            pages.append(full.split("#")[0])
    g["pages"] = list(dict.fromkeys(pages + find_pagination(s, page_url)))
    return g


def parse_folder_meta(html: str, page_url: str) -> Dict[str, Any]:
    """Folder page: name, description (sanitized, without a repeated title), its
    images, and links to child folders of the same group."""
    s = soup_of(html)
    name = ""
    mt = s.find("meta", attrs={"property": "og:title"})
    if mt and (mt.get("content") or "").strip():
        name = mt["content"].strip()
    name = name or page_title(s)
    name = re.sub(r"\s*[-|\u2013]\s*(FiMFiction(\.net)?|Fimfiction)\s*$", "", name, flags=re.I).strip()
    d: Dict[str, Any] = {"name": name}
    desc = _first_bbcode(s, [".folder-description", ".folder_description", ".group-folder-description",
                             ".folder-header .bbcode", ".folder .description", ".description .bbcode"])
    if desc is not None:
        # drop a leading heading/paragraph that only repeats the folder name
        first = desc.find(True)
        if first is not None and _text(first).strip().lower() == name.lower():
            first.decompose()
    d["description_html"] = sanitize_html(desc, page_url)
    d["images"] = image_urls(d["description_html"], page_url)
    m = re.search(r"([\d,]+)\s+stor(?:y|ies)", _text(s.select_one(".folder-header, .folder_info, .folder-stats") or s)[:3000], re.I)
    if m:
        d["story_total"] = _int(m.group(1))
    pm = GROUP_FOLDER.search(urlsplit(page_url).path)
    gid, me = (int(pm.group(1)), int(pm.group(2))) if pm else (0, 0)
    subs, seen = [], set()
    for a in s.find_all("a", href=True):
        full = urljoin(page_url, a["href"])
        fm = GROUP_FOLDER.search(urlsplit(full).path)
        if not fm or int(fm.group(1)) != gid or int(fm.group(2)) == me or _in_foreign_box(a):
            continue
        fid = int(fm.group(2))
        if fid in seen:
            continue
        seen.add(fid)
        subs.append({"id": fid, "name": _text(a), "url": full.split("?")[0].split("#")[0]})
    d["subfolders"] = subs
    return d


def parse_author(html: str, page_url: str, uid: int) -> Dict[str, Any]:
    s = soup_of(html)
    name = ""
    mt = s.find("meta", attrs={"property": "og:title"})
    if mt and (mt.get("content") or "").strip():
        name = mt["content"].strip()
    name = name or page_title(s)
    name = re.sub(r"\s*[-|\u2013]\s*(FiMFiction(\.net)?|Fimfiction)\s*$", "", name, flags=re.I)
    name = re.sub(r"^(User|Profile)\s*[:\-]\s*", "", name).strip()
    a: Dict[str, Any] = {"id": uid, "name": name}
    raw = html.replace("\\/", "/")
    mm = re.search(r"(?:https?:)?//[\w.-]*fimfiction\.net/user/[^\s\"'()<>/]*-%d-(?:256|512|128|full)" % uid, raw)
    if mm:
        a["avatar_url"] = urljoin(page_url, mm.group(0))
    else:
        for img in s.find_all("img"):
            src = urljoin(page_url, _img_src(img))
            if re.search(r"/(user|avatars?)/[^/]*-?%d-" % uid, src):
                a["avatar_url"] = src
                break
    bio = _first_bbcode(s, [".user-bio", ".bio", ".user-page-header .bbcode", ".user_description", ".bbcode"])
    a["description_html"] = sanitize_html(bio, page_url)
    return a
