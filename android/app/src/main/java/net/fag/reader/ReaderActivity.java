package net.fag.reader;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.WindowManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toolbar;

import net.fag.core.Json;
import net.fag.core.Themes;
import net.fag.core.Util;

import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Reads the original story.html from the library, offline, one chapter at a time. The reader theme's colours and the
 * independent reading text size are injected as CSS. Position (chapter + fraction), percent, time read and bookmarks
 * are saved in library.json's reading fields, so they travel with exported archives.
 */
public class ReaderActivity extends Activity {
    static final String[] FONTS = {"serif", "sans-serif", "monospace"};
    static final String[] FONT_LABELS = {"Serif", "Sans serif", "Monospace"};
    static final double[] LINE_HEIGHTS = {1.4, 1.6, 1.8, 2.0};
    static final int[] MARGINS = {8, 18, 32};
    static final String[] MARGIN_LABELS = {"Narrow", "Normal", "Wide"};

    WebView web;
    Toolbar bar;
    TextView status;
    long id;
    Map<String, Object> story;
    List<String> chapters = new ArrayList<>();
    int chapter;
    double frac;
    boolean loaded;
    long openedAt;
    long secondsBefore;
    final Runnable saver = new Runnable() {
        public void run() { savePosition(); web.postDelayed(this, 5000); }
    };

    static void open(Context c, long id, int chapter, double frac) {
        Intent i = new Intent(c, ReaderActivity.class);
        i.putExtra("id", id);
        i.putExtra("chapter", chapter);
        i.putExtra("frac", frac);
        c.startActivity(i);
    }

