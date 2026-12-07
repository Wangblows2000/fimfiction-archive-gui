package net.fag.reader;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.Window;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import android.widget.Toolbar;

import net.fag.core.ArchiveIO;
import net.fag.core.Archiver;
import net.fag.core.LibraryStore;
import net.fag.core.Util;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.zip.ZipFile;

/**
 * Single activity hosting every section. Phones get a bottom navigation bar; tablets and landscape (width >= 600dp) a
 * side navigation rail. Settings, Themes, Storage and Wi-Fi transfer are in the app bar overflow. Back walks out of
 * detail screens, then to Library, then leaves the app.
 */
public class MainActivity extends Activity implements LibraryStore.Listener, Archiver.Listener {
    static final String[] SECTIONS = {"library", "download", "groups", "authors", "reading", "export"};
    static final String[] LABELS = {"Library", "Download", "Groups", "Authors", "Reading", "Export"};
    static final int[] ICONS = {R.drawable.ic_library, R.drawable.ic_download, R.drawable.ic_groups, R.drawable.ic_author,
            R.drawable.ic_reading, R.drawable.ic_export};
    static final int REQ_IMPORT = 11, REQ_EXPORT = 12, REQ_NOTIFY = 13, REQ_THEME_EXPORT = 14;

    int section;
    final List<ArrayList<String>> stacks = new ArrayList<>();
    Screen current;
    Toolbar toolbar;
    FrameLayout content;
    LinearLayout nav;
    final List<View> navItems = new ArrayList<>();
    boolean wide;
    private boolean refreshPending;
    private long lastRefresh;
    /** Callback for the next ACTION_CREATE_DOCUMENT result (export / theme export). */
    Screen resultTarget;

    @Override
    protected void onCreate(Bundle state) {
        Ui.init(this);
        setTheme(Ui.dark() ? R.style.AppTheme_Dark : R.style.AppTheme);
        super.onCreate(state);
        for (int i = 0; i < SECTIONS.length; i++) {
            ArrayList<String> s = new ArrayList<>();
            s.add(SECTIONS[i]);
            stacks.add(s);
        }
        if (state != null) {
            section = state.getInt("section", 0);
            for (int i = 0; i < SECTIONS.length; i++) {
                ArrayList<String> s = state.getStringArrayList("stack" + i);
                if (s != null && !s.isEmpty()) stacks.set(i, s);
            }
        } else if (getIntent() != null && getIntent().hasExtra("section")) {
            section = Math.max(0, Math.min(5, getIntent().getIntExtra("section", 0)));
        }
        buildChrome();
        show();
        App app = App.get(this);
        app.lib.addListener(this);
        app.archiver.addListener(this);
        if (state == null) handleIntent(getIntent());
        app.ensureService();
        if (state == null && !app.prefs.getBoolean(App.BROWSER_INTRO_SHOWN, false)) browserIntro();
    }

    @Override
    protected void onDestroy() {
        App app = App.get(this);
        app.lib.removeListener(this);
        app.archiver.removeListener(this);
        super.onDestroy();
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putInt("section", section);
        for (int i = 0; i < stacks.size(); i++) out.putStringArrayList("stack" + i, stacks.get(i));
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (intent.hasExtra("section")) select(intent.getIntExtra("section", 0));
        handleIntent(intent);
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (current != null) current.onHide();
        App.get(this).lib.flush();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (current != null) current.refresh();
    }

