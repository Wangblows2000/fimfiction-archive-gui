package net.fag.reader;

import android.app.Activity;
import android.app.AlertDialog;
import android.net.Uri;
import android.os.Bundle;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.webkit.CookieManager;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.Toolbar;

/**
 * In-app browser for Fimfiction: lets the user complete a Cloudflare browser check or log in themselves. The cookies it
 * receives live in the shared CookieManager, which the downloader reads for every request. Nothing here solves or
 * bypasses a check automatically, and TLS errors are never ignored (the default WebViewClient cancels them).
 */
public class BrowserActivity extends Activity {
    WebView web;
    ProgressBar progress;
    Toolbar bar;

    @Override
    protected void onCreate(Bundle state) {
        Ui.init(this);
        setTheme(Ui.dark() ? R.style.AppTheme_Dark : R.style.AppTheme);
        super.onCreate(state);
        LinearLayout root = Ui.col(this);
        bar = new Toolbar(this);
        bar.setBackgroundColor(Ui.c("top"));
        bar.setTitleTextColor(Ui.c("top_text"));
        bar.setSubtitleTextColor(Ui.c("top_text"));
        bar.setTitle("Fimfiction");
        bar.setSubtitle("Complete the check or log in, then tap Done");
        android.graphics.drawable.Drawable close = getDrawable(R.drawable.ic_close).mutate();
        close.setTint(Ui.c("top_text"));
        bar.setNavigationIcon(close);
        bar.setNavigationContentDescription("Close");
        setActionBar(bar);
        bar.setNavigationOnClickListener(v -> done());   // after setActionBar(), which replaces earlier listeners
        Ui.tintOverflow(bar);
        root.addView(bar, Ui.lp(-1, -2));
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setMax(100);
        progress.setProgressTintList(android.content.res.ColorStateList.valueOf(Ui.c("accent")));
        root.addView(progress, Ui.lp(-1, Ui.dp(4)));
        web = new WebView(this);
        WebSettings ws = web.getSettings();
        ws.setJavaScriptEnabled(true);           // Cloudflare's check and Fimfiction's login need JavaScript
        ws.setDomStorageEnabled(true);
        ws.setAllowFileAccess(false);
        ws.setAllowContentAccess(false);
        CookieManager cm = CookieManager.getInstance();
        cm.setAcceptCookie(true);
        cm.setAcceptThirdPartyCookies(web, true);
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onProgressChanged(WebView v, int p) {
                progress.setProgress(p);
                progress.setVisibility(p >= 100 ? View.INVISIBLE : View.VISIBLE);
            }
        });
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                String s = r.getUrl() == null ? "" : r.getUrl().getScheme();
                return !("http".equals(s) || "https".equals(s));   // only web pages; no intent:, file: or other schemes
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                bar.setTitle(v.getTitle() == null || v.getTitle().isEmpty() ? "Fimfiction" : v.getTitle());
                CookieManager.getInstance().flush();
            }
        });
        root.addView(web, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        String url = getIntent().getStringExtra("url");
        if (state != null) web.restoreState(state);
        else web.loadUrl(url == null || !url.matches("(?i)^https?://.*") ? App.get(this).http.baseUrl() : url);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public boolean onCreateOptionsMenu(Menu m) {
        m.add(0, 1, 0, "Done").setShowAsAction(MenuItem.SHOW_AS_ACTION_ALWAYS);
        m.add(0, 2, 0, "Reload");
        m.add(0, 3, 0, "Open in another browser");
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem it) {
        switch (it.getItemId()) {
            case android.R.id.home:
            case 1: done(); return true;
            case 2: web.reload(); return true;
            case 3:
                try { startActivity(new android.content.Intent(android.content.Intent.ACTION_VIEW, Uri.parse(web.getUrl()))); } catch (RuntimeException ignored) { }
                return true;
        }
        return super.onOptionsItemSelected(it);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack(); else done();
    }

    /** Save cookies and offer to retry what failed because of the check. */
    void done() {
        CookieManager.getInstance().flush();
        final App app = App.get(this);
        app.prefs.edit().putBoolean(App.BROWSER_VISITED, true).apply();
        int failed = 0;
        for (java.util.Map<String, Object> j : app.archiver.jobs()) if ("failed".equals(net.fag.core.Json.str(j, "state"))) failed++;
        Integer fd = app.archiver.counts().get("failed");
        failed += fd == null ? 0 : fd;
        if (failed == 0) { finish(); return; }
        new AlertDialog.Builder(this).setTitle("Retry failed items?")
                .setMessage(failed + " failed item(s) in the queue. Retry them now with the browser's cookies?")
                .setPositiveButton("Retry", (d, w) -> { app.archiver.retryFailed(); app.ensureService(); finish(); })
                .setNegativeButton("Not now", (d, w) -> finish()).show();
    }

    @Override
    protected void onDestroy() {
        if (web != null) web.destroy();
        super.onDestroy();
    }
}