    @Override
    protected void onCreate(Bundle state) {
        Ui.init(this);
        setTheme(Ui.dark() ? R.style.AppTheme_Dark : R.style.AppTheme);
        super.onCreate(state);
        final App app = App.get(this);
        id = getIntent().getLongExtra("id", 0);
        story = app.lib.story(id);
        if (story == null || !app.lib.isArchived(id)) {
            setContentView(MainActivity.centered(this, "This story has not been downloaded yet."));
            return;
        }
        chapters = Json.strs(story, "chapter_titles");
        Map<String, Object> r = Json.obj(story, "reading");
        secondsBefore = Json.lng(r, "seconds");
        int reqCh = getIntent().getIntExtra("chapter", -1);
        double reqFrac = getIntent().getDoubleExtra("frac", -1);
        if (state != null) { chapter = state.getInt("chapter"); frac = state.getDouble("frac"); }
        else if (reqCh >= 0) { chapter = reqCh; frac = Math.max(0, reqFrac); }
        else { chapter = (int) Json.lng(r, "chapter"); frac = Json.dbl(r, "chapter_frac"); if ("finished".equals(Json.str(r, "status"))) { chapter = 0; frac = 0; } }
        if (app.prefs.getBoolean("reader_keep_on", false)) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        Map<String, Object> rd = readerColours();
        LinearLayout root = Ui.col(this);
        root.setBackgroundColor(Ui.parse(Json.str(rd, "bg"), 0xfffbfaf7));
        bar = new Toolbar(this);
        bar.setBackgroundColor(Ui.c("top"));
        bar.setTitleTextColor(Ui.c("top_text"));
        bar.setSubtitleTextColor(Ui.c("top_text"));
        bar.setTitle(Json.str(story, "title"));
        android.graphics.drawable.Drawable back = getDrawable(R.drawable.ic_back).mutate();
        back.setTint(Ui.c("top_text"));
        bar.setNavigationIcon(back);
        bar.setNavigationContentDescription("Close reader");
        setActionBar(bar);
        // after setActionBar(): it installs its own navigation listener and would replace an earlier one
        bar.setNavigationOnClickListener(v -> close());
        Ui.tintOverflow(bar);
        root.addView(bar, Ui.lp(-1, -2));
        getWindow().setStatusBarColor(MainActivity.darker(Ui.c("top")));

        web = new WebView(this);
        WebSettings ws = web.getSettings();
        ws.setJavaScriptEnabled(true);                // our injected chapter/position script only
        ws.setAllowFileAccess(true);                  // the story file itself lives in app storage
        ws.setAllowFileAccessFromFileURLs(false);
        ws.setAllowUniversalAccessFromFileURLs(false);
        ws.setAllowContentAccess(false);
        ws.setBlockNetworkLoads(true);                // fully offline: no remote images, trackers or fonts
        ws.setTextZoom(100);
        ws.setSupportZoom(false);
        web.setBackgroundColor(Ui.parse(Json.str(rd, "bg"), 0xfffbfaf7));
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest req) {
                Uri u = req.getUrl();
                String s = u == null ? "" : u.getScheme();
                if (("http".equals(s) || "https".equals(s)) && req.hasGesture()) {
                    new AlertDialog.Builder(ReaderActivity.this).setTitle("Open link?").setMessage(u.toString())
                            .setPositiveButton("Open in browser", (d, w) -> {
                                try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (RuntimeException ignored) { }
                            }).setNegativeButton("Cancel", null).show();
                }
                return true;                          // never navigate away from the story inside the reader
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                loaded = true;
                style();
                show(chapter, frac);
            }
        });
        root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));

        LinearLayout nav = Ui.row(this);
        nav.setBackgroundColor(Ui.c("panel"));
        nav.addView(Ui.icon(this, R.drawable.ic_prev, "text", "Previous chapter", v -> go(chapter - 1)));
        nav.addView(Ui.icon(this, R.drawable.ic_list, "text", "Chapters", v -> chapterList()));
        status = Ui.oneLine(Ui.muted(this, ""));
        status.setGravity(Gravity.CENTER);
        nav.addView(status, new LinearLayout.LayoutParams(0, -2, 1));
        nav.addView(Ui.icon(this, R.drawable.ic_textsize, "text", "Reading settings", v -> readerSettings()));
        nav.addView(Ui.icon(this, R.drawable.ic_next, "text", "Next chapter", v -> go(chapter + 1)));
        View sep = new View(this);
        sep.setBackgroundColor(Ui.c("border"));
        root.addView(sep, Ui.lp(-1, Math.max(1, Ui.dp(1))));
        root.addView(nav, Ui.lp(-1, -2));
        setContentView(root);
        updateStatus();

        File html = app.lib.file(Json.str(story, "html_path"));
        web.loadUrl(Uri.fromFile(html).toString());
        openedAt = SystemClock.elapsedRealtime();
        markOpened();
    }

    Map<String, Object> readerColours() {
        App app = App.get(this);
        String rt = app.prefs.getString("reader_theme", "");
        Map<String, Object> t = rt.isEmpty() ? Ui.theme : app.themes.get(rt);
        Map<String, Object> rd = Themes.readerSettings(t);
        rd.put("font_family", app.prefs.getString("reader_font", Json.str(rd, "font_family")));
        rd.put("line_height", (double) app.prefs.getFloat("reader_lh", (float) Json.dbl(rd, "line_height")));
        rd.put("margin", (long) app.prefs.getInt("reader_margin", (int) Json.lng(rd, "margin")));
        return rd;
    }

    int nChapters() { return Math.max(1, chapters.size()); }

    void style() {
        if (!loaded) return;
        Map<String, Object> rd = readerColours();
        int sp = App.get(this).prefs.getInt("reader_sp", SettingsScreens.READER_SP_DEFAULT);
        float px = sp * getResources().getConfiguration().fontScale;
        long margin = Json.lng(rd, "margin");
        String css = String.format(Locale.ROOT,
                "html,body{background:%s!important;color:%s!important}"
                        + "body{font-family:%s;font-size:%.1fpx;line-height:%.2f;margin:0 auto;padding:12px %dpx 30vh %dpx;max-width:%dpx;"
                        + "word-wrap:break-word;-webkit-text-size-adjust:100%%}"
                        + "h1,h2,h3,h4{color:%s;line-height:1.25}a{color:%s}hr{border:0;border-top:1px solid %s}"
                        + "p{margin:0 0 %.2fem}%s img{max-width:100%%;height:auto}blockquote{border-left:3px solid %s;margin-left:0;padding-left:1em;color:%s}"
                        + "footer{color:%s;font-size:.9em}::selection{background:%s}"
                        + "body.fag-ch article.chapter{display:none}body.fag-ch article.chapter.fag-cur{display:block}"
                        + "body.fag-ch.fag-later>header{display:none}",
                Json.str(rd, "bg"), Json.str(rd, "fg"), Json.str(rd, "font_family"), px, Json.dbl(rd, "line_height"), margin, margin,
                Json.lng(rd, "text_width"), Json.str(rd, "head"), Json.str(rd, "link"), Json.str(rd, "rule"), Json.dbl(rd, "paragraph_spacing"),
                Json.bool(rd, "indent") ? "p+p{text-indent:1.5em}" : "", Json.str(rd, "rule"), Json.str(rd, "muted"), Json.str(rd, "muted"),
                Json.str(rd, "mark"));
        js("(function(){var s=document.getElementById('fagcss');if(!s){s=document.createElement('style');s.id='fagcss';"
                + "(document.head||document.documentElement).appendChild(s);}s.textContent=" + Json.quote(css) + ";})()", null);
        web.setBackgroundColor(Ui.parse(Json.str(rd, "bg"), 0xfffbfaf7));
    }

    void js(String code, android.webkit.ValueCallback<String> cb) {
        try { web.evaluateJavascript(code, cb); } catch (RuntimeException ignored) { }
    }

    /** Show chapter i (0-based) and scroll to fraction f of it. */
    void show(int i, double f) {
        chapter = Math.max(0, Math.min(nChapters() - 1, i));
        frac = Math.max(0, Math.min(1, f));
        js("(function(i,f){var a=document.querySelectorAll('article.chapter');if(!a.length){"
                + "window.scrollTo(0,f*Math.max(0,document.documentElement.scrollHeight-innerHeight));return a.length;}"
                + "document.body.classList.add('fag-ch');document.body.classList.toggle('fag-later',i>0);"
                + "for(var k=0;k<a.length;k++)a[k].classList.toggle('fag-cur',k==i);"
                + "requestAnimationFrame(function(){window.scrollTo(0,f*Math.max(0,document.documentElement.scrollHeight-innerHeight));});"
                + "return a.length;})(" + chapter + "," + frac + ")", v -> {
            try {
                int n = Integer.parseInt(v.replace("\"", ""));
                if (n > 0 && chapters.size() != n) {
                    if (chapters.size() < n) while (chapters.size() < n) chapters.add("Chapter " + (chapters.size() + 1));
                }
            } catch (Exception ignored) {
            }
        });
        updateStatus();
    }

    void go(int i) {
        if (i < 0 || i >= nChapters()) return;
        show(i, 0);
        savePosition();
    }

    void updateStatus() {
        if (status == null) return;
        String ct = chapter < chapters.size() ? chapters.get(chapter) : "";
        bar.setSubtitle(ct);
        status.setText(String.format(Locale.ROOT, "Chapter %d of %d · %d%%", chapter + 1, nChapters(), Math.round(percent())));
        status.setContentDescription(status.getText());
    }

    double percent() { return Math.min(100, (chapter + frac) / nChapters() * 100); }

    void markOpened() {
        Map<String, Object> r = Json.obj(App.get(this).lib.story(id), "reading");
        String st = Json.str(r, "status");
        writeReading("finished".equals(st) && chapter == 0 && frac == 0 ? "reading" : (st.isEmpty() || "unread".equals(st) ? "reading" : st));
    }

    void savePosition() {
        if (!loaded) return;
        js("(function(){return window.pageYOffset/Math.max(1,document.documentElement.scrollHeight-innerHeight);})()", v -> {
            try {
                double f = Double.parseDouble(v.replace("\"", ""));
                if (!Double.isNaN(f)) frac = Math.max(0, Math.min(1, f));
            } catch (Exception ignored) {
            }
            boolean finished = chapter >= nChapters() - 1 && frac > 0.97;
            writeReading(finished ? "finished" : "reading");
            updateStatus();
        });
    }

    void writeReading(String st) {
        App app = App.get(this);
        long secs = secondsBefore + (openedAt == 0 ? 0 : (SystemClock.elapsedRealtime() - openedAt) / 1000);
        app.lib.setReading(id, Json.map("status", st, "chapter", (long) chapter, "chapter_frac", frac, "percent", st.equals("finished") ? 100.0 : percent(),
                "last_opened", Util.nowIso(), "seconds", secs));
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putInt("chapter", chapter);
        out.putDouble("frac", frac);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.postDelayed(saver, 5000);
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (web == null) return;
        web.removeCallbacks(saver);
        savePosition();
        App.get(this).lib.flush();
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            App.get(this).lib.flush();
            web.destroy();
        }
        super.onDestroy();
    }

    // ------------------------------------------------------------------ menu
    @Override
    public boolean onCreateOptionsMenu(Menu m) {
        if (web == null) return false;
        m.add(0, 1, 0, "Chapters");
        m.add(0, 2, 0, "Add bookmark");
        m.add(0, 3, 0, "Bookmarks");
        m.add(0, 4, 0, "Reading settings");
        m.add(0, 5, 0, "Mark as finished");
        m.add(0, 6, 0, "Close reader");
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem it) {
        switch (it.getItemId()) {
            case android.R.id.home:
            case 6: close(); return true;
            case 1: chapterList(); return true;
            case 2: addBookmark(); return true;
            case 3: bookmarks(); return true;
            case 4: readerSettings(); return true;
            case 5:
                chapter = nChapters() - 1;
                frac = 1;
                writeReading("finished");
                App.get(this).lib.flush();
                updateStatus();
                return true;
        }
        return super.onOptionsItemSelected(it);
    }

    /** Leave the reader; the reading position is saved in onPause. */
    void close() { finish(); }

    void chapterList() {
        String[] items = new String[nChapters()];
        for (int i = 0; i < items.length; i++) items[i] = (i + 1) + ". " + (i < chapters.size() ? chapters.get(i) : "Chapter " + (i + 1));
        new AlertDialog.Builder(this).setTitle("Chapters").setSingleChoiceItems(items, chapter, (d, w) -> { d.dismiss(); go(w); }).show();
    }

    void addBookmark() {
        js("(function(){var ps=document.querySelectorAll('article.chapter.fag-cur p, body > p, article p');"
                + "for(var i=0;i<ps.length;i++){var r=ps[i].getBoundingClientRect();if(r.bottom>0&&r.height>0)return ps[i].textContent.trim().substring(0,140);}return '';})()", v -> {
            String text = "";
            try { Object o = Json.parse(v); if (o instanceof String) text = (String) o; } catch (Exception ignored) { }
            savePosition();
            App.get(this).lib.addBookmark(id, chapter, frac, text, "");
            App.get(this).lib.flush();
            android.widget.Toast.makeText(this, "Bookmark added", android.widget.Toast.LENGTH_SHORT).show();
        });
    }

    void bookmarks() {
        final List<Map<String, Object>> bms = Json.objs(App.get(this).lib.story(id), "bookmarks");
        if (bms.isEmpty()) {
            new AlertDialog.Builder(this).setTitle("Bookmarks").setMessage("No bookmarks yet. Use “Add bookmark” to mark your place.").setPositiveButton("OK", null).show();
            return;
        }
        String[] items = new String[bms.size()];
        for (int i = 0; i < items.length; i++) {
            Map<String, Object> b = bms.get(i);
            String t = Json.str(b, "text");
            items[i] = "Chapter " + (Json.lng(b, "chapter") + 1) + ", " + Math.round(Json.dbl(b, "chapter_frac") * 100) + "%" + (t.isEmpty() ? "" : " – " + t);
        }
        new AlertDialog.Builder(this).setTitle("Bookmarks").setItems(items, (d, w) -> {
            Map<String, Object> b = bms.get(w);
            show((int) Json.lng(b, "chapter"), Json.dbl(b, "chapter_frac"));
        }).show();
    }

    /** Reading settings: text size (independent of the interface), font, spacing, margins, colours. */
    void readerSettings() {
        final App app = App.get(this);
        ScrollView sv = new ScrollView(this);
        LinearLayout box = Ui.col(this);
        box.setPadding(0, Ui.dp(8), 0, Ui.dp(8));
        sv.addView(box);
        final int sp = app.prefs.getInt("reader_sp", SettingsScreens.READER_SP_DEFAULT);
        final TextView sizeLabel = SettingsScreens.label(this, "Text size: " + sp + "sp");
        box.addView(sizeLabel);
        box.addView(SettingsScreens.slider(this, 12, 30, 1, sp, "Reading text size", new SettingsScreens.Slide() {
            public void moved(int v) { sizeLabel.setText("Text size: " + v + "sp"); }
            public void done(int v) { app.prefs.edit().putInt("reader_sp", v).apply(); style(); }
        }));
        box.addView(Ui.heading(this, "Font"));
        box.addView(choices(FONT_LABELS, java.util.Arrays.asList(FONTS).indexOf(Json.str(readerColours(), "font_family")),
                i -> { app.prefs.edit().putString("reader_font", FONTS[i]).apply(); style(); }));
        box.addView(Ui.heading(this, "Line spacing"));
        String[] lh = new String[LINE_HEIGHTS.length];
        int cur = 1;
        for (int i = 0; i < lh.length; i++) {
            lh[i] = String.valueOf(LINE_HEIGHTS[i]);
            if (Math.abs(LINE_HEIGHTS[i] - Json.dbl(readerColours(), "line_height")) < 0.05) cur = i;
        }
        box.addView(choices(lh, cur, i -> { app.prefs.edit().putFloat("reader_lh", (float) LINE_HEIGHTS[i]).apply(); style(); }));
        box.addView(Ui.heading(this, "Margins"));
        int mi = 1;
        for (int i = 0; i < MARGINS.length; i++) if (MARGINS[i] == Json.lng(readerColours(), "margin")) mi = i;
        box.addView(choices(MARGIN_LABELS, mi, i -> { app.prefs.edit().putInt("reader_margin", MARGINS[i]).apply(); style(); }));
        box.addView(Ui.heading(this, "Colours"));
        final List<Map<String, Object>> themes = app.themes.list();
        String[] names = new String[themes.size() + 1];
        names[0] = "Follow app theme";
        String rt = app.prefs.getString("reader_theme", "");
        int ti = 0;
        for (int i = 0; i < themes.size(); i++) {
            names[i + 1] = Json.str(themes.get(i), "name");
            if (Json.str(themes.get(i), "id").equals(rt)) ti = i + 1;
        }
        box.addView(choices(names, ti, i -> { app.prefs.edit().putString("reader_theme", i == 0 ? "" : Json.str(themes.get(i - 1), "id")).apply(); style(); }));
        box.addView(Ui.toggle(this, "Keep the screen on while reading", app.prefs.getBoolean("reader_keep_on", false), (v, on) -> {
            app.prefs.edit().putBoolean("reader_keep_on", on).apply();
            if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }));
        new AlertDialog.Builder(this).setTitle("Reading settings").setView(sv).setPositiveButton("Done", null).show();
    }

    interface Pick { void on(int i); }

    View choices(String[] labels, int selected, final Pick p) {
        Flow f = new Flow(this, 6, 6);
        f.setPadding(Ui.dp(16), 0, Ui.dp(16), Ui.dp(4));
        final List<TextView> bs = new ArrayList<>();
        for (int i = 0; i < labels.length; i++) {
            final int idx = i;
            TextView b = Ui.button(this, labels[i], i == selected, null);
            b.setOnClickListener(v -> {
                for (int k = 0; k < bs.size(); k++) {
                    boolean on = k == idx;
                    bs.get(k).setBackground(Ui.ripple(Ui.round(on ? Ui.c("accent") : Ui.c("button"), 6, on ? 0 : Ui.c("border"))));
                    bs.get(k).setTextColor(Ui.c(on ? "accent_text" : "button_text"));
                }
                p.on(idx);
            });
            b.setSelected(i == selected);
            bs.add(b);
            f.addView(b);
        }
        return f;
    }
}
