package net.fag.core;

import org.jsoup.Jsoup;
import org.jsoup.internal.StringUtil;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.nodes.Node;
import org.jsoup.select.Elements;

import java.net.URL;
import java.net.URLDecoder;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * HTML parsing for Fimfiction pages - a port of the desktop app/metadata/parser.py using jsoup.
 * Listings are parsed heuristically: story ids come from /story/&lt;id&gt; links in the main listing, fields are
 * read with selector fallbacks, and pagination is discovered from the links actually present on the page.
 */
public final class Parser {
    private Parser() { }

    public static final Pattern STORY_HREF = Pattern.compile("/story/(\\d+)(?:/|$|\\?|#)");
    public static final Pattern GROUP = Pattern.compile("^/group/(\\d+)(?:/[^/]+)?(?:/(?:folders|stories|about))?/?$");
    public static final Pattern GROUP_FOLDER = Pattern.compile("/group/(\\d+)(?:/[^/]*)?/folder/(\\d+)");
    static final Pattern BOOKSHELF = Pattern.compile("/bookshelf/(\\d+)");
    static final Pattern PAGE_PARAM = Pattern.compile("^(page|p|pg|offset|start|cursor|after)$", Pattern.CASE_INSENSITIVE);
    static final Pattern FOREIGN = Pattern.compile("similar|related|recommend|other-groups|suggest", Pattern.CASE_INSENSITIVE);
    static final Pattern SITE_SUFFIX = Pattern.compile("\\s*[-|\u2013]\\s*(FiMFiction(\\.net)?|Fimfiction)\\s*$", Pattern.CASE_INSENSITIVE);

    static final Map<String, String> RATING_WORDS = new HashMap<>();
    static final Map<String, String> STATUS_WORDS = new HashMap<>();
    static final Set<String> KNOWN_GENRES = new HashSet<>(Arrays.asList(
            "2nd person", "adventure", "alternate universe", "anthro", "comedy", "crossover", "dark", "drama", "equestria girls",
            "horror", "human", "mystery", "random", "romance", "sad", "scifi", "sci-fi", "slice of life", "thriller", "tragedy",
            "action", "fantasy", "war", "porn", "science fiction", "slice-of-life", "isekai"));

    static {
        RATING_WORDS.put("everyone", "Everyone"); RATING_WORDS.put("teen", "Teen"); RATING_WORDS.put("mature", "Mature");
        RATING_WORDS.put("e", "Everyone"); RATING_WORDS.put("t", "Teen"); RATING_WORDS.put("m", "Mature");
        STATUS_WORDS.put("complete", "Complete"); STATUS_WORDS.put("incomplete", "Incomplete");
        STATUS_WORDS.put("hiatus", "On Hiatus"); STATUS_WORDS.put("on-hiatus", "On Hiatus");
        STATUS_WORDS.put("cancelled", "Cancelled"); STATUS_WORDS.put("canceled", "Cancelled");
    }

    // ------------------------------------------------------------------ urls
    public static final class Kind {
        public final String kind;
        public final long id;
        public final long groupId;

        Kind(String kind, long id, long groupId) { this.kind = kind; this.id = id; this.groupId = groupId; }

        @Override public String toString() { return kind + ":" + id; }
    }

    public static String path(String url) {
        try {
            String p = new URL(url).getPath();
            return p == null ? "" : p;
        } catch (Exception e) {
            String u = url.replaceFirst("^[a-zA-Z]+://[^/]*", "");
            int q = u.indexOf('?');
            if (q >= 0) u = u.substring(0, q);
            int h = u.indexOf('#');
            return h >= 0 ? u.substring(0, h) : u;
        }
    }

    static String host(String url) {
        try { return new URL(url).getHost().toLowerCase(Locale.ROOT); } catch (Exception e) { return ""; }
    }

    static String hostPort(String url) {
        try {
            URL u = new URL(url);
            return u.getHost().toLowerCase(Locale.ROOT) + (u.getPort() >= 0 ? ":" + u.getPort() : "");
        } catch (Exception e) {
            return "";
        }
    }

    static String query(String url) {
        try {
            String q = new URL(url).getQuery();
            return q == null ? "" : q;
        } catch (Exception e) {
            return "";
        }
    }

    static List<String[]> parseQs(String q) {
        List<String[]> out = new ArrayList<>();
        if (q == null || q.isEmpty()) return out;
        for (String part : q.split("[&;]")) {
            if (part.isEmpty()) continue;
            int eq = part.indexOf('=');
            String k = eq < 0 ? part : part.substring(0, eq), v = eq < 0 ? "" : part.substring(eq + 1);
            try { k = URLDecoder.decode(k, "UTF-8"); v = URLDecoder.decode(v, "UTF-8"); } catch (Exception ignored) { }
            out.add(new String[]{k, v});
        }
        return out;
    }

    public static String resolve(String base, String rel) {
        if (rel == null) return "";
        String r = rel.trim();
        if (base == null || base.isEmpty()) return r;
        return StringUtil.resolve(base, r);
    }

    public static Long storyIdFromUrl(String url) {
        Matcher m = STORY_HREF.matcher(path(url) + "/");
        return m.find() ? Long.parseLong(m.group(1)) : null;
    }

    /** (kind, id) for a user-supplied URL or bare story id: story, group, group_folder, author, bookshelf, listing, unknown. */
    public static Kind classifyUrl(String url) {
        String u = url.trim();
        if (u.matches("\\d+")) return new Kind("story", Long.parseLong(u), 0);
        if (!u.matches("(?i)^https?://.*")) u = "https://www.fimfiction.net/" + u.replaceFirst("^/+", "").replaceFirst("(?i)^(www\\.)?fimfiction\\.net/", "");
        String p = path(u);
        Matcher m;
        if (p.contains("/story/download/")) {
            m = Pattern.compile("/story/download/(\\d+)").matcher(p);
            return m.find() ? new Kind("story", Long.parseLong(m.group(1)), 0) : new Kind("unknown", 0, 0);
        }
        Long sid = storyIdFromUrl(u);
        if (sid != null) return new Kind("story", sid, 0);
        m = GROUP_FOLDER.matcher(p);
        if (m.find()) return new Kind("group_folder", Long.parseLong(m.group(2)), Long.parseLong(m.group(1)));
        m = GROUP.matcher(p);
        if (m.find()) return new Kind("group", Long.parseLong(m.group(1)), Long.parseLong(m.group(1)));
        m = Pattern.compile("^/user/(\\d+)(?:/[^/]+)?(?:/(?:stories|profile|about))?/?$").matcher(p);
        if (m.find()) return new Kind("author", Long.parseLong(m.group(1)), 0);
        m = BOOKSHELF.matcher(p);
        if (m.find()) return new Kind("bookshelf", Long.parseLong(m.group(1)), 0);
        if (Pattern.compile("/stories(?:/|$)").matcher(p).find() || p.contains("/group/") || p.contains("/user/") || p.contains("search"))
            return new Kind("listing", 0, 0);
        return new Kind("unknown", 0, 0);
    }

