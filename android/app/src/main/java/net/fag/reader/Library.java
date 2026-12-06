package net.fag.reader;

import android.content.Context;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.Charset;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** Reads FAG unified archives (format "fag-archive", v1) that were imported into app storage. */
public class Library {
    public static class Story {
        public long id;
        public String title = "", author = "", description = "", rating = "", status = "", htmlPath = "", coverPath = "",
                updated = "", url = "";
        public int words, chapters;
        public List<String> tags = new ArrayList<>(), chapterTitles = new ArrayList<>();
        public File root;           // archive directory
        public String hay = "";

        public File html() { return new File(root, "stories/" + htmlPath); }
        public File cover() { return coverPath.isEmpty() ? null : new File(root, "stories/" + coverPath); }
    }

    public static class Folder {
        public long id, parentId, groupId, authorId;
        public String name = "", kind = "", key = "";
        public List<Long> members = new ArrayList<>();
        public int depth;
    }

    public final Map<Long, Story> stories = new LinkedHashMap<>();
    public final List<Folder> folders = new ArrayList<>();
    public final Map<Long, String> groups = new LinkedHashMap<>();
    private final File base;

    public Library(Context ctx) { this(new File(ctx.getFilesDir(), "archives")); }

    /** Plain-JVM constructor (used by tests and any non-Android host). */
    public Library(File base) { this.base = base; }

    public File baseDir() { base.mkdirs(); return base; }

    public void load() {
        stories.clear();
        folders.clear();
        groups.clear();
        File[] dirs = baseDir().listFiles();
        if (dirs == null) return;
        java.util.Arrays.sort(dirs);
        for (File d : dirs) {
            File lib = new File(d, "library.json");
            if (!lib.isFile()) continue;
            try {
                loadOne(d, new JSONObject(read(lib)));
            } catch (Exception ignored) {
            }
        }
    }

    private void loadOne(File root, JSONObject j) throws Exception {
        if (!"fag-archive".equals(j.optString("format"))) return;
        JSONArray ss = j.getJSONArray("stories");
        for (int i = 0; i < ss.length(); i++) {
            JSONObject o = ss.getJSONObject(i);
            long id = o.getLong("id");
            if (stories.containsKey(id)) continue;          // first archive wins; no duplicates
            Story s = new Story();
            s.id = id;
            s.root = root;
            s.title = o.optString("title");
            s.author = o.optString("author");
            s.description = o.optString("short_description", "");
            if (s.description.isEmpty() || s.description.equals("null")) s.description = o.optString("description", "");
            s.rating = o.optString("rating");
            s.status = o.optString("status");
            s.htmlPath = o.optString("html_path");
            s.coverPath = o.isNull("cover_path") ? "" : o.optString("cover_path");
            s.updated = o.optString("updated");
            s.url = o.optString("url");
            s.words = o.optInt("words");
            s.chapters = o.optInt("chapters");
            JSONArray t = o.optJSONArray("tags");
            if (t != null) for (int k = 0; k < t.length(); k++) s.tags.add(t.getString(k));
            JSONArray c = o.optJSONArray("chapter_titles");
            if (c != null) for (int k = 0; k < c.length(); k++) s.chapterTitles.add(c.getString(k));
            s.hay = (s.title + " " + s.author + " " + s.description + " " + join(s.tags)).toLowerCase();
            stories.put(id, s);
        }
        JSONArray gs = j.optJSONArray("groups");
        if (gs != null) for (int i = 0; i < gs.length(); i++) groups.put(gs.getJSONObject(i).getLong("id"), gs.getJSONObject(i).optString("name"));
        JSONObject mem = j.optJSONObject("memberships");
        JSONArray fs = j.getJSONArray("folders");
        for (int i = 0; i < fs.length(); i++) {
            JSONObject o = fs.getJSONObject(i);
            Folder f = new Folder();
            f.id = o.getLong("id");
            f.parentId = o.isNull("parent_id") ? 0 : o.optLong("parent_id");
            f.groupId = o.isNull("group_id") ? 0 : o.optLong("group_id");
            f.authorId = o.isNull("author_id") ? 0 : o.optLong("author_id");
            f.name = o.optString("name");
            f.kind = o.optString("kind");
            f.key = root.getName() + ":" + f.id;
            JSONArray m = mem != null ? mem.optJSONArray(String.valueOf(f.id)) : null;
            if (m != null) for (int k = 0; k < m.length(); k++) f.members.add(m.getLong(k));
            folders.add(f);
        }
    }

