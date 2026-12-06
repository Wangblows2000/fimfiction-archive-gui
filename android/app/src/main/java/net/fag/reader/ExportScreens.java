package net.fag.reader;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.TextView;

import net.fag.core.ArchiveIO;
import net.fag.core.Cancel;
import net.fag.core.Epub;
import net.fag.core.Json;
import net.fag.core.LibraryStore;
import net.fag.core.Util;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Map;

/** Export (scope + format, saved with the system file picker), storage usage and the opt-in Wi-Fi transfer. */
final class ExportScreens {
    private ExportScreens() { }

    static final String[] FORMATS = {"fagz", "zip", "epub", "html"};
    static final String[] FORMAT_LABELS = {"FAG archive (.fagz)", "ZIP archive (.zip)", "EPUB e-book (.epub)", "Portable HTML library (.zip)"};
    static final String[] FORMAT_HELP = {
            "Everything FAG needs to merge into another library: stories, covers, folders, groups, authors, reading progress. Opens in FAG on desktop and phone.",
            "The same fag-archive content with a .zip name, for tools and file managers that only know ZIP.",
            "One EPUB for a single story; several stories are saved as a ZIP of EPUB files. For e-readers.",
            "An archive with the offline HTML reader inside: unzip it anywhere and open read.html in a browser."};

    static File scratch(App app) {
        File d = new File(app.getCacheDir(), "export");
        d.mkdirs();
        return d;
    }

    // ================================================================ Export
    static final class Export extends Screen {
        String scope = "all";
        final List<Long> ids = new ArrayList<>();
        String scopeLabel = "Whole library";
        int format;
        TextView summary;
        LinearLayout body;

        Export(MainActivity a, String route) {
            super(a, route);
            String[] p = route.split(":");
            if (p.length >= 3) {
                scope = p[1];
                for (String x : p[2].split(",")) try { ids.add(Long.parseLong(x)); } catch (NumberFormatException ignored) { }
            }
            format = Math.max(0, Math.min(3, App.get(a).prefs.getInt("export_format", 0)));
        }

        @Override String title() { return "Export"; }

        @Override
        View build() {
            ScrollView sv = new ScrollView(ctx());
            sv.setBackgroundColor(Ui.c("bg"));
            body = Ui.col(ctx());
            body.setPadding(0, 0, 0, Ui.dp(32));
            sv.addView(body);
            fill();
            return sv;
        }

