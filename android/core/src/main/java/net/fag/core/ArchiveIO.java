package net.fag.core;

import java.io.BufferedOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

/**
 * Export and import of fag-archive v1 (docs/ARCHIVE_FORMAT.md), port of app/export/archive.py.
 *
 * <ul>
 * <li>.fagz / .zip: fag-archive.json (manifest with sha256 of every file, written last), library.json, library.js,
 * stories/... - byte-for-byte copies of the archived files.</li>
 * <li>HTML library: the same archive plus the portable HTML reader (index.html, reader/, stories/*&#47;read.html).</li>
 * <li>Import merges: ids are the merge key, existing stories and files are never overwritten, a higher format version
 * is refused, every path is checked against zip-slip, free space is checked before writing, and files written by a
 * failed import are removed again.</li>
 * </ul>
 */
public final class ArchiveIO {
    private ArchiveIO() { }

    public interface Progress { void update(int done, int total, String what); }

    /** Source of the portable HTML reader files (APK assets on Android, a directory on the JVM). */
    public interface ReaderAssets { byte[] read(String archivePath) throws IOException; }

    public static final String[] READER_FILES = {"index.html", "reader/reader.js", "reader/reader.css", "reader/page.js"};

    public static class Selection {
        public final Set<Long> storyIds = new LinkedHashSet<>();
        public final Set<Long> folderIds = new TreeSet<>();
    }

    /** scope: all | stories | folder | group | author (port of archive.select). */
    public static Selection select(LibraryStore lib, String scope, List<Long> ids) {
        Selection sel = new Selection();
        LibraryStore.Snapshot s = lib.snapshot();
        if ("all".equals(scope)) {
            sel.folderIds.addAll(s.folders.keySet());
            for (long id : s.stories.keySet()) if (s.archived.contains(id)) sel.storyIds.add(id);
            return sel;
        }
        List<Long> sids = new ArrayList<>();
        if ("stories".equals(scope)) sids.addAll(ids);
        else {
            List<Long> roots = new ArrayList<>();
            for (Map.Entry<Long, Map<String, Object>> e : s.folders.entrySet()) {
                if ("folder".equals(scope) && ids.contains(e.getKey())) roots.add(e.getKey());
                if ("group".equals(scope) && ids.contains(Json.lng(e.getValue(), "group_id"))) roots.add(e.getKey());
                if ("author".equals(scope) && ids.contains(Json.lng(e.getValue(), "author_id"))) roots.add(e.getKey());
            }
            List<Long> todo = new ArrayList<>(roots);
            while (!todo.isEmpty()) {
                long f = todo.remove(todo.size() - 1);
                if (!sel.folderIds.add(f)) continue;
                for (Map.Entry<Long, Map<String, Object>> e : s.folders.entrySet())
                    if (e.getValue().get("parent_id") != null && Json.lng(e.getValue(), "parent_id") == f) todo.add(e.getKey());
            }
            for (long f : sel.folderIds) { List<Long> m = s.members.get(f); if (m != null) sids.addAll(m); }
        }
        for (long id : sids) if (s.archived.contains(id)) sel.storyIds.add(id);
        return sel;
    }

    public static long estimate(LibraryStore lib, Selection sel) {
        long total = 0;
        for (long id : sel.storyIds) {
            Map<String, Object> st = lib.story(id);
            for (String k : new String[]{"html_path", "cover_path"}) {
                String rel = Json.str(st, k);
                if (!rel.isEmpty()) total += lib.file(rel).length();
            }
        }
        return total + 4096L * Math.max(1, sel.storyIds.size());
    }

    // ----------------------------------------------------------------- export
    static final class Sink {
        final ZipOutputStream z;
        final List<Object> files = new ArrayList<>();
        final Set<String> names = new HashSet<>();

        Sink(OutputStream out) { z = new ZipOutputStream(new BufferedOutputStream(out, 1 << 16)); }

