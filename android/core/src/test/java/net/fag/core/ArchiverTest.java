package net.fag.core;

import org.junit.AfterClass;
import org.junit.BeforeClass;
import org.junit.Test;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/** End-to-end tests of the Android archiver core against tests/mock_server.py (plain JVM, no Android). */
public class ArchiverTest {
    static MockServer mock;
    static File work;

    @BeforeClass
    public static void up() throws Exception {
        mock = new MockServer();
        work = new File(System.getProperty("fag.out", "build/test-output"), "libs-" + System.currentTimeMillis());
        work.mkdirs();
        System.out.println("mock server: " + mock.url + "   work dir: " + work);
    }

    @AfterClass
    public static void down() { if (mock != null) mock.stop(); }

    static class Env {
        final LibraryStore lib;
        final Settings s;
        final Http http;
        final Archiver arch;

        Env(String name, boolean fallback) {
            File root = new File(work, name);
            Util.deleteTree(root);
            lib = new LibraryStore(root);
            s = new Settings(new File(lib.privDir, "settings.json"));
            s.put("base_url", mock.url).put("fimfetch_url", mock.url).put("request_delay_ms", 0L).put("retry_base_ms", 30L)
                    .put("fallback_fimfetch", fallback);
            http = new Http(s, new Http.MemoryJar(null));
            arch = new Archiver(lib, http, s);
        }

        Map<String, Object> run(String url, String then) throws Exception {
            long id = arch.submit(url, then);
            arch.start();
            assertTrue("queue did not finish", arch.waitIdle(120000));
            return arch.job(id);
        }
    }

    static List<Long> ids(Map<String, Object> job) { return Json.longs(Json.obj(job, "result"), "story_ids"); }

    static Map<String, Object> folderByFf(LibraryStore lib, long ff) {
        for (Map<String, Object> f : lib.listFolders()) if (Json.lng(f, "ff_folder_id") == ff) return f;
        return null;
    }

    // ------------------------------------------------------------------ story
    @Test
    public void storyIsArchivedValidatedAndReRead() throws Exception {
        Env e = new Env("story", false);
        Map<String, Object> job = e.run(mock.url + "/story/101/test-story-101", "all");
        assertEquals("done", Json.str(job, "state"));
        assertTrue(e.lib.isArchived(101));
        Map<String, Object> st = e.lib.story(101);
        assertEquals("Test Story 101", Json.str(st, "title"));
        assertEquals("Author2", Json.str(st, "author"));
        assertEquals(2, Json.lng(st, "chapters"));
        assertEquals(Arrays.asList("Chapter 1: Part 1", "Chapter 2: Part 2"), Json.strs(st, "chapter_titles"));
        assertTrue(Json.strs(st, "tags").size() >= 3);
        File html = e.lib.file(Json.str(st, "html_path"));
        assertNull(Parser.validateExport(Util.readBytes(html), -1, 2, "text/html"));
        assertTrue("cover saved", e.lib.file(Json.str(st, "cover_path")).isFile());
        assertEquals(".png", Util.imageExt(Util.readBytes(e.lib.file(Json.str(st, "cover_path")))));
        // a fresh store reads it back from library.json
        LibraryStore again = new LibraryStore(e.lib.root);
        assertTrue(again.isArchived(101));
        Map<String, Object> mj = Json.parseObject(Util.readText(new File(html.getParentFile(), "metadata.json")));
        assertEquals(101, Json.lng(mj, "id"));
        assertNoPartFiles(e.lib);
        System.out.println("story 101 archived: " + html.length() + " bytes, cover " + Json.str(st, "cover_path"));
    }

    static void assertNoPartFiles(LibraryStore lib) {
        List<String> bad = new ArrayList<>();
        find(lib.storiesDir, bad);
        assertTrue("leftover temp files: " + bad, bad.isEmpty());
    }

    static void find(File d, List<String> out) {
        File[] fs = d.listFiles();
        if (fs != null) for (File f : fs) {
            if (f.isDirectory()) find(f, out);
            else if (f.getName().endsWith(".part") || f.getName().endsWith(".tmp") || f.getName().endsWith(".import")) out.add(f.getPath());
        }
    }

    @Test
    public void brokenDownloadsAreFailuresNotSuccess() throws Exception {
        Env e = new Env("failures", false);
        e.arch.start();
        e.arch.queueStories(Arrays.asList(105L, 106L, 108L, 109L), false, null);
        assertTrue(e.arch.waitIdle(120000));
        Map<Long, Map<String, Object>> by = new HashMap<>();
        for (Map<String, Object> d : e.arch.downloads()) by.put(Json.lng(d, "sid"), d);
        assertEquals("incomplete", Json.str(by.get(105L), "code"));        // truncated transfer
        assertEquals("login_required", Json.str(by.get(106L), "code"));    // login page served with HTTP 200
        assertEquals("incomplete", Json.str(by.get(108L), "code"));        // no </html>
        assertEquals("not_found", Json.str(by.get(109L), "code"));         // 404
        for (long id : new long[]{105, 106, 108, 109}) {
            assertEquals("failed", Json.str(by.get(id), "state"));
            assertFalse("story " + id + " must not be archived", e.lib.isArchived(id));
        }
        assertNoPartFiles(e.lib);
        for (long id : new long[]{105, 106, 108, 109}) System.out.println(id + ": " + Json.str(by.get(id), "error"));
    }

