package net.fag.core;

import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Stage 1 of archiving: indexing (port of FolderIndexer / AuthorIndexer / GroupIndexer in app/downloader/engine.py).
 * Nothing is downloaded here except group/author artwork; every discovered story is recorded in the library catalog
 * and in the folder it was found in. Progress is checkpointed through {@link Cursor} so a killed process resumes.
 */
public class Indexer {
    public static final int MAX_PAGES = 500;

    public interface Cursor {
        Map<String, Object> load();

        void save(Map<String, Object> cursor);
    }

    public interface Progress {
        void update(String message, int pages, int found);
    }

    public static class Result {
        public String title = "";
        public long folderId = -1, groupId, authorId;
        public final List<Long> storyIds = new ArrayList<>();
        public final List<String> pages = new ArrayList<>();
        public final List<Long> folderIds = new ArrayList<>();
        public final List<String> failedFolders = new ArrayList<>();
        public boolean complete = true;
    }

    interface Accept { boolean ok(Map<String, Object> story); }

    interface FolderMeta { void on(long localFolderId, Map<String, Object> meta, String pageUrl) throws IOException; }

    final LibraryStore lib;
    final Http http;

    public Indexer(LibraryStore lib, Http http) {
        this.lib = lib;
        this.http = http;
    }

    // ---------------------------------------------------------------- folder
    /** Breadth-first crawl of a listing's pagination links (any listing: group folder, author stories, bookshelf). */
    public Result indexListing(String url, Cancel cancel, Cursor cursor, Progress progress, Accept accept, String kind, String title,
                               FolderMeta onMeta, long fixedFolderId) throws IOException {
        Result res = new Result();
        Map<String, Object> cur = cursor != null ? cursor.load() : null;
        if (cur == null) cur = new LinkedHashMap<>();
        List<String> pending = new ArrayList<>(Json.strs(cur, "pending"));
        if (pending.isEmpty() && !Json.bool(cur, "finished")) pending.add(url);
        List<String> visited = new ArrayList<>(Json.strs(cur, "visited"));
        Set<String> visitedNorm = new HashSet<>();
        for (String v : visited) visitedNorm.add(Parser.normalizeUrl(v));
        List<Long> found = new ArrayList<>(Json.longs(cur, "found"));
        Set<Long> foundSet = new HashSet<>(found);
        String ttl = Json.str(cur, "title");
        res.folderId = fixedFolderId > 0 ? fixedFolderId : cur.containsKey("folder_id") ? Json.lng(cur, "folder_id") : -1;
        Set<String> fingerprints = new HashSet<>();
        boolean metaDone = Json.bool(cur, "meta_done");
        while (!pending.isEmpty()) {
            if (cancel != null) cancel.check();
            String page = pending.remove(0);
            String norm = Parser.normalizeUrl(page);
            if (visitedNorm.contains(norm)) continue;
            if (visited.size() >= MAX_PAGES) break;
            String[] fin = new String[1];
            String text = http.getText(page, cancel, fin);
            visited.add(page);
            visitedNorm.add(norm);
            visitedNorm.add(Parser.normalizeUrl(fin[0]));
            Parser.Listing data = Parser.parseListing(text, fin[0]);
            StringBuilder fp = new StringBuilder();
            for (Map<String, Object> s : data.stories) fp.append(Json.lng(s, "id")).append(',');
            if (fp.length() > 0 && !fingerprints.add(fp.toString())) continue;    // same content under another URL
            if (ttl.isEmpty()) ttl = data.title;
            if (res.folderId < 0) res.folderId = lib.ensureFolder(url, title != null && !title.isEmpty() ? title : ttl.isEmpty() ? "Imported folder" : ttl, kind);
            if (!metaDone) {
                Map<String, Object> fm = Parser.parseFolderMeta(text, fin[0]);
                if (onMeta != null) onMeta.on(res.folderId, fm, fin[0]);
                else lib.updateFolder(res.folderId, Json.map("description_html", Json.str(fm, "description_html")));
                metaDone = true;
            }
            List<Long> newIds = new ArrayList<>();
            for (Map<String, Object> s : data.stories) {
                long sid = Json.lng(s, "id");
                if (foundSet.contains(sid) || (accept != null && !accept.ok(s))) continue;
                Map<String, Object> meta = new LinkedHashMap<>(s);
                meta.remove("id");
                meta.put("date_checked", Util.nowIso());
                lib.upsertStory(sid, meta, false);
                found.add(sid);
                foundSet.add(sid);
                newIds.add(sid);
            }
            if (!newIds.isEmpty()) lib.addToFolder(res.folderId, newIds);
            for (String p : data.pages) if (!visitedNorm.contains(Parser.normalizeUrl(p)) && !pending.contains(p)) pending.add(p);
            lib.save();
            if (cursor != null)
                cursor.save(Json.map("pending", new ArrayList<Object>(pending), "visited", new ArrayList<Object>(visited),
                        "found", new ArrayList<Object>(found), "title", ttl, "folder_id", res.folderId, "meta_done", metaDone));
            if (progress != null) progress.update(fin[0], visited.size(), found.size());
        }
        if (cursor != null)
            cursor.save(Json.map("pending", new ArrayList<Object>(), "visited", new ArrayList<Object>(visited), "found", new ArrayList<Object>(found),
                    "title", ttl, "folder_id", res.folderId, "meta_done", metaDone, "finished", true));
        res.title = ttl;
        res.storyIds.addAll(found);
        res.pages.addAll(visited);
        return res;
    }