        void addFile(File src, String arc) throws IOException {
            if (!names.add(arc)) return;
            MessageDigest md = Util.digest("SHA-256");
            long size = 0;
            z.putNextEntry(new ZipEntry(arc));
            try (InputStream in = new FileInputStream(src)) {
                byte[] buf = new byte[1 << 16];
                int r;
                while ((r = in.read(buf)) > 0) { md.update(buf, 0, r); z.write(buf, 0, r); size += r; }
            }
            z.closeEntry();
            files.add(Json.map("path", arc, "size", size, "sha256", Util.hex(md.digest())));
        }

        void addBytes(byte[] data, String arc, boolean record) throws IOException {
            if (!names.add(arc)) return;
            z.putNextEntry(new ZipEntry(arc));
            z.write(data);
            z.closeEntry();
            if (record) files.add(Json.map("path", arc, "size", (long) data.length, "sha256", Util.sha256(data)));
        }
    }

    static final Pattern LOCAL_REF = Pattern.compile("src=\"ffa-local:([^\"]+)\"");

    static List<String> localRefs(String html) {
        List<String> out = new ArrayList<>();
        if (html == null) return out;
        Matcher m = LOCAL_REF.matcher(html);
        while (m.find()) out.add(m.group(1));
        return out;
    }

    /**
     * Write a fag-archive ZIP to {@code out} (which is closed). With {@code reader != null} the portable HTML reader is
     * added. Returns the manifest.
     */
    public static Map<String, Object> writeArchive(LibraryStore lib, Selection sel, OutputStream out, ReaderAssets reader, String note,
                                                   Progress progress, Cancel cancel) throws IOException {
        return writeArchive(lib, sel, out, reader, null, note, progress, cancel);
    }

    /** As above; with {@code themes} the HTML reader carries every theme and a theme selector (like desktop exports). */
    public static Map<String, Object> writeArchive(LibraryStore lib, Selection sel, OutputStream out, ReaderAssets reader,
                                                   ThemePack.Source themes, String note, Progress progress, Cancel cancel) throws IOException {
        Map<String, Object> data = lib.libraryData(sel.storyIds, sel.folderIds);
        Sink sink = new Sink(out);
        boolean ok = false;
        try {
            Set<String> images = new TreeSet<>();
            for (Map<String, Object> f : Json.objs(data, "folders")) {
                if (!Json.str(f, "image_path").isEmpty()) images.add(Json.str(f, "image_path"));
                images.addAll(localRefs(Json.str(f, "description_html")));
            }
            for (Map<String, Object> g : Json.objs(data, "groups")) {
                for (String k : new String[]{"icon_path", "banner_path"}) if (!Json.str(g, k).isEmpty()) images.add(Json.str(g, k));
                images.addAll(localRefs(Json.str(g, "description_html")));
            }
            for (Map<String, Object> a : Json.objs(data, "authors")) if (!Json.str(a, "avatar_path").isEmpty()) images.add(Json.str(a, "avatar_path"));
            List<Map<String, Object>> stories = Json.objs(data, "stories");
            int total = stories.size() + images.size(), n = 0;
            for (Map<String, Object> st : stories) {
                if (cancel != null) cancel.check();
                for (String k : new String[]{"html_path", "cover_path"}) {
                    String rel = Json.str(st, k);
                    if (!rel.isEmpty() && Util.safeRelPath(rel) && lib.file(rel).isFile()) sink.addFile(lib.file(rel), "stories/" + rel);
                }
                if (progress != null) progress.update(++n, total, Json.str(st, "title"));
            }
            for (String rel : images) {
                if (cancel != null) cancel.check();
                if (Util.safeRelPath(rel) && lib.file(rel).isFile()) sink.addFile(lib.file(rel), "stories/" + rel);
                if (progress != null) progress.update(++n, total, rel);
            }
            byte[] libBytes = Json.pretty(data).getBytes(Util.UTF8);
            sink.addBytes(libBytes, "library.json", true);
            ByteArrayBuilder js = new ByteArrayBuilder();
            js.add("window.FAG_LIBRARY = ".getBytes(Util.UTF8)).add(libBytes).add(";\n".getBytes(Util.UTF8));
            sink.addBytes(js.bytes(), "library.js", true);
            List<Object> readers = new ArrayList<>();
            if (reader != null) {
                writeHtmlReader(lib, sink, stories, reader, themes);
                readers.add("html");
            }
            Map<String, Object> man = new LinkedHashMap<>();
            man.put("format", LibraryStore.FORMAT);
            man.put("version", (long) LibraryStore.VERSION);
            man.put("app", "FAG Android " + Settings.APP_VERSION);
            man.put("created", Util.nowIso());
            man.put("note", note == null ? "" : note);
            man.put("counts", Json.map("stories", (long) stories.size(), "folders", (long) Json.arr(data, "folders").size(),
                    "groups", (long) Json.arr(data, "groups").size(), "authors", (long) Json.arr(data, "authors").size()));
            List<Object> ids = new ArrayList<>();
            for (Map<String, Object> st : stories) ids.add(Json.lng(st, "id"));
            man.put("story_ids", ids);
            man.put("readers", readers);
            man.put("volume", null);
            man.put("files", sink.files);
            sink.addBytes(Json.pretty(man).getBytes(Util.UTF8), "fag-archive.json", false);
            sink.z.finish();
            ok = true;
            return man;
        } finally {
            try { sink.z.close(); } catch (IOException e) { if (ok) throw e; }
        }
    }

