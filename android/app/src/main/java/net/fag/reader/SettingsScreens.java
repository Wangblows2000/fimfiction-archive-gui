package net.fag.reader;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.webkit.CookieManager;
import android.widget.EditText;
import android.widget.GridLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.TextView;

import net.fag.core.Json;
import net.fag.core.Settings;
import net.fag.core.Themes;

import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** Settings, the theme list (apply / import / export / delete) and a simple theme editor. */
final class SettingsScreens {
    private SettingsScreens() { }

    static final int READER_SP_DEFAULT = 16;

    static ScrollView scroller(Context c, LinearLayout body) {
        ScrollView sv = new ScrollView(c);
        sv.setBackgroundColor(Ui.c("bg"));
        body.setPadding(0, 0, 0, Ui.dp(32));
        sv.addView(body);
        return sv;
    }

    static TextView label(Context c, String s) {
        TextView t = Ui.body(c, s);
        t.setPadding(Ui.dp(16), Ui.dp(8), Ui.dp(16), Ui.dp(2));
        return t;
    }

    static TextView help(Context c, String s) {
        TextView t = Ui.muted(c, s);
        t.setPadding(Ui.dp(16), 0, Ui.dp(16), Ui.dp(6));
        return t;
    }

    // ============================================================= Settings
    static final class Prefs extends Screen {
        final List<Runnable> commits = new ArrayList<>();

        Prefs(MainActivity a, String route) { super(a, route); }

        @Override String title() { return "Settings"; }

