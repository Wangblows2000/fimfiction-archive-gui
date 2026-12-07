package net.fag.reader;

import android.content.Intent;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;

import java.io.File;

import static org.junit.Assert.assertTrue;

/**
 * JVM-rendered screenshots of the real activities with demo data (Robolectric native graphics). They are not device
 * captures: system bars are missing and WebView content (the story text in the reader) is not rendered.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class ScreenshotTest {
    App app;

    @Before
    public void demo() throws Exception {
        app = (App) RuntimeEnvironment.getApplication();
        DemoData.install(app);
    }

    MainActivity main() {
        ActivityController<MainActivity> c = Robolectric.buildActivity(MainActivity.class).setup();
        Shots.settle();
        return c.get();
    }

    void go(MainActivity a, int section, String route) {
        a.select(section);
        if (route != null) a.push(route);
        Shots.settle();
    }

    @Test
    @Config(qualifiers = "w360dp-h640dp-xhdpi")
    public void phone() throws Exception {
        MainActivity a = main();
        assertTrue(Shots.shot(a, "phone-library").length() > 10000);
        go(a, 0, "story:501");
        Shots.shot(a, "phone-story-details");
        go(a, 1, null);
        Shots.shot(a, "phone-downloader-queue");
        go(a, 1, "job:1");
        Shots.shot(a, "phone-index-result");
        go(a, 2, null);
        Shots.shot(a, "phone-groups");
        go(a, 2, "group:" + DemoData.GROUP);
        Shots.shot(a, "phone-group");
        long adventures = 0;
        for (java.util.Map<String, Object> f : app.lib.listFolders()) if ("Adventures".equals(net.fag.core.Json.str(f, "name"))) adventures = net.fag.core.Json.lng(f, "id");
        a.push("folder:" + adventures);
        Shots.settle();
        Shots.shot(a, "phone-folder");
        go(a, 3, null);
        Shots.shot(a, "phone-authors");
        go(a, 3, "author:" + DemoData.AUTHOR);
        Shots.shot(a, "phone-author");
        go(a, 4, null);
        Shots.shot(a, "phone-reading");
        go(a, 5, null);
        Shots.shot(a, "phone-export");
        a.push("storage");
        Shots.settle();
        Shots.shot(a, "phone-storage");
        a.push("settings");
        Shots.settle();
        Shots.shot(a, "phone-settings");
        a.push("themes");
        Shots.settle();
        Shots.shot(a, "phone-themes");
        a.push("theme-edit:midnight-orchard");
        Shots.settle();
        Shots.shot(a, "phone-theme-editor");
    }

    @Test
    @Config(qualifiers = "w360dp-h640dp-xhdpi")
    public void firstRun() throws Exception {
        app.prefs.edit().putBoolean(App.BROWSER_VISITED, false).putBoolean(App.BROWSER_INTRO_SHOWN, false).apply();
        MainActivity a = main();
        Shots.shotWithDialog(a, "phone-first-run");
        android.app.Dialog d = org.robolectric.shadows.ShadowDialog.getLatestDialog();
        if (d != null) d.dismiss();
        go(a, 1, null);
        Shots.shot(a, "phone-download-browser-check");
    }

    @Test
    @Config(qualifiers = "w360dp-h640dp-xhdpi")
    public void phoneDark() throws Exception {
        app.prefs.edit().putString("theme", "fimfiction-dark").apply();
        MainActivity a = main();
        Shots.shot(a, "phone-library-dark");
        go(a, 2, "group:" + DemoData.GROUP);
        Shots.shot(a, "phone-group-dark");
    }

    @Test
    @Config(qualifiers = "w360dp-h640dp-xhdpi")
    public void reader() throws Exception {
        Intent i = new Intent(app, ReaderActivity.class).putExtra("id", 501L).putExtra("chapter", -1).putExtra("frac", -1.0);
        ReaderActivity r = Robolectric.buildActivity(ReaderActivity.class, i).setup().get();
        Shots.shot(r, "phone-reader-chrome");
        r.readerSettings();
        Shots.shotWithDialog(r, "phone-reader-settings");
    }

    @Test
    @Config(qualifiers = "w411dp-h891dp-xhdpi")
    public void largePhone() throws Exception {
        MainActivity a = main();
        Shots.shot(a, "large-phone-library");
        go(a, 2, "group:" + DemoData.GROUP);
        Shots.shot(a, "large-phone-group");
        go(a, 1, null);
        Shots.shot(a, "large-phone-downloader-queue");
    }

    @Test
    @Config(qualifiers = "w800dp-h1280dp-hdpi")
    public void tablet() throws Exception {
        MainActivity a = main();
        Shots.shot(a, "tablet-library");
        go(a, 0, "story:501");
        Shots.shot(a, "tablet-story-details");
        go(a, 2, "group:" + DemoData.GROUP);
        Shots.shot(a, "tablet-group");
        go(a, 1, null);
        Shots.shot(a, "tablet-downloader-queue");
    }

    @Test
    @Config(qualifiers = "w640dp-h360dp-land-xhdpi")
    public void landscape() throws Exception {
        MainActivity a = main();
        Shots.shot(a, "landscape-library");
        go(a, 4, null);
        Shots.shot(a, "landscape-reading");
    }

    static boolean exists(String name) { return new File(Shots.dir(), name + ".png").isFile(); }
}
