package net.fag.reader;

import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.webkit.CookieManager;
import android.webkit.WebSettings;

import net.fag.core.ArchiveIO;
import net.fag.core.Archiver;
import net.fag.core.Http;
import net.fag.core.Json;
import net.fag.core.LibraryStore;
import net.fag.core.Settings;
import net.fag.core.Themes;
import net.fag.core.Util;

import java.io.File;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Process-wide singletons: the library store, the archiver queue, settings, themes and worker threads. */
public class App extends Application {
    static App self;
    LibraryStore lib;
    Settings settings;
    Http http;
    Archiver archiver;
    Themes.Store themes;
    SharedPreferences prefs;
    /** Set once the user has opened Fimfiction in the in-app browser and tapped Done / closed it. */
    static final String BROWSER_VISITED = "browser_visited";
    /** Set once the first-run "open Fimfiction in the browser first" explanation has been shown. */
    static final String BROWSER_INTRO_SHOWN = "browser_intro_shown";

    boolean browserVisited() { return prefs.getBoolean(BROWSER_VISITED, false); }
    /** Long work started from the UI (imports, exports, scans). */
    final ExecutorService io = Executors.newSingleThreadExecutor();
    /** Cover and image decoding. */
    final ExecutorService images = Executors.newFixedThreadPool(2);
    /** Library queries for the screens (snapshot, filter, sort) so lists never block the UI thread. */
    final ExecutorService query = Executors.newSingleThreadExecutor();
    final Handler ui = new Handler(Looper.getMainLooper());

    public static App get(Context c) { return (App) c.getApplicationContext(); }

    @Override
    public void onCreate() {
        super.onCreate();
        self = this;
        prefs = getSharedPreferences("fag", MODE_PRIVATE);
        lib = new LibraryStore(new File(getFilesDir(), "library"));
        settings = new Settings(new File(lib.privDir, "settings.json"));
        http = new Http(settings, new WebViewJar());
        try {
            // Cloudflare's clearance cookie is tied to the browser's user agent: use the WebView's own.
            http.userAgentOverride = WebSettings.getDefaultUserAgent(this);
        } catch (Throwable ignored) {
        }
        archiver = new Archiver(lib, http, settings);
        themes = new Themes.Store(new File(getFilesDir(), "themes"));
        migrateOldReaderArchives();
    }

    /** Version 1 of the app ("FAG Reader") kept imported archives in files/archives/; merge them into the library once. */
    void migrateOldReaderArchives() {
        final File old = new File(getFilesDir(), "archives");
        if (!old.isDirectory() || prefs.getBoolean("migrated-v1", false)) return;
        io.execute(new Runnable() {
            public void run() {
                File[] dirs = old.listFiles();
                int n = 0;
                if (dirs != null) for (File d : dirs) {
                    if (!new File(d, "library.json").isFile()) continue;
                    try { n += ArchiveIO.importArchive(lib, d, null).added; } catch (Exception ignored) { }
                }
                // old reading positions were stored as a fraction per story id
                for (Map.Entry<String, ?> e : prefs.getAll().entrySet()) {
                    if (!e.getKey().startsWith("pos-") || !(e.getValue() instanceof Float)) continue;
                    try {
                        long id = Long.parseLong(e.getKey().substring(4));
                        float f = (Float) e.getValue();
                        Map<String, Object> st = lib.story(id);
                        Map<String, Object> r = st == null ? null : Json.obj(st, "reading");
                        if (st != null && (r == null || Json.dbl(r, "percent") == 0))
                            lib.setReading(id, Json.map("status", f > 0.98 ? "finished" : "reading", "percent", (double) f * 100, "chapter", 0L,
                                    "chapter_frac", 0.0, "last_opened", Util.nowIso()));
                    } catch (Exception ignored) {
                    }
                }
                lib.flush();
                prefs.edit().putBoolean("migrated-v1", true).apply();
                if (n > 0) lib.saveAndNotifyQuietly();
            }
        });
    }

    /** Start (or keep) the foreground service whenever there is queued work. */
    void ensureService() {
        if (!archiver.hasWork() || archiver.isPaused()) return;
        archiver.start();      // the worker runs while the process lives; the service keeps the process alive
        Intent i = new Intent(this, ArchiveService.class);
        try {
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(i); else startService(i);
        } catch (RuntimeException e) {
            // background start not allowed right now (Android 12+); the service starts with the next UI action
        }
    }

    /** Cookies shared with the in-app WebView (Cloudflare check / login done by the user). */
    static final class WebViewJar implements Http.CookieJar {
        public String cookieHeader(String url) {
            try { return CookieManager.getInstance().getCookie(url); } catch (Throwable t) { return null; }
        }

        public void store(String url, String setCookie) {
            try { CookieManager.getInstance().setCookie(url, setCookie); } catch (Throwable ignored) { }
        }
    }
}