        @Override
        View build() {
            final Context c = ctx();
            final App app = app();
            final Settings st = app.settings;
            LinearLayout b = Ui.col(c);
            ScrollView sv = scroller(c, b);

            b.addView(Screens.sectionTitle(c, "Appearance"));
            b.addView(CollectionScreens.navRow(c, null, R.drawable.ic_palette, "Theme", Json.str(Ui.theme, "name"), 0, v -> a.push("themes")));
            final int uiPct = Math.round(app.prefs.getFloat("ui_scale", 1f) * 100);
            final TextView uiLabel = label(c, "Interface text size: " + uiPct + "%");
            b.addView(uiLabel);
            b.addView(slider(c, 85, 150, 5, uiPct, "Interface text size", new Slide() {
                public void moved(int v) { uiLabel.setText("Interface text size: " + v + "%"); }
                public void done(int v) { app.prefs.edit().putFloat("ui_scale", v / 100f).apply(); a.restyle(); }
            }));
            b.addView(help(c, "Menus, lists and buttons. Touch targets stay at least 48dp at every size."));
            final int rsp = app.prefs.getInt("reader_sp", READER_SP_DEFAULT);
            final TextView rLabel = label(c, "Reading text size: " + rsp + "sp");
            b.addView(rLabel);
            final TextView sample = Ui.text(c, "The quick brown pony jumps over the lazy dragon.", rsp, "text");
            sample.setTextSize(TypedValue.COMPLEX_UNIT_SP, rsp);
            sample.setTypeface(android.graphics.Typeface.SERIF);
            sample.setPadding(Ui.dp(16), Ui.dp(4), Ui.dp(16), Ui.dp(4));
            b.addView(slider(c, 12, 30, 1, rsp, "Reading text size", new Slide() {
                public void moved(int v) { rLabel.setText("Reading text size: " + v + "sp"); sample.setTextSize(TypedValue.COMPLEX_UNIT_SP, v); }
                public void done(int v) { app.prefs.edit().putInt("reader_sp", v).apply(); }
            }));
            b.addView(sample);
            b.addView(help(c, "Story text in the reader, independent of the interface size. Also adjustable while reading."));

            b.addView(Screens.sectionTitle(c, "Downloading"));
            b.addView(text(c, st, "base_url", "Fimfiction address", false));
            b.addView(number(c, st, "request_delay_ms", "Pause between requests (milliseconds)", 500));
            b.addView(help(c, "FAG waits between requests to be polite to Fimfiction. 1000 ms is the default; lower values risk rate limits."));
            b.addView(number(c, st, "retry_count", "Retries for failed downloads", 0));
            b.addView(number(c, st, "timeout_ms", "Network timeout (milliseconds)", 5000));
            b.addView(toggle(c, st, "skip_existing", "Skip stories that are already downloaded", true));
            b.addView(toggle(c, st, "download_covers", "Download cover images", true));
            b.addView(toggle(c, st, "fetch_story_page", "Read each story page for full details", true));
            b.addView(toggle(c, st, "view_mature", "Include Mature stories when indexing", true));
            b.addView(toggle(c, st, "fallback_fimfetch", "Use fimfetch.net when Fimfiction's download fails", true));
            b.addView(text(c, st, "fimfetch_url", "fimfetch address", false));
            boolean bootOn = app.prefs.getBoolean("resume_on_boot", true);
            b.addView(Ui.toggle(c, "Resume unfinished downloads after the phone restarts", bootOn, (v, on) -> app.prefs.edit().putBoolean("resume_on_boot", on).apply()));

            b.addView(Screens.sectionTitle(c, "Tag blacklist"));
            b.addView(toggle(c, st, "tag_blacklist_enabled", "Skip stories with these tags", false));
            final EditText tags = Ui.input(c, "Tags, comma separated");
            tags.setText(Util2.join(st.getList("tag_blacklist")));
            commits.add(() -> st.put("tag_blacklist", Util2.split(tags.getText().toString())));
            b.addView(tags, Ui.margins(-1, -2, 16, 4, 16, 4));
            b.addView(help(c, "Off by default. Excluded stories stay visible in index results and can be downloaded anyway."));

            b.addView(Screens.sectionTitle(c, "Browser and notifications"));
            b.addView(help(c, "If Fimfiction shows a browser check (Cloudflare) or needs you to log in, open it here and complete it yourself. FAG then reuses the cookies; it never bypasses these checks."));
            TextView notif = null;
            if (Build.VERSION.SDK_INT >= 33 && a.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
                notif = Ui.button(c, "Allow notifications", false, v -> a.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, MainActivity.REQ_NOTIFY));
            b.addView(Flow.of(c, Ui.button(c, "Open Fimfiction", false, v -> a.openBrowser(app.http.baseUrl())),
                    Ui.button(c, "Clear browser cookies", false, v -> new AlertDialog.Builder(a).setTitle("Clear cookies?")
                            .setMessage("You will be logged out of Fimfiction in FAG and may need to pass the browser check again.")
                            .setPositiveButton("Clear", (d, w) -> {
                                try { CookieManager.getInstance().removeAllCookies(null); } catch (Throwable ignored) { }
                                a.toast("Cookies cleared");
                            }).setNegativeButton("Cancel", null).show()),
                    notif));

            b.addView(Screens.sectionTitle(c, "About"));
            b.addView(help(c, "FAG " + Settings.APP_VERSION + " for Android – Fimfiction archiver and reader.\nLibrary: " + app.lib.root.getAbsolutePath()
                    + "\nThe library uses the same fag-archive format as FAG on desktop."));
            return sv;
        }

        View toggle(Context c, final Settings st, final String key, String label, boolean def) {
            return Ui.toggle(c, label, st.getBool(key, def), (v, on) -> { st.put(key, on); st.save(); });
        }

        View text(Context c, final Settings st, final String key, String label, boolean multi) {
            LinearLayout l = Ui.col(c);
            l.addView(label(c, label));
            final EditText e = Ui.input(c, label);
            e.setSingleLine(!multi);
            e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
            e.setText(st.getString(key, ""));
            commits.add(() -> { String v = e.getText().toString().trim(); if (v.matches("https?://\\S+")) st.put(key, v.replaceAll("/+$", "")); });
            l.addView(e, Ui.margins(-1, -2, 16, 2, 16, 4));
            return l;
        }

