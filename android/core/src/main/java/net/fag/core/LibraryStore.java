package net.fag.core;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * The on-device library: a fag-archive v1 directory (docs/ARCHIVE_FORMAT.md).
 *
 * <pre>
 * root/library.json            stories (archived), folders, memberships, groups, authors, reading, bookmarks
 * root/library.js              the same data for file:// readers (written with library.json)
 * root/stories/&lt;dir&gt;/story.html, cover.*, metadata.json
 * root/stories/_groups/&lt;gid&gt;/img-*, root/stories/_authors/&lt;uid&gt;/img-*
 * root/.fag/catalog.json       Android-only: indexed but not yet archived stories, full folder memberships, states
 * </pre>
 *
 * Every file is written atomically (temp file + fsync + rename). Each archived story also has its own
 * metadata.json, so if library.json is ever lost or damaged the library is rebuilt from the story folders.
 * A story that belongs to several folders is stored once; folders only list its id.
 */
public class LibraryStore {
    public static final String FORMAT = "fag-archive";
    public static final int VERSION = 1;
    public static final List<String> STORY_KEYS = Arrays.asList("id", "title", "author", "author_url", "url", "description",
            "short_description", "rating", "tags", "genres", "characters", "series", "warnings", "words", "chapters",
            "chapter_titles", "published", "updated", "status", "likes", "dislikes", "views", "cover_url", "cover_path",
            "local_dir", "html_path", "file_size", "date_downloaded", "source", "favourite");
    public static final List<String> FOLDER_KEYS = Arrays.asList("id", "name", "kind", "source_url", "parent_id", "group_id",
            "ff_folder_id", "author_id", "description_html", "image_url", "image_path", "removed", "position");

    public interface Listener { void libraryChanged(); }

    public final File root, storiesDir, privDir;
    final Map<Long, Map<String, Object>> stories = new LinkedHashMap<>();
    final Map<Long, Map<String, Object>> folders = new LinkedHashMap<>();
    final Map<Long, List<Long>> members = new LinkedHashMap<>();
    final Map<Long, Map<String, Object>> groups = new LinkedHashMap<>();
    final Map<Long, Map<String, Object>> authors = new LinkedHashMap<>();
    /** Per-story download state: {state, error, tags_excluded}. */
    final Map<Long, Map<String, Object>> states = new LinkedHashMap<>();
    private final List<Listener> listeners = new CopyOnWriteArrayList<>();
    private boolean dirty;
    public final List<String> loadWarnings = new ArrayList<>();

    public LibraryStore(File root) {
        this.root = root;
        this.storiesDir = new File(root, "stories");
        this.privDir = new File(root, ".fag");
        storiesDir.mkdirs();
        privDir.mkdirs();
        load();
    }

    public void addListener(Listener l) { listeners.add(l); }

    public void removeListener(Listener l) { listeners.remove(l); }

    void fire() { for (Listener l : listeners) try { l.libraryChanged(); } catch (RuntimeException ignored) { } }