    public static String normalizeUrl(String url) {
        String scheme = url.replaceFirst("^([a-zA-Z]+)://.*$", "$1").toLowerCase(Locale.ROOT);
        String p = path(url);
        while (p.endsWith("/")) p = p.substring(0, p.length() - 1);
        if (p.isEmpty()) p = "/";
        TreeMap<String, List<String>> q = new TreeMap<>();
        List<String[]> items = parseQs(query(url));
        List<String> flat = new ArrayList<>();
        for (String[] kv : items) {
            if ((kv[0].equalsIgnoreCase("page") || kv[0].equalsIgnoreCase("p")) && kv[1].equals("1")) continue;
            flat.add(kv[0] + "=" + kv[1]);
        }
        Collections.sort(flat);
        return scheme + "://" + hostPort(url) + p + (flat.isEmpty() ? "" : "?" + Util.join(flat, "&"));
    }

    // ------------------------------------------------------------ detection
    static final Pattern LOGIN_TITLE = Pattern.compile("<title>[^<]*(log ?in|sign ?in)[^<]*</title>");
    static final Pattern UNAVAILABLE = Pattern.compile("this story (?:is not available|is not accessible|has been deleted|could not be found|does not exist)");

    /** Classify non-content responses; returns a reason code or null. */
    public static String detectProblemPage(String html, int status) {
        String head = html.substring(0, Math.min(20000, html.length())).toLowerCase(Locale.ROOT);
        if ((head.contains("just a moment") && (head.contains("cf-chl") || head.contains("challenge-platform") || head.contains("cloudflare")))
                || head.contains("cf-browser-verification")
                || (head.contains("challenges.cloudflare.com") && head.contains("<title>just a moment")))
            return "challenge";
        if (head.contains("attention required! | cloudflare")) return "blocked";
        if (status == 401 || status == 403) return "forbidden";
        if (status == 404) return "not_found";
        if (status == 429) return "rate_limited";
        if (status >= 500) return "server_error";
        String low = html.substring(0, Math.min(60000, html.length())).toLowerCase(Locale.ROOT);
        if (LOGIN_TITLE.matcher(low).find() && low.contains("password")) return "login_required";
        if (low.contains("you must be logged in") || low.contains("please log in to") || low.contains("must be logged in to"))
            return "login_required";
        if (UNAVAILABLE.matcher(low).find()) return "unavailable";
        if (low.contains("mature content warning") && low.contains("view_mature") && !low.contains("<article class=\"chapter"))
            return "mature_gate";
        return null;
    }

    // ------------------------------------------------------------- helpers
    static String text(Element el) { return el == null ? "" : el.text().replaceAll("\\s+", " ").trim(); }

    public static long parseInt(String s) {
        if (s == null) return 0;
        String t = s.trim().toLowerCase(Locale.ROOT).replace(",", "").replace(" ", "").replace("\u00a0", "");
        Matcher m = Pattern.compile("(\\d+(?:\\.\\d+)?)\\s*([km])?").matcher(t);
        if (!m.find()) return 0;
        double v = Double.parseDouble(m.group(1));
        if ("k".equals(m.group(2))) v *= 1000;
        else if ("m".equals(m.group(2))) v *= 1000000;
        return (long) v;
    }

    public static String bestCoverUrl(String url) {
        if (url == null || url.isEmpty()) return "";
        return url.replaceAll("(cdn-img\\.fimfiction\\.net/story/[^/?#]+-)(thumbnail|small|medium)(?=$|[?#])", "$1large");
    }

    static Element first(Element el, String... selectors) {
        for (String sel : selectors) {
            try {
                Element r = el.selectFirst(sel);
                if (r != null) return r;
            } catch (Exception ignored) {
            }
        }
        return null;
    }

    static String imgSrc(Element img) {
        for (String k : new String[]{"data-fullsize", "data-src", "data-lightbox", "src"}) {
            String v = img.attr(k);
            if (!v.isEmpty() && !v.startsWith("data:")) return v;
        }
        String srcset = img.hasAttr("data-srcset") ? img.attr("data-srcset") : img.attr("srcset");
        if (!srcset.isEmpty()) {
            String[] parts = srcset.split(",");
            return parts[parts.length - 1].trim().split(" ")[0];
        }
        return "";
    }

    static Set<Long> storyIdsIn(Element el, String pageUrl) {
        Set<Long> ids = new HashSet<>();
        for (Element a : el.select("a[href]")) {
            Matcher m = STORY_HREF.matcher(path(resolve(pageUrl, a.attr("href"))) + "/");
            if (m.find()) ids.add(Long.parseLong(m.group(1)));
        }
        return ids;
    }

    static final String[] CONTAINER_HINTS = {"story-card", "story_content_box", "story-container", "story_container", "story-list",
            "story_list", "story-item", "story-listing", "story_item"};