        void fill() {
            final Context c = ctx();
            body.removeAllViews();
            LibraryStore.Snapshot s = app().lib.snapshot();
            scopeLabel = label(s);
            body.addView(Screens.sectionTitle(c, "What to export"));
            RadioGroup rg = new RadioGroup(c);
            rg.setPadding(Ui.dp(12), 0, Ui.dp(12), 0);
            String[][] scopes = {{"all", "Whole library"}, {"group", "A group…"}, {"folder", "A folder…"}, {"author", "An author…"},
                    {"stories", "Selected stories…"}};
            for (final String[] sc : scopes) {
                RadioButton rb = radio(c, sc[0].equals(scope) && !"all".equals(sc[0]) ? scopeLabel : sc[1]);
                rb.setChecked(sc[0].equals(scope));
                rb.setOnClickListener(v -> pickScope(sc[0]));
                rg.addView(rb);
            }
            body.addView(rg);
            body.addView(Screens.sectionTitle(c, "Format"));
            RadioGroup fg = new RadioGroup(c);
            fg.setPadding(Ui.dp(12), 0, Ui.dp(12), 0);
            for (int i = 0; i < FORMATS.length; i++) {
                final int idx = i;
                RadioButton rb = radio(c, FORMAT_LABELS[i]);
                rb.setChecked(i == format);
                rb.setOnClickListener(v -> { format = idx; app().prefs.edit().putInt("export_format", idx).apply(); fill(); });
                fg.addView(rb);
            }
            body.addView(fg);
            TextView help = Ui.muted(c, FORMAT_HELP[format]);
            help.setPadding(Ui.dp(16), Ui.dp(2), Ui.dp(16), Ui.dp(8));
            body.addView(help);
            final ArchiveIO.Selection sel = selection();
            summary = Ui.body(c, Screens.stories(sel.storyIds.size()) + (sel.folderIds.isEmpty() ? "" : ", " + Screens.plural(sel.folderIds.size(), "folder"))
                    + " · about " + Util.formatBytes(ArchiveIO.estimate(app().lib, sel)));
            summary.setPadding(Ui.dp(16), Ui.dp(4), Ui.dp(16), Ui.dp(4));
            body.addView(summary);
            TextView go = Ui.button(c, "Export…", true, v -> chooseTarget());
            go.setEnabled(!sel.storyIds.isEmpty());
            go.setAlpha(sel.storyIds.isEmpty() ? 0.5f : 1f);
            body.addView(Flow.of(c, go));
            TextView note = Ui.muted(c, "You choose where the file is saved (Downloads, an SD card, a cloud drive…). Archives are checked after writing: every file's checksum is verified before FAG reports success.");
            note.setPadding(Ui.dp(16), Ui.dp(4), Ui.dp(16), Ui.dp(8));
            body.addView(note);

            body.addView(Screens.sectionTitle(c, "Import"));
            TextView imp = Ui.muted(c, "Merge a .fagz or .zip archive from FAG on a computer or another phone. Stories you already have are kept; newer archive versions are refused. A .fagtheme file installs a theme.");
            imp.setPadding(Ui.dp(16), 0, Ui.dp(16), Ui.dp(4));
            body.addView(imp);
            body.addView(Flow.of(c, Ui.button(c, "Import archive or theme…", false, v -> a.pickImport()),
                    Ui.button(c, "Wi-Fi transfer", false, v -> a.push("wifi")),
                    Ui.button(c, "Storage", false, v -> a.push("storage"))));
        }

        RadioButton radio(Context c, String label) {
            RadioButton rb = new RadioButton(c);
            rb.setText(label);
            rb.setTextColor(Ui.c("text"));
            rb.setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, Ui.BODY * Ui.uiScale);
            rb.setMinHeight(Ui.dp(48));
            rb.setButtonTintList(android.content.res.ColorStateList.valueOf(Ui.c("accent")));
            return rb;
        }

        String label(LibraryStore.Snapshot s) {
            if ("all".equals(scope)) return "Whole library";
            if (ids.isEmpty()) return "Nothing chosen";
            long first = ids.get(0);
            switch (scope) {
                case "group": return "Group: " + Json.str(s.groups.get(first), "name");
                case "folder": return "Folder: " + Json.str(s.folders.get(first), "name");
                case "author": {
                    Map<String, Object> au = s.authors.get(first);
                    String n = au == null ? "" : Json.str(au, "name");
                    if (n.isEmpty()) for (long id : CollectionScreens.authorStories(s, first)) { n = Json.str(s.stories.get(id), "author"); break; }
                    return "Author: " + n;
                }
                default: return ids.size() == 1 ? "Story: " + Json.str(s.stories.get(first), "title") : "Selected: " + Screens.stories(ids.size());
            }
        }

        ArchiveIO.Selection selection() {
            LibraryStore lib = app().lib;
            if ("all".equals(scope)) return ArchiveIO.select(lib, "all", null);
            if ("author".equals(scope) && !ids.isEmpty()) {
                ArchiveIO.Selection sel = ArchiveIO.select(lib, "author", ids);
                LibraryStore.Snapshot s = lib.snapshot();
                for (long id : CollectionScreens.authorStories(s, ids.get(0))) if (s.archived.contains(id)) sel.storyIds.add(id);
                return sel;
            }
            return ArchiveIO.select(lib, scope, ids);
        }