    // ------------------------------------------------------------------ load
    private synchronized void load() {
        stories.clear(); folders.clear(); members.clear(); groups.clear(); authors.clear(); states.clear();
        File lib = new File(root, "library.json");
        if (lib.isFile()) {
            try {
                Map<String, Object> j = Json.parseObject(Util.readText(lib));
                if (!FORMAT.equals(Json.str(j, "format")) && j.containsKey("format")) throw new IOException("not a fag-archive library");
                if (Json.lng(j, "version") > VERSION) throw new IOException("library.json version " + Json.lng(j, "version") + " is newer than this app");
                for (Map<String, Object> s : Json.objs(j, "stories")) stories.put(Json.lng(s, "id"), s);
                for (Map<String, Object> f : Json.objs(j, "folders")) folders.put(Json.lng(f, "id"), f);
                for (Map<String, Object> g : Json.objs(j, "groups")) groups.put(Json.lng(g, "id"), g);
                for (Map<String, Object> a : Json.objs(j, "authors")) authors.put(Json.lng(a, "id"), a);
                Map<String, Object> mem = Json.obj(j, "memberships");
                if (mem != null) for (String k : mem.keySet()) members.put(Long.parseLong(k), new ArrayList<>(Json.longs(mem, k)));
                for (long id : stories.keySet()) state(id).put("state", "done");
            } catch (Exception e) {
                loadWarnings.add("library.json could not be read (" + e.getMessage() + "); rebuilding from story folders");
                File bad = new File(privDir, "library.json.damaged-" + System.currentTimeMillis());
                lib.renameTo(bad);
            }
        }
        File cat = new File(privDir, "catalog.json");
        if (cat.isFile()) {
            try {
                Map<String, Object> c = Json.parseObject(Util.readText(cat));
                Map<String, Object> cs = Json.obj(c, "stories");
                if (cs != null) for (String k : cs.keySet()) {
                    long id = Long.parseLong(k);
                    if (!stories.containsKey(id)) stories.put(id, Json.obj(cs, k));
                }
                Map<String, Object> mem = Json.obj(c, "memberships");
                if (mem != null) for (String k : mem.keySet()) {
                    long fid = Long.parseLong(k);
                    List<Long> l = members.get(fid);
                    if (l == null) members.put(fid, l = new ArrayList<>());
                    for (Long x : Json.longs(mem, k)) if (!l.contains(x)) l.add(x);
                }
                Map<String, Object> st = Json.obj(c, "states");
                if (st != null) for (String k : st.keySet()) {
                    long id = Long.parseLong(k);
                    Map<String, Object> m = Json.obj(st, k);
                    if (m != null && !"done".equals(Json.str(state(id), "state"))) states.put(id, m);
                }
                for (Map<String, Object> f : Json.objs(c, "folders")) if (!folders.containsKey(Json.lng(f, "id"))) folders.put(Json.lng(f, "id"), f);
                for (Map<String, Object> g : Json.objs(c, "groups")) if (!groups.containsKey(Json.lng(g, "id"))) groups.put(Json.lng(g, "id"), g);
                for (Map<String, Object> a : Json.objs(c, "authors")) if (!authors.containsKey(Json.lng(a, "id"))) authors.put(Json.lng(a, "id"), a);
            } catch (Exception e) {
                loadWarnings.add("catalog.json could not be read: " + e.getMessage());
            }
        }
        int recovered = recoverFromStoryFolders();
        if (recovered > 0) {
            loadWarnings.add("Recovered " + recovered + " archived stories from their metadata.json files");
            try { save(); } catch (IOException ignored) { }
        }
        cleanupPartFiles();
    }

    /** Archived stories whose metadata.json exists but which library.json does not list (crash between writes). */
    private int recoverFromStoryFolders() {
        File[] dirs = storiesDir.listFiles();
        if (dirs == null) return 0;
        int n = 0;
        for (File d : dirs) {
            File mj = new File(d, "metadata.json");
            if (!d.isDirectory() || d.getName().startsWith("_") || !mj.isFile()) continue;
            try {
                Map<String, Object> m = Json.parseObject(Util.readText(mj));
                long id = Json.lng(m, "id");
                String html = Json.str(m, "html_path");
                if (id <= 0 || html.isEmpty() || !new File(storiesDir, html).isFile()) continue;
                Map<String, Object> cur = stories.get(id);
                if (cur != null && !Json.str(cur, "html_path").isEmpty() && "done".equals(Json.str(state(id), "state"))) continue;
                Map<String, Object> s = cur != null ? cur : new LinkedHashMap<String, Object>();
                for (Map.Entry<String, Object> e : m.entrySet()) if (!e.getKey().equals("format") && !e.getKey().equals("folders")) s.put(e.getKey(), e.getValue());
                stories.put(id, s);
                state(id).put("state", "done");
                state(id).remove("error");
                n++;
            } catch (Exception ignored) {
            }
        }
        return n;
    }

    private void cleanupPartFiles() {
        File[] fs = storiesDir.listFiles();
        if (fs != null) for (File f : fs) if (f.isFile() && f.getName().endsWith(".part")) f.delete();
        File tmp = new File(privDir, "tmp");
        if (tmp.isDirectory()) Util.deleteTree(tmp);
    }