    // ---------------------------------------------------------------- images
    /** Download an image once into stories/&lt;relDir&gt;/img-&lt;sha1-16&gt;.&lt;ext&gt;; returns the relative path or "". */
    public String cacheImage(String url, String relDir, Cancel cancel) throws FetchError.Cancelled {
        if (url == null || !url.startsWith("http")) return "";
        String h = Util.sha1(url).substring(0, 16);
        File dir = new File(lib.storiesDir, relDir);
        File[] hit = dir.listFiles();
        if (hit != null) for (File f : hit) if (f.getName().startsWith("img-" + h + ".")) return relDir + "/" + f.getName();
        try {
            Http.Response r = http.get(url, cancel, true);
            String ext = Util.imageExt(r.body);
            if (ext.isEmpty()) return "";
            String rel = relDir + "/img-" + h + ext;
            Util.atomicWrite(new File(lib.storiesDir, rel), r.body);
            return rel;
        } catch (FetchError.Cancelled c) {
            throw c;
        } catch (IOException e) {
            return "";
        }
    }

    /** Cache every embedded image; images point to "ffa-local:&lt;path&gt;" and keep the original URL in data-original. */
    public String localize(String html, String relDir, Cancel cancel, List<String> cached) throws FetchError.Cancelled {
        if (html == null || html.isEmpty()) return html == null ? "" : html;
        Document d = Jsoup.parseBodyFragment(html);
        d.outputSettings().prettyPrint(false);
        for (Element img : d.select("img")) {
            String src = img.hasAttr("data-original") ? img.attr("data-original") : img.attr("src");
            String loc = cacheImage(src, relDir, cancel);
            img.attr("data-original", src);
            if (!loc.isEmpty()) {
                img.attr("src", "ffa-local:" + loc);
                if (cached != null) cached.add(loc);
            }
        }
        return d.body().html();
    }