        void pickScope(final String sc) {
            final LibraryStore.Snapshot s = app().lib.snapshot();
            final List<Long> keys = new ArrayList<>();
            final List<String> labels = new ArrayList<>();
            if ("all".equals(sc)) { scope = "all"; ids.clear(); fill(); return; }
            if ("group".equals(sc)) for (Map.Entry<Long, Map<String, Object>> e : s.groups.entrySet()) { keys.add(e.getKey()); labels.add(Json.str(e.getValue(), "name")); }
            if ("folder".equals(sc)) for (Map.Entry<Long, Map<String, Object>> e : s.folders.entrySet()) {
                Map<String, Object> g = e.getValue().get("group_id") == null ? null : s.groups.get(Json.lng(e.getValue(), "group_id"));
                keys.add(e.getKey());
                labels.add((g == null ? "" : Json.str(g, "name") + " › ") + Json.str(e.getValue(), "name"));
            }
            if ("author".equals(sc)) {
                Map<Long, String> names = new java.util.TreeMap<>();
                for (Map.Entry<Long, Map<String, Object>> e : s.authors.entrySet()) names.put(e.getKey(), Json.str(e.getValue(), "name"));
                for (long id : s.archived) {
                    long uid = LibraryScreens.authorId(Json.str(s.stories.get(id), "author_url"));
                    if (uid > 0 && (!names.containsKey(uid) || names.get(uid).isEmpty())) names.put(uid, Json.str(s.stories.get(id), "author"));
                }
                for (Map.Entry<Long, String> e : names.entrySet()) { keys.add(e.getKey()); labels.add(e.getValue()); }
            }
            if ("stories".equals(sc)) {
                List<Long> arch = new ArrayList<>(s.archived);
                Collections.sort(arch, new Comparator<Long>() {
                    public int compare(Long x, Long y) { return Json.str(s.stories.get(x), "title").compareToIgnoreCase(Json.str(s.stories.get(y), "title")); }
                });
                for (long id : arch) { keys.add(id); labels.add(Json.str(s.stories.get(id), "title") + " – " + Json.str(s.stories.get(id), "author")); }
                final boolean[] on = new boolean[keys.size()];
                for (int i = 0; i < keys.size(); i++) on[i] = "stories".equals(scope) && ids.contains(keys.get(i));
                if (keys.isEmpty()) { a.toast("No downloaded stories yet"); return; }
                new AlertDialog.Builder(a).setTitle("Choose stories").setMultiChoiceItems(labels.toArray(new String[0]), on, (d, w, v) -> on[w] = v)
                        .setPositiveButton("Done", (d, w) -> {
                            scope = "stories";
                            ids.clear();
                            for (int i = 0; i < on.length; i++) if (on[i]) ids.add(keys.get(i));
                            fill();
                        }).setNegativeButton("Cancel", (d, w) -> fill()).show();
                return;
            }
            if (keys.isEmpty()) { a.toast("Nothing of that kind in your library yet"); fill(); return; }
            new AlertDialog.Builder(a).setTitle("Choose").setItems(labels.toArray(new String[0]), (d, w) -> {
                scope = sc;
                ids.clear();
                ids.add(keys.get(w));
                fill();
            }).setOnCancelListener(d -> fill()).show();
        }

        String fileName() {
            String base = Util.safeName(scopeLabel.replace("Whole library", "fag-library").replaceAll("^[A-Za-z]+: ", ""));
            if (base.isEmpty()) base = "fag-export";
            ArchiveIO.Selection sel = selection();
            switch (FORMATS[format]) {
                case "zip": return base + ".zip";
                case "epub": return base + (sel.storyIds.size() == 1 ? ".epub" : "-epub.zip");
                case "html": return base + "-html.zip";
                default: return base + ".fagz";
            }
        }

        void chooseTarget() {
            Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
            i.addCategory(Intent.CATEGORY_OPENABLE);
            String name = fileName();
            i.setType(name.endsWith(".epub") ? "application/epub+zip" : name.endsWith(".fagz") ? "application/octet-stream" : "application/zip");
            i.putExtra(Intent.EXTRA_TITLE, name);
            try { a.startActivityForResult(i, MainActivity.REQ_EXPORT); } catch (RuntimeException e) { a.toast("No file picker available"); }
        }

        @Override
        void onResult(int req, int res, Intent data) {
            if (req != MainActivity.REQ_EXPORT || res != Activity.RESULT_OK || data == null || data.getData() == null) return;
            run(data.getData());
        }

