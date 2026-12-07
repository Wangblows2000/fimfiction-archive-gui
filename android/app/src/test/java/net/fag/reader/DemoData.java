package net.fag.reader;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Shader;
import android.graphics.Typeface;

import net.fag.core.Archiver;
import net.fag.core.Http;
import net.fag.core.Json;
import net.fag.core.LibraryStore;
import net.fag.core.Settings;
import net.fag.core.Themes;
import net.fag.core.Util;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

/**
 * Clean, invented demo content for screenshots and UI tests, written through the real core APIs (story folders,
 * metadata.json, library.json, folders, groups, authors, reading progress, the persistent queue).
 */
final class DemoData {
    private DemoData() { }

    static final long GROUP = 4242, AUTHOR = 1001;

    /** The archiver used in UI tests: it never starts its worker, so nothing touches the network. */
    static final class FrozenArchiver extends Archiver {
        FrozenArchiver(LibraryStore lib, Http http, Settings settings) { super(lib, http, settings); }

        @Override public synchronized void start() { }
    }

    static final Object[][] STORIES = {
            // id, title, author, uid, rating, status, words, chapters, tags, description, downloaded, reading%, colour
            {501L, "The Lighthouse at Saddle Point", "Quill Feather", AUTHOR, "Everyone", "Complete", 48200L, 12L,
                    new String[]{"Adventure", "Slice of Life", "Mystery"},
                    "A retired lighthouse keeper finds a logbook that predicts storms a week before they arrive.", true, 62.0, 0xff3b68af},
            {502L, "Letters from the Crystal Mountains", "Amber Lantern", 1002L, "Teen", "Incomplete", 21500L, 6L,
                    new String[]{"Drama", "Slice of Life"},
                    "Two old friends keep a winter-long correspondence across a closed mountain pass.", true, 18.0, 0xff6b4c9a},
            {503L, "A Recipe for Thunderstorms", "Quill Feather", AUTHOR, "Everyone", "Complete", 8900L, 3L,
                    new String[]{"Comedy"},
                    "The weather team's newest recruit learns that baking and cloud-making have more in common than expected.", true, 100.0, 0xffc98a1b},
            {504L, "Starlight Cartography", "North Meridian", 1003L, "Everyone", "Complete", 112000L, 28L,
                    new String[]{"Adventure", "Sci-Fi"},
                    "An apprentice mapmaker charts the night sky, one constellation and one unlikely friendship at a time.", true, 0.0, 0xff1b2a42},
            {505L, "The Clockmaker's Apprentice", "Copper Gear", 1004L, "Teen", "On Hiatus", 35600L, 9L,
                    new String[]{"Mystery", "Drama"},
                    "Every clock in town stops at the same minute, and only the apprentice knows why.", true, 0.0, 0xff8a5a2b},
            {506L, "Small Hours", "Amber Lantern", 1002L, "Everyone", "Complete", 4100L, 1L,
                    new String[]{"Slice of Life"},
                    "A quiet night shift at the library, a lost book, and a cup of tea that goes cold.", true, 0.0, 0xff4b8f3a},
            {507L, "Winter Wrap-Up Diaries", "Snowfall Quartz", 1005L, "Everyone", "Complete", 17000L, 5L,
                    new String[]{"Slice of Life", "Comedy"},
                    "Five days, five chores, one very determined snowplough.", true, 0.0, 0xff5f8fb4},
            {508L, "Over the Hills to Appleloosa", "Dusty Trail", 1006L, "Everyone", "Incomplete", 63000L, 15L,
                    new String[]{"Adventure"},
                    "A travelling troupe crosses the badlands with a wagon full of costumes and a map that is mostly guesses.", false, 0.0, 0xffb8433b},
            {509L, "The Orchard Keeper", "Quill Feather", AUTHOR, "Everyone", "Incomplete", 12800L, 4L,
                    new String[]{"Slice of Life"},
                    "An orchard that only grows in the moonlight needs a new caretaker.", false, 0.0, 0xff78ac40},
    };