    /** Folders as an indented tree: groups, then authors, then other collections. */
    public List<Folder> tree() {
        List<Folder> out = new ArrayList<>();
        for (int pass = 0; pass < 3; pass++) {
            for (Folder f : folders) {
                if (f.parentId != 0 && hasFolder(f.parentId)) continue;
                int kind = f.groupId != 0 ? 0 : "author".equals(f.kind) ? 1 : 2;
                if (kind == pass) add(out, f, 0);
            }
        }
        return out;
    }

    private boolean hasFolder(long id) {
        for (Folder f : folders) if (f.id == id) return true;
        return false;
    }

    private void add(List<Folder> out, Folder f, int depth) {
        f.depth = depth;
        out.add(f);
        for (Folder c : folders) if (c.parentId == f.id && c != f) add(out, c, depth + 1);
    }

    // ---------------------------------------------------------------- import
    /** Extract a .fagz/.zip unified archive into app storage. Returns stories in it. */
    public int importZip(InputStream in, ProgressCb cb) throws IOException {
        File dst = new File(baseDir(), "a" + System.currentTimeMillis());
        File tmp = new File(baseDir(), ".import-" + System.currentTimeMillis());
        if (!tmp.mkdirs()) throw new IOException("cannot create " + tmp);
        int n = 0;
        try (ZipInputStream z = new ZipInputStream(new BufferedInputStream(in))) {
            ZipEntry e;
            byte[] buf = new byte[65536];
            while ((e = z.getNextEntry()) != null) {
                String name = e.getName();
                if (name.contains("..") || name.startsWith("/")) continue;          // zip-slip guard
                File f = new File(tmp, name);
                if (e.isDirectory()) { f.mkdirs(); continue; }
                f.getParentFile().mkdirs();
                try (OutputStream o = new FileOutputStream(f)) {
                    int r;
                    while ((r = z.read(buf)) > 0) o.write(buf, 0, r);
                }
                if (cb != null && (++n % 20 == 0)) cb.progress(n, name);
            }
        }
        File lib = new File(tmp, "library.json");
        if (!lib.isFile()) { deleteTree(tmp); throw new IOException("Not a FAG archive (library.json missing)"); }
        int count;
        try {
            JSONObject j = new JSONObject(read(lib));
            if (!"fag-archive".equals(j.optString("format")) || j.optInt("version") > 1) {
                deleteTree(tmp);
                throw new IOException("Unsupported archive format/version");
            }
            count = j.getJSONArray("stories").length();
        } catch (org.json.JSONException ex) {
            deleteTree(tmp);
            throw new IOException("Damaged library.json: " + ex.getMessage());
        }
        File man = new File(tmp, "fag-archive.json");
        File[] olds = baseDir().listFiles();
        if (man.isFile() && olds != null) {                 // same export imported twice: keep one copy
            String m = read(man);
            for (File o : olds) {
                File om = new File(o, "fag-archive.json");
                if (!o.getName().equals(tmp.getName()) && om.isFile() && read(om).equals(m)) { deleteTree(tmp); return 0; }
            }
        }
        if (!tmp.renameTo(dst)) throw new IOException("rename failed");
        return count;
    }

    static String join(List<String> l) {
        StringBuilder b = new StringBuilder();
        for (String x : l) b.append(x).append(' ');
        return b.toString();
    }

    public interface ProgressCb { void progress(int n, String name); }

    public static void deleteTree(File f) {
        File[] c = f.listFiles();
        if (c != null) for (File x : c) deleteTree(x);
        f.delete();
    }

    public static String read(File f) throws IOException {
        try (InputStream in = new FileInputStream(f)) {
            java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream();
            byte[] buf = new byte[65536];
            int r;
            while ((r = in.read(buf)) > 0) b.write(buf, 0, r);
            return new String(b.toByteArray(), Charset.forName("UTF-8"));
        }
    }
}