    @Test
    public void fimfetchFallbackAndFlakyRetry() throws Exception {
        Env e = new Env("fallback", true);
        e.arch.start();
        e.arch.queueStories(Arrays.asList(106L, 107L, 108L), false, null);
        assertTrue(e.arch.waitIdle(120000));
        assertTrue(e.lib.isArchived(106));
        assertEquals("fimfetch", Json.str(e.lib.story(106), "source"));
        assertTrue("flaky 500s retried", e.lib.isArchived(107));
        assertEquals("fimfiction", Json.str(e.lib.story(107), "source"));
        assertFalse("108 is broken on both sources", e.lib.isArchived(108));
    }

    // ------------------------------------------------------------------ author
    @Test
    public void authorIndexFollowsPaginationAndKeepsOnlyAuthoredStories() throws Exception {
        Env e = new Env("author", false);
        Map<String, Object> job = e.run(mock.url + "/user/900/Author0", "none");
        assertEquals("indexed", Json.str(job, "state"));
        assertEquals(Arrays.asList(102L, 105L, 108L, 111L), ids(job));          // 101 (by user 902) is not this author's
        assertEquals(2, Json.lng(job, "pages"));
        Map<String, Object> a = e.lib.author(900);
        assertEquals("Author0", Json.str(a, "name"));
        assertTrue(Pattern.matches("_authors/900/img-[0-9a-f]{16}\\.png", Json.str(a, "avatar_path")));
        assertTrue(e.lib.file(Json.str(a, "avatar_path")).isFile());
        long fid = Json.lng(Json.obj(job, "result"), "folder_id");
        Map<String, Object> f = e.lib.folder(fid);
        assertEquals("author", Json.str(f, "kind"));
        assertEquals(900, Json.lng(f, "author_id"));
        assertEquals("Author0", Json.str(f, "name"));
        assertEquals(Arrays.asList(102L, 105L, 108L, 111L), e.lib.folderStoryIds(fid));
        assertTrue("index only: nothing downloaded", e.lib.archivedIds().isEmpty());
        // download only new after one story was archived already
        e.arch.queueStories(Arrays.asList(102L), false, null);
        assertTrue(e.arch.waitIdle(60000));
        int n = e.arch.queueFromJob(Json.lng(job, "id"), "new", null, null);
        assertEquals(3, n);
    }

    // ------------------------------------------------------------------ group
    @Test
    public void groupIndexExactIdNestedFoldersSimilarGroupsIgnoredImagesCached() throws Exception {
        Env e = new Env("group", false);
        Map<String, Object> job = e.run(mock.url + "/group/1/test-group", "none");
        assertEquals("indexed", Json.str(job, "state"));
        Map<String, Object> g = e.lib.group(1);
        assertEquals("Test Group", Json.str(g, "name"));
        assertEquals("Boss", Json.str(g, "founder"));
        assertEquals(1234, Json.lng(Json.obj(g, "stats"), "members"));
        for (String k : new String[]{"icon_path", "banner_path"}) {
            assertTrue(k + " " + Json.str(g, k), Pattern.matches("_groups/1/img-[0-9a-f]{16}\\.png", Json.str(g, k)));
            assertEquals(Util.sha1(Json.str(g, k.replace("path", "url"))).substring(0, 16), Json.str(g, k).substring(14, 30));
            assertTrue(e.lib.file(Json.str(g, k)).isFile());
        }
        assertTrue("icon is this group's, not the similar group's", Json.str(g, "icon_url").endsWith("cfyb-1-128"));
        assertTrue(Json.str(g, "description_html").contains("src=\"ffa-local:_groups/1/img-"));
        assertNull("group 2 (similar groups box) not indexed", e.lib.group(2));
        Set<Long> ffs = new HashSet<>();
        for (Map<String, Object> f : e.lib.listFolders()) {
            assertEquals("every folder belongs to group 1", 1, Json.lng(f, "group_id"));
            ffs.add(Json.lng(f, "ff_folder_id"));
        }
        assertEquals(new HashSet<>(Arrays.asList(2L, 3L, 4L, 5L)), ffs);     // 4 is only on folder-list page 2, 5 is nested
        Map<String, Object> f3 = folderByFf(e.lib, 3), f5 = folderByFf(e.lib, 5), f2 = folderByFf(e.lib, 2);
        assertEquals("Sub Folder", Json.str(f5, "name"));
        assertEquals(Json.lng(f3, "id"), Json.lng(f5, "parent_id"));
        assertEquals("One Human Folder", Json.str(f2, "name"));
        assertTrue("folder image cached", e.lib.file(Json.str(f3, "image_path")).isFile());
        assertFalse("repeated title removed from description", Json.str(f5, "description_html").contains(">Sub Folder<"));
        List<Long> all = ids(job);
        assertFalse("sidebar story 999 ignored", all.contains(999L));
        assertEquals(new HashSet<>(Arrays.asList(101L, 102L, 103L, 104L, 105L, 106L, 107L, 108L, 109L, 110L, 111L)), new HashSet<>(all));
        assertEquals(Arrays.asList(101L, 102L, 103L, 104L, 105L, 106L, 107L, 108L, 109L, 110L, 111L), e.lib.folderStoryIds(Json.lng(f2, "id")));
        assertEquals(Arrays.asList(101L, 102L, 111L), e.lib.folderStoryIds(Json.lng(f3, "id")));
        assertEquals(Arrays.asList(103L), e.lib.folderStoryIds(Json.lng(f5, "id")));
        // blacklist is off by default: nothing excluded
        assertTrue(Json.obj(Json.obj(job, "result"), "excluded").isEmpty());
        System.out.println("group folders: " + e.lib.listFolders().size() + ", stories found: " + all.size());

        // stage 2: download all; story 101 (in folders 2 and 3) is stored once
        e.s.put("fallback_fimfetch", true);
        int queued = e.arch.queueFromJob(Json.lng(job, "id"), "all", null, null);
        assertEquals(11, queued);
        assertTrue(e.arch.waitIdle(180000));
        int dirs101 = 0;
        for (File d : e.lib.storiesDir.listFiles()) if (d.isDirectory() && LibraryStore.dirStoryId(d) == 101) dirs101++;
        assertEquals("deduplicated", 1, dirs101);
        Map<String, Object> lj = Json.parseObject(Util.readText(new File(e.lib.root, "library.json")));
        int n101 = 0;
        for (Map<String, Object> s : Json.objs(lj, "stories")) if (Json.lng(s, "id") == 101) n101++;
        assertEquals(1, n101);
        Map<String, Object> mem = Json.obj(lj, "memberships");
        assertTrue(Json.longs(mem, String.valueOf(Json.lng(f2, "id"))).contains(101L));
        assertTrue(Json.longs(mem, String.valueOf(Json.lng(f3, "id"))).contains(101L));
        assertEquals(10, e.lib.archivedIds().size());                   // 108 is broken on both sources
        System.out.println("archived after download all: " + e.lib.archivedIds());
    }