    static final class ByteArrayBuilder {
        final java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream();

        ByteArrayBuilder add(byte[] x) { b.write(x, 0, x.length); return this; }

        byte[] bytes() { return b.toByteArray(); }
    }

    /** index.html + reader/ + a read.html copy of each story with the reader bar injected (story.html stays untouched). */
    static void writeHtmlReader(LibraryStore lib, Sink sink, List<Map<String, Object>> stories, ReaderAssets reader,
                                ThemePack.Source themes) throws IOException {
        final Sink fs = sink;
        String def = "fimfiction-light";
        if (themes != null) def = ThemePack.write(themes, reader, (data, arc) -> fs.addBytes(data, arc, true));
        for (String f : READER_FILES) {
            byte[] b = reader.read(f);
            if ("index.html".equals(f)) b = new String(b, Util.UTF8).replace("{default}", def).getBytes(Util.UTF8);
            sink.addBytes(b, f, true);
        }
        for (Map<String, Object> st : stories) {
            String rel = Json.str(st, "html_path");
            if (rel.isEmpty() || !lib.file(rel).isFile()) continue;
            byte[] src = Util.readBytes(lib.file(rel));
            int depthN = rel.split("/").length;
            StringBuilder depth = new StringBuilder();
            for (int i = 0; i < depthN; i++) depth.append("../");
            String inj = "<link rel=\"stylesheet\" href=\"" + depth + "reader/reader.css\">"
                    + (themes != null ? "<link rel=\"stylesheet\" id=\"fagtheme\" href=\"" + depth + "themes/" + def + ".css\">" : "")
                    + "<script>var FAG_ID=" + Json.lng(st, "id") + ",FAG_ROOT=\"" + depth + "\";</script>"
                    + (themes != null ? "<script src=\"" + depth + "themes/themes.js\"></script><script src=\"" + depth + "themes/theme.js\"></script>" : "")
                    + "<script src=\"" + depth + "reader/page.js\"></script>";
            String text = new String(src, "ISO-8859-1");
            // the copy (not story.html) points at the archived cover and is marked for the theme CSS, as on the desktop
            String cov = Json.str(st, "cover_path");
            int slash = rel.lastIndexOf('/');
            if (!cov.isEmpty() && cov.lastIndexOf('/') == slash && cov.startsWith(rel.substring(0, slash + 1)))
                text = text.replaceFirst("(<img[^>]*class=\"cover\"[^>]*src=\")[^\"]*(\")",
                        "$1" + java.util.regex.Matcher.quoteReplacement(new String(cov.substring(slash + 1).getBytes(Util.UTF8), "ISO-8859-1")) + "$2");
            if (themes != null) text = text.replaceFirst("(?i)<html(?![^>]*class=)", "<html class=\"fagstory\"");
            String low = text.toLowerCase(java.util.Locale.ROOT);
            int i = low.indexOf("</head>");
            String outS = i >= 0 ? text.substring(0, i) + new String(inj.getBytes(Util.UTF8), "ISO-8859-1") + text.substring(i)
                    : new String(inj.getBytes(Util.UTF8), "ISO-8859-1") + text;
            sink.addBytes(outS.getBytes("ISO-8859-1"), "stories/" + rel.substring(0, slash) + "/read.html", true);
        }
    }