    static void install(App app) throws Exception {
        LibraryStore lib = app.lib;
        // an established user: Fimfiction has already been opened in the in-app browser
        app.prefs.edit().putBoolean(App.BROWSER_VISITED, true).putBoolean(App.BROWSER_INTRO_SHOWN, true).apply();
        for (Object[] s : STORIES) addStory(lib, s);
        long now = System.currentTimeMillis() / 1000;
        lib.setReading(501, Json.map("status", "reading", "chapter", 7L, "chapter_frac", 0.45, "percent", 62.0, "last_opened", Util.isoUtc(now - 3600), "seconds", 5400L));
        lib.setReading(502, Json.map("status", "reading", "chapter", 1L, "chapter_frac", 0.1, "percent", 18.0, "last_opened", Util.isoUtc(now - 86400 * 2), "seconds", 1300L));
        lib.setReading(503, Json.map("status", "finished", "chapter", 2L, "chapter_frac", 1.0, "percent", 100.0, "last_opened", Util.isoUtc(now - 86400 * 5), "seconds", 2600L));
        lib.addBookmark(501, 4, 0.3, "The lamp turned once, twice, and then not at all.", "");
        lib.addBookmark(501, 7, 0.45, "She opened the logbook to a page dated next Tuesday.", "");
        lib.setFavourite(501, true);

        // group with icon, banner, description and nested folders
        writePng(lib.file("_groups/4242/img-icon.png"), icon(0xff3b5480, "LR", 128));
        writePng(lib.file("_groups/4242/img-banner.png"), banner(0xff3b5480, 0xff7fa7e6, 900, 180));
        lib.upsertGroup(GROUP, Json.map("name", "Lighthouse Readers' Guild", "url", "https://www.fimfiction.net/group/4242/lighthouse-readers-guild",
                "founder", "Quill Feather", "description_html", "<p><b>Welcome!</b> A small group collecting cozy adventures, seaside mysteries "
                        + "and stories best read with a warm drink.</p><p>Folders are curated by members. Suggestions are always welcome.</p>",
                "icon_path", "_groups/4242/img-icon.png", "banner_path", "_groups/4242/img-banner.png",
                "stats", Json.map("members", 312L, "stories", 9L), "date_indexed", Util.isoUtc(now - 86400)));
        long featured = lib.ensureGroupFolder(GROUP, 1, "https://www.fimfiction.net/group/4242/lighthouse-readers-guild/folder/1/featured", "Featured");
        long adventures = lib.ensureGroupFolder(GROUP, 2, "https://www.fimfiction.net/group/4242/lighthouse-readers-guild/folder/2/adventures", "Adventures");
        long longReads = lib.ensureGroupFolder(GROUP, 3, "https://www.fimfiction.net/group/4242/lighthouse-readers-guild/folder/3/long-reads", "Long reads");
        long cozy = lib.ensureGroupFolder(GROUP, 4, "https://www.fimfiction.net/group/4242/lighthouse-readers-guild/folder/4/cozy", "Cozy stories");
        lib.setFolderParent(longReads, adventures);
        lib.updateFolder(adventures, Json.map("description_html", "<p>Maps, journeys and the occasional shipwreck.</p>"));
        lib.addToFolder(featured, Arrays.asList(501L, 504L));
        lib.addToFolder(adventures, Arrays.asList(501L, 508L));
        lib.addToFolder(longReads, Arrays.asList(504L, 505L));
        lib.addToFolder(cozy, Arrays.asList(503L, 506L, 507L, 509L));

        writePng(lib.file("_authors/1001/img-avatar.png"), icon(0xff6b4c9a, "QF", 128));
        lib.upsertAuthor(AUTHOR, Json.map("name", "Quill Feather", "url", "https://www.fimfiction.net/user/1001/Quill+Feather",
                "avatar_path", "_authors/1001/img-avatar.png", "description_html", "<p>Writes about lighthouses, weather and bakeries. Updates on Sundays.</p>",
                "date_indexed", Util.isoUtc(now - 86400 * 3)));
        lib.save();

        // a custom theme next to the built-ins
        Map<String, Object> t = Json.copy(Themes.builtIns().get(1));
        t.remove("builtin");
        t.put("id", "midnight-orchard");
        t.put("name", "Midnight Orchard");
        t.put("author", "FAG demo");
        t.put("description", "Deep green night colours with a warm reader page.");
        t.put("app", Json.map("top", "#1f3b2d", "accent", "#5f9c6b", "link", "#8fc79a", "side_sel", "#2c4a38"));
        t.put("reader", Json.map("bg", "#1d241f", "fg", "#dcd6c4"));
        app.themes.save(t);

        // queue state: one finished group index, one author index running, a few downloads
        Map<String, Object> res = Json.map("story_ids", list(501L, 504L, 505L, 508L, 503L, 506L, 507L, 509L), "excluded",
                Json.map("509", list("Slice of Life")), "folder_ids", list(featured, adventures, longReads, cozy), "folder_id", null,
                "group_id", GROUP, "author_id", null, "failed_folders", list(), "complete", true);
        Map<String, Object> q = Json.map("format", "fag-android-queue", "version", 1L, "paused", false, "next_id", 4L,
                "jobs", list(
                        Json.map("id", 1L, "kind", "group", "url", "https://www.fimfiction.net/group/4242/lighthouse-readers-guild", "target_id", GROUP,
                                "group_id", null, "state", "indexed", "error", "", "then", "none", "created", Util.isoUtc(now - 600),
                                "title", "Lighthouse Readers' Guild", "cursor", null, "result", res, "pages", 6L, "found", 8L),
                        Json.map("id", 2L, "kind", "author", "url", "https://www.fimfiction.net/user/1006/Dusty+Trail", "target_id", 1006L,
                                "group_id", null, "state", "queued", "error", "", "then", "new", "created", Util.isoUtc(now - 60),
                                "title", "", "cursor", null, "result", null, "pages", 0L, "found", 0L)),
                "downloads", list(
                        dl(508, "queued", "", 1), dl(509, "excluded", "Excluded by tag blacklist: Slice of Life", 1),
                        dl(505, "done", "", 1), dl(504, "done", "", 1), dl(507, "failed", "Fimfiction asked for a browser check (Cloudflare). Open the in-app browser, complete it, then retry.", 1)));
        Util.atomicWrite(new File(lib.privDir, "jobs.json"), Json.write(q));
        app.archiver = new FrozenArchiver(lib, app.http, app.settings);
        app.archiver.live = Json.map("kind", "download", "sid", 508L, "phase", "downloading story", "percent", 41.0, "bytes", 182000L,
                "title", "Over the Hills to Appleloosa");
    }