    @Test
    public void singleGroupFolderKeepsItsRealIdentity() throws Exception {
        Env e = new Env("folder", false);
        Map<String, Object> job = e.run(mock.url + "/group/1/folder/3/second-folder", "none");
        assertEquals("indexed", Json.str(job, "state"));
        Map<String, Object> f3 = folderByFf(e.lib, 3), f5 = folderByFf(e.lib, 5);
        assertNotNull(f3);
        assertEquals("Second Folder", Json.str(f3, "name"));
        assertEquals(1, Json.lng(f3, "group_id"));
        assertEquals(Json.lng(f3, "id"), Json.lng(f5, "parent_id"));
        assertNull("only the requested folder", folderByFf(e.lib, 2));
        assertEquals("Test Group", Json.str(e.lib.group(1), "name"));
        assertEquals(new HashSet<>(Arrays.asList(101L, 102L, 111L, 103L)), new HashSet<>(ids(job)));
    }

    @Test
    public void groupIdentityMismatchIsRejectedAndChallengesAreReported() throws Exception {
        com.sun.net.httpserver.HttpServer hs = com.sun.net.httpserver.HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        final int[] hits429 = {0};
        hs.createContext("/", ex -> {
            String p = ex.getRequestURI().getPath();
            int code = 200;
            String body;
            if (p.startsWith("/group/5")) body = "<html><head><title>Other</title><link rel=\"canonical\" href=\"/group/6/other\"></head><body>x</body></html>";
            else if (p.startsWith("/cf")) { code = 503; body = "<html><head><title>Just a moment...</title></head><body><div id=\"cf-chl\">challenge-platform</div></body></html>"; }
            else if (p.startsWith("/limited")) {
                if (hits429[0]++ == 0) { code = 429; ex.getResponseHeaders().add("Retry-After", "1"); body = "slow down"; }
                else body = "<html><body>ok now</body></html>";
            } else if (p.startsWith("/redir")) { code = 302; ex.getResponseHeaders().add("Location", "file:///etc/passwd"); body = ""; }
            else body = "<html><head><title>Log In</title></head><body><input type=password></body></html>";
            byte[] b = body.getBytes("UTF-8");
            ex.sendResponseHeaders(code, b.length == 0 ? -1 : b.length);
            if (b.length > 0) ex.getResponseBody().write(b);
            ex.close();
        });
        hs.start();
        String base = "http://127.0.0.1:" + hs.getAddress().getPort();
        try {
            Env e = new Env("identity", false);
            e.s.put("base_url", base);
            try {
                new Indexer(e.lib, e.http).indexGroup(base + "/group/5/x", 0, null, null, null, null);
                fail("group with a different canonical id accepted");
            } catch (FetchError fe) {
                assertEquals("invalid", fe.code);
                System.out.println("identity check: " + fe.getMessage());
            }
            final List<String> browser = new ArrayList<>();
            e.http.listener = (url, code) -> browser.add(code);
            try { e.http.get(base + "/cf", null, false); fail(); } catch (FetchError fe) { assertEquals("challenge", fe.code); }
            try { e.http.get(base + "/login-page", null, false); fail(); } catch (FetchError fe) { assertEquals("login_required", fe.code); }
            assertEquals(Arrays.asList("challenge", "login_required"), browser);
            long t0 = System.currentTimeMillis();
            Http.Response r = e.http.get(base + "/limited", null, false);
            assertTrue(r.text().contains("ok now"));
            assertTrue("Retry-After honoured", System.currentTimeMillis() - t0 >= 900);
            try { e.http.get(base + "/redir", null, false); fail(); } catch (FetchError fe) { assertEquals("invalid", fe.code); }
        } finally {
            hs.stop(0);
        }
    }