    /** Climb from a story link to the element that holds that story's card. */
    static Element findCard(Element anchor, long sid, String pageUrl) {
        Element best = null;
        Element el = anchor;
        for (int k = 0; k < 12; k++) {
            el = el.parent();
            if (el == null || el.tagName().equals("body") || el.tagName().equals("html") || el instanceof Document) break;
            Set<Long> ids = storyIdsIn(el, pageUrl);
            if (!ids.isEmpty() && !(ids.size() == 1 && ids.contains(sid))) break;
            best = el;
            String cls = el.className().toLowerCase(Locale.ROOT);
            boolean hint = false;
            for (String h : CONTAINER_HINTS) if (cls.contains(h)) { hint = true; break; }
            String tag = el.tagName();
            if (tag.equals("article") || tag.equals("li") || hint || el.id().startsWith("story_")) {
                if (tag.equals("article") || tag.equals("li") || cls.contains("card") || cls.contains("box") || cls.contains("item")
                        || cls.contains("container"))
                    return el;
            }
        }
        return best;
    }

    static List<Element> mainArea(Document s) {
        String[] sels = {".story-card-list", "ul.story-list", ".story-listing", "#folder-stories", ".folder-stories",
                ".group-folder-stories", "main", ".content_box_wide", ".content"};
        for (String sel : sels) {
            Elements els = s.select(sel);
            if (!els.isEmpty()) {
                if (els.size() > 1 && (sel.equals(".story-card-list") || sel.equals("ul.story-list"))) return new ArrayList<Element>(els);
                return Collections.singletonList(els.first());
            }
        }
        return Collections.<Element>singletonList(s);
    }

    public static String pageTitle(Document s) {
        for (String sel : new String[]{".folder-title", "h1.folder_name", ".group-folder-title", "h1", "title"}) {
            String t = text(s.selectFirst(sel));
            if (!t.isEmpty()) return t.replaceAll("(?i)\\s*[-|]\\s*FiMFiction\\.net\\s*$", "");
        }
        return "";
    }

    // ------------------------------------------------------------- listings
    public static final class Listing {
        public String title = "";
        public final List<Map<String, Object>> stories = new ArrayList<>();
        public final List<String> pages = new ArrayList<>();
    }

    public static Document soup(String html, String url) { return Jsoup.parse(html, url == null ? "" : url); }

    public static Listing parseListing(String html, String pageUrl) {
        Document s = soup(html, pageUrl);
        List<Element> areas = mainArea(s);
        Listing out = collect(s, areas, pageUrl, false);
        if (out.stories.isEmpty() && !(areas.size() == 1 && areas.get(0) == s)) out = collect(s, Collections.<Element>singletonList(s), pageUrl, true);
        return out;
    }

    private static Listing collect(Document s, List<Element> areas, String pageUrl, boolean all) {
        Listing out = new Listing();
        Map<Long, Map<String, Object>> seen = new LinkedHashMap<>();
        for (Element area : areas) {
            for (Element a : area.select("a[href]")) {
                String href = a.attr("href");
                if (href.contains("/story/download/") || href.contains("#comment") || (!all && !href.contains("/story/"))) continue;
                Matcher m = STORY_HREF.matcher(path(resolve(pageUrl, href)) + "/");
                if (!m.find()) continue;
                long sid = Long.parseLong(m.group(1));
                if (seen.containsKey(sid)) continue;
                Element card = findCard(a, sid, pageUrl);
                Map<String, Object> meta = extractStoryFields(card != null ? card : a.parent(), pageUrl);
                meta.put("id", sid);
                if (all || Json.str(meta, "url").isEmpty()) meta.put("url", resolve(pageUrl, "/story/" + sid));
                if (Json.str(meta, "title").isEmpty()) meta.put("title", text(a));
                seen.put(sid, meta);
            }
        }
        out.title = pageTitle(s);
        out.stories.addAll(seen.values());
        out.pages.addAll(findPagination(s, pageUrl));
        return out;
    }

    /**
     * Links to other pages of the same listing: inside a pagination container, rel=next/prev, or differing from the
     * current URL only by a page-like parameter or a trailing /page/N segment. Same host and listing path only.
     */
    public static List<String> findPagination(Document s, String pageUrl) {
        final String baseHost = hostPort(pageUrl);
        String basePath = path(pageUrl).replaceAll("/+$", "");
        final String rootPath = basePath.replaceAll("/page/\\d+$", "");
        final Map<String, String> baseQ = new TreeMap<>();
        for (String[] kv : parseQs(query(pageUrl))) if (!PAGE_PARAM.matcher(kv[0]).matches()) baseQ.put(kv[0], kv[1]);
        Matcher bgf = GROUP_FOLDER.matcher(basePath);
        final String baseFolder = bgf.find() ? bgf.group(2) : null;
        final List<String> out = new ArrayList<>();
        final Set<String> seen = new HashSet<>();
        final String selfNorm = normalizeUrl(pageUrl);

        class Acc {
            void accept(String href, boolean strong) {
                if (href == null || href.isEmpty() || href.startsWith("javascript:") || href.startsWith("#") || href.startsWith("mailto:")) return;
                String full = resolve(pageUrl, href);
                String h = hostPort(full);
                if (!h.isEmpty() && !h.equalsIgnoreCase(baseHost)) return;
                String p = path(full).replaceAll("/+$", "");
                Map<String, String> q = new TreeMap<>(), other = new TreeMap<>();
                boolean hasPage = false;
                for (String[] kv : parseQs(query(full))) {
                    q.put(kv[0], kv[1]);
                    if (PAGE_PARAM.matcher(kv[0]).matches()) hasPage = true; else other.put(kv[0], kv[1]);
                }
                Matcher gf = GROUP_FOLDER.matcher(p);
                boolean sameListing = p.replaceAll("/page/\\d+$", "").equals(rootPath)
                        || (baseFolder != null && gf.find() && gf.group(2).equals(baseFolder));
                if (!sameListing) return;
                if (Pattern.compile("/page/\\d+$").matcher(p).find()) hasPage = true;
                if (!strong && !hasPage) return;
                if (!strong && !other.equals(baseQ)) return;        // e.g. a different sort order link
                String n = normalizeUrl(full);
                if (!seen.contains(n) && !n.equals(selfNorm)) {
                    seen.add(n);
                    int hash = full.indexOf('#');
                    out.add(hash >= 0 ? full.substring(0, hash) : full);
                }
            }
        }
        Acc acc = new Acc();
        for (Element link : s.select("a[href], link[href]")) {
            String rel = link.attr("rel").toLowerCase(Locale.ROOT);
            List<String> rels = Arrays.asList(rel.split("\\s+"));
            if (rels.contains("next") || rels.contains("prev") || rels.contains("previous")) acc.accept(link.attr("href"), true);
        }
        Pattern pagCls = Pattern.compile("pag(e|ination|inator)|page_list|page-list", Pattern.CASE_INSENSITIVE);
        for (Element el : s.getAllElements()) {
            if (el.className().isEmpty()) continue;
            boolean match = false;
            for (String c : el.classNames()) if (pagCls.matcher(c).find()) { match = true; break; }
            if (!match) continue;
            for (Element a : el.select("a[href]")) acc.accept(a.attr("href"), true);
        }
        for (Element a : s.select("a[href]")) acc.accept(a.attr("href"), false);
        return out;
    }

