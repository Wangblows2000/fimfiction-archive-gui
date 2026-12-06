package net.fag.reader;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Menu;
import android.view.MenuItem;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.File;
import java.util.ArrayList;
import java.util.Locale;

/** Renders the original story.html offline with reader CSS; saves/restores position and bookmarks. */
public class ReaderActivity extends Activity {
    WebView web;
    SharedPreferences prefs;
    long id;
    ArrayList<String> chapters;
    final Handler h = new Handler(Looper.getMainLooper());
    final Runnable saver = new Runnable() {
        public void run() { save(); h.postDelayed(this, 4000); }
    };

    static final String[][] THEMES = {{"Sepia", "#f4ecd8", "#433422"}, {"Light", "#fbfaf7", "#2b2b2b"}, {"Dark", "#1b1d20", "#d6d2ca"}};

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences("fag", MODE_PRIVATE);
        id = getIntent().getLongExtra("id", 0);
        chapters = getIntent().getStringArrayListExtra("chapters");
        setTitle(getIntent().getStringExtra("title"));
        applyOrientation();
        web = new WebView(this);
        WebSettings ws = web.getSettings();
        ws.setJavaScriptEnabled(true);           // only our own injected script; story files are local
        ws.setAllowFileAccess(true);
        ws.setBlockNetworkLoads(!prefs.getBoolean("netImages", false));   // offline by default
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return true; }
            @Override public void onPageFinished(WebView v, String url) {
                style();
                float f = prefs.getFloat("pos-" + id, 0f);
                h.postDelayed(() -> web.evaluateJavascript("window.scrollTo(0," + f + "*(document.documentElement.scrollHeight-innerHeight))", null), 300);
                h.postDelayed(saver, 4000);
            }
        });
        setContentView(web);
        web.loadUrl("file://" + new File(getIntent().getStringExtra("html")).getAbsolutePath());
    }

    void style() {
        int theme = prefs.getInt("theme", 0);
        String css = String.format(Locale.ROOT,
                "body{background:%s!important;color:%s!important;font-family:%s;font-size:%dpx;line-height:%.2f;" +
                        "margin:0 auto;padding:16px %dpx 40vh %dpx;max-width:46em}p{margin:0 0 .8em}img{max-width:100%%}a{color:#3b68af}",
                THEMES[theme][1], THEMES[theme][2], prefs.getString("font", "serif"), prefs.getInt("size", 19),
                prefs.getFloat("lh", 1.6f), prefs.getInt("margin", 18), prefs.getInt("margin", 18));
        web.evaluateJavascript("(function(){var s=document.getElementById('fagcss');if(!s){s=document.createElement('style');" +
                "s.id='fagcss';document.head.appendChild(s);}s.textContent=" + org.json.JSONObject.quote(css) + ";})()", null);
    }

    void save() {
        web.evaluateJavascript("(window.pageYOffset/Math.max(1,document.documentElement.scrollHeight-innerHeight)).toString()", v -> {
            try {
                float f = Float.parseFloat(v.replace("\"", ""));
                if (!Float.isNaN(f)) prefs.edit().putFloat("pos-" + id, Math.min(1f, f)).apply();
            } catch (Exception ignored) {
            }
        });
    }

    @Override protected void onPause() { super.onPause(); save(); h.removeCallbacks(saver); }

    void applyOrientation() {
        int o = prefs.getInt("orient", 0);
        setRequestedOrientation(o == 1 ? ActivityInfo.SCREEN_ORIENTATION_PORTRAIT : o == 2 ? ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
                : ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);
    }

    @Override
    public boolean onCreateOptionsMenu(Menu m) {
        m.add(0, 1, 0, "Chapters");
        m.add(0, 2, 0, "Add bookmark");
        m.add(0, 3, 0, "Bookmarks");
        m.add(0, 4, 0, "Text size");
        m.add(0, 5, 0, "Theme");
        m.add(0, 6, 0, "Font");
        m.add(0, 7, 0, "Margins & spacing");
        m.add(0, 8, 0, "Orientation");
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem it) {
        SharedPreferences.Editor e = prefs.edit();
        switch (it.getItemId()) {
            case 1:
                if (chapters == null || chapters.isEmpty()) return true;
                new AlertDialog.Builder(this).setTitle("Chapters").setItems(chapters.toArray(new String[0]), (d, w) ->
                        web.evaluateJavascript("(function(){var a=document.querySelectorAll('article.chapter');if(!a.length)a=document.querySelectorAll('article');" +
                                "if(a[" + w + "])window.scrollTo(0,a[" + w + "].getBoundingClientRect().top+pageYOffset-8);})()", null)).show();
                return true;
            case 2:
                web.evaluateJavascript("(window.pageYOffset/Math.max(1,document.documentElement.scrollHeight-innerHeight)).toString()", v -> {
                    String list = prefs.getString("bm-" + id, "");
                    prefs.edit().putString("bm-" + id, list + v.replace("\"", "") + ";").apply();
                    android.widget.Toast.makeText(this, "Bookmark added", android.widget.Toast.LENGTH_SHORT).show();
                });
                return true;
            case 3: {
                String[] bm = prefs.getString("bm-" + id, "").split(";");
                ArrayList<String> labels = new ArrayList<>();
                ArrayList<Float> vals = new ArrayList<>();
                for (String s : bm) {
                    try { float f = Float.parseFloat(s); vals.add(f); labels.add(Math.round(f * 100) + "% through the story"); } catch (Exception ignored) { }
                }
                if (labels.isEmpty()) labels.add("No bookmarks yet");
                new AlertDialog.Builder(this).setTitle("Bookmarks").setItems(labels.toArray(new String[0]), (d, w) -> {
                    if (w < vals.size()) web.evaluateJavascript("window.scrollTo(0," + vals.get(w) + "*(document.documentElement.scrollHeight-innerHeight))", null);
                }).setNeutralButton("Clear all", (d, w) -> prefs.edit().remove("bm-" + id).apply()).show();
                return true;
            }
            case 4:
                pick("Text size", new String[]{"15", "17", "19", "21", "24", "28"}, v -> { e.putInt("size", Integer.parseInt(v)).apply(); style(); });
                return true;
            case 5:
                pick("Theme", new String[]{"Sepia", "Light", "Dark"}, v -> { e.putInt("theme", v.equals("Light") ? 1 : v.equals("Dark") ? 2 : 0).apply(); style(); });
                return true;
            case 6:
                pick("Font", new String[]{"serif", "sans-serif", "monospace", "Georgia"}, v -> { e.putString("font", v).apply(); style(); });
                return true;
            case 7:
                pick("Margins & spacing", new String[]{"Narrow / 1.4", "Normal / 1.6", "Wide / 1.8"}, v -> {
                    int i = v.startsWith("Narrow") ? 0 : v.startsWith("Normal") ? 1 : 2;
                    e.putInt("margin", new int[]{8, 18, 36}[i]).putFloat("lh", new float[]{1.4f, 1.6f, 1.8f}[i]).apply();
                    style();
                });
                return true;
            case 8:
                pick("Orientation", new String[]{"Automatic", "Portrait", "Landscape"}, v -> {
                    e.putInt("orient", v.equals("Portrait") ? 1 : v.equals("Landscape") ? 2 : 0).apply();
                    applyOrientation();
                });
                return true;
        }
        return super.onOptionsItemSelected(it);
    }

    interface P { void on(String v); }

    void pick(String t, String[] items, P p) { new AlertDialog.Builder(this).setTitle(t).setItems(items, (d, w) -> p.on(items[w])).show(); }
}