        void run(final Uri target) {
            final App app = app();
            final ArchiveIO.Selection sel = selection();
            final String fmt = FORMATS[format];
            final Cancel cancel = new Cancel();
            final TextView[] status = new TextView[1];
            LinearLayout l = Ui.col(a);
            l.setPadding(Ui.dp(24), Ui.dp(16), Ui.dp(24), Ui.dp(8));
            status[0] = Ui.body(a, "Preparing…");
            l.addView(status[0]);
            final AlertDialog dlg = new AlertDialog.Builder(a).setTitle("Exporting").setView(l).setCancelable(false)
                    .setNegativeButton("Cancel", (d, w) -> cancel.cancel()).show();
            app.io.execute(new Runnable() {
                public void run() {
                    String msg;
                    File tmp = new File(scratch(app), "export-" + System.currentTimeMillis() + ".tmp");
                    try {
                        long need = ArchiveIO.estimate(app.lib, sel);
                        if (tmp.getParentFile().getUsableSpace() < need + ArchiveIO.SPACE_MARGIN) throw new IOException("not enough free space to build the export");
                        ArchiveIO.Progress prog = new ArchiveIO.Progress() {
                            public void update(final int done, final int total, final String what) {
                                app.ui.post(() -> status[0].setText(done + " / " + total + "\n" + (what == null ? "" : what)));
                            }
                        };
                        try (OutputStream o = new FileOutputStream(tmp)) {
                            if ("epub".equals(fmt)) Epub.writeMany(app.lib, new ArrayList<>(sel.storyIds), o, prog, cancel);
                            else ArchiveIO.writeArchive(app.lib, sel, o, "html".equals(fmt) ? new ArchiveIO.ReaderAssets() {
                                public byte[] read(String p) throws IOException {
                                    try (InputStream in = app.getAssets().open("fagreader/" + p)) { return Util.readAll(in, 8 << 20); }
                                }
                            } : null, "html".equals(fmt) ? themeSource(app) : null,
                                    "Exported from FAG for Android " + net.fag.core.Settings.APP_VERSION, prog, cancel);
                        }
                        String verified = "";
                        if (!"epub".equals(fmt)) {
                            ArchiveIO.Verify v = ArchiveIO.verify(tmp);
                            if (!v.ok) throw new IOException("verification failed: " + Util.join(v.bad, ", "));
                            verified = " Verified " + v.checked + " files.";
                        }
                        app.ui.post(() -> status[0].setText("Saving…"));
                        try (OutputStream o = app.getContentResolver().openOutputStream(target, "wt"); InputStream in = new FileInputStream(tmp)) {
                            if (o == null) throw new IOException("cannot write to the chosen file");
                            Util.copy(in, o);
                        }
                        msg = "Exported " + Screens.stories(sel.storyIds.size()) + " (" + Util.formatBytes(tmp.length()) + ")." + verified;
                    } catch (Exception e) {
                        msg = cancel.isSet() ? "Export cancelled." : "Export failed: " + e.getMessage();
                        try { android.provider.DocumentsContract.deleteDocument(app.getContentResolver(), target); } catch (Exception ignored) { }
                    } finally {
                        tmp.delete();
                    }
                    final String m = msg;
                    app.ui.post(() -> {
                        dlg.dismiss();
                        if (!a.isFinishing()) new AlertDialog.Builder(a).setTitle("Export").setMessage(m).setPositiveButton("OK", null).show();
                    });
                }
            });
        }
    }

    // =============================================================== Storage
    static final class Storage extends Screen {
        LinearLayout body;

        Storage(MainActivity a, String route) { super(a, route); }

        @Override String title() { return "Storage"; }

        @Override
        View build() {
            ScrollView sv = new ScrollView(ctx());
            sv.setBackgroundColor(Ui.c("bg"));
            body = Ui.col(ctx());
            body.setPadding(0, 0, 0, Ui.dp(32));
            sv.addView(body);
            body.addView(MainActivity.centered(ctx(), "Measuring…"));
            measure();
            return sv;
        }

        void measure() {
            final App app = app();
            app.query.execute(new Runnable() {
                public void run() {
                    final LibraryStore lib = app.lib;
                    File stories = lib.storiesDir;
                    long total = Util.treeSize(stories);
                    long images = 0;
                    File[] tops = stories.listFiles();
                    if (tops != null) for (File f : tops) if (f.getName().startsWith("_")) images += Util.treeSize(f);
                    long priv = Util.treeSize(lib.privDir);
                    long tmp = Util.treeSize(new File(lib.privDir, "tmp"));
                    long cache = Util.treeSize(app.getCacheDir());
                    long themes = Util.treeSize(app.themes.dir);
                    long free = app.getFilesDir().getUsableSpace();
                    final List<Object[]> big = new ArrayList<>();
                    LibraryStore.Snapshot s = lib.snapshot();
                    for (long id : s.archived) {
                        String dir = Json.str(s.stories.get(id), "local_dir");
                        if (dir.isEmpty()) continue;
                        big.add(new Object[]{Json.str(s.stories.get(id), "title"), Util.treeSize(lib.file(dir)), id});
                    }
                    Collections.sort(big, (x, y) -> Long.compare((Long) y[1], (Long) x[1]));
                    final long[] v = {total - images, images, priv - tmp, tmp + cache, themes, free, s.archived.size()};
                    app.ui.post(() -> { if (a.current == Storage.this) show(v, big); });
                }
            });
        }

        void show(long[] v, List<Object[]> big) {
            Context c = ctx();
            body.removeAllViews();
            body.addView(Screens.sectionTitle(c, "On this device"));
            row(c, "Stories (" + v[6] + ")", v[0]);
            row(c, "Group, folder and author images", v[1]);
            row(c, "Library index, queue and settings", v[2]);
            row(c, "Themes", v[4]);
            row(c, "Temporary files and cache", v[3]);
            row(c, "Free space", v[5]);
            TextView note = Ui.muted(c, "Clearing the cache only removes temporary files (unfinished imports and exports, decoded images, browser cache). Your stories, reading progress and settings are never touched.");
            note.setPadding(Ui.dp(16), Ui.dp(8), Ui.dp(16), Ui.dp(4));
            body.addView(note);
            body.addView(Flow.of(c, Ui.button(c, "Clear cache", true, x -> clearCache())));
            if (!big.isEmpty()) {
                body.addView(Screens.sectionTitle(c, "Largest stories"));
                for (int i = 0; i < Math.min(10, big.size()); i++) {
                    final long id = (Long) big.get(i)[2];
                    LinearLayout r = Ui.row(c);
                    r.setMinimumHeight(Ui.dp(48));
                    r.setPadding(Ui.dp(16), 0, Ui.dp(16), 0);
                    r.addView(Ui.oneLine(Ui.body(c, (String) big.get(i)[0])), new LinearLayout.LayoutParams(0, -2, 1));
                    r.addView(Ui.muted(c, Util.formatBytes((Long) big.get(i)[1])));
                    r.setOnClickListener(x -> a.push("story:" + id));
                    Ui.clickable(r, null);
                    body.addView(r);
                }
            }
        }

        void row(Context c, String label, long bytes) {
            LinearLayout r = Ui.row(c);
            r.setMinimumHeight(Ui.dp(44));
            r.setPadding(Ui.dp(16), 0, Ui.dp(16), 0);
            r.addView(Ui.body(c, label), new LinearLayout.LayoutParams(0, -2, 1));
            TextView t = Ui.body(c, Util.formatBytes(bytes));
            Screens.bold(t);
            t.setGravity(Gravity.END);
            r.addView(t);
            body.addView(r);
        }

        void clearCache() {
            final App app = app();
            app.io.execute(new Runnable() {      // same thread as imports/exports, so nothing in use is deleted
                public void run() {
                    File[] fs = app.getCacheDir().listFiles();
                    if (fs != null) for (File f : fs) Util.deleteTree(f);
                    File tmp = new File(app.lib.privDir, "tmp");
                    File[] ts = tmp.listFiles();
                    long cutoff = System.currentTimeMillis() - 10 * 60 * 1000L;   // leave anything a download may be writing right now
                    if (ts != null) for (File f : ts) if (f.lastModified() < cutoff) Util.deleteTree(f);
                    Ui.CACHE.evictAll();
                    app.ui.post(() -> { a.toast("Cache cleared"); if (a.current == Storage.this) measure(); });
                }
            });
        }
    }

    // ================================================================== Wifi
    static final class Wifi extends Screen {
        WifiServer server;
        LinearLayout body;
        TextView log;

        Wifi(MainActivity a, String route) { super(a, route); }

        @Override String title() { return "Wi-Fi transfer"; }

        @Override
        View build() {
            ScrollView sv = new ScrollView(ctx());
            sv.setBackgroundColor(Ui.c("bg"));
            body = Ui.col(ctx());
            body.setPadding(0, Ui.dp(8), 0, Ui.dp(32));
            sv.addView(body);
            fill();
            return sv;
        }

        void fill() {
            final Context c = ctx();
            body.removeAllViews();
            TextView intro = Ui.body(c, "Move archives between this phone and a computer on the same Wi-Fi without cables or cloud services. "
                    + "The transfer server only runs while this screen is open and uses a secret address that changes every time.");
            intro.setPadding(Ui.dp(16), Ui.dp(8), Ui.dp(16), Ui.dp(8));
            body.addView(intro);
            if (server == null) {
                body.addView(Flow.of(c, Ui.button(c, "Start Wi-Fi transfer", true, v -> start())));
                TextView warn = Ui.muted(c, "Only use this on a network you trust: the connection is plain HTTP inside your local network.");
                warn.setPadding(Ui.dp(16), Ui.dp(4), Ui.dp(16), Ui.dp(4));
                body.addView(warn);
                return;
            }
            String ip = WifiServer.localAddress();
            body.addView(Screens.sectionTitle(c, "Open this address on your computer"));
            TextView url = Ui.text(c, ip == null ? "No Wi-Fi address found. Connect to Wi-Fi (or turn on the hotspot) and restart the transfer."
                    : "http://" + ip + ":" + port + "/" + server.token + "/", Ui.TITLE, "link");
            url.setTextIsSelectable(true);
            url.setPadding(Ui.dp(16), Ui.dp(4), Ui.dp(16), Ui.dp(8));
            body.addView(url);
            body.addView(Flow.of(c, Ui.button(c, "Stop", false, v -> { stopServer(); fill(); })));
            body.addView(Screens.sectionTitle(c, "Activity"));
            log = Ui.muted(c, logText.length() == 0 ? "Waiting for a connection…" : logText.toString());
            log.setPadding(Ui.dp(16), 0, Ui.dp(16), 0);
            body.addView(log);
        }

        int port;
        final StringBuilder logText = new StringBuilder();

        void start() {
            final App app = app();
            server = new WifiServer(app, line -> app.ui.post(() -> {
                logText.append(line).append('\n');
                if (log != null) log.setText(logText.toString());
            }));
            try {
                port = server.start();
            } catch (Exception e) {
                server = null;
                a.toast("Could not start: " + e.getMessage());
            }
            a.getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            fill();
        }

        void stopServer() {
            if (server != null) server.stop();
            server = null;
            a.getWindow().clearFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }

        @Override void onHide() { stopServer(); }

        @Override void refresh() { if (server == null) fill(); }
    }

    /** Every installed theme goes into an HTML library export; the theme in use is its default. */
    static net.fag.core.ThemePack.Source themeSource(final App app) {
        return new net.fag.core.ThemePack.Source() {
            public java.util.List<java.util.Map<String, Object>> list() { return app.themes.list(); }
            public String defaultId() { return app.prefs.getString("theme", "fimfiction-light"); }
            public java.io.File asset(String id, String rel) throws java.io.IOException { return app.themes.assetFile(id, rel); }
            public byte[] packageBytes(String id) throws java.io.IOException { return app.themes.export(id); }
        };
    }
}