    // ------------------------------------------------------------------ save
    /** Persist everything atomically: catalog.json, then library.json (+ library.js). */
    public synchronized void save() throws IOException {
        Map<String, Object> cat = new LinkedHashMap<>();
        Map<String, Object> cs = new LinkedHashMap<>();
        for (Map.Entry<Long, Map<String, Object>> e : stories.entrySet()) if (!isArchivedLocked(e.getKey())) cs.put(String.valueOf(e.getKey()), e.getValue());
        cat.put("stories", cs);
        Map<String, Object> mem = new LinkedHashMap<>();
        for (Map.Entry<Long, List<Long>> e : members.entrySet()) mem.put(String.valueOf(e.getKey()), e.getValue());
        cat.put("memberships", mem);
        Map<String, Object> st = new LinkedHashMap<>();
        for (Map.Entry<Long, Map<String, Object>> e : states.entrySet()) if (!"done".equals(Json.str(e.getValue(), "state"))) st.put(String.valueOf(e.getKey()), e.getValue());
        cat.put("states", st);
        Util.atomicWrite(new File(privDir, "catalog.json"), Json.write(cat));
        byte[] lib = Json.pretty(libraryData(null, null)).getBytes(Util.UTF8);
        Util.atomicWrite(new File(root, "library.json"), lib);
        byte[] js = new byte[lib.length + 24];
        byte[] pre = "window.FAG_LIBRARY = ".getBytes(Util.UTF8);
        System.arraycopy(pre, 0, js, 0, pre.length);
        System.arraycopy(lib, 0, js, pre.length, lib.length);
        byte[] post = ";\n".getBytes(Util.UTF8);
        System.arraycopy(post, 0, js, pre.length + lib.length, post.length);
        Util.atomicWrite(new File(root, "library.js"), Arrays.copyOf(js, pre.length + lib.length + post.length));
        dirty = false;
    }

    public void saveAndNotify() throws IOException {
        save();
        fire();
    }

    public void saveAndNotifyQuietly() {
        try { saveAndNotify(); } catch (IOException ignored) { }
    }

    /** Write pending reading-progress changes, if any. */
    public synchronized void flush() {
        if (!dirty) return;
        try { save(); } catch (IOException ignored) { }
    }

    /**
     * library.json content for the given story ids and folder ids (null = everything archived). Memberships only list
     * archived stories in the selection; folder parents outside the selection are cut (like the desktop exporter).
     */
    public synchronized Map<String, Object> libraryData(Set<Long> storyIds, Set<Long> folderIds) {
        List<Object> outStories = new ArrayList<>();
        Set<Long> sids = new HashSet<>();
        for (Map.Entry<Long, Map<String, Object>> e : stories.entrySet()) {
            long id = e.getKey();
            if (!isArchivedLocked(id) || (storyIds != null && !storyIds.contains(id))) continue;
            Map<String, Object> s = e.getValue();
            Map<String, Object> d = new LinkedHashMap<>();
            for (String k : STORY_KEYS) d.put(k, s.containsKey(k) ? s.get(k) : null);
            d.put("id", id);
            for (Map.Entry<String, Object> x : s.entrySet())       // keep unknown keys (forward compatibility)
                if (!d.containsKey(x.getKey()) && !x.getKey().startsWith("_") && !x.getKey().equals("folders")) d.put(x.getKey(), x.getValue());
            Map<String, Object> r = Json.obj(s, "reading");
            d.put("reading", r != null ? r : Json.map("status", "unread", "chapter", 0L, "chapter_frac", 0.0, "percent", 0.0, "last_opened", null, "seconds", 0L));
            if (!(s.get("bookmarks") instanceof List)) d.put("bookmarks", new ArrayList<Object>());
            outStories.add(d);
            sids.add(id);
        }
        List<Object> outFolders = new ArrayList<>();
        Map<String, Object> mem = new LinkedHashMap<>();
        Set<Long> present = new HashSet<>();
        for (Map.Entry<Long, Map<String, Object>> e : folders.entrySet()) {
            long fid = e.getKey();
            List<Long> m = new ArrayList<>();
            List<Long> all = members.get(fid);
            if (all != null) for (Long x : all) if (sids.contains(x)) m.add(x);
            if (folderIds != null && !folderIds.contains(fid) && m.isEmpty()) continue;
            Map<String, Object> f = new LinkedHashMap<>();
            for (String k : FOLDER_KEYS) f.put(k, e.getValue().get(k));
            for (Map.Entry<String, Object> x : e.getValue().entrySet()) if (!f.containsKey(x.getKey())) f.put(x.getKey(), x.getValue());
            f.put("id", fid);
            outFolders.add(f);
            present.add(fid);
            mem.put(String.valueOf(fid), m);
        }
        Set<Long> gids = new LinkedHashSet<>(), aids = new LinkedHashSet<>();
        for (Object o : outFolders) {
            @SuppressWarnings("unchecked") Map<String, Object> f = (Map<String, Object>) o;
            if (f.get("parent_id") != null && !present.contains(Json.lng(f, "parent_id"))) f.put("parent_id", null);
            if (Json.lng(f, "group_id") > 0) gids.add(Json.lng(f, "group_id"));
            if (Json.lng(f, "author_id") > 0) aids.add(Json.lng(f, "author_id"));
        }
        List<Object> outGroups = new ArrayList<>(), outAuthors = new ArrayList<>();
        for (Map.Entry<Long, Map<String, Object>> e : groups.entrySet()) if (storyIds == null && folderIds == null || gids.contains(e.getKey())) outGroups.add(e.getValue());
        for (Map.Entry<Long, Map<String, Object>> e : authors.entrySet()) if (storyIds == null && folderIds == null || aids.contains(e.getKey())) outAuthors.add(e.getValue());
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("format", FORMAT);
        out.put("version", (long) VERSION);
        out.put("app", "FAG Android " + Settings.APP_VERSION);
        out.put("stories", outStories);
        out.put("folders", outFolders);
        out.put("memberships", mem);
        out.put("groups", outGroups);
        out.put("authors", outAuthors);
        return out;
    }