    // ---------------------------------------------------------- story fields
    /** Whatever metadata a story card/box/page element contains. */
    public static Map<String, Object> extractStoryFields(Element el, String pageUrl) {
        Map<String, Object> d = new LinkedHashMap<>();
        if (el == null) return d;
        Element t = first(el, "a.story_name", "a.story_link", ".story-card__title a", "a.story-card__title", ".title a[href*='/story/']",
                "h1 a[href*='/story/']", "h2 a[href*='/story/']", "a.title");
        if (t != null) {
            d.put("title", text(t));
            d.put("url", resolve(pageUrl, t.attr("href")));
        }
        Element a = first(el, "a.story-card__author", ".author a[href*='/user/']", "span.author a", ".by a[href*='/user/']",
                "a[href*='/user/'][class*='author']", "a[href*='/user/']");
        if (a != null) {
            d.put("author", text(a));
            d.put("author_url", resolve(pageUrl, a.attr("href")));
        }
        List<Object> tags = new ArrayList<>(), genres = new ArrayList<>(), chars = new ArrayList<>(), series = new ArrayList<>(), warnings = new ArrayList<>();
        for (Element tag : el.select("a[class*='tag-'], span[class*='tag-'], li.tag a, a.story-tag, a[href*='/tag/'], a[data-tag-id]")) {
            String name = (tag.hasAttr("title") && !tag.attr("title").isEmpty() ? tag.attr("title") : text(tag)).trim();
            if (name.isEmpty() || name.length() > 60) continue;
            String cls = tag.className().toLowerCase(Locale.ROOT);
            if (!tags.contains(name)) tags.add(name);
            if (cls.contains("tag-character")) addOnce(chars, name);
            else if (cls.contains("tag-series")) addOnce(series, name);
            else if (cls.contains("tag-warning")) addOnce(warnings, name);
            else if (cls.contains("tag-genre") || cls.contains("tag-content") || KNOWN_GENRES.contains(name.toLowerCase(Locale.ROOT))) addOnce(genres, name);
            else if (tag.attr("href").contains("character")) addOnce(chars, name);
        }
        if (!tags.isEmpty()) {
            d.put("tags", tags);
            d.put("genres", genres);
            d.put("characters", chars);
            d.put("series", series);
            d.put("warnings", warnings);
        }
        outer:
        for (Element r : el.select("[class*='content-rating-'], [class*='content_rating_']")) {
            for (String c : r.classNames()) {
                Matcher m = Pattern.compile("content[-_]rating[-_](\\w+)").matcher(c.toLowerCase(Locale.ROOT));
                if (m.lookingAt() && RATING_WORDS.containsKey(m.group(1))) { d.put("rating", RATING_WORDS.get(m.group(1))); break outer; }
            }
        }
        if (!d.containsKey("rating")) {
            Element r = firstWithAttr(el, "title", Pattern.compile("^(Everyone|Teen|Mature)$", Pattern.CASE_INSENSITIVE));
            if (r != null) d.put("rating", RATING_WORDS.get(r.attr("title").toLowerCase(Locale.ROOT)));
        }
        outer2:
        for (Element st : el.select("[class*='completed-status-'], [class*='status-']")) {
            for (String c : st.classNames()) {
                Matcher m = Pattern.compile("(?:completed-)?status-([\\w-]+)").matcher(c.toLowerCase(Locale.ROOT));
                if (m.lookingAt() && STATUS_WORDS.containsKey(m.group(1))) { d.put("status", STATUS_WORDS.get(m.group(1))); break outer2; }
            }
        }
        String all = text(el);
        if (!d.containsKey("status")) {
            String low = all.toLowerCase(Locale.ROOT);
            String[][] st = {{"on hiatus", "On Hiatus"}, {"incomplete", "Incomplete"}, {"cancelled", "Cancelled"}, {"complete", "Complete"}};
            for (String[] kv : st) if (Pattern.compile("\\b" + kv[0] + "\\b").matcher(low).find()) { d.put("status", kv[1]); break; }
        }
        Element w = first(el, ".word_count b", ".word_count", "[class*='word-count']", "[class*='words']");
        if (w != null && parseInt(text(w)) > 0) d.put("words", parseInt(text(w)));
        else {
            Matcher m = Pattern.compile("([\\d,.]+\\s*[km]?)\\s*words", Pattern.CASE_INSENSITIVE).matcher(all);
            if (m.find()) d.put("words", parseInt(m.group(1)));
        }
        Element desc = first(el, ".description-text", ".story-card__description", ".description", ".short_description", "span.description");
        if (desc != null) d.put("description", text(desc));
        Element sd = first(el, ".short_description", ".story-card__short-description");
        if (sd != null) d.put("short_description", text(sd));
        Element img = first(el, "img.story_image", ".story_image img", ".story-card__image img", "img.story-card__image",
                ".story_container__story_image img", "img[data-fullsize]", "img[src*='story']");
        if (img != null) {
            String src = imgSrc(img);
            if (!src.isEmpty()) d.put("cover_url", bestCoverUrl(resolve(pageUrl, src)));
        }
        Element lk = first(el, ".likes", "[class*='likes']", "[title*='like']");
        if (lk != null && parseInt(text(lk)) > 0) d.put("likes", parseInt(text(lk)));
        Element dk = first(el, ".dislikes", "[class*='dislikes']");
        if (dk != null && parseInt(text(dk)) > 0) d.put("dislikes", parseInt(text(dk)));
        Element vw = firstWithAttr(el, "title", Pattern.compile("views", Pattern.CASE_INSENSITIVE));
        if (vw != null) d.put("views", parseInt(vw.attr("title")));
        Elements chs = el.select(".chapters li .chapter-title, ul.chapters .chapter_link, a.chapter-title, .chapter-title");
        if (!chs.isEmpty()) {
            List<Object> titles = new ArrayList<>();
            for (Element c : chs) if (!text(c).isEmpty()) titles.add(text(c));
            if (!titles.isEmpty()) { d.put("chapter_titles", titles); d.put("chapters", (long) titles.size()); }
        } else {
            Matcher m = Pattern.compile("(\\d+)\\s+chapters?", Pattern.CASE_INSENSITIVE).matcher(all);
            if (m.find()) d.put("chapters", Long.parseLong(m.group(1)));
        }
        Elements times = el.select("[data-time]");
        if (!times.isEmpty()) {
            List<Long> stamps = new ArrayList<>();
            for (Element x : times) if (x.attr("data-time").matches("\\d+")) stamps.add(Long.parseLong(x.attr("data-time")));
            Collections.sort(stamps);
            if (!stamps.isEmpty()) {
                d.put("published", Util.isoUtc(stamps.get(0)));
                d.put("updated", Util.isoUtc(stamps.get(stamps.size() - 1)));
            }
        } else {
            Element pub = first(el, ".date_approved", ".published", "[class*='publish']");
            if (pub != null) {
                Matcher m = Pattern.compile("\\d{4}-\\d{2}-\\d{2}").matcher(text(pub));
                if (m.find()) d.put("published", m.group());
            }
        }
        return d;
    }