    static Map<String, Object> dl(long sid, String state, String err, long job) {
        Map<String, Object> s = null;
        for (Object[] x : STORIES) if ((Long) x[0] == sid) s = Json.map("title", x[1], "author", x[2]);
        return Json.map("sid", sid, "state", state, "error", err, "attempts", 0L, "force", false, "override", false, "job", job,
                "title", Json.str(s, "title"), "author", Json.str(s, "author"));
    }

    static List<Object> list(Object... v) { return new ArrayList<>(Arrays.asList(v)); }

    static void addStory(LibraryStore lib, Object[] s) throws Exception {
        long id = (Long) s[0];
        String title = (String) s[1];
        long chapters = (Long) s[7];
        List<Object> titles = new ArrayList<>();
        String[] names = {"Arrival", "The Logbook", "Low Tide", "A Light in the Fog", "Inventory", "The Keeper's Cat", "Cartographers",
                "Next Tuesday", "Rain Before Noon", "Signals", "Harbour Lights", "Clear Skies"};
        for (int i = 0; i < chapters; i++) titles.add(i < names.length && id == 501 ? names[i] : "Chapter " + (i + 1));
        Map<String, Object> m = Json.map("title", title, "author", s[2], "author_url", "https://www.fimfiction.net/user/" + s[3] + "/" + ((String) s[2]).replace(' ', '+'),
                "url", "https://www.fimfiction.net/story/" + id, "description", s[9], "short_description", s[9], "rating", s[4],
                "tags", new ArrayList<Object>(Arrays.asList((String[]) s[8])), "words", s[6], "chapters", chapters, "chapter_titles", titles,
                "published", "2025-0" + (1 + id % 9) + "-1" + (id % 9) + "T12:00:00Z", "updated", "2026-1" + (id % 2) + "-0" + (1 + id % 9) + "T12:00:00Z",
                "status", s[5], "likes", 40 + id % 37 * 11, "dislikes", id % 7, "views", 1000 + id * 3);
        if (!(Boolean) s[10]) { lib.upsertStory(id, m, true); return; }
        String dir = lib.storyDirFor(id, title);
        StringBuilder html = new StringBuilder("<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>").append(Util.esc(title))
                .append("</title></head><body><header><h1>").append(Util.esc(title)).append("</h1><h2>by ").append(Util.esc((String) s[2])).append("</h2></header>");
        for (int i = 0; i < chapters; i++)
            html.append("<article class=\"chapter\"><header><h1>").append(Util.esc((String) titles.get(i))).append("</h1></header>")
                    .append("<p>The morning came in grey and quiet over the water.</p><p>Chapter ").append(i + 1).append(" continues the story.</p></article>");
        html.append("</body></html>");
        Util.atomicWrite(lib.file(dir + "/story.html"), html.toString());
        writePng(lib.file(dir + "/cover.png"), cover(title, (Integer) s[12]));
        m.put("local_dir", dir);
        m.put("html_path", dir + "/story.html");
        m.put("cover_path", dir + "/cover.png");
        m.put("file_size", lib.file(dir + "/story.html").length());
        m.put("date_downloaded", "2026-11-" + (10 + id % 20) + "T09:30:00Z");
        m.put("source", "fimfiction");
        lib.markArchived(id, m, Util.sha256(lib.file(dir + "/story.html")));
    }