    // --------------------------------------------------------------- stories
    Map<String, Object> state(long id) {
        Map<String, Object> s = states.get(id);
        if (s == null) { s = new LinkedHashMap<>(); states.put(id, s); }
        return s;
    }

    public synchronized String storyState(long id) {
        if (isArchivedLocked(id)) return "done";
        Map<String, Object> s = states.get(id);
        return s == null ? "" : Json.str(s, "state");
    }

    public synchronized String storyError(long id) {
        Map<String, Object> s = states.get(id);
        return s == null ? "" : Json.str(s, "error");
    }

    public synchronized void setState(long id, String state, String error) {
        Map<String, Object> s = state(id);
        s.put("state", state);
        if (error == null || error.isEmpty()) s.remove("error"); else s.put("error", error);
    }

    public synchronized boolean hasStory(long id) { return stories.containsKey(id); }

    public synchronized Map<String, Object> story(long id) {
        Map<String, Object> s = stories.get(id);
        return s == null ? null : Json.copy(s);
    }

    private boolean isArchivedLocked(long id) {
        Map<String, Object> s = stories.get(id);
        if (s == null) return false;
        Map<String, Object> st = states.get(id);
        if (st != null && !"done".equals(Json.str(st, "state"))) return false;
        String h = Json.str(s, "html_path");
        return !h.isEmpty() && new File(storiesDir, h).isFile();
    }

    public synchronized boolean isArchived(long id) { return isArchivedLocked(id); }

    /** Merge fields into a story record; empty values never overwrite existing ones unless {@code overwrite}. */
    public synchronized void upsertStory(long id, Map<String, Object> data, boolean overwrite) {
        Map<String, Object> s = stories.get(id);
        if (s == null) { s = new LinkedHashMap<>(); s.put("id", id); stories.put(id, s); }
        for (Map.Entry<String, Object> e : data.entrySet()) {
            if (e.getKey().equals("id")) continue;
            Object v = e.getValue();
            boolean empty = v == null || (v instanceof String && ((String) v).isEmpty()) || (v instanceof List && ((List<?>) v).isEmpty())
                    || (v instanceof Number && ((Number) v).doubleValue() == 0 && !(s.get(e.getKey()) == null));
            if (!empty || overwrite || !s.containsKey(e.getKey())) s.put(e.getKey(), v);
        }
    }

    public synchronized List<Long> storyIds() { return new ArrayList<>(stories.keySet()); }

    public synchronized List<Long> archivedIds() {
        List<Long> out = new ArrayList<>();
        for (long id : stories.keySet()) if (isArchivedLocked(id)) out.add(id);
        return out;
    }

    public File file(String rel) { return new File(storiesDir, rel); }