    // --------------------------------------------------------------- blacklist
    @Test
    public void blacklistOffByDefaultExcludedStayVisibleAndCanBeOverridden() throws Exception {
        Env e = new Env("blacklist", true);
        assertFalse(e.s.getBool("tag_blacklist_enabled", true));
        e.s.put("tag_blacklist_enabled", true).put("tag_blacklist", new ArrayList<Object>(Arrays.asList("Comedy")));
        Map<String, Object> job = e.run(mock.url + "/group/1/folder/5/sub-folder", "none");
        // folder 5 holds story 103, whose tags include Comedy? compute expected from the catalog instead of hard-coding
        List<Long> found = ids(job);
        Map<String, Object> excl = Json.obj(Json.obj(job, "result"), "excluded");
        Set<Long> expectExcluded = new HashSet<>();
        for (long id : found) if (Json.strs(e.lib.story(id), "tags").contains("Comedy")) expectExcluded.add(id);
        Set<Long> got = new HashSet<>();
        for (String k : excl.keySet()) got.add(Long.parseLong(k));
        assertEquals(expectExcluded, got);
        // a folder where some stories are excluded and some are not
        Map<String, Object> job2 = e.run(mock.url + "/group/1/folder/3/second-folder", "none");
        Map<String, Object> excl2 = Json.obj(Json.obj(job2, "result"), "excluded");
        assertFalse("some stories excluded", excl2.isEmpty());
        assertTrue("excluded stories stay in the index result", ids(job2).containsAll(toIds(excl2.keySet())));
        e.arch.queueFromJob(Json.lng(job2, "id"), "all", null, null);
        assertTrue(e.arch.waitIdle(120000));
        long excludedId = toIds(excl2.keySet()).get(0);
        assertFalse(e.lib.isArchived(excludedId));
        String st = "";
        for (Map<String, Object> d : e.arch.downloads()) if (Json.lng(d, "sid") == excludedId) st = Json.str(d, "state");
        assertEquals("excluded", st);
        for (long id : ids(job2)) if (!excl2.containsKey(String.valueOf(id))) assertTrue(e.lib.isArchived(id));
        // override
        e.arch.queueFromJob(Json.lng(job2, "id"), "selected", Arrays.asList(excludedId), Arrays.asList(excludedId));
        assertTrue(e.arch.waitIdle(60000));
        assertTrue("override archives the excluded story", e.lib.isArchived(excludedId));
        System.out.println("excluded " + excl2 + "; override archived " + excludedId);
    }

    static List<Long> toIds(Set<String> keys) {
        List<Long> out = new ArrayList<>();
        for (String k : keys) out.add(Long.parseLong(k));
        return out;
    }

    // ---------------------------------------------------------------- recovery
    @Test
    public void killedProcessResumesQueue() throws Exception {
        File root = new File(work, "killed");
        Util.deleteTree(root);
        ProcessBuilder pb = new ProcessBuilder(new File(System.getProperty("java.home"), "bin/java").getPath(), "-cp",
                System.getProperty("java.class.path"), "net.fag.core.Cli", root.getPath(), mock.url, "250", "submit",
                mock.url + "/group/1/folder/2/test-folder", "all");
        pb.redirectErrorStream(true);
        pb.redirectOutput(new File(work, "killed-cli.log"));
        Process p = pb.start();
        long end = System.currentTimeMillis() + 120000;
        int archived = 0;
        while (System.currentTimeMillis() < end) {
            Thread.sleep(100);
            File lj = new File(root, "library.json");
            if (!lj.isFile()) continue;
            try { archived = Json.objs(Json.parseObject(Util.readText(lj)), "stories").size(); } catch (Exception ignored) { }
            if (archived >= 3) break;
        }
        p.destroyForcibly();          // SIGKILL: no shutdown hooks, no final save
        p.waitFor();
        assertTrue("killed after some progress (archived " + archived + ")", archived >= 3);
        Map<String, Object> q = Json.parseObject(Util.readText(new File(root, ".fag/jobs.json")));
        int pending = 0;
        for (Map<String, Object> d : Json.objs(q, "downloads"))
            if ("queued".equals(Json.str(d, "state")) || "running".equals(Json.str(d, "state"))) pending++;
        assertTrue("work left when killed", pending > 0);
        System.out.println("killed with " + archived + " archived, " + pending + " queued/running");

        LibraryStore lib = new LibraryStore(root);           // also removes .part leftovers
        Settings s = new Settings(new File(lib.privDir, "settings.json"));
        s.put("request_delay_ms", 0L);
        Archiver arch = new Archiver(lib, new Http(s, null), s);
        for (Map<String, Object> d : arch.downloads()) assertFalse("running reset to queued", "running".equals(Json.str(d, "state")));
        arch.start();
        assertTrue(arch.waitIdle(180000));
        arch.shutdown();
        Set<Long> expect = new HashSet<>(Arrays.asList(101L, 102L, 103L, 104L, 105L, 106L, 107L, 109L, 110L, 111L));
        assertEquals(expect, new HashSet<>(lib.archivedIds()));
        assertNoPartFiles(lib);
        Json.parseObject(Util.readText(new File(root, "library.json")));      // still valid JSON
        System.out.println("resumed: archived " + lib.archivedIds().size() + ", counts " + arch.counts());
    }