        View number(Context c, final Settings st, final String key, String label, final long min) {
            LinearLayout l = Ui.row(c);
            l.setPadding(0, 0, Ui.dp(16), 0);
            TextView t = label(c, label);
            l.addView(t, new LinearLayout.LayoutParams(0, -2, 1));
            final EditText e = Ui.input(c, label);
            e.setInputType(InputType.TYPE_CLASS_NUMBER);
            e.setText(String.valueOf(st.getLong(key, min)));
            e.setGravity(Gravity.END);
            commits.add(() -> { try { st.put(key, Math.max(min, Long.parseLong(e.getText().toString().trim()))); } catch (NumberFormatException ignored) { } });
            l.addView(e, Ui.lp(Ui.dp(110), -2));
            return l;
        }

        @Override
        void onHide() {
            for (Runnable r : commits) r.run();
            app().settings.save();
        }
    }

    interface Slide {
        void moved(int v);

        void done(int v);
    }

    static SeekBar slider(Context c, final int min, int max, final int step, int value, String desc, final Slide s) {
        SeekBar sb = new SeekBar(c);
        sb.setMax((max - min) / step);
        sb.setProgress((value - min) / step);
        sb.setMinimumHeight(Ui.dp(48));
        sb.setPadding(Ui.dp(24), Ui.dp(12), Ui.dp(24), Ui.dp(12));
        sb.setContentDescription(desc);
        sb.setProgressTintList(android.content.res.ColorStateList.valueOf(Ui.c("accent")));
        sb.setThumbTintList(android.content.res.ColorStateList.valueOf(Ui.c("accent")));
        sb.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            public void onProgressChanged(SeekBar b, int p, boolean user) { s.moved(min + p * step); }
            public void onStartTrackingTouch(SeekBar b) { }
            public void onStopTrackingTouch(SeekBar b) { s.done(min + b.getProgress() * step); }
        });
        return sb;
    }

    /** Small string helpers kept out of core. */
    static final class Util2 {
        static String join(List<String> l) { return net.fag.core.Util.join(l, ", "); }

        static List<Object> split(String s) {
            List<Object> out = new ArrayList<>();
            for (String t : s.split(",")) if (!t.trim().isEmpty()) out.add(t.trim());
            return out;
        }
    }

    // ================================================================ Themes
    /** Swatch strip showing a theme's toolbar, background, card and accent colours. */
    static View swatch(Context c, Map<String, Object> theme) {
        Map<String, Object> col = Themes.appColours(theme);
        Map<String, Object> rd = Themes.readerSettings(theme);
        LinearLayout box = Ui.col(c);
        box.setBackground(Ui.round(Ui.parse(Json.str(col, "bg"), 0), 6, Ui.parse(Json.str(col, "border"), 0)));
        box.setClipToOutline(true);
        View top = new View(c);
        top.setBackgroundColor(Ui.parse(Json.str(col, "top"), 0));
        box.addView(top, Ui.lp(-1, Ui.dp(12)));
        LinearLayout mid = Ui.row(c);
        mid.setPadding(Ui.dp(5), Ui.dp(5), Ui.dp(5), Ui.dp(5));
        View card = new View(c);
        card.setBackground(Ui.round(Ui.parse(Json.str(col, "card"), 0), 3, Ui.parse(Json.str(col, "border_soft"), 0)));
        mid.addView(card, new LinearLayout.LayoutParams(0, Ui.dp(22), 1));
        View acc = new View(c);
        acc.setBackground(Ui.round(Ui.parse(Json.str(col, "accent"), 0), 3, 0));
        LinearLayout.LayoutParams ap = Ui.lp(Ui.dp(14), Ui.dp(22));
        ap.setMargins(Ui.dp(4), 0, 0, 0);
        mid.addView(acc, ap);
        View page = new View(c);
        page.setBackground(Ui.round(Ui.parse(Json.str(rd, "bg"), 0), 3, Ui.parse(Json.str(rd, "rule"), 0)));
        LinearLayout.LayoutParams pp = Ui.lp(Ui.dp(14), Ui.dp(22));
        pp.setMargins(Ui.dp(4), 0, 0, 0);
        mid.addView(page, pp);
        box.addView(mid);
        box.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        return box;
    }

    static final class ThemeList extends ListScreen {
        String exporting;

        ThemeList(MainActivity a, String route) { super(a, route); }

        @Override String title() { return "Themes"; }

        @Override
        void buildTop(LinearLayout top) {
            Context c = ctx();
            top.addView(Flow.of(c, Ui.button(c, "Import .fagtheme…", false, v -> a.pickImport()),
                    Ui.button(c, "Customise current", false, v -> a.push("theme-edit:" + Json.str(Ui.theme, "id")))));
        }

        @Override
        List<Object> load() {
            final String cur = app().prefs.getString("theme", "fimfiction-light");
            List<Object> out = new ArrayList<>();
            List<Map<String, Object>> list = app().themes.list();
            out.add(new Rows.Header("Built in"));
            boolean importedHeader = false;
            for (final Map<String, Object> t : list) {
                if (!Json.bool(t, "builtin") && !importedHeader) { out.add(new Rows.Header("Imported and custom")); importedHeader = true; }
                out.add(new Rows.Custom() { public View make(Context c) { return row(c, t, Json.str(t, "id").equals(cur)); } });
            }
            return out;
        }

        View row(Context c, final Map<String, Object> t, boolean active) {
            final String id = Json.str(t, "id");
            LinearLayout r = Ui.row(c);
            r.setMinimumHeight(Ui.dp(64));
            r.setPadding(Ui.dp(16), Ui.dp(8), Ui.dp(4), Ui.dp(8));
            r.addView(swatch(c, t), Ui.lp(Ui.dp(72), Ui.dp(44)));
            LinearLayout col = Ui.col(c);
            col.setPadding(Ui.dp(12), 0, 0, 0);
            TextView name = Ui.text(c, Json.str(t, "name") + (active ? "  ✓" : ""), Ui.BODY + 1, active ? "link" : "text");
            Screens.bold(name);
            col.addView(name);
            String desc = Json.str(t, "description");
            String by = Json.str(t, "author");
            TextView d = Ui.muted(c, desc + (by.isEmpty() ? "" : (desc.isEmpty() ? "" : " · ") + "by " + by));
            d.setMaxLines(2);
            col.addView(d);
            r.addView(col, new LinearLayout.LayoutParams(0, -2, 1));
            r.addView(Ui.icon(c, R.drawable.ic_more, "muted", "More actions for " + Json.str(t, "name"), v -> actions(t)));
            r.setOnClickListener(v -> apply(id));
            Ui.clickable(r, "Use theme " + Json.str(t, "name") + (active ? ", in use" : ""));
            return r;
        }

        void apply(String id) {
            app().prefs.edit().putString("theme", id).apply();
            a.restyle();
        }

        void actions(final Map<String, Object> t) {
            final String id = Json.str(t, "id");
            final boolean builtin = Json.bool(t, "builtin");
            List<String> items = new ArrayList<>();
            items.add("Use this theme");
            items.add(builtin ? "Customise (makes a copy)" : "Edit");
            items.add("Export .fagtheme…");
            if (!builtin) items.add("Delete");
            new AlertDialog.Builder(a).setTitle(Json.str(t, "name")).setItems(items.toArray(new String[0]), (d, w) -> {
                if (w == 0) apply(id);
                else if (w == 1) a.push("theme-edit:" + id);
                else if (w == 2) export(id, Json.str(t, "name"));
                else new AlertDialog.Builder(a).setTitle("Delete theme?").setMessage(Json.str(t, "name"))
                            .setPositiveButton("Delete", (dd, ww) -> {
                                app().themes.delete(id);
                                if (id.equals(app().prefs.getString("theme", ""))) apply("fimfiction-light"); else reload();
                            }).setNegativeButton("Cancel", null).show();
            }).show();
        }

        void export(String id, String name) {
            exporting = id;
            Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
            i.addCategory(Intent.CATEGORY_OPENABLE);
            i.setType("application/octet-stream");
            i.putExtra(Intent.EXTRA_TITLE, Themes.slug(name) + ".fagtheme");
            try { a.startActivityForResult(i, MainActivity.REQ_THEME_EXPORT); } catch (RuntimeException e) { a.toast("No file picker available"); }
        }

        @Override
        void onResult(int req, int res, Intent data) {
            if (req != MainActivity.REQ_THEME_EXPORT || res != Activity.RESULT_OK || data == null || data.getData() == null || exporting == null) return;
            try (OutputStream o = a.getContentResolver().openOutputStream(data.getData(), "wt")) {
                if (o == null) throw new java.io.IOException("cannot write the file");
                o.write(app().themes.export(exporting));
                a.toast("Theme exported");
            } catch (Exception e) {
                a.toast("Export failed: " + e.getMessage());
            }
        }
    }

    // ========================================================== ThemeEditor
    static final String[] APP_KEYS = {"bg", "panel", "card", "card_head", "border", "border_soft", "text", "muted", "link", "accent",
            "accent_text", "top", "top_text", "side", "side_sel", "danger", "ok", "warn", "progress_bg", "input", "button", "button_text"};
    static final String[] APP_LABELS = {"Background", "Panels", "Cards", "Card headers", "Borders", "Soft borders", "Text", "Muted text",
            "Links", "Accent (buttons)", "Text on accent", "Top bar", "Top bar text", "Navigation", "Selected navigation", "Danger", "Success",
            "Warning", "Progress track", "Input fields", "Buttons", "Button text"};
    static final String[] READER_KEYS = {"bg", "fg", "head", "link", "muted", "rule", "mark"};
    static final String[] READER_LABELS = {"Page background", "Story text", "Headings", "Links", "Muted text", "Rules", "Highlight"};
    static final String[] PALETTE = {"#ffffff", "#fbfaf7", "#f4ecd8", "#ece6db", "#e2dacb", "#d6cdbd", "#9c978d", "#7d7466", "#333333",
            "#1f2226", "#1b1d20", "#000000", "#3b68af", "#3b5480", "#1b2a42", "#7fa7e6", "#4b8f3a", "#78ac40", "#c98a1b", "#e8a121",
            "#b8433b", "#c03d2f", "#8a5a2b", "#6b4c9a"};

    static final class ThemeEditor extends Screen {
        Map<String, Object> theme;
        LinearLayout body;
        LinearLayout preview;

        ThemeEditor(MainActivity a, String route) {
            super(a, route);
            theme = Json.copy(App.get(a).themes.get(sarg()));
            if (!(theme.get("app") instanceof Map)) theme.put("app", new java.util.LinkedHashMap<String, Object>());
            if (!(theme.get("reader") instanceof Map)) theme.put("reader", new java.util.LinkedHashMap<String, Object>());
        }

        @Override String title() { return Json.bool(theme, "builtin") ? "Customise theme" : "Edit theme"; }

        @Override
        View build() {
            body = Ui.col(ctx());
            ScrollView sv = scroller(ctx(), body);
            fill();
            return sv;
        }

        void fill() {
            final Context c = ctx();
            body.removeAllViews();
            preview = Ui.col(c);
            body.addView(preview, Ui.margins(-1, -2, 16, 12, 16, 4));
            drawPreview();
            body.addView(label(c, "Name"));
            final EditText name = Ui.input(c, "Theme name");
            name.setText(Json.str(theme, "name"));
            name.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int x, int y, int z) { }
                public void onTextChanged(CharSequence s, int x, int y, int z) { }
                public void afterTextChanged(Editable e) { theme.put("name", e.toString()); }
            });
            body.addView(name, Ui.margins(-1, -2, 16, 2, 16, 4));
            body.addView(Ui.toggle(c, "Dark base", "dark".equals(Json.str(theme, "base")), (v, on) -> { theme.put("base", on ? "dark" : "light"); fill(); }));
            body.addView(Flow.of(c, Ui.button(c, "Save and use", true, v -> save()), Ui.button(c, "Reset colours", false, v -> {
                theme.put("app", new java.util.LinkedHashMap<String, Object>());
                theme.put("reader", new java.util.LinkedHashMap<String, Object>());
                fill();
            })));
            body.addView(Screens.sectionTitle(c, "Reader"));
            Map<String, Object> rd = Themes.readerSettings(theme);
            for (int i = 0; i < READER_KEYS.length; i++) body.addView(colourRow(c, "reader", READER_KEYS[i], READER_LABELS[i], Json.str(rd, READER_KEYS[i])));
            body.addView(Screens.sectionTitle(c, "App"));
            Map<String, Object> col = Themes.appColours(theme);
            for (int i = 0; i < APP_KEYS.length; i++) body.addView(colourRow(c, "app", APP_KEYS[i], APP_LABELS[i], Json.str(col, APP_KEYS[i])));
        }

        void drawPreview() {
            Context c = ctx();
            preview.removeAllViews();
            Map<String, Object> col = Themes.appColours(theme);
            Map<String, Object> rd = Themes.readerSettings(theme);
            preview.setBackground(Ui.round(Ui.parse(Json.str(col, "bg"), 0), 8, Ui.parse(Json.str(col, "border"), 0)));
            preview.setClipToOutline(true);
            TextView bar = new TextView(c);
            bar.setText("FAG");
            bar.setTextColor(Ui.parse(Json.str(col, "top_text"), 0));
            bar.setBackgroundColor(Ui.parse(Json.str(col, "top"), 0));
            bar.setPadding(Ui.dp(12), Ui.dp(10), Ui.dp(12), Ui.dp(10));
            bar.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
            preview.addView(bar, Ui.lp(-1, -2));
            LinearLayout row = Ui.row(c);
            row.setPadding(Ui.dp(10), Ui.dp(10), Ui.dp(10), Ui.dp(10));
            LinearLayout card = Ui.col(c);
            card.setBackground(Ui.round(Ui.parse(Json.str(col, "card"), 0), 6, Ui.parse(Json.str(col, "border_soft"), 0)));
            card.setPadding(Ui.dp(10), Ui.dp(8), Ui.dp(10), Ui.dp(8));
            TextView t1 = new TextView(c);
            t1.setText("Story title");
            t1.setTextColor(Ui.parse(Json.str(col, "link"), 0));
            t1.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
            card.addView(t1);
            TextView t2 = new TextView(c);
            t2.setText("by An Author · 12k words");
            t2.setTextColor(Ui.parse(Json.str(col, "muted"), 0));
            t2.setTextSize(12);
            card.addView(t2);
            TextView btn = new TextView(c);
            btn.setText("Button");
            btn.setTextColor(Ui.parse(Json.str(col, "accent_text"), 0));
            btn.setBackground(Ui.round(Ui.parse(Json.str(col, "accent"), 0), 4, 0));
            btn.setPadding(Ui.dp(10), Ui.dp(4), Ui.dp(10), Ui.dp(4));
            LinearLayout.LayoutParams bp = Ui.lp(-2, -2);
            bp.setMargins(0, Ui.dp(6), 0, 0);
            card.addView(btn, bp);
            row.addView(card, new LinearLayout.LayoutParams(0, -2, 1));
            TextView page = new TextView(c);
            page.setText("Reading text looks like this.");
            page.setTypeface(android.graphics.Typeface.SERIF);
            page.setTextColor(Ui.parse(Json.str(rd, "fg"), 0));
            page.setBackground(Ui.round(Ui.parse(Json.str(rd, "bg"), 0), 6, Ui.parse(Json.str(rd, "rule"), 0)));
            page.setPadding(Ui.dp(10), Ui.dp(8), Ui.dp(10), Ui.dp(8));
            LinearLayout.LayoutParams pp = new LinearLayout.LayoutParams(0, -1, 1);
            pp.setMargins(Ui.dp(10), 0, 0, 0);
            row.addView(page, pp);
            preview.addView(row);
            preview.setContentDescription("Theme preview");
        }

        View colourRow(final Context c, final String section, final String key, String label, String value) {
            LinearLayout r = Ui.row(c);
            r.setMinimumHeight(Ui.dp(52));
            r.setPadding(Ui.dp(16), Ui.dp(2), Ui.dp(16), Ui.dp(2));
            final View sw = new View(c);
            sw.setBackground(Ui.round(Ui.parse(value, 0), 6, Ui.c("border")));
            sw.setContentDescription("Pick colour for " + label);
            r.addView(sw, Ui.lp(Ui.dp(40), Ui.dp(40)));
            TextView t = Ui.body(c, label);
            t.setPadding(Ui.dp(12), 0, Ui.dp(8), 0);
            r.addView(t, new LinearLayout.LayoutParams(0, -2, 1));
            final EditText hex = Ui.input(c, label + " colour");
            hex.setText(value);
            hex.setSingleLine(true);
            hex.setTypeface(android.graphics.Typeface.MONOSPACE);
            hex.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
            hex.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int x, int y, int z) { }
                public void onTextChanged(CharSequence s, int x, int y, int z) { }
                public void afterTextChanged(Editable e) {
                    String v = e.toString().trim();
                    if (!Themes.validColour(v)) { hex.setTextColor(Ui.c("danger")); return; }
                    hex.setTextColor(Ui.c("text"));
                    set(section, key, Themes.norm(v));
                    sw.setBackground(Ui.round(Ui.parse(Themes.norm(v), 0), 6, Ui.c("border")));
                    drawPreview();
                }
            });
            r.addView(hex, Ui.lp(Ui.dp(112), -2));
            sw.setOnClickListener(v -> palette(label, hex));
            Ui.clickable(sw, "Pick colour for " + label);
            return r;
        }

        @SuppressWarnings("unchecked")
        void set(String section, String key, String v) { ((Map<String, Object>) theme.get(section)).put(key, v); }

        void palette(String label, final EditText hex) {
            Context c = ctx();
            GridLayout g = new GridLayout(c);
            g.setColumnCount(6);
            g.setPadding(Ui.dp(12), Ui.dp(12), Ui.dp(12), Ui.dp(12));
            final AlertDialog[] dlg = new AlertDialog[1];
            for (final String p : PALETTE) {
                View v = new View(c);
                v.setBackground(Ui.ripple(Ui.round(Ui.parse(p, 0), 6, Ui.c("border"))));
                v.setContentDescription(p);
                v.setOnClickListener(x -> { hex.setText(p); dlg[0].dismiss(); });
                GridLayout.LayoutParams lp = new GridLayout.LayoutParams();
                lp.width = Ui.dp(44);
                lp.height = Ui.dp(44);
                lp.setMargins(Ui.dp(3), Ui.dp(3), Ui.dp(3), Ui.dp(3));
                g.addView(v, lp);
            }
            dlg[0] = new AlertDialog.Builder(a).setTitle(label).setView(g).setNegativeButton("Cancel", null).show();
        }

        void save() {
            try {
                if (Json.str(theme, "name").trim().isEmpty()) theme.put("name", "My theme");
                if (Json.str(theme, "author").isEmpty()) theme.put("author", "Me");
                String id = app().themes.save(theme);
                app().prefs.edit().putString("theme", id).apply();
                a.toast("Theme saved");
                java.util.ArrayList<String> st = a.stacks.get(a.section);
                if (st.size() > 1) st.remove(st.size() - 1);
                a.restyle();
            } catch (Exception e) {
                new AlertDialog.Builder(a).setTitle("Cannot save theme").setMessage(String.valueOf(e.getMessage())).setPositiveButton("OK", null).show();
            }
        }
    }
}