    static final Pattern USER_LINK = Pattern.compile("/user/\\d+");

    /** First element (self or descendant, document order) whose attribute matches {@code p}; links only for href. */
    static Element firstWithAttr(Element root, String attr, Pattern p) {
        for (Element e : root.select("[" + attr + "]")) {
            if (attr.equals("href") && !e.tagName().equals("a")) continue;
            if (p.matcher(e.attr(attr)).find()) return e;
        }
        return null;
    }

    private static void addOnce(List<Object> l, String v) { if (!l.contains(v)) l.add(v); }

    static String meta(Document s, String prop) {
        Element m = s.selectFirst("meta[property=" + prop + "]");
        if (m == null) m = s.selectFirst("meta[name=" + prop + "]");
        return m == null ? "" : m.attr("content").trim();
    }

    public static Map<String, Object> parseStoryPage(String html, String pageUrl) {
        Document s = soup(html, pageUrl);
        Element box = first(s, ".story_content_box", "article.story_container", "#story_container", ".story-page", "main");
        Map<String, Object> d = extractStoryFields(box != null ? box : s, pageUrl);
        if (Json.str(d, "title").isEmpty()) {
            String og = meta(s, "og:title");
            d.put("title", og.isEmpty() ? pageTitle(s) : og);
        }
        if (Json.str(d, "cover_url").isEmpty() && !meta(s, "og:image").isEmpty()) d.put("cover_url", bestCoverUrl(resolve(pageUrl, meta(s, "og:image"))));
        if (Json.str(d, "description").isEmpty() && !meta(s, "og:description").isEmpty()) d.put("description", meta(s, "og:description"));
        for (Element sc : s.select("script[type=application/ld+json]")) {
            try {
                Object j = Json.parse(sc.data());
                if (j instanceof Map) {
                    @SuppressWarnings("unchecked") Map<String, Object> jm = (Map<String, Object>) j;
                    if (!d.containsKey("published")) d.put("published", Json.str(jm, "datePublished"));
                    if (!Json.str(jm, "dateModified").isEmpty()) d.put("updated", Json.str(jm, "dateModified"));
                    Map<String, Object> au = Json.obj(jm, "author");
                    if (au != null && Json.str(d, "author").isEmpty()) d.put("author", Json.str(au, "name"));
                }
            } catch (Exception ignored) {
            }
        }
        String cu = Json.str(d, "cover_url");
        if (cu.endsWith("/logo.png") || cu.endsWith("favicon.ico")) d.remove("cover_url");
        return d;
    }

    // ------------------------------------------------------------- export
    /** Fimfiction's HTML export: title, author, chapter list (keys as the desktop parse_export). */
    public static Map<String, Object> parseExport(String html) {
        Document s = Jsoup.parse(html);
        Map<String, Object> info = new LinkedHashMap<>();
        info.put("title", "");
        info.put("author", "");
        Element head = s.selectFirst("header");
        if (head != null) {
            Element h1 = head.selectFirst("h1");
            info.put("title", text(h1));
            Element h2 = head.selectFirst("h2");
            if (h2 != null) {
                Element a = h2.selectFirst("a");
                info.put("author", a != null ? text(a) : text(h2).replaceFirst("(?i)^by\\s+", ""));
                if (a != null) info.put("author_url", a.attr("href"));
            }
            Element a = h1 != null ? h1.selectFirst("a") : null;
            if (a != null) info.put("url", a.attr("href"));
        }
        if (Json.str(info, "title").isEmpty()) info.put("title", s.title().trim());
        List<Object> chapters = new ArrayList<>();
        Elements arts = s.select("article.chapter");
        if (arts.isEmpty()) arts = s.select("article");
        for (Element art : arts) {
            Element hdr = art.selectFirst("header");
            Element h = (hdr != null ? hdr : art).selectFirst("h1, h2, h3");
            String t = h != null ? text(h).replaceFirst("^\\d+\\.\\s+", "") : "";
            chapters.add(t.isEmpty() ? "Chapter " + (chapters.size() + 1) : t);
        }
        if (chapters.isEmpty()) {
            Element body = s.body();
            Elements hs = body.select("h1");
            List<Element> list = new ArrayList<>(hs);
            if (head != null && !list.isEmpty()) list.remove(0);
            for (Element h : list) chapters.add(text(h));
            if (chapters.isEmpty()) for (Element h : body.select("h2")) chapters.add(text(h));
        }
        info.put("chapters", chapters);
        Element desc = s.selectFirst("section.description, .description, .story-description, header details, body > details");
        if (desc != null) info.put("description", text(desc));
        Element cov = s.selectFirst("img.cover, header img");
        if (cov != null && cov.attr("src").startsWith("http")) info.put("cover_url", bestCoverUrl(cov.attr("src")));
        Element tm = s.selectFirst("header time[datetime]");
        if (tm != null) info.put("published", tm.attr("datetime").substring(0, Math.min(19, tm.attr("datetime").length())));
        return info;
    }