    // ------------------------------------------------------------- chrome
    void buildChrome() {
        Configuration cfg = getResources().getConfiguration();
        wide = cfg.screenWidthDp >= 600;
        Window w = getWindow();
        w.setStatusBarColor(darker(Ui.c("top")));
        w.setNavigationBarColor(Ui.c("side"));
        LinearLayout root = Ui.col(this);
        root.setBackgroundColor(Ui.c("bg"));
        toolbar = new Toolbar(this);
        toolbar.setBackgroundColor(Ui.c("top"));
        toolbar.setTitleTextColor(Ui.c("top_text"));
        toolbar.setSubtitleTextColor(Ui.c("top_text"));
        toolbar.setElevation(Ui.dp(4));
        setActionBar(toolbar);
        toolbar.setNavigationOnClickListener(new View.OnClickListener() { public void onClick(View v) { onBackPressed(); } });
        Ui.tintOverflow(toolbar);
        root.addView(toolbar, Ui.lp(-1, -2));
        LinearLayout body = Ui.row(this);
        body.setGravity(Gravity.TOP);
        content = new FrameLayout(this);
        nav = wide ? Ui.col(this) : Ui.row(this);
        nav.setBackgroundColor(Ui.c("side"));
        navItems.clear();
        for (int i = 0; i < SECTIONS.length; i++) {
            final int idx = i;
            LinearLayout item = Ui.col(this);
            item.setGravity(Gravity.CENTER);
            item.setMinimumHeight(Ui.dp(wide ? 64 : 56));
            item.setPadding(Ui.dp(2), Ui.dp(4), Ui.dp(2), Ui.dp(4));
            ImageView ic = new ImageView(this);
            ic.setImageResource(ICONS[i]);
            item.addView(ic, Ui.lp(Ui.dp(24), Ui.dp(24)));
            TextView lab = Ui.oneLine(Ui.text(this, LABELS[i], 11, "text"));
            lab.setGravity(Gravity.CENTER);
            item.addView(lab, Ui.lp(-2, -2));
            item.setContentDescription(LABELS[i]);
            item.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { select(idx); } });
            item.setBackground(Ui.ripple(null));
            item.setClickable(true);
            item.setFocusable(true);
            navItems.add(item);
            if (wide) nav.addView(item, Ui.lp(Ui.dp(88), -2));
            else nav.addView(item, new LinearLayout.LayoutParams(0, -2, 1));
        }
        if (wide) {
            nav.setPadding(0, Ui.dp(8), 0, Ui.dp(8));
            android.widget.ScrollView rail = new android.widget.ScrollView(this);   // short landscape screens
            rail.setBackgroundColor(Ui.c("side"));
            rail.setVerticalScrollBarEnabled(false);
            rail.addView(nav, Ui.lp(Ui.dp(88), -2));
            body.addView(rail, Ui.lp(Ui.dp(88), -1));
            View sep = new View(this);
            sep.setBackgroundColor(Ui.c("border"));
            body.addView(sep, Ui.lp(Math.max(1, Ui.dp(1)), -1));
            body.addView(content, new LinearLayout.LayoutParams(0, -1, 1));
            root.addView(body, new LinearLayout.LayoutParams(-1, 0, 1));
        } else {
            body.addView(content, new LinearLayout.LayoutParams(-1, -1));
            root.addView(body, new LinearLayout.LayoutParams(-1, 0, 1));
            View sep = new View(this);
            sep.setBackgroundColor(Ui.c("border"));
            root.addView(sep, Ui.lp(-1, Math.max(1, Ui.dp(1))));
            root.addView(nav, Ui.lp(-1, -2));
        }
        setContentView(root);
    }

    static int darker(int c) {
        return Color.rgb((int) (Color.red(c) * 0.8), (int) (Color.green(c) * 0.8), (int) (Color.blue(c) * 0.8));
    }

    void highlightNav() {
        for (int i = 0; i < navItems.size(); i++) {
            LinearLayout item = (LinearLayout) navItems.get(i);
            boolean sel = i == section;
            int col = sel ? Ui.c("link") : Ui.c("muted");
            ((ImageView) item.getChildAt(0)).setColorFilter(col);
            TextView t = (TextView) item.getChildAt(1);
            t.setTextColor(sel ? Ui.c("link") : Ui.c("text"));
            t.setTypeface(sel ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
            item.setBackground(Ui.ripple(sel ? Ui.round(Ui.c("side_sel"), 12, 0) : null));
            item.setSelected(sel);
        }
    }

    // ---------------------------------------------------------- navigation
    void select(int idx) {
        if (idx == section && stacks.get(idx).size() > 1) {      // tapping the current section again goes to its root
            ArrayList<String> s = stacks.get(idx);
            while (s.size() > 1) s.remove(s.size() - 1);
        }
        section = idx;
        show();
    }

    void push(String route) {
        stacks.get(section).add(route);
        show();
    }

    /** Open a route in its natural section (e.g. a story from the Groups section stays in Groups). */
    void open(String route) { push(route); }

    void show() {
        if (current != null) current.onHide();
        ArrayList<String> s = stacks.get(section);
        String route = s.get(s.size() - 1);
        current = Screens.make(this, route);
        content.removeAllViews();
        current.view = current.build();
        content.addView(current.view, new FrameLayout.LayoutParams(-1, -1));
        updateToolbar();
        highlightNav();
    }

    void updateToolbar() {
        if (current == null) return;
        toolbar.setTitle(current.title());
        boolean deep = stacks.get(section).size() > 1;
        if (deep) {
            android.graphics.drawable.Drawable d = getDrawable(R.drawable.ic_back).mutate();
            d.setTint(Ui.c("top_text"));
            toolbar.setNavigationIcon(d);
            toolbar.setNavigationContentDescription("Back");
        } else {
            toolbar.setNavigationIcon(null);
        }
    }

    @Override
    public void onBackPressed() {
        if (current != null && current.onBack()) return;
        ArrayList<String> s = stacks.get(section);
        if (s.size() > 1) {
            s.remove(s.size() - 1);
            show();
        } else if (section != 0) {
            section = 0;
            show();
        } else {
            super.onBackPressed();
        }
    }

    /** Route stack depth of the current section (tests). */
    int depth() { return stacks.get(section).size(); }

    // --------------------------------------------------------------- menu
    @Override
    public boolean onCreateOptionsMenu(Menu m) {
        m.add(0, 1, 0, "Settings");
        m.add(0, 2, 0, "Themes");
        m.add(0, 3, 0, "Storage");
        m.add(0, 4, 0, "Wi-Fi transfer");
        m.add(0, 5, 0, "Open Fimfiction in browser (browser check / log in)");
        m.add(0, 6, 0, "Import archive or theme…");
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem it) {
        switch (it.getItemId()) {
            case 1: push("settings"); return true;
            case 2: push("themes"); return true;
            case 3: push("storage"); return true;
            case 4: push("wifi"); return true;
            case 5: openBrowser(App.get(this).http.baseUrl()); return true;
            case 6: pickImport(); return true;
        }
        return super.onOptionsItemSelected(it);
    }

    static final String BROWSER_WHY = "Fimfiction protects its site with a browser check (Cloudflare), and some stories are only "
            + "shown to logged-in readers. FAG cannot pass that check by itself and never tries to get around it.";

    /** First start: explain that Fimfiction has to be opened once in the in-app browser before downloading. */
    AlertDialog browserIntro() {
        App.get(this).prefs.edit().putBoolean(App.BROWSER_INTRO_SHOWN, true).apply();
        return new AlertDialog.Builder(this).setTitle("Before your first download")
                .setMessage(BROWSER_WHY + "\n\nOpen Fimfiction in the in-app browser first: wait until the Fimfiction home page "
                        + "appears (log in too if you want mature or private stories), then tap Done. Downloads use that browser's "
                        + "cookies.\n\nIf Fimfiction asks for the check again later, FAG tells you. You can always open the browser "
                        + "from the Download tab or the ⋮ menu.")
                .setPositiveButton("Open Fimfiction", (d, w) -> openBrowser(App.get(this).http.baseUrl()))
                .setNegativeButton("Later", null).show();
    }

    void openBrowser(String url) {
        Intent i = new Intent(this, BrowserActivity.class);
        i.putExtra("url", url);
        startActivity(i);
    }

    // -------------------------------------------------------- data events
    @Override public void libraryChanged() { scheduleRefresh(); }

    @Override public void changed() { scheduleRefresh(); }

    @Override
    public void needsBrowser(final String url, final String code) {
        App.get(this).ui.post(new Runnable() {
            public void run() {
                if (isFinishing()) return;
                new AlertDialog.Builder(MainActivity.this).setTitle("challenge".equals(code) ? "Browser check needed" : "Log in needed")
                        .setMessage(("challenge".equals(code) ? "Fimfiction asked for a browser check (Cloudflare)."
                                : "Fimfiction needs you to be logged in for this page.")
                                + " Open the page in the in-app browser, complete it yourself, then come back and retry. FAG never bypasses these checks.")
                        .setPositiveButton("Open browser", (d, w) -> openBrowser(url)).setNegativeButton("Later", null).show();
            }
        });
    }

    void scheduleRefresh() {
        final App app = App.get(this);
        synchronized (this) {
            if (refreshPending) return;
            refreshPending = true;
        }
        long delay = Math.max(0, 400 - (System.currentTimeMillis() - lastRefresh));
        app.ui.postDelayed(new Runnable() {
            public void run() {
                synchronized (MainActivity.this) { refreshPending = false; }
                lastRefresh = System.currentTimeMillis();
                if (current != null && !isFinishing()) current.refresh();
            }
        }, delay);
    }

    // ---------------------------------------------------- notification perm
    void ensureNotificationPermission() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                && !App.get(this).prefs.getBoolean("asked-notify", false)) {
            App.get(this).prefs.edit().putBoolean("asked-notify", true).apply();
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFY);
        }
    }

    /** Start the foreground service for queued work (and ask for the notification permission first time). */
    void startWork() {
        ensureNotificationPermission();
        App.get(this).ensureService();
    }

    // ------------------------------------------------------------ import
    void pickImport() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        i.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/zip", "application/octet-stream", "application/x-zip-compressed", "*/*"});
        try { startActivityForResult(i, REQ_IMPORT); } catch (RuntimeException e) { toast("No file picker available"); }
    }

    void handleIntent(Intent in) {
        if (in == null) return;
        Uri u = null;
        if (Intent.ACTION_VIEW.equals(in.getAction())) u = in.getData();
        else if (Intent.ACTION_SEND.equals(in.getAction())) u = in.getParcelableExtra(Intent.EXTRA_STREAM);
        if (u != null) importUri(u);
    }

    /** Import a .fagz/.zip archive (merge) or a .fagtheme package, detected from the ZIP content. */
    void importUri(final Uri uri) {
        final AlertDialog dlg = progressDialog("Importing…");
        final App app = App.get(this);
        app.io.execute(new Runnable() {
            public void run() {
                String msg;
                File tmp = null;
                try {
                    File dir = new File(app.lib.privDir, "tmp");
                    dir.mkdirs();
                    tmp = new File(dir, "incoming-" + System.currentTimeMillis());
                    try (InputStream in = getContentResolver().openInputStream(uri); OutputStream o = new FileOutputStream(tmp)) {
                        if (in == null) throw new java.io.IOException("cannot open the file");
                        byte[] buf = new byte[1 << 16];
                        long n = 0;
                        int r;
                        while ((r = in.read(buf)) > 0) {
                            o.write(buf, 0, r);
                            n += r;
                            if ((n & ((1 << 24) - 1)) < r && dir.getUsableSpace() < ArchiveIO.SPACE_MARGIN)
                                throw new java.io.IOException("not enough free storage space");
                        }
                    }
                    msg = importFile(app, tmp);
                } catch (Exception e) {
                    msg = "Import failed: " + e.getMessage();
                } finally {
                    if (tmp != null) tmp.delete();
                }
                final String m = msg;
                app.ui.post(new Runnable() {
                    public void run() {
                        dlg.dismiss();
                        if (m.startsWith("theme:")) {
                            Ui.init(MainActivity.this);
                            toast("Theme imported: " + m.substring(6));
                            recreate();
                        } else {
                            new AlertDialog.Builder(MainActivity.this).setTitle("Import").setMessage(m).setPositiveButton("OK", null).show();
                        }
                    }
                });
            }
        });
    }

    static String importFile(App app, File f) throws Exception {
        boolean theme;
        try (ZipFile z = new ZipFile(f)) {
            theme = z.getEntry("theme.json") != null && z.getEntry("library.json") == null;
        }
        if (theme) {
            List<String> warn = new ArrayList<>();
            String id;
            try (InputStream in = new java.io.FileInputStream(f)) { id = app.themes.importPackage(in, new AndroidImages(), warn); }
            app.prefs.edit().putString("theme", id).apply();
            return "theme:" + id + (warn.isEmpty() ? "" : " (" + warn.size() + " warning(s))");
        }
        ArchiveIO.ImportReport r = ArchiveIO.importArchive(app.lib, f, null);
        StringBuilder b = new StringBuilder();
        b.append("Added ").append(r.added).append(" stories, kept ").append(r.skippedExisting).append(" already in your library");
        if (r.folders > 0) b.append(", ").append(r.folders).append(" new folders");
        b.append('.');
        if (!r.warnings.isEmpty()) b.append("\n\n").append(Util.join(r.warnings.subList(0, Math.min(8, r.warnings.size())), "\n"));
        return b.toString();
    }

    AlertDialog progressDialog(String msg) {
        LinearLayout l = Ui.row(this);
        l.setPadding(Ui.dp(24), Ui.dp(20), Ui.dp(24), Ui.dp(20));
        l.addView(new ProgressBar(this), Ui.lp(Ui.dp(40), Ui.dp(40)));
        TextView t = Ui.body(this, msg);
        t.setPadding(Ui.dp(16), 0, 0, 0);
        l.addView(t);
        AlertDialog d = new AlertDialog.Builder(this).setView(l).setCancelable(false).create();
        d.show();
        return d;
    }

    void toast(String s) { Toast.makeText(this, s, Toast.LENGTH_LONG).show(); }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req == REQ_IMPORT) {
            if (res == RESULT_OK && data != null && data.getData() != null) importUri(data.getData());
            return;
        }
        if (current != null) current.onResult(req, res, data);
    }

    /** Re-apply theme or text size: rebuild the chrome and the current screen. */
    void restyle() {
        Ui.init(this);
        recreate();
    }

    static TextView centered(android.content.Context c, String s) {
        TextView t = Ui.body(c, s);
        t.setGravity(Gravity.CENTER);
        t.setPadding(Ui.dp(24), Ui.dp(32), Ui.dp(24), Ui.dp(32));
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, Ui.BODY * Ui.uiScale);
        t.setTextColor(Ui.c("muted"));
        return t;
    }
}