    @Test
    public void lostLibraryJsonIsRebuiltFromStoryFolders() throws Exception {
        Env e = new Env("rebuild", false);
        e.run(mock.url + "/story/102", "all");
        e.run(mock.url + "/story/103", "all");
        new File(e.lib.root, "library.json").delete();
        new File(e.lib.privDir, "catalog.json").delete();
        LibraryStore again = new LibraryStore(e.lib.root);
        assertEquals(new HashSet<>(Arrays.asList(102L, 103L)), new HashSet<>(again.archivedIds()));
        assertTrue(again.loadWarnings.toString(), again.loadWarnings.toString().contains("Recovered 2"));
    }

    // -------------------------------------------------------------- export/import
    @Test
    public void fagzRoundTripMergeAndSafety() throws Exception {
        Env a = new Env("export-src", true);
        a.run(mock.url + "/group/1/test-group", "all");
        assertTrue(a.arch.waitIdle(180000));
        a.lib.setReading(101, Json.map("status", "reading", "chapter", 1L, "chapter_frac", 0.5, "percent", 60.0));
        a.lib.addBookmark(101, 1, 0.25, "a line", "note");
        a.lib.save();
        File fagz = new File(work, "roundtrip.fagz");
        try (OutputStream o = new FileOutputStream(fagz)) {
            ArchiveIO.writeArchive(a.lib, ArchiveIO.select(a.lib, "all", null), o, null, "test", null, null);
        }
        ArchiveIO.Verify v = ArchiveIO.verify(fagz);
        assertTrue("sha256 verification: " + v.bad, v.ok);
        assertTrue(v.checked > 12);
        try (ZipFile z = new ZipFile(fagz)) {
            assertNotNull(z.getEntry("library.js"));
            Map<String, Object> man = Json.parseObject(new String(Util.readAll(z.getInputStream(z.getEntry("fag-archive.json")), 1 << 24), "UTF-8"));
            assertEquals("fag-archive", Json.str(man, "format"));
            assertEquals(10, Json.lng(Json.obj(man, "counts"), "stories"));
        }
        System.out.println("exported " + fagz.length() + " bytes, verified " + v.checked + " files");

        // fresh library
        Env b = new Env("import-fresh", false);
        ArchiveIO.ImportReport r = ArchiveIO.importArchive(b.lib, fagz, null);
        assertEquals(10, r.added);
        assertEquals(0, r.badHash);
        for (long id : a.lib.archivedIds()) {
            assertTrue(b.lib.isArchived(id));
            assertEquals(Util.sha256(a.lib.file(Json.str(a.lib.story(id), "html_path"))), Util.sha256(b.lib.file(Json.str(b.lib.story(id), "html_path"))));
        }
        assertEquals("Test Group", Json.str(b.lib.group(1), "name"));
        assertTrue(b.lib.file(Json.str(b.lib.group(1), "icon_path")).isFile());
        Map<String, Object> f5 = folderByFf(b.lib, 5), f3 = folderByFf(b.lib, 3);
        assertEquals(Json.lng(f3, "id"), Json.lng(f5, "parent_id"));
        assertEquals(60.0, Json.dbl(Json.obj(b.lib.story(101), "reading"), "percent"), 0.001);
        assertEquals(1, Json.arr(b.lib.story(101), "bookmarks").size());
        // the imported library re-exports and verifies
        ByteArrayOutputStream again = new ByteArrayOutputStream();
        ArchiveIO.writeArchive(b.lib, ArchiveIO.select(b.lib, "all", null), again, null, "", null, null);
        assertTrue(again.size() > 1000);

        // second import of the same archive adds nothing
        ArchiveIO.ImportReport r2 = ArchiveIO.importArchive(b.lib, fagz, null);
        assertEquals(0, r2.added);
        assertEquals(10, r2.skippedExisting);

        // merge never overwrites: library C has its own (different) copy of 101 and reading progress
        Env c = new Env("import-merge", false);
        c.run(mock.url + "/story/101", "all");
        File mine = c.lib.file(Json.str(c.lib.story(101), "html_path"));
        byte[] local = (new String(Util.readBytes(mine), "UTF-8").replace("</body>", "<!-- local copy --></body>")).getBytes("UTF-8");
        Util.atomicWrite(mine, local);
        c.lib.setReading(101, Json.map("status", "reading", "percent", 12.0));
        c.lib.save();
        ArchiveIO.ImportReport r3 = ArchiveIO.importArchive(c.lib, fagz, null);
        assertEquals(9, r3.added);
        assertEquals(1, r3.skippedExisting);
        assertEquals(Util.sha256(local), Util.sha256(mine));
        assertEquals(12.0, Json.dbl(Json.obj(c.lib.story(101), "reading"), "percent"), 0.001);
        System.out.println("merge: added " + r3.added + ", kept existing " + r3.skippedExisting);
    }