    private static int count(String hay, String needle) {
        int n = 0, i = 0;
        while ((i = hay.indexOf(needle, i)) >= 0) { n++; i += needle.length(); }
        return n;
    }

    /** Strict validation of a downloaded HTML export; returns null when it is OK, else the reason. */
    public static String validateExport(byte[] data, long expectedLen, int expectedChapters, String contentType) {
        if (expectedLen >= 0 && data.length != expectedLen)
            return "incomplete download: received " + data.length + " of " + expectedLen + " bytes";
        String ct = contentType == null ? "" : contentType.toLowerCase(Locale.ROOT);
        if (!ct.isEmpty() && !ct.contains("html") && !ct.contains("octet-stream")) return "unexpected content type '" + contentType + "'";
        java.nio.charset.CharsetDecoder dec = Util.UTF8.newDecoder();
        String text;
        try {
            text = dec.decode(java.nio.ByteBuffer.wrap(data)).toString();
        } catch (java.nio.charset.CharacterCodingException e) {
            // a cut inside a multi-byte sequence at the very end is a strong truncation signal
            int bad = firstInvalidUtf8(data);
            if (bad >= data.length - 4) return "incomplete download: truncated inside a UTF-8 sequence";
            text = new String(data, Util.UTF8);
        }
        String problem = detectProblemPage(text, 200);
        if (problem != null) return "server returned a " + problem.replace("_", " ") + " page instead of the story";
        if (data.length < 200) return "response too small (" + data.length + " bytes)";
        String low = text.toLowerCase(Locale.ROOT);
        String head = low.substring(0, Math.min(2000, low.length())).replaceFirst("^[\uFEFF \r\n\t]+", "");
        if (!(head.startsWith("<!doctype html") || head.startsWith("<html") || head.startsWith("<?xml"))) return "not an HTML document";
        String tail = low.substring(Math.max(0, low.length() - 512)).replaceAll("\\s+$", "");
        if (!tail.endsWith("</html>")) return "incomplete download: document is not terminated by </html>";
        if (count(low, "<body") != 1 || !low.contains("</body>")) return "malformed HTML: body element missing or duplicated";
        int nArticles = count(low, "<article");
        if (nArticles > 0 && count(low, "</article>") != nArticles) return "incomplete download: unbalanced chapter elements";
        if (expectedChapters > 0 && nArticles > 0 && nArticles < expectedChapters)
            return "incomplete export: " + nArticles + " of " + expectedChapters + " chapters";
        if (nArticles == 0 && !low.contains("<h1") && !low.contains("<h2") && !low.contains("<p")) return "document contains no story text";
        return null;
    }

    static int firstInvalidUtf8(byte[] d) {
        int i = 0;
        while (i < d.length) {
            int b = d[i] & 0xff, n;
            if (b < 0x80) n = 0;
            else if ((b & 0xe0) == 0xc0) n = 1;
            else if ((b & 0xf0) == 0xe0) n = 2;
            else if ((b & 0xf8) == 0xf0) n = 3;
            else return i;
            if (i + n >= d.length) return i;
            for (int k = 1; k <= n; k++) if ((d[i + k] & 0xc0) != 0x80) return i;
            i += n + 1;
        }
        return d.length;
    }

    // ------------------------------------------------------------------ html
    static final Set<String> SAFE_TAGS = new HashSet<>(Arrays.asList("p", "br", "a", "b", "i", "u", "s", "strong", "em", "img",
            "blockquote", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "span", "div", "center", "hr", "sup", "sub", "small",
            "big", "pre", "code", "table", "tr", "td", "th", "tbody", "thead", "font"));
    static final Set<String> SAFE_ATTRS = new HashSet<>(Arrays.asList("href", "src", "alt", "title", "width", "height"));
    static final Set<String> BAD_TAGS = new HashSet<>(Arrays.asList("script", "style", "iframe", "object", "embed", "form", "input",
            "button", "noscript"));

    /** Keep formatting, links and images; drop scripts, styles and event handlers. */
    public static String sanitizeHtml(Element el, String baseUrl) {
        if (el == null) return "";
        return sanitizeHtml(el.outerHtml(), baseUrl);
    }

    public static String sanitizeHtml(String html, String baseUrl) {
        if (html == null || html.isEmpty()) return "";
        Document frag = Jsoup.parseBodyFragment(html, baseUrl == null ? "" : baseUrl);
        frag.outputSettings().prettyPrint(false);
        Element body = frag.body();
        for (Element bad : new ArrayList<>(body.getAllElements())) if (bad != body && BAD_TAGS.contains(bad.tagName())) bad.remove();
        for (Element t : new ArrayList<>(body.getAllElements())) {
            if (t == body || t.parent() == null) continue;
            if (!SAFE_TAGS.contains(t.tagName())) { t.unwrap(); continue; }
            List<String> names = new ArrayList<>();
            for (org.jsoup.nodes.Attribute at : t.attributes()) names.add(at.getKey());
            for (String n : names) {
                if (!SAFE_ATTRS.contains(n) && !(t.tagName().equals("img") && (n.equals("data-src") || n.equals("data-fullsize") || n.equals("data-original"))))
                    t.removeAttr(n);
            }
            for (String k : new String[]{"href", "src", "data-src"}) {
                String v = t.attr(k);
                if (!v.isEmpty()) {
                    String lv = v.trim().toLowerCase(Locale.ROOT);
                    if (lv.startsWith("javascript:") || lv.startsWith("data:text") || lv.startsWith("vbscript:")) t.removeAttr(k);
                    else if (!lv.startsWith("ffa-local:")) t.attr(k, resolve(baseUrl, v));
                }
            }
            if (t.tagName().equals("img") && t.attr("src").isEmpty() && !t.attr("data-src").isEmpty()) t.attr("src", t.attr("data-src"));
        }
        return body.html().trim();
    }