    /** Pick (and reserve) a directory for a story; reuses its previous one. */
    public synchronized String storyDirFor(long sid, String title) throws IOException {
        Map<String, Object> st = stories.get(sid);
        String prev = st == null ? "" : Json.str(st, "local_dir");
        if (!prev.isEmpty() && new File(storiesDir, prev).isDirectory()) return prev;
        String name = Util.safeName(title == null || title.isEmpty() ? "Story " + sid : title);
        String cand = name;
        File full = new File(storiesDir, cand);
        if (full.exists() && dirStoryId(full) != sid && dirStoryId(full) != -1) cand = name + " (" + sid + ")";
        else if (full.exists() && dirStoryId(full) == -1 && full.list() != null && full.list().length > 0) cand = name + " (" + sid + ")";
        full = new File(storiesDir, cand);
        if (!full.isDirectory() && !full.mkdirs()) {
            cand = "Story " + sid;
            full = new File(storiesDir, cand);
            if (!full.isDirectory() && !full.mkdirs()) throw new IOException("cannot create story folder " + full);
        }
        File marker = new File(full, "metadata.json");
        if (!marker.exists()) Util.atomicWrite(marker, Json.write(Json.map("id", sid, "title", title, "state", "downloading")));
        return cand;
    }

    static long dirStoryId(File dir) {
        try { return Json.lng(Json.parseObject(Util.readText(new File(dir, "metadata.json"))), "id"); } catch (Exception e) { return -1; }
    }

    /**
     * Record a finished download: metadata.json in the story folder, then library.json - both atomic. Then both are read
     * back from disk and checked; only then is the story reported as archived.
     */
    public synchronized void markArchived(long sid, Map<String, Object> upd, String expectSha256) throws IOException {
        upsertStory(sid, upd, false);
        Map<String, Object> s = stories.get(sid);
        for (String k : new String[]{"local_dir", "html_path", "file_size", "date_downloaded", "source", "chapters", "chapter_titles", "cover_path"})
            if (upd.containsKey(k)) s.put(k, upd.get(k));
        setState(sid, "done", null);
        writeMetadataJson(sid);
        save();
        // re-read: content, metadata.json and library.json must all describe the story
        File html = new File(storiesDir, Json.str(s, "html_path"));
        if (!html.isFile()) throw new IOException("story file missing after save");
        if (expectSha256 != null && !expectSha256.equals(Util.sha256(html))) throw new IOException("story file changed on disk after save");
        Map<String, Object> mj = Json.parseObject(Util.readText(new File(storiesDir, Json.str(s, "local_dir") + "/metadata.json")));
        if (Json.lng(mj, "id") != sid || !Json.str(mj, "html_path").equals(Json.str(s, "html_path"))) throw new IOException("metadata.json did not verify");
        Map<String, Object> lib = Json.parseObject(Util.readText(new File(root, "library.json")));
        boolean found = false;
        for (Map<String, Object> x : Json.objs(lib, "stories")) if (Json.lng(x, "id") == sid) { found = true; break; }
        if (!found) throw new IOException("library.json did not verify");
    }

    public synchronized void writeMetadataJson(long sid) throws IOException {
        Map<String, Object> s = stories.get(sid);
        if (s == null || Json.str(s, "local_dir").isEmpty()) return;
        Map<String, Object> keep = Json.copy(s);
        List<Object> fn = new ArrayList<>();
        for (Map.Entry<Long, List<Long>> e : members.entrySet())
            if (e.getValue().contains(sid) && folders.containsKey(e.getKey())) fn.add(Json.str(folders.get(e.getKey()), "name"));
        keep.put("folders", fn);
        keep.put("format", "fimfiction-archive/1");
        Util.atomicWrite(new File(storiesDir, Json.str(s, "local_dir") + "/metadata.json"), Json.pretty(keep));
    }

    // ---------------------------------------------------------------- reading
    public synchronized void setReading(long sid, Map<String, Object> reading) {
        Map<String, Object> s = stories.get(sid);
        if (s == null) return;
        Map<String, Object> r = Json.obj(s, "reading");
        if (r == null) { r = new LinkedHashMap<>(); s.put("reading", r); }
        r.putAll(reading);
        dirty = true;
    }

    public synchronized void addBookmark(long sid, long chapter, double frac, String text, String note) {
        Map<String, Object> s = stories.get(sid);
        if (s == null) return;
        if (!(s.get("bookmarks") instanceof List)) s.put("bookmarks", new ArrayList<Object>());
        @SuppressWarnings("unchecked") List<Object> b = (List<Object>) s.get("bookmarks");
        b.add(Json.map("kind", "bookmark", "chapter", chapter, "chapter_frac", frac, "text", text == null ? "" : text,
                "note", note == null ? "" : note, "created", Util.nowIso()));
        dirty = true;
    }