    // ----------------------------------------------------------------- verify
    public static class Verify {
        public boolean ok;
        public int checked;
        public final List<String> bad = new ArrayList<>();
        public Map<String, Object> manifest;
    }

    /** Recompute SHA-256 for every files[] entry of a zip archive. */
    public static Verify verify(File zip) throws IOException {
        Verify v = new Verify();
        try (ZipFile z = new ZipFile(zip)) {
            ZipEntry me = z.getEntry("fag-archive.json");
            if (me == null) throw new IOException("no fag-archive.json manifest");
            v.manifest = Json.parseObject(new String(Util.readAll(z.getInputStream(me), 16L << 20), Util.UTF8));
            for (Map<String, Object> e : Json.objs(v.manifest, "files")) {
                v.checked++;
                ZipEntry ze = z.getEntry(Json.str(e, "path"));
                if (ze == null) { v.bad.add(Json.str(e, "path")); continue; }
                MessageDigest md = Util.digest("SHA-256");
                try (InputStream in = z.getInputStream(ze)) {
                    byte[] buf = new byte[1 << 16];
                    int r;
                    while ((r = in.read(buf)) > 0) md.update(buf, 0, r);
                }
                if (!Util.hex(md.digest()).equals(Json.str(e, "sha256"))) v.bad.add(Json.str(e, "path"));
            }
        }
        v.ok = v.bad.isEmpty();
        return v;
    }

    // ----------------------------------------------------------------- import
    public static class ImportReport {
        public int added, skippedExisting, folders, files, badHash;
        public final List<String> warnings = new ArrayList<>();
    }

    /** Free space we always leave on the device. */
    public static final long SPACE_MARGIN = 50L * 1024 * 1024;

    /** Copy an incoming stream (SAF, Wi-Fi upload) to a private temp file, watching free space, then import it. */
    public static ImportReport importStream(LibraryStore lib, InputStream in, Progress progress) throws IOException {
        File tmpDir = new File(lib.privDir, "tmp");
        tmpDir.mkdirs();
        File tmp = new File(tmpDir, "import-" + System.currentTimeMillis() + ".zip");
        try {
            try (OutputStream o = new FileOutputStream(tmp)) {
                byte[] buf = new byte[1 << 16];
                long n = 0;
                int r;
                while ((r = in.read(buf)) > 0) {
                    o.write(buf, 0, r);
                    n += r;
                    if ((n & ((1 << 24) - 1)) < r && tmpDir.getUsableSpace() < SPACE_MARGIN)
                        throw new FetchError("storage", "not enough free space to receive the archive");
                }
            }
            return importArchive(lib, tmp, progress);
        } finally {
            tmp.delete();
        }
    }

    /** Merge a fag-archive ZIP into the library. Never overwrites an existing story or file. */
    public static ImportReport importArchive(LibraryStore lib, File zipFile, Progress progress) throws IOException {
        if (zipFile.isDirectory()) return importFrom(lib, new DirSrc(zipFile), progress);
        try (ZipFile zf = new ZipFile(zipFile)) { return importFrom(lib, new ZipSrc(zf), progress); }
    }

    /** Read access to an archive: a ZIP file or an unpacked archive directory (e.g. the old reader app's storage). */
    interface Src {
        ZipEntry getEntry(String name);

        InputStream getInputStream(ZipEntry e) throws IOException;
    }

    static final class ZipSrc implements Src {
        final ZipFile z;

        ZipSrc(ZipFile z) { this.z = z; }

        public ZipEntry getEntry(String name) { return z.getEntry(name); }

        public InputStream getInputStream(ZipEntry e) throws IOException { return z.getInputStream(e); }
    }

    static final class DirSrc implements Src {
        final File dir;

        DirSrc(File dir) { this.dir = dir; }

        public ZipEntry getEntry(String name) {
            if (!Util.safeRelPath(name)) return null;
            File f = new File(dir, name);
            if (!f.isFile()) return null;
            ZipEntry e = new ZipEntry(name);
            e.setSize(f.length());
            return e;
        }