    /** Image URLs embedded in a description (Fimfiction, CDN and camo-proxied), emoticons excluded. */
    public static List<String> imageUrls(String html, String baseUrl) {
        List<String> out = new ArrayList<>();
        if (html == null || html.isEmpty()) return out;
        for (Element img : Jsoup.parseBodyFragment(html).select("img")) {
            String src = imgSrc(img);
            if (src.isEmpty()) continue;
            src = resolve(baseUrl, src);
            if (src.startsWith("http") && !out.contains(src) && !Pattern.compile("emoticon|smil(ey|ie)|/images/icons/", Pattern.CASE_INSENSITIVE).matcher(src).find())
                out.add(src);
        }
        return out;
    }

    static Element firstBbcode(Document s, String... selectors) {
        for (String sel : selectors) {
            try {
                Element el = s.selectFirst(sel);
                if (el != null && !text(el).isEmpty()) return el;
            } catch (Exception ignored) {
            }
        }
        return null;
    }

    static String styleUrl(Element el) {
        Matcher m = Pattern.compile("url\\(['\"]?([^'\")]+)").matcher(el.attr("style"));
        return m.find() ? m.group(1) : "";
    }

    /** True when an element sits inside a "Similar groups"-style box. */
    public static boolean inForeignBox(Element el) {
        Element p = el;
        for (int k = 0; k < 12; k++) {
            p = p.parent();
            if (p == null || p instanceof Document || p.tagName().equals("body")) return false;
            String ident = p.className() + " " + p.id();
            if (FOREIGN.matcher(ident).find()) return true;
            for (Element c : p.children()) {
                String tn = c.tagName();
                if (tn.equals("h1") || tn.equals("h2") || tn.equals("h3") || tn.equals("h4")) {
                    if (FOREIGN.matcher(text(c)).find()) return true;
                    break;      // BeautifulSoup find(..., recursive=False) looks at the first heading only
                }
            }
        }
        return false;
    }

    static String stripSuffix(String name) { return SITE_SUFFIX.matcher(name).replaceAll("").trim(); }

    static String noQuery(String url) {
        int i = url.indexOf('#');
        if (i >= 0) url = url.substring(0, i);
        i = url.indexOf('?');
        return i >= 0 ? url.substring(0, i) : url;
    }

    /** Group page: name, founder, description, icon, banner, stats, folder links, folder-list pages. */
    public static Map<String, Object> parseGroup(String html, String pageUrl) {
        Document s = soup(html, pageUrl);
        Matcher m = Pattern.compile("/group/(\\d+)").matcher(path(pageUrl));
        long gid = m.find() ? Long.parseLong(m.group(1)) : 0;
        Map<String, Object> g = new LinkedHashMap<>();
        g.put("id", gid);
        g.put("url", noQuery(pageUrl));
        String name = meta(s, "og:title");
        if (name.isEmpty()) name = s.title().trim();
        if (name.isEmpty()) {
            outer:
            for (String sel : new String[]{".group-name", ".group_name", ".group-header h1", "h1"})
                for (Element el : s.select(sel))
                    if (!inForeignBox(el) && !text(el).isEmpty()) { name = text(el); break outer; }
        }
        g.put("name", stripSuffix(name));
        Element canon = s.selectFirst("link[rel=canonical]");
        String cu = canon != null ? canon.attr("href") : meta(s, "og:url");
        Matcher cm = Pattern.compile("/group/(\\d+)").matcher(cu);
        g.put("canonical_id", cm.find() ? Long.parseLong(cm.group(1)) : gid);
        Element founder = null;
        for (Element lab : s.getElementsMatchingOwnText("(?i)Found(er|ed by)")) {
            Element par = lab;
            for (int k = 0; k < 4 && par != null; k++) {
                Element a = firstWithAttr(par, "href", USER_LINK);
                if (a != null) { founder = a; break; }
                par = par.parent();
            }
            if (founder != null) break;
        }
        if (founder != null) {
            g.put("founder", text(founder));
            g.put("founder_url", resolve(pageUrl, founder.attr("href")));
        }
        String raw = html.replace("\\/", "/");
        Matcher bm = Pattern.compile("(?:https?:)?//[\\w.-]*fimfiction\\.net/group-bg/[^\\s\"'()<>]*-" + gid + "-[A-Za-z0-9]+").matcher(raw);
        if (bm.find()) g.put("banner_url", resolve(pageUrl, bm.group()));
        Matcher im = Pattern.compile("(?:https?:)?//[\\w.-]*fimfiction\\.net/group/[^\\s\"'()<>/]*-" + gid + "-\\d+").matcher(raw);
        while (im.find()) {
            g.put("icon_url", resolve(pageUrl, im.group()));
            if (im.group().endsWith("-128") || im.group().endsWith("-256") || im.group().endsWith("-full")) break;
        }
        Pattern iconLocal = Pattern.compile("/group/[^/]*-" + gid + "-\\d+$");
        for (Element img : s.select("img")) {                 // local/mock hosts without the CDN domain
            if (inForeignBox(img)) continue;
            String src = resolve(pageUrl, imgSrc(img));
            if (src.contains("group-bg") && src.contains("-" + gid + "-")) { if (!g.containsKey("banner_url")) g.put("banner_url", src); }
            else if (iconLocal.matcher(src).find() && !g.containsKey("icon_url")) g.put("icon_url", src);
        }
        for (Element el : s.select("[style]")) {
            if (!el.attr("style").contains("url(")) continue;
            String u = resolve(pageUrl, styleUrl(el));
            if (u.contains("group-bg") && u.contains("-" + gid + "-") && !g.containsKey("banner_url")) g.put("banner_url", u);
        }
        if (!Json.str(g, "icon_url").isEmpty()) g.put("icon_url", Json.str(g, "icon_url").replaceAll("-(32|64)$", "-128"));
        Element desc = firstBbcode(s, ".group-description", ".group_description", ".group-about", "#group_description",
                ".description .bbcode", ".bbcode", ".description");
        g.put("description_html", sanitizeHtml(desc, pageUrl));
        Map<String, Object> stats = new LinkedHashMap<>();
        String txt = text(s.body() != null ? s.body() : s);
        String[][] pats = {{"members", "([\\d,]+)\\s+members?"}, {"stories", "([\\d,]+)\\s+stor(?:y|ies)"}, {"folders", "([\\d,]+)\\s+folders?"}};
        for (String[] kp : pats) {
            Matcher mm = Pattern.compile(kp[1], Pattern.CASE_INSENSITIVE).matcher(txt);
            if (mm.find()) stats.put(kp[0], parseInt(mm.group(1)));
        }
        g.put("stats", stats);
        List<Object> folders = new ArrayList<>();
        Map<Long, Map<String, Object>> seen = new LinkedHashMap<>();
        for (Element a : s.select("a[href]")) {
            String full = resolve(pageUrl, a.attr("href"));
            Matcher fm = GROUP_FOLDER.matcher(path(full));
            if (!fm.find() || Long.parseLong(fm.group(1)) != gid || inForeignBox(a)) continue;
            long fid = Long.parseLong(fm.group(2));
            String nm = text(a);
            if (seen.containsKey(fid)) {
                if (!nm.isEmpty() && Json.str(seen.get(fid), "name").isEmpty()) seen.get(fid).put("name", nm);
                continue;
            }
            Map<String, Object> f = Json.map("id", fid, "name", nm, "url", noQuery(full));
            seen.put(fid, f);
            folders.add(f);
        }
        g.put("folders", folders);
        LinkedHashSet<String> pages = new LinkedHashSet<>();
        String myHost = hostPort(pageUrl);
        Pattern foldersPage = Pattern.compile("^/group/" + gid + "(?:/[^/]+)?/folders/?$");
        for (Element a : s.select("a[href]")) {
            String full = resolve(pageUrl, a.attr("href"));
            String h = hostPort(full);
            if (!h.isEmpty() && !h.equals(myHost)) continue;
            String p = path(full);
            boolean pageParam = false;
            for (String[] kv : parseQs(query(full))) if (PAGE_PARAM.matcher(kv[0]).matches()) pageParam = true;
            Matcher gm = GROUP.matcher(p);
            if (foldersPage.matcher(p).find() || (gm.find() && Long.parseLong(gm.group(1)) == gid && pageParam)) {
                int hash = full.indexOf('#');
                pages.add(hash >= 0 ? full.substring(0, hash) : full);
            }
        }
        pages.addAll(findPagination(s, pageUrl));
        g.put("pages", new ArrayList<Object>(pages));
        return g;
    }