    // ---------------------------------------------------------------- author
    /** Every story authored by one user (stable user id), all pages; favourites / other authors' stories are skipped. */
    public Result indexAuthor(String url, Cancel cancel, Cursor cursor, Progress progress) throws IOException {
        Matcher m = Pattern.compile("/user/(\\d+)").matcher(Parser.path(url));
        if (!m.find()) throw new FetchError("invalid", "not a Fimfiction user URL: " + url);
        final long uid = Long.parseLong(m.group(1));
        String[] fin = new String[1];
        String text = http.getText(http.baseUrl() + "/user/" + uid, cancel, fin);
        Matcher fm = Pattern.compile("/user/(\\d+)/([^/?#]+)").matcher(Parser.path(fin[0]));
        String slug;
        if (fm.find() && Long.parseLong(fm.group(1)) == uid) slug = fm.group(2);
        else {
            Matcher pm = Pattern.compile("/user/" + uid + "/([^/\"'?#<>]+)").matcher(text);
            slug = pm.find() ? pm.group(1) : "user";
        }
        Map<String, Object> a = Parser.parseAuthor(text, fin[0], uid);
        String rel = "_authors/" + uid;
        a.put("avatar_path", cacheImage(Json.str(a, "avatar_url"), rel, cancel));
        a.put("url", http.baseUrl() + "/user/" + uid + "/" + slug);
        a.put("date_indexed", Util.nowIso());
        lib.upsertAuthor(uid, a);
        String name = Json.str(a, "name").isEmpty() ? slug : Json.str(a, "name");
        Accept mine = new Accept() {
            public boolean ok(Map<String, Object> s) {
                Matcher am = Pattern.compile("/user/(\\d+)").matcher(Json.str(s, "author_url"));
                return !am.find() || Long.parseLong(am.group(1)) == uid;
            }
        };
        Result res = indexListing(Json.str(a, "url") + "/stories", cancel, cursor, progress, mine, "author", name, null, -1);
        lib.updateFolder(res.folderId, Json.map("name", name, "author_id", uid, "kind", "author"));
        lib.save();
        res.title = name;
        res.authorId = uid;
        res.folderIds.add(res.folderId);
        return res;
    }