    // ------------------------------------------------------------- artwork
    static void writePng(File f, Bitmap b) throws Exception {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        b.compress(Bitmap.CompressFormat.PNG, 100, o);
        Util.atomicWrite(f, o.toByteArray());
    }

    static Bitmap cover(String title, int colour) {
        Bitmap b = Bitmap.createBitmap(300, 420, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(b);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setShader(new LinearGradient(0, 0, 0, 420, colour, blend(colour, 0xff000000, 0.55f), Shader.TileMode.CLAMP));
        c.drawRect(0, 0, 300, 420, p);
        p.setShader(null);
        p.setColor(0x33ffffff);
        c.drawCircle(220, 120, 70, p);
        p.setColor(0x22ffffff);
        c.drawCircle(80, 300, 110, p);
        p.setColor(Color.WHITE);
        p.setTypeface(Typeface.create(Typeface.SERIF, Typeface.BOLD));
        p.setTextSize(30);
        float y = 250;
        StringBuilder line = new StringBuilder();
        for (String w : title.split(" ")) {
            if (p.measureText(line + " " + w) > 250 && line.length() > 0) { c.drawText(line.toString(), 24, y, p); y += 36; line.setLength(0); }
            if (line.length() > 0) line.append(' ');
            line.append(w);
        }
        c.drawText(line.toString(), 24, y, p);
        return b;
    }

    static Bitmap icon(int colour, String letters, int size) {
        Bitmap b = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(b);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setColor(colour);
        c.drawRect(0, 0, size, size, p);
        p.setColor(0x44ffffff);
        c.drawCircle(size * 0.75f, size * 0.25f, size * 0.3f, p);
        p.setColor(Color.WHITE);
        p.setTextSize(size * 0.42f);
        p.setTypeface(Typeface.DEFAULT_BOLD);
        p.setTextAlign(Paint.Align.CENTER);
        c.drawText(letters, size / 2f, size * 0.66f, p);
        return b;
    }

    static Bitmap banner(int a, int b2, int w, int h) {
        Bitmap b = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(b);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setShader(new LinearGradient(0, 0, w, h, a, b2, Shader.TileMode.CLAMP));
        c.drawRect(0, 0, w, h, p);
        p.setShader(null);
        p.setColor(0x30ffffff);
        for (int i = 0; i < 6; i++) c.drawCircle(w * (0.1f + i * 0.17f), h * (i % 2 == 0 ? 0.3f : 0.8f), h * 0.35f, p);
        p.setColor(0xfff4f1ea);
        c.drawRect(w * 0.82f, h * 0.15f, w * 0.86f, h * 0.95f, p);
        p.setColor(0xffffe9a8);
        c.drawCircle(w * 0.84f, h * 0.15f, h * 0.08f, p);
        return b;
    }

    static int blend(int a, int b, float t) {
        return Color.rgb((int) (Color.red(a) * (1 - t) + Color.red(b) * t), (int) (Color.green(a) * (1 - t) + Color.green(b) * t),
                (int) (Color.blue(a) * (1 - t) + Color.blue(b) * t));
    }
}