    /** Folder page: name, description (without a repeated title), its images, and links to child folders of the same group. */
    public static Map<String, Object> parseFolderMeta(String html, String pageUrl) {
        Document s = soup(html, pageUrl);
        String name = meta(s, "og:title");
        if (name.isEmpty()) name = pageTitle(s);
        name = stripSuffix(name);
        Map<String, Object> d = new LinkedHashMap<>();
        d.put("name", name);
        Element desc = firstBbcode(s, ".folder-description", ".folder_description", ".group-folder-description",
                ".folder-header .bbcode", ".folder .description", ".description .bbcode");
        if (desc != null) {
            Element firstChild = desc.children().isEmpty() ? null : desc.child(0);
            if (firstChild != null && text(firstChild).trim().equalsIgnoreCase(name)) firstChild.remove();
        }
        String dh = sanitizeHtml(desc, pageUrl);
        d.put("description_html", dh);
        d.put("images", new ArrayList<Object>(imageUrls(dh, pageUrl)));
        Element hdr = s.selectFirst(".folder-header, .folder_info, .folder-stats");
        String ht = text(hdr != null ? hdr : s);
        Matcher m = Pattern.compile("([\\d,]+)\\s+stor(?:y|ies)", Pattern.CASE_INSENSITIVE).matcher(ht.substring(0, Math.min(3000, ht.length())));
        if (m.find()) d.put("story_total", parseInt(m.group(1)));
        Matcher pm = GROUP_FOLDER.matcher(path(pageUrl));
        long gid = 0, me = 0;
        if (pm.find()) { gid = Long.parseLong(pm.group(1)); me = Long.parseLong(pm.group(2)); }
        List<Object> subs = new ArrayList<>();
        Set<Long> seen = new HashSet<>();
        for (Element a : s.select("a[href]")) {
            String full = resolve(pageUrl, a.attr("href"));
            Matcher fm = GROUP_FOLDER.matcher(path(full));
            if (!fm.find() || Long.parseLong(fm.group(1)) != gid || Long.parseLong(fm.group(2)) == me || inForeignBox(a)) continue;
            long fid = Long.parseLong(fm.group(2));
            if (!seen.add(fid)) continue;
            subs.add(Json.map("id", fid, "name", text(a), "url", noQuery(full)));
        }
        d.put("subfolders", subs);
        return d;
    }

    public static Map<String, Object> parseAuthor(String html, String pageUrl, long uid) {
        Document s = soup(html, pageUrl);
        String name = meta(s, "og:title");
        if (name.isEmpty()) name = pageTitle(s);
        name = stripSuffix(name).replaceFirst("^(User|Profile)\\s*[:\\-]\\s*", "").trim();
        Map<String, Object> a = new LinkedHashMap<>();
        a.put("id", uid);
        a.put("name", name);
        String raw = html.replace("\\/", "/");
        Matcher mm = Pattern.compile("(?:https?:)?//[\\w.-]*fimfiction\\.net/user/[^\\s\"'()<>/]*-" + uid + "-(?:256|512|128|full)").matcher(raw);
        if (mm.find()) a.put("avatar_url", resolve(pageUrl, mm.group()));
        else {
            Pattern p = Pattern.compile("/(user|avatars?)/[^/]*-?" + uid + "-");
            for (Element img : s.select("img")) {
                String src = resolve(pageUrl, imgSrc(img));
                if (p.matcher(src).find()) { a.put("avatar_url", src); break; }
            }
        }
        Element bio = firstBbcode(s, ".user-bio", ".bio", ".user-page-header .bbcode", ".user_description", ".bbcode");
        a.put("description_html", sanitizeHtml(bio, pageUrl));
        return a;
    }

    /** Nodes helper used by the EPUB writer. */
    static List<Node> children(Element e) { return new ArrayList<>(e.childNodes()); }
}