    // ----------------------------------------------------------------- group
    /**
     * A whole group: the group page (identity verified: requested id == page id == canonical id), every folder-list
     * page (pagination links found on the page), every folder recursively with its sub-folders, each folder's stories.
     * With {@code onlyFolder} > 0 only that folder (and its sub-folders) is indexed, under its real group.
     */
    public Result indexGroup(String url, long onlyFolder, String onlyFolderUrl, Cancel cancel, Cursor cursor, Progress progress) throws IOException {
        String p = Parser.path(url);
        Matcher want = Parser.GROUP.matcher(p);
        Matcher wantF = Parser.GROUP_FOLDER.matcher(p);
        long wantGid = want.find() ? Long.parseLong(want.group(1)) : wantF.find() ? Long.parseLong(wantF.group(1)) : 0;
        final Map<String, Object> cur = cursor != null && cursor.load() != null ? cursor.load() : new LinkedHashMap<String, Object>();
        String groupUrl = wantGid > 0 ? http.baseUrl() + "/group/" + wantGid : url;
        String[] fin = new String[1];
        String text = http.getText(groupUrl, cancel, fin);
        Map<String, Object> g = Parser.parseGroup(text, fin[0]);
        long gid = Json.lng(g, "id");
        long canon = g.containsKey("canonical_id") ? Json.lng(g, "canonical_id") : gid;
        if (wantGid == 0 || gid != wantGid || canon != wantGid)
            throw new FetchError("invalid", "requested group " + wantGid + " but the page is group " + gid + " (canonical " + canon + ") - not accepted");
        Map<Long, Map<String, Object>> top = new LinkedHashMap<>();
        for (Map<String, Object> f : Json.objs(g, "folders")) top.put(Json.lng(f, "id"), f);
        Set<String> seen = new HashSet<>();
        seen.add(Parser.normalizeUrl(fin[0]));
        List<String> pending = new ArrayList<>(Json.strs(g, "pages"));
        while (!pending.isEmpty()) {                       // every folder-list page of the group
            String pg = pending.remove(0);
            String n = Parser.normalizeUrl(pg);
            if (seen.contains(n) || seen.size() > 200) continue;
            seen.add(n);
            String t2;
            String[] f2 = new String[1];
            try {
                t2 = http.getText(pg, cancel, f2);
            } catch (FetchError.Cancelled c) {
                throw c;
            } catch (FetchError e) {
                continue;
            }
            Map<String, Object> g2 = Parser.parseGroup(t2, f2[0]);
            if (Json.lng(g2, "id") != gid) continue;
            for (Map<String, Object> f : Json.objs(g2, "folders")) if (!top.containsKey(Json.lng(f, "id"))) top.put(Json.lng(f, "id"), f);
            for (String q : Json.strs(g2, "pages")) if (!seen.contains(Parser.normalizeUrl(q))) pending.add(q);
            for (String k : new String[]{"description_html", "icon_url", "banner_url", "founder", "founder_url"})
                if (Json.str(g, k).isEmpty() && !Json.str(g2, k).isEmpty()) g.put(k, g2.get(k));
        }
        if (progress != null) progress.update("Group: " + Json.str(g, "name"), 0, 0);
        final String rel = "_groups/" + gid;
        g.put("icon_path", cacheImage(Json.str(g, "icon_url"), rel, cancel));
        g.put("banner_path", cacheImage(Json.str(g, "banner_url"), rel, cancel));
        g.put("description_html", localize(Json.str(g, "description_html"), rel, cancel, null));
        g.put("date_indexed", Util.nowIso());
        lib.upsertGroup(gid, g);
        lib.save();

        // recursive folder walk: (fimfiction folder id, parent fimfiction folder id)
        List<long[]> queue = new ArrayList<>();
        final Map<Long, String> names = new HashMap<>(), urls = new HashMap<>();
        for (Map.Entry<Long, Map<String, Object>> e : top.entrySet()) {
            names.put(e.getKey(), Json.str(e.getValue(), "name"));
            urls.put(e.getKey(), Json.str(e.getValue(), "url"));
        }
        Map<Long, Long> knownLocal = new HashMap<>();
        Map<Long, Long> knownParentFf = new HashMap<>();
        for (Map<String, Object> f : lib.groupFolders(gid)) {
            knownLocal.put(Json.lng(f, "ff_folder_id"), Json.lng(f, "id"));
            Map<String, Object> pf = f.get("parent_id") == null ? null : lib.folder(Json.lng(f, "parent_id"));
            if (pf != null) knownParentFf.put(Json.lng(f, "ff_folder_id"), Json.lng(pf, "ff_folder_id"));
        }
        if (onlyFolder > 0) {
            Long par = knownParentFf.get(onlyFolder);
            queue.add(new long[]{onlyFolder, par == null ? -1 : par});
            if (!urls.containsKey(onlyFolder))
                urls.put(onlyFolder, onlyFolderUrl != null && !onlyFolderUrl.isEmpty() ? Parser.noQuery(onlyFolderUrl) : http.baseUrl() + "/group/" + gid + "/folder/" + onlyFolder);
        } else {
            for (long fid : top.keySet()) queue.add(new long[]{fid, -1});
        }
        Set<Long> visited = new LinkedHashSet<>();
        Map<Long, Long> localOf = new HashMap<>(knownLocal);
        Set<Long> done = new HashSet<>(Json.longs(cur, "done"));
        LinkedHashSet<Long> allStories = new LinkedHashSet<>(Json.longs(cur, "stories"));
        Result res = new Result();
        res.groupId = gid;
        res.title = Json.str(g, "name");
        while (!queue.isEmpty()) {
            long[] item = queue.remove(0);
            final long ffid = item[0];
            long parent = item[1];
            if (!visited.add(ffid)) continue;
            String fname = names.get(ffid);
            final long local = lib.ensureGroupFolder(gid, ffid, urls.get(ffid), fname == null || fname.isEmpty() ? "Folder " + ffid : fname);
            localOf.put(ffid, local);
            Map<String, Object> upd = Json.map("group_id", gid, "ff_folder_id", ffid, "removed", 0L);
            if (fname != null && !fname.isEmpty()) upd.put("name", fname);
            lib.updateFolder(local, upd);
            if (parent >= 0 && localOf.containsKey(parent)) lib.setFolderParent(local, localOf.get(parent));
            final Map<String, Object> metaBox = new LinkedHashMap<>();
            final Cancel cc = cancel;
            FolderMeta onMeta = new FolderMeta() {
                public void on(long lf, Map<String, Object> fm, String pageUrl) throws IOException {
                    metaBox.putAll(fm);
                    String nm = names.get(ffid);
                    if ((nm == null || nm.isEmpty()) && !Json.str(fm, "name").isEmpty()) lib.updateFolder(lf, Json.map("name", Json.str(fm, "name")));
                    List<String> cached = new ArrayList<>();
                    String html = localize(Json.str(fm, "description_html"), rel, cc, cached);
                    Map<String, Object> up = Json.map("description_html", html);
                    if (fm.get("story_total") != null) up.put("story_total", fm.get("story_total"));
                    List<String> imgs = Json.strs(fm, "images");
                    if (!imgs.isEmpty()) {
                        up.put("image_url", imgs.get(0));
                        up.put("image_path", cached.isEmpty() ? "" : cached.get(0));
                    }
                    lib.updateFolder(lf, up);
                }
            };
            try {
                if (done.contains(ffid)) {
                    // already indexed before an interruption: only its sub-folders are needed
                    String[] f3 = new String[1];
                    String t3 = http.getText(urls.get(ffid), cancel, f3);
                    onMeta.on(local, Parser.parseFolderMeta(t3, f3[0]), f3[0]);
                } else {
                    final int already = allStories.size();
                    Result fr = indexListing(urls.get(ffid), cancel, null, progress == null ? null : new Progress() {
                        public void update(String msg, int pages, int found) { progress.update(msg, pages, already + found); }
                    }, null, "fimfiction", fname, onMeta, local);
                    allStories.addAll(fr.storyIds);
                }
            } catch (FetchError e) {
                if (e instanceof FetchError.Cancelled || e.needsBrowser()) throw e;
                res.failedFolders.add((fname == null || fname.isEmpty() ? "Folder " + ffid : fname) + ": " + e.userMessage());
                if ("not_found".equals(e.code) || "unavailable".equals(e.code)) lib.updateFolder(local, Json.map("removed", 1L));
                continue;
            }
            for (Map<String, Object> sub : Json.objs(metaBox, "subfolders")) {
                long sid = Json.lng(sub, "id");
                if (!visited.contains(sid) && !top.containsKey(sid)) {      // siblings in a sidebar are not children
                    if (!names.containsKey(sid)) names.put(sid, Json.str(sub, "name"));
                    if (!urls.containsKey(sid)) urls.put(sid, Json.str(sub, "url"));
                    queue.add(new long[]{sid, ffid});
                }
            }
            done.add(ffid);
            lib.save();
            if (cursor != null) cursor.save(Json.map("done", new ArrayList<Object>(done), "stories", new ArrayList<Object>(allStories)));
            if (progress != null) progress.update("Folder: " + Json.str(lib.folder(local), "name"), visited.size(), allStories.size());
        }
        if (onlyFolder <= 0) {
            for (Map.Entry<Long, Long> e : knownLocal.entrySet())
                if (e.getKey() > 0 && !visited.contains(e.getKey())) lib.updateFolder(e.getValue(), Json.map("removed", 1L));
        }
        Map<String, Object> stats = Json.obj(g, "stats");
        stats = stats == null ? new LinkedHashMap<String, Object>() : new LinkedHashMap<>(stats);
        stats.put("folders", (long) lib.groupFolders(gid).size());
        lib.upsertGroup(gid, Json.map("stats", stats));
        lib.save();
        for (long ff : visited) if (localOf.containsKey(ff)) res.folderIds.add(localOf.get(ff));
        res.storyIds.addAll(allStories);
        res.complete = res.failedFolders.isEmpty();
        if (onlyFolder > 0 && localOf.containsKey(onlyFolder)) res.folderId = localOf.get(onlyFolder);
        return res;
    }
}