    static File zip(String name, Map<String, byte[]> entries) throws IOException {
        File f = new File(work, name);
        try (ZipOutputStream z = new ZipOutputStream(new FileOutputStream(f))) {
            for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                z.putNextEntry(new ZipEntry(e.getKey()));
                z.write(e.getValue());
                z.closeEntry();
            }
        }
        return f;
    }

    @Test
    public void importRefusesNewerVersionsZipSlipAndBadChecksums() throws Exception {
        Env e = new Env("import-safety", false);
        Map<String, byte[]> m = new LinkedHashMap<>();
        m.put("library.json", "{\"format\":\"fag-archive\",\"version\":2,\"stories\":[],\"folders\":[]}".getBytes("UTF-8"));
        try { ArchiveIO.importArchive(e.lib, zip("v2.fagz", m), null); fail("version 2 accepted"); } catch (IOException ex) { assertTrue(ex.getMessage().contains("version")); }

        String html = "<!DOCTYPE html><html><head></head><body><header><h1>Evil</h1></header><article class=\"chapter\"><h1>c</h1><p>x</p></article></body></html>";
        m.clear();
        m.put("library.json", ("{\"format\":\"fag-archive\",\"version\":1,\"folders\":[],\"memberships\":{},\"stories\":["
                + "{\"id\":7001,\"title\":\"Evil\",\"html_path\":\"../../escape/story.html\"},"
                + "{\"id\":7002,\"title\":\"Bad hash\",\"html_path\":\"Bad hash/story.html\"},"
                + "{\"id\":7003,\"title\":\"Fine\",\"html_path\":\"Fine/story.html\"}]}").getBytes("UTF-8"));
        m.put("stories/../../escape/story.html", html.getBytes("UTF-8"));
        m.put("stories/Bad hash/story.html", html.getBytes("UTF-8"));
        m.put("stories/Fine/story.html", html.getBytes("UTF-8"));
        m.put("fag-archive.json", ("{\"format\":\"fag-archive\",\"version\":1,\"files\":[{\"path\":\"stories/Bad hash/story.html\",\"size\":1,"
                + "\"sha256\":\"0000\"},{\"path\":\"stories/Fine/story.html\",\"size\":1,\"sha256\":\"" + Util.sha256(html.getBytes("UTF-8")) + "\"}]}").getBytes("UTF-8"));
        ArchiveIO.ImportReport r = ArchiveIO.importArchive(e.lib, zip("evil.fagz", m), null);
        assertEquals(1, r.added);
        assertTrue(e.lib.isArchived(7003));
        assertFalse(e.lib.isArchived(7001));
        assertFalse(e.lib.isArchived(7002));
        assertEquals(1, r.badHash);
        assertFalse("nothing written outside the library", new File(e.lib.root.getParentFile(), "escape").exists());
        assertFalse(new File(e.lib.storiesDir, "Bad hash/story.html").exists());
        assertNoPartFiles(e.lib);
        System.out.println("import safety warnings: " + r.warnings);
    }

    // ---------------------------------------------------------- epub / html
    @Test
    public void epubAndHtmlLibraryExports() throws Exception {
        Env e = new Env("formats", false);
        e.run(mock.url + "/story/104", "all");
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        Epub.writeMany(e.lib, Arrays.asList(104L), b, null, null);
        File ep = new File(work, "104.epub");
        try (FileOutputStream o = new FileOutputStream(ep)) { o.write(b.toByteArray()); }
        try (ZipFile z = new ZipFile(ep)) {
            ZipEntry first = z.entries().nextElement();
            assertEquals("mimetype", first.getName());
            assertEquals(ZipEntry.STORED, first.getMethod());
            javax.xml.parsers.DocumentBuilderFactory f = javax.xml.parsers.DocumentBuilderFactory.newInstance();
            f.setNamespaceAware(true);
            for (String n : new String[]{"OEBPS/content.opf", "OEBPS/ch0001.xhtml", "OEBPS/nav.xhtml", "OEBPS/toc.ncx", "OEBPS/title.xhtml"})
                f.newDocumentBuilder().parse(z.getInputStream(z.getEntry(n)));      // well-formed XML
            assertNotNull(z.getEntry("OEBPS/cover.png"));
        }
        final File assets = new File(System.getProperty("fag.assets"));
        ByteArrayOutputStream h = new ByteArrayOutputStream();
        ArchiveIO.writeArchive(e.lib, ArchiveIO.select(e.lib, "all", null), h, name -> Util.readBytes(new File(assets, name)), "", null, null);
        File hz = new File(work, "html-library.zip");
        try (FileOutputStream o = new FileOutputStream(hz)) { o.write(h.toByteArray()); }
        List<String> names = ArchiveIO.entries(hz);
        for (String n : ArchiveIO.READER_FILES) assertTrue(n, names.contains(n));
        String dir = Json.str(e.lib.story(104), "local_dir");
        assertTrue(names.contains("stories/" + dir + "/read.html"));
        assertTrue(ArchiveIO.verify(hz).ok);
        try (ZipFile z = new ZipFile(hz)) {
            String read = new String(Util.readAll(z.getInputStream(z.getEntry("stories/" + dir + "/read.html")), 1 << 24), "UTF-8");
            assertTrue(read.contains("FAG_ID=104"));
            assertEquals(Util.sha256(e.lib.file(Json.str(e.lib.story(104), "html_path"))),
                    Util.sha256(Util.readAll(z.getInputStream(z.getEntry("stories/" + dir + "/story.html")), 1 << 24)));
        }
        System.out.println("epub " + ep.length() + " bytes; html library " + hz.length() + " bytes, " + names.size() + " entries");

        // with themes: every installed theme, a selector and the default, like a desktop export
        final Themes.Store ts = new Themes.Store(new File(work, "export-themes"));
        try (java.io.FileInputStream in = new java.io.FileInputStream(new File(System.getProperty("fag.repo"), "assets/themes/midnight-library.fagtheme"))) {
            assertEquals("midnight-library", ts.importPackage(in, Themes.HEADER_CHECK, null));
        }
        ThemePack.Source src = new ThemePack.Source() {
            public List<Map<String, Object>> list() { return ts.list(); }
            public String defaultId() { return "midnight-library"; }
            public File asset(String id, String rel) throws IOException { return ts.assetFile(id, rel); }
            public byte[] packageBytes(String id) throws IOException { return ts.export(id); }
        };
        ByteArrayOutputStream ht = new ByteArrayOutputStream();
        ArchiveIO.writeArchive(e.lib, ArchiveIO.select(e.lib, "all", null), ht, name -> Util.readBytes(new File(assets, name)), src, "", null, null);
        File htz = new File(work, "html-library-themed.zip");
        try (FileOutputStream o = new FileOutputStream(htz)) { o.write(ht.toByteArray()); }
        assertTrue(ArchiveIO.verify(htz).ok);
        List<String> tn = ArchiveIO.entries(htz);
        for (String n : new String[]{"themes/themes.js", "themes/theme.js", "themes/midnight-library.css", "themes/fimfiction-dark.css",
                "themes/midnight-library/bg.jpg", "themes/midnight-library/logo.png", "themes/packages/midnight-library.fagtheme"})
            assertTrue(n, tn.contains(n));
        try (ZipFile z = new ZipFile(htz)) {
            String idx = new String(Util.readAll(z.getInputStream(z.getEntry("index.html")), 1 << 24), "UTF-8");
            assertFalse(idx.contains("{default}"));
            assertTrue(idx.contains("themes/midnight-library.css"));
            String tj = new String(Util.readAll(z.getInputStream(z.getEntry("themes/themes.js")), 1 << 20), "UTF-8");
            assertTrue(tj, tj.contains("FAG_DEFAULT_THEME = \"midnight-library\""));
            String read = new String(Util.readAll(z.getInputStream(z.getEntry("stories/" + dir + "/read.html")), 1 << 24), "UTF-8");
            assertTrue(read.contains("<html class=\"fagstory\"") || read.contains("<HTML class=\"fagstory\""));
            assertTrue(read.contains("themes/theme.js"));
            byte[] css = Util.readAll(z.getInputStream(z.getEntry("themes/midnight-library.css")), 1 << 20);
            File out = new File("build/android-midnight-library.css");      // compared with the desktop CSS in tests/test_themes.py
            try (FileOutputStream o = new FileOutputStream(out)) { o.write(css); }
        }
    }

    // ------------------------------------------------------------------ themes
    @Test
    public void themePackageRoundTripAndValidation() throws Exception {
        File dir = new File(work, "themes");
        Util.deleteTree(dir);
        Themes.Store store = new Themes.Store(dir);
        byte[] png = Util.readBytes(new File(System.getProperty("fag.repo"), "assets/icons/app.png"));
        Map<String, Object> t = Json.map("format", "fag-theme", "version", 1L, "id", "Midnight Library!", "name", "Midnight Library",
                "base", "dark", "app", Json.map("bg", "#14182A", "text", "#e8e2d4", "accent", "d9a441", "top", "not-a-colour"),
                "reader", Json.map("bg", "#1b2035", "fg", "#e6dfcf", "bg_image", "assets/background.png", "bg_opacity", 3.0),
                "logos", Json.map("app", "assets/logo.png", "reader", "/etc/passwd"));
        Map<String, byte[]> assets = new LinkedHashMap<>();
        assets.put("assets/background.png", png);
        assets.put("assets/logo.png", png);
        byte[] pkg = Themes.write(t, assets);
        // add hostile entries to the package by hand
        Map<String, byte[]> hostile = new LinkedHashMap<>();
        try (java.util.zip.ZipInputStream zi = new java.util.zip.ZipInputStream(new java.io.ByteArrayInputStream(pkg))) {
            ZipEntry ze;
            while ((ze = zi.getNextEntry()) != null) hostile.put(ze.getName(), Util.readAll(zi, 1 << 26));
        }
        hostile.put("assets/../../escape.png", png);
        hostile.put("assets/big.png", new byte[9 * 1024 * 1024]);
        hostile.put("assets/fake.png", "not an image".getBytes("UTF-8"));
        File hp = zip("hostile.fagtheme", hostile);
        List<String> warn = new ArrayList<>();
        String id;
        try (java.io.FileInputStream in = new java.io.FileInputStream(hp)) { id = store.importPackage(in, Themes.HEADER_CHECK, warn); }
        assertEquals("midnight-library", id);
        Map<String, Object> got = store.get(id);
        assertEquals("#14182a", Json.str(Json.obj(got, "app"), "bg"));
        assertEquals("#d9a441", Json.str(Json.obj(got, "app"), "accent"));
        assertFalse("invalid colour dropped", Json.obj(got, "app").containsKey("top"));
        assertEquals(1.0, Json.dbl(Json.obj(got, "reader"), "bg_opacity"), 0.0);
        assertFalse("absolute logo path refused", Json.obj(got, "logos").containsKey("reader"));
        assertTrue(store.assetFile(id, "assets/background.png").isFile());
        assertFalse(new File(dir, "escape.png").exists());
        assertFalse(new File(dir, id + "/assets/big.png").exists());
        assertFalse(new File(dir, id + "/assets/fake.png").exists());
        System.out.println("theme import warnings: " + warn);
        // export -> import again: same colours, id clash resolved with -2
        byte[] out = store.export(id);
        String id2 = store.importPackage(new java.io.ByteArrayInputStream(out), Themes.HEADER_CHECK, null);
        assertEquals("midnight-library-2", id2);
        assertEquals(Json.obj(got, "app"), Json.obj(store.get(id2), "app"));
        assertEquals(Json.str(Json.obj(got, "reader"), "fg"), Json.str(Json.obj(store.get(id2), "reader"), "fg"));
        assertEquals("#e8e2d4", Json.str(Themes.appColours(store.get(id2)), "text"));
        assertEquals(Json.str(Themes.DARK, "panel"), Json.str(Themes.appColours(store.get(id2)), "panel"));
        // built-ins are listed and never overwritten; editing one creates a copy
        assertEquals(3 + 2, store.list().size());
        Map<String, Object> dark = Json.copy(store.get("fimfiction-dark"));
        Json.obj(dark, "app").put("accent", "#ff0000");
        String copyId = store.save(dark);
        assertFalse(copyId.equals("fimfiction-dark"));
        assertEquals("#ff0000", Json.str(Json.obj(store.get(copyId), "app"), "accent"));
        // newer version refused
        Map<String, Object> v2 = Json.copy(t);
        v2.put("version", 2L);
        // Themes.write always writes version 1, so build the v2 package by hand
        Map<String, byte[]> m = new LinkedHashMap<>();
        m.put("theme.json", Json.write(v2).getBytes("UTF-8"));
        try { Themes.read(new java.io.FileInputStream(zip("v2.fagtheme", m)), null, Themes.HEADER_CHECK); fail("v2 theme accepted"); } catch (IOException ex) {
            assertTrue(ex.getMessage().contains("newer"));
        }
    }

    // ------------------------------------------------------------------ parser
    @Test
    public void classifyUrls() {
        assertEquals("story:123", Parser.classifyUrl("123").toString());
        assertEquals("story:42", Parser.classifyUrl("https://www.fimfiction.net/story/42/some-title").toString());
        assertEquals("author:900", Parser.classifyUrl("https://www.fimfiction.net/user/900/Author0").toString());
        assertEquals("author:900", Parser.classifyUrl("https://www.fimfiction.net/user/900/Author0/stories").toString());
        assertEquals("group:1", Parser.classifyUrl("https://www.fimfiction.net/group/1/test-group").toString());
        Parser.Kind k = Parser.classifyUrl("https://www.fimfiction.net/group/1/test-group/folder/3/second-folder");
        assertEquals("group_folder:3", k.toString());
        assertEquals(1, k.groupId);
        assertEquals("group_folder:3", Parser.classifyUrl("fimfiction.net/group/1/folder/3/x").toString());
        assertEquals("unknown", Parser.classifyUrl("https://example.com/").kind);
        assertEquals("challenge", Parser.detectProblemPage("<title>Just a moment...</title><script src=/cdn-cgi/challenge-platform/x>", 403));
    }
}