    public synchronized void removeBookmark(long sid, int index) {
        Map<String, Object> s = stories.get(sid);
        if (s == null || !(s.get("bookmarks") instanceof List)) return;
        List<?> b = (List<?>) s.get("bookmarks");
        if (index >= 0 && index < b.size()) { b.remove(index); dirty = true; }
    }

    public synchronized void setFavourite(long sid, boolean fav) {
        Map<String, Object> s = stories.get(sid);
        if (s != null) { s.put("favourite", fav); dirty = true; }
    }

    // ---------------------------------------------------------------- folders
    public synchronized long ensureFolder(String sourceUrl, String name, String kind) {
        String norm = sourceUrl == null || sourceUrl.isEmpty() ? "" : Parser.normalizeUrl(sourceUrl);
        if (!norm.isEmpty()) for (Map.Entry<Long, Map<String, Object>> e : folders.entrySet())
            if (norm.equals(Json.str(e.getValue(), "source_url"))) return e.getKey();
        long id = 1;
        for (long k : folders.keySet()) id = Math.max(id, k + 1);
        Map<String, Object> f = new LinkedHashMap<>();
        f.put("id", id);
        f.put("name", name);
        f.put("kind", kind == null ? "fimfiction" : kind);
        f.put("source_url", norm);
        f.put("parent_id", null);
        f.put("group_id", null);
        f.put("ff_folder_id", null);
        f.put("author_id", null);
        f.put("description_html", "");
        f.put("image_url", "");
        f.put("image_path", "");
        f.put("removed", 0L);
        f.put("position", (long) folders.size());
        folders.put(id, f);
        return id;
    }

    /** Folder for a group's Fimfiction folder id, matched by identity first (group id + folder id), then by URL. */
    public synchronized long ensureGroupFolder(long gid, long ffid, String url, String name) {
        for (Map.Entry<Long, Map<String, Object>> e : folders.entrySet())
            if (Json.lng(e.getValue(), "group_id") == gid && Json.lng(e.getValue(), "ff_folder_id") == ffid) return e.getKey();
        long id = ensureFolder(url, name, "fimfiction");
        Map<String, Object> f = folders.get(id);
        f.put("group_id", gid);
        f.put("ff_folder_id", ffid);
        return id;
    }

    public synchronized void updateFolder(long fid, Map<String, Object> data) {
        Map<String, Object> f = folders.get(fid);
        if (f != null) f.putAll(data);
    }

    public synchronized void setFolderParent(long fid, Long parent) {
        Map<String, Object> f = folders.get(fid);
        if (f == null || (parent != null && parent == fid)) return;
        for (Long p = parent; p != null; ) {          // refuse cycles
            if (p == fid) return;
            Map<String, Object> pf = folders.get(p);
            p = pf == null || pf.get("parent_id") == null ? null : Json.lng(pf, "parent_id");
        }
        f.put("parent_id", parent);
    }

    public synchronized void addToFolder(long fid, List<Long> ids) {
        List<Long> l = members.get(fid);
        if (l == null) { l = new ArrayList<>(); members.put(fid, l); }
        for (Long x : ids) if (!l.contains(x)) l.add(x);
    }

    public synchronized List<Long> folderStoryIds(long fid) {
        List<Long> l = members.get(fid);
        return l == null ? new ArrayList<Long>() : new ArrayList<>(l);
    }

    public synchronized Map<String, Object> folder(long fid) {
        Map<String, Object> f = folders.get(fid);
        return f == null ? null : Json.copy(f);
    }