        public InputStream getInputStream(ZipEntry e) throws IOException { return new FileInputStream(Util.inside(dir, e.getName())); }
    }

    static ImportReport importFrom(LibraryStore lib, Src z, Progress progress) throws IOException {
        ImportReport rep = new ImportReport();
        List<File> created = new ArrayList<>();
        try {
            ZipEntry le = z.getEntry("library.json");
            if (le == null) throw new IOException("Not a FAG archive (library.json missing)");
            Map<String, Object> data;
            try {
                data = Json.parseObject(new String(Util.readAll(z.getInputStream(le), 256L << 20), Util.UTF8));
            } catch (IllegalArgumentException e) {
                throw new IOException("Damaged library.json: " + e.getMessage());
            }
            if (!LibraryStore.FORMAT.equals(Json.str(data, "format")) || Json.lng(data, "version") > LibraryStore.VERSION)
                throw new IOException("Unsupported archive format/version: " + Json.str(data, "format") + " " + Json.lng(data, "version")
                        + " (this app reads fag-archive version " + LibraryStore.VERSION + ")");
            Map<String, String> sha = new HashMap<>();
            ZipEntry me = z.getEntry("fag-archive.json");
            if (me != null) {
                try {
                    Map<String, Object> man = Json.parseObject(new String(Util.readAll(z.getInputStream(me), 64L << 20), Util.UTF8));
                    if (Json.lng(man, "version") > LibraryStore.VERSION) throw new IOException("Archive manifest version " + Json.lng(man, "version") + " is not supported");
                    for (Map<String, Object> f : Json.objs(man, "files")) sha.put(Json.str(f, "path"), Json.str(f, "sha256"));
                } catch (IllegalArgumentException e) {
                    rep.warnings.add("manifest unreadable; files not verified");
                }
            }
            // ---------- plan: which stories and files are new
            List<Map<String, Object>> stories = Json.objs(data, "stories");
            List<Map<String, Object>> toAdd = new ArrayList<>();
            Map<String, String> copy = new LinkedHashMap<>();      // archive rel -> library rel
            long need = 0;
            for (Map<String, Object> st : stories) {
                long id = Json.lng(st, "id");
                if (id <= 0) continue;
                if (lib.isArchived(id)) { rep.skippedExisting++; continue; }
                String html = Json.str(st, "html_path");
                if (!Util.safeRelPath(html) || z.getEntry("stories/" + html) == null) { rep.warnings.add("story " + id + ": story file missing or unsafe path, skipped"); continue; }
                String dir = html.contains("/") ? html.substring(0, html.lastIndexOf('/')) : "";
                String targetDir = dir;
                File td = new File(lib.storiesDir, targetDir);
                if (dir.isEmpty() || (td.exists() && LibraryStore.dirStoryId(td) != id && td.list() != null && td.list().length > 0))
                    targetDir = Util.safeName((dir.isEmpty() ? "Story" : dir) + " (" + id + ")");
                Map<String, Object> rec = Json.copy(st);
                for (String k : new String[]{"html_path", "cover_path"}) {
                    String rel = Json.str(st, k);
                    if (rel.isEmpty()) continue;
                    if (!Util.safeRelPath(rel) || z.getEntry("stories/" + rel) == null) { rec.put(k, k.equals("cover_path") ? "" : rel); continue; }
                    String name = rel.substring(rel.lastIndexOf('/') + 1);
                    String dst = targetDir + "/" + name;
                    copy.put(rel, dst);
                    rec.put(k, dst);
                    need += Math.max(0, z.getEntry("stories/" + rel).getSize());
                }
                rec.put("local_dir", targetDir);
                toAdd.add(rec);
            }
            List<String> images = new ArrayList<>();
            for (String coll : new String[]{"groups", "authors", "folders"})
                for (Map<String, Object> g : Json.objs(data, coll)) {
                    for (String k : new String[]{"icon_path", "banner_path", "avatar_path", "image_path"}) if (!Json.str(g, k).isEmpty()) images.add(Json.str(g, k));
                    images.addAll(localRefs(Json.str(g, "description_html")));
                }
            for (String rel : images) {
                if (!Util.safeRelPath(rel) || z.getEntry("stories/" + rel) == null || lib.file(rel).exists()) continue;
                copy.put(rel, rel);
                need += Math.max(0, z.getEntry("stories/" + rel).getSize());
            }
            long free = lib.storiesDir.getUsableSpace();
            if (free > 0 && free - need < SPACE_MARGIN)
                throw new FetchError("storage", "not enough free space: the import needs " + Util.formatBytes(need) + " and " + Util.formatBytes(free) + " is free");
            // ---------- phase 1: copy files (zip-slip guarded, never overwriting, sha256 checked)
            int total = copy.size(), n = 0;
            for (Map.Entry<String, String> e : copy.entrySet()) {
                File dst = Util.inside(lib.storiesDir, e.getValue());
                if (dst.exists()) { n++; continue; }           // never overwrite
                ZipEntry ze = z.getEntry("stories/" + e.getKey());
                File parent = dst.getParentFile();
                List<File> madeDirs = new ArrayList<>();
                for (File p = parent; p != null && !p.exists(); p = p.getParentFile()) madeDirs.add(0, p);
                if (!parent.isDirectory() && !parent.mkdirs()) throw new IOException("cannot create " + parent);
                created.addAll(madeDirs);
                File tmp = new File(parent, "." + dst.getName() + ".import");
                created.add(tmp);
                MessageDigest md = Util.digest("SHA-256");
                long written = 0;
                try (InputStream in = z.getInputStream(ze); OutputStream o = new FileOutputStream(tmp)) {
                    byte[] buf = new byte[1 << 16];
                    int r;
                    while ((r = in.read(buf)) > 0) {
                        written += r;
                        if (ze.getSize() >= 0 && written > ze.getSize()) throw new IOException("zip entry larger than declared: " + e.getKey());
                        md.update(buf, 0, r);
                        o.write(buf, 0, r);
                    }
                    if (o instanceof FileOutputStream) ((FileOutputStream) o).getFD().sync();
                }
                String want = sha.get("stories/" + e.getKey());
                if (want != null && !want.isEmpty() && !want.equals(Util.hex(md.digest()))) {
                    tmp.delete();
                    rep.badHash++;
                    rep.warnings.add("checksum mismatch, not imported: " + e.getKey());
                    continue;
                }
                if (!tmp.renameTo(dst)) throw new IOException("cannot write " + dst);
                created.add(dst);
                rep.files++;
                if (progress != null) progress.update(++n, total, e.getValue());
            }
            // ---------- phase 2: metadata (in memory, then one atomic save)
            List<Long> addedIds = new ArrayList<>();
            for (Map<String, Object> rec : toAdd) {
                long id = Json.lng(rec, "id");
                if (!lib.file(Json.str(rec, "html_path")).isFile()) { rep.warnings.add("story " + id + " not imported (file failed verification)"); continue; }
                if (!Json.str(rec, "cover_path").isEmpty() && !lib.file(Json.str(rec, "cover_path")).isFile()) rec.put("cover_path", "");
                Map<String, Object> local = lib.story(id);
                if (local != null) {
                    // keep local reading progress/bookmarks when they exist
                    Map<String, Object> lr = Json.obj(local, "reading");
                    if (lr != null && (Json.dbl(lr, "percent") > 0 || !"unread".equals(Json.str(lr, "status")))) rec.put("reading", lr);
                    if (!Json.arr(local, "bookmarks").isEmpty()) rec.put("bookmarks", local.get("bookmarks"));
                }
                rec.remove("id");
                lib.upsertStory(id, rec, true);
                lib.setState(id, "done", null);
                addedIds.add(id);
                rep.added++;
            }
            for (Map<String, Object> g : Json.objs(data, "groups")) {
                Map<String, Object> cur = lib.group(Json.lng(g, "id"));
                lib.upsertGroup(Json.lng(g, "id"), cur == null ? g : fillMissing(cur, g));
            }
            for (Map<String, Object> a : Json.objs(data, "authors")) {
                Map<String, Object> cur = lib.author(Json.lng(a, "id"));
                lib.upsertAuthor(Json.lng(a, "id"), cur == null ? a : fillMissing(cur, a));
            }
            Map<Long, Long> idmap = new HashMap<>();
            for (Map<String, Object> f : Json.objs(data, "folders")) {
                long gid = Json.lng(f, "group_id"), ff = Json.lng(f, "ff_folder_id"), aid = Json.lng(f, "author_id");
                Long local = null;
                for (Map<String, Object> lf : lib.listFolders()) {
                    if (gid > 0 && ff > 0 && Json.lng(lf, "group_id") == gid && Json.lng(lf, "ff_folder_id") == ff) { local = Json.lng(lf, "id"); break; }
                    if (aid > 0 && "author".equals(Json.str(f, "kind")) && Json.lng(lf, "author_id") == aid && "author".equals(Json.str(lf, "kind"))) { local = Json.lng(lf, "id"); break; }
                    if (!Json.str(f, "source_url").isEmpty() && Parser.normalizeUrl(Json.str(f, "source_url")).equals(Json.str(lf, "source_url"))) { local = Json.lng(lf, "id"); break; }
                    if (Json.str(f, "source_url").isEmpty() && gid == 0 && aid == 0 && Json.str(lf, "source_url").isEmpty()
                            && Json.str(lf, "name").equals(Json.str(f, "name")) && Json.str(lf, "kind").equals(Json.str(f, "kind"))) { local = Json.lng(lf, "id"); break; }
                }
                if (local == null) {
                    local = lib.ensureFolder(Json.str(f, "source_url"), Json.str(f, "name"), Json.str(f, "kind").isEmpty() ? "user" : Json.str(f, "kind"));
                    rep.folders++;
                }
                idmap.put(Json.lng(f, "id"), local);
                Map<String, Object> cur = lib.folder(local);
                Map<String, Object> upd = new LinkedHashMap<>();
                for (String k : new String[]{"group_id", "ff_folder_id", "author_id", "description_html", "image_url", "image_path", "removed", "name"}) {
                    Object v = f.get(k);
                    Object cv = cur.get(k);
                    boolean curEmpty = cv == null || "".equals(cv) || (cv instanceof Number && ((Number) cv).longValue() == 0);
                    if (v != null && !"".equals(v) && curEmpty) upd.put(k, v);
                }
                lib.updateFolder(local, upd);
            }
            Map<String, Object> mem = Json.obj(data, "memberships");
            for (Map<String, Object> f : Json.objs(data, "folders")) {
                long local = idmap.get(Json.lng(f, "id"));
                if (f.get("parent_id") != null && idmap.containsKey(Json.lng(f, "parent_id")) && lib.folder(local).get("parent_id") == null)
                    lib.setFolderParent(local, idmap.get(Json.lng(f, "parent_id")));
                List<Long> ids = new ArrayList<>();
                for (long sid : Json.longs(mem, String.valueOf(Json.lng(f, "id")))) if (lib.hasStory(sid)) ids.add(sid);
                lib.addToFolder(local, ids);
            }
            for (long id : addedIds) lib.writeMetadataJson(id);
            lib.saveAndNotify();
            created.clear();          // committed
            return rep;
        } finally {
            for (int i = created.size() - 1; i >= 0; i--) {     // failed import: remove only what this import created
                File f = created.get(i);
                if (f.isFile()) f.delete();
                else if (f.isDirectory()) { String[] l = f.list(); if (l == null || l.length == 0) f.delete(); }
            }
        }
    }

    static Map<String, Object> fillMissing(Map<String, Object> cur, Map<String, Object> incoming) {
        Map<String, Object> out = new LinkedHashMap<>();
        for (Map.Entry<String, Object> e : incoming.entrySet()) {
            Object cv = cur.get(e.getKey());
            if (cv == null || "".equals(cv)) out.put(e.getKey(), e.getValue());
        }
        return out;
    }

    /** List zip entry names (for diagnostics). */
    public static List<String> entries(File zip) throws IOException {
        List<String> out = new ArrayList<>();
        try (ZipFile z = new ZipFile(zip)) {
            Enumeration<? extends ZipEntry> en = z.entries();
            while (en.hasMoreElements()) out.add(en.nextElement().getName());
        }
        return out;
    }
}
