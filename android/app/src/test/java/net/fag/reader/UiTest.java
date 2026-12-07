package net.fag.reader;

import android.content.Intent;
import android.widget.AbsListView;

import net.fag.core.ArchiveIO;
import net.fag.core.Json;
import net.fag.core.Util;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/** Robolectric UI tests on the real activities: launch, navigation, back, rotation, reader progress, Wi-Fi transfer. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, qualifiers = "w360dp-h640dp-xhdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class UiTest {
    App app;

    @Before
    public void demo() throws Exception {
        app = (App) RuntimeEnvironment.getApplication();
        DemoData.install(app);
    }

    static int stories(MainActivity a) {
        AbsListView l = ((ListScreen) a.current).list;
        int n = 0;
        for (int i = 0; i < l.getAdapter().getCount(); i++) if (l.getAdapter().getItem(i) instanceof Rows.Story) n++;
        return n;
    }

    @Test
    public void launchShowsOnlyDownloadedStoriesAndFiltersWork() {
        MainActivity a = Robolectric.buildActivity(MainActivity.class).setup().get();
        Shots.settle();
        assertTrue(a.current instanceof LibraryScreens.Library);
        assertEquals(7, stories(a));                       // 9 known, 2 only indexed
        LibraryScreens.Library lib = (LibraryScreens.Library) a.current;
        lib.search.setText("lighthouse");
        Shots.settle();
        assertEquals(1, stories(a));
        assertTrue(a.current.onBack());                     // back clears the search first
        Shots.settle();
        assertEquals(7, stories(a));
        app.prefs.edit().putStringSet("lib_rating", new java.util.HashSet<>(java.util.Arrays.asList("Teen"))).apply();
        lib.reload();
        Shots.settle();
        assertEquals(2, stories(a));
        app.prefs.edit().remove("lib_rating").putBoolean("lib_all", true).apply();
        lib.reload();
        Shots.settle();
        assertEquals(9, stories(a));
    }

    @Test
    public void navigationBackAndRotationKeepTheStack() {
        ActivityController<MainActivity> c = Robolectric.buildActivity(MainActivity.class).setup();
        MainActivity a = c.get();
        a.select(2);
        a.push("group:" + DemoData.GROUP);
        long fid = app.lib.listFolders().get(0).get("id") instanceof Long ? (Long) app.lib.listFolders().get(0).get("id") : 1;
        a.push("folder:" + fid);
        a.push("story:501");
        Shots.settle();
        assertEquals(4, a.depth());
        assertTrue(a.current instanceof LibraryScreens.Story);

        c.recreate();                                       // rotation: destroy + recreate with saved state
        MainActivity b = c.get();
        assertTrue(b != a);
        Shots.settle();
        assertEquals(2, b.section);
        assertEquals(4, b.depth());
        assertTrue(b.current instanceof LibraryScreens.Story);

        b.onBackPressed();
        assertTrue(b.current instanceof CollectionScreens.Folder);
        b.onBackPressed();
        b.onBackPressed();
        assertTrue(b.current instanceof CollectionScreens.Groups);
        b.onBackPressed();                                  // section root -> Library
        assertEquals(0, b.section);
        assertFalse(b.isFinishing());
        b.onBackPressed();                                  // Library root -> leave
        assertTrue(b.isFinishing());
    }

    @Test
    public void everyRouteBuildsOnPhoneAndTablet() {
        MainActivity a = Robolectric.buildActivity(MainActivity.class).setup().get();
        String[] routes = {"library", "download", "job:1", "groups", "group:" + DemoData.GROUP, "authors", "author:" + DemoData.AUTHOR,
                "author:1002", "reading", "export", "export:group:" + DemoData.GROUP, "export:stories:501,502", "storage", "wifi", "settings",
                "themes", "theme-edit:fimfiction-light", "story:508", "story:999", "group:1", "folder:999"};
        for (String r : routes) {
            a.push(r);
            Shots.settle();
            assertNotNull(r, a.current.view);
            assertNotNull(r, a.current.title());
        }
    }

    @Test
    @Config(qualifiers = "w800dp-h1280dp-hdpi")
    public void tabletUsesNavigationRailAndGrid() {
        MainActivity a = Robolectric.buildActivity(MainActivity.class).setup().get();
        Shots.settle();
        assertTrue(a.wide);
        assertTrue(((ListScreen) a.current).list instanceof android.widget.GridView);
    }

    @Test
    public void readerSavesProgressAndBookmarksInLibrary() {
        Intent i = new Intent(app, ReaderActivity.class).putExtra("id", 502L).putExtra("chapter", 3).putExtra("frac", 0.5);
        ActivityController<ReaderActivity> c = Robolectric.buildActivity(ReaderActivity.class, i).setup();
        ReaderActivity r = c.get();
        assertEquals(3, r.chapter);
        r.writeReading("reading");
        Map<String, Object> rd = Json.obj(app.lib.story(502), "reading");
        assertEquals(3L, Json.lng(rd, "chapter"));
        assertEquals(0.5, Json.dbl(rd, "chapter_frac"), 1e-9);
        assertEquals((3 + 0.5) / 6 * 100, Json.dbl(rd, "percent"), 1e-6);
        r.go(5);
        assertEquals(5, r.chapter);
        r.go(9);                                            // past the last chapter: ignored
        assertEquals(5, r.chapter);
        app.lib.addBookmark(502, 5, 0.2, "x", "");
        c.pause().stop().destroy();
        app.lib.flush();
        // persisted in library.json (so it travels with exports)
        Map<String, Object> disk = Json.parseObject(readText(new File(app.lib.root, "library.json")));
        boolean found = false;
        for (Map<String, Object> s : Json.objs(disk, "stories"))
            if (Json.lng(s, "id") == 502) { found = true; assertEquals(1, Json.objs(s, "bookmarks").size()); assertEquals("reading", Json.str(Json.obj(s, "reading"), "status")); }
        assertTrue(found);
    }

    @Test
    public void wifiTransferNeedsTheTokenAndMergesUploads() throws Exception {
        // an archive from another library to send to the phone
        File other = new File(app.getCacheDir(), "other-lib");
        net.fag.core.LibraryStore src = new net.fag.core.LibraryStore(other);
        Object[] s = {777L, "A Postcard from the Coast", "Amber Lantern", 1002L, "Everyone", "Complete", 3000L, 1L, new String[]{"Slice of Life"},
                "A short one.", true, 0.0, 0xff3b68af};
        DemoData.addStory(src, s);
        File fagz = new File(app.getCacheDir(), "send.fagz");
        try (OutputStream o = new FileOutputStream(fagz)) { ArchiveIO.writeArchive(src, ArchiveIO.select(src, "all", null), o, null, "test", null, null); }

        WifiServer srv = new WifiServer(app, null);
        int port = srv.start();
        try {
            assertEquals(404, status(new URL("http://127.0.0.1:" + port + "/")));
            assertEquals(404, status(new URL("http://127.0.0.1:" + port + "/0123456789abcdef0123456789abcdef/")));
            String base = "http://127.0.0.1:" + port + "/" + srv.token + "/";
            assertEquals(200, status(new URL(base)));
            // download the library archive and verify every checksum
            HttpURLConnection d = (HttpURLConnection) new URL(base + "library.fagz").openConnection();
            File got = new File(app.getCacheDir(), "got.fagz");
            try (InputStream in = d.getInputStream(); OutputStream o = new FileOutputStream(got)) { Util.copy(in, o); }
            ArchiveIO.Verify v = ArchiveIO.verify(got);
            assertTrue(v.ok);
            assertTrue(v.checked >= 7);
            // upload: multipart form like a browser sends it
            String b = "----fagboundary42";
            ByteArrayOutputStream body = new ByteArrayOutputStream();
            body.write(("--" + b + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"send.fagz\"\r\nContent-Type: application/octet-stream\r\n\r\n").getBytes("UTF-8"));
            body.write(Util.readBytes(fagz));
            body.write(("\r\n--" + b + "--\r\n").getBytes("UTF-8"));
            HttpURLConnection u = (HttpURLConnection) new URL(base + "upload").openConnection();
            u.setDoOutput(true);
            u.setRequestMethod("POST");
            u.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + b);
            u.setFixedLengthStreamingMode(body.size());
            try (OutputStream o = u.getOutputStream()) { o.write(body.toByteArray()); }
            assertEquals(200, u.getResponseCode());
            String page = new String(Util.readAll(u.getInputStream(), 1 << 20), "UTF-8");
            assertTrue(page, page.contains("Added 1 stories"));
            assertTrue(app.lib.isArchived(777));
        } finally {
            srv.stop();
        }
    }

    @Test
    public void choosingAThemePersistsAndRestyles() {
        MainActivity a = Robolectric.buildActivity(MainActivity.class).setup().get();
        a.push("themes");
        Shots.settle();
        ((SettingsScreens.ThemeList) a.current).apply("midnight-orchard");
        assertEquals("midnight-orchard", app.prefs.getString("theme", ""));
        Ui.init(a);
        assertEquals(android.graphics.Color.parseColor("#1f3b2d"), Ui.c("top"));
    }

    static android.view.View find(android.view.View v, java.util.function.Predicate<android.view.View> p) {
        if (p.test(v)) return v;
        if (v instanceof android.view.ViewGroup) {
            android.view.ViewGroup g = (android.view.ViewGroup) v;
            for (int i = 0; i < g.getChildCount(); i++) {
                android.view.View r = find(g.getChildAt(i), p);
                if (r != null) return r;
            }
        }
        return null;
    }

    static android.view.View navButton(android.app.Activity a, String description) {
        return find(a.getWindow().getDecorView(), v -> v instanceof android.widget.ImageButton
                && description.contentEquals(String.valueOf(v.getContentDescription())));
    }

    static boolean hasText(android.app.Activity a, String text) {
        return find(a.getWindow().getDecorView(), v -> v instanceof android.widget.TextView
                && String.valueOf(((android.widget.TextView) v).getText()).contains(text)) != null;
    }

    @Test
    public void readerToolbarArrowAndCloseItemLeaveTheReader() {
        Intent i = new Intent(app, ReaderActivity.class).putExtra("id", 502L).putExtra("chapter", 1).putExtra("frac", 0.2);
        ReaderActivity r = Robolectric.buildActivity(ReaderActivity.class, i).setup().get();
        android.view.View back = navButton(r, "Close reader");
        assertNotNull("toolbar close arrow", back);
        assertFalse(r.isFinishing());
        back.performClick();
        assertTrue("toolbar arrow must close the reader", r.isFinishing());

        ReaderActivity r2 = Robolectric.buildActivity(ReaderActivity.class, i).setup().get();
        assertTrue(r2.onOptionsItemSelected(new org.robolectric.fakes.RoboMenuItem(6)));
        assertTrue("Close reader menu item", r2.isFinishing());
        ReaderActivity r3 = Robolectric.buildActivity(ReaderActivity.class, i).setup().get();
        assertTrue(r3.onOptionsItemSelected(new org.robolectric.fakes.RoboMenuItem(android.R.id.home)));
        assertTrue("android.R.id.home", r3.isFinishing());
    }

    @Test
    public void browserCloseArrowWorksAndRemembersTheVisit() {
        app.prefs.edit().putBoolean(App.BROWSER_VISITED, false).apply();
        BrowserActivity b = Robolectric.buildActivity(BrowserActivity.class, new Intent(app, BrowserActivity.class)).setup().get();
        android.view.View close = navButton(b, "Close");
        assertNotNull(close);
        close.performClick();
        assertTrue(app.browserVisited());
        // finishes at once, or first offers to retry failed items in the queue
        android.app.Dialog d = org.robolectric.shadows.ShadowDialog.getLatestDialog();
        assertTrue(b.isFinishing() || (d != null && d.isShowing()));
    }

    @Test
    public void firstStartExplainsTheBrowserCheckOnce() {
        app.prefs.edit().putBoolean(App.BROWSER_VISITED, false).putBoolean(App.BROWSER_INTRO_SHOWN, false).apply();
        org.robolectric.shadows.ShadowDialog.reset();
        Robolectric.buildActivity(MainActivity.class).setup().get();
        Shots.settle();
        android.app.Dialog d = org.robolectric.shadows.ShadowDialog.getLatestDialog();
        assertNotNull("first-run explanation", d);
        assertTrue(d.isShowing());
        assertTrue(app.prefs.getBoolean(App.BROWSER_INTRO_SHOWN, false));
        d.dismiss();
        org.robolectric.shadows.ShadowDialog.reset();
        MainActivity a = Robolectric.buildActivity(MainActivity.class).setup().get();
        Shots.settle();
        assertEquals("shown only once", null, org.robolectric.shadows.ShadowDialog.getLatestDialog());

        // the Download screen keeps saying it until the browser has been used
        a.select(1);
        Shots.settle();
        assertTrue(hasText(a, "First: open Fimfiction in the browser"));
        app.prefs.edit().putBoolean(App.BROWSER_VISITED, true).apply();
        a.current.refresh();
        Shots.settle();
        assertFalse(hasText(a, "First: open Fimfiction in the browser"));
        assertTrue(hasText(a, "If Fimfiction asks for a check again"));
    }

    @Test
    public void downloadingBeforeTheBrowserCheckAsksFirst() {
        app.prefs.edit().putBoolean(App.BROWSER_VISITED, false).apply();
        MainActivity a = Robolectric.buildActivity(MainActivity.class).setup().get();
        a.select(1);
        Shots.settle();
        DownloadScreens.Download dl = (DownloadScreens.Download) a.current;
        int before = app.archiver.downloads().size() + app.archiver.jobs().size();
        dl.url.setText("https://www.fimfiction.net/story/424242/a-story");
        org.robolectric.shadows.ShadowDialog.reset();
        dl.submit("none");
        android.app.Dialog d = org.robolectric.shadows.ShadowDialog.getLatestDialog();
        assertNotNull("asks to open the browser first", d);
        assertEquals("nothing queued yet", before, app.archiver.downloads().size() + app.archiver.jobs().size());
    }

    static int status(URL u) throws Exception {
        HttpURLConnection c = (HttpURLConnection) u.openConnection();
        try { return c.getResponseCode(); } finally { c.disconnect(); }
    }

    static String readText(File f) {
        try { return Util.readText(f); } catch (Exception e) { throw new RuntimeException(e); }
    }
}