    public synchronized List<Map<String, Object>> listFolders() {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> f : folders.values()) out.add(Json.copy(f));
        return out;
    }

    public synchronized List<Long> subFolderIds(long fid, boolean recursive) {
        List<Long> out = new ArrayList<>();
        List<Long> todo = new ArrayList<>(Collections.singletonList(fid));
        while (!todo.isEmpty()) {
            long cur = todo.remove(0);
            for (Map.Entry<Long, Map<String, Object>> e : folders.entrySet()) {
                Object p = e.getValue().get("parent_id");
                if (p != null && Json.lng(e.getValue(), "parent_id") == cur && !out.contains(e.getKey())) {
                    out.add(e.getKey());
                    if (recursive) todo.add(e.getKey());
                }
            }
        }
        return out;
    }

    public synchronized List<Map<String, Object>> groupFolders(long gid) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> f : folders.values()) if (Json.lng(f, "group_id") == gid) out.add(Json.copy(f));
        return out;
    }

    // ---------------------------------------------------------- groups/authors
    public synchronized void upsertGroup(long gid, Map<String, Object> data) {
        Map<String, Object> g = groups.get(gid);
        if (g == null) {
            g = Json.map("id", gid, "name", "", "url", "", "founder", "", "founder_url", "", "description_html", "",
                    "icon_url", "", "icon_path", "", "banner_url", "", "banner_path", "", "stats", new LinkedHashMap<String, Object>(), "date_indexed", "");
            groups.put(gid, g);
        }
        for (String k : new String[]{"name", "url", "founder", "founder_url", "description_html", "icon_url", "icon_path", "banner_url",
                "banner_path", "stats", "date_indexed"}) {
            Object v = data.get(k);
            if (v != null && !(v instanceof String && ((String) v).isEmpty())) g.put(k, v);
        }
    }

    public synchronized void upsertAuthor(long uid, Map<String, Object> data) {
        Map<String, Object> a = authors.get(uid);
        if (a == null) {
            a = Json.map("id", uid, "name", "", "url", "", "avatar_url", "", "avatar_path", "", "description_html", "", "date_indexed", "");
            authors.put(uid, a);
        }
        for (String k : new String[]{"name", "url", "avatar_url", "avatar_path", "description_html", "date_indexed"}) {
            Object v = data.get(k);
            if (v != null && !(v instanceof String && ((String) v).isEmpty())) a.put(k, v);
        }
    }

    public synchronized Map<String, Object> group(long gid) { Map<String, Object> g = groups.get(gid); return g == null ? null : Json.copy(g); }

    public synchronized Map<String, Object> author(long uid) { Map<String, Object> a = authors.get(uid); return a == null ? null : Json.copy(a); }

    public synchronized List<Map<String, Object>> listGroups() {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> g : groups.values()) out.add(Json.copy(g));
        return out;
    }

    public synchronized List<Map<String, Object>> listAuthors() {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> a : authors.values()) out.add(Json.copy(a));
        return out;
    }

    // --------------------------------------------------------------- snapshot
    /** An immutable deep copy for the UI thread. */
    public static class Snapshot {
        public final Map<Long, Map<String, Object>> stories = new LinkedHashMap<>();
        public final Set<Long> archived = new HashSet<>();
        public final Map<Long, Map<String, Object>> folders = new LinkedHashMap<>();
        public final Map<Long, List<Long>> members = new LinkedHashMap<>();
        public final Map<Long, Map<String, Object>> groups = new LinkedHashMap<>();
        public final Map<Long, Map<String, Object>> authors = new LinkedHashMap<>();
        public final Map<Long, String> states = new LinkedHashMap<>();
    }

    public synchronized Snapshot snapshot() {
        Snapshot s = new Snapshot();
        for (Map.Entry<Long, Map<String, Object>> e : stories.entrySet()) {
            s.stories.put(e.getKey(), Json.copy(e.getValue()));
            if (isArchivedLocked(e.getKey())) s.archived.add(e.getKey());
        }
        for (Map.Entry<Long, Map<String, Object>> e : folders.entrySet()) s.folders.put(e.getKey(), Json.copy(e.getValue()));
        for (Map.Entry<Long, List<Long>> e : members.entrySet()) s.members.put(e.getKey(), new ArrayList<>(e.getValue()));
        for (Map.Entry<Long, Map<String, Object>> e : groups.entrySet()) s.groups.put(e.getKey(), Json.copy(e.getValue()));
        for (Map.Entry<Long, Map<String, Object>> e : authors.entrySet()) s.authors.put(e.getKey(), Json.copy(e.getValue()));
        for (Map.Entry<Long, Map<String, Object>> e : states.entrySet()) s.states.put(e.getKey(), Json.str(e.getValue(), "state"));
        return s;
    }

    /** Bytes used by archived content (stories + cached images), excluding private state. */
    public long storageUsed() { return Util.treeSize(storiesDir); }
}
