package net.fag.reader;

import android.content.Context;
import android.graphics.Typeface;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import net.fag.core.Json;
import net.fag.core.LibraryStore;

import java.io.File;
import java.util.List;
import java.util.Map;

/** Route -> screen factory, plus the story card shared by every list. */
final class Screens {
    private Screens() { }

    static Screen make(MainActivity a, String route) {
        String p = route.contains(":") ? route.substring(0, route.indexOf(':')) : route;
        switch (p) {
            case "download": return new DownloadScreens.Download(a, route);
            case "job": return new DownloadScreens.JobResult(a, route);
            case "groups": return new CollectionScreens.Groups(a, route);
            case "group": return new CollectionScreens.Group(a, route);
            case "folder": return new CollectionScreens.Folder(a, route);
            case "authors": return new CollectionScreens.Authors(a, route);
            case "author": return new CollectionScreens.Author(a, route);
            case "reading": return new LibraryScreens.Reading(a, route);
            case "export": return new ExportScreens.Export(a, route);
            case "storage": return new ExportScreens.Storage(a, route);
            case "wifi": return new ExportScreens.Wifi(a, route);
            case "settings": return new SettingsScreens.Prefs(a, route);
            case "themes": return new SettingsScreens.ThemeList(a, route);
            case "theme-edit": return new SettingsScreens.ThemeEditor(a, route);
            case "story": return new LibraryScreens.Story(a, route);
            default: return new LibraryScreens.Library(a, route);
        }
    }

    /** Story card: cover, title, author, rating/status chips, words/chapters, description, reading progress. */
    static final class StoryCard {
        final LinearLayout root;
        final ImageView cover;
        final TextView title, author, meta, desc, state;
        final LinearLayout chips;
        final ProgressBar bar;
        final android.widget.CheckBox check;

        StoryCard(Context c, boolean compact, boolean checkable) {
            root = Ui.row(c);
            root.setGravity(Gravity.TOP);
            root.setPadding(Ui.dp(checkable ? 4 : 12), Ui.dp(10), Ui.dp(12), Ui.dp(10));
            root.setMinimumHeight(Ui.dp(48));
            if (checkable) {
                check = new android.widget.CheckBox(c);
                check.setClickable(false);
                check.setFocusable(false);
                check.setMinimumWidth(Ui.dp(48));
                check.setMinimumHeight(Ui.dp(48));
                check.setButtonTintList(android.content.res.ColorStateList.valueOf(Ui.c("accent")));
                root.addView(check, Ui.lp(-2, -2));
            } else {
                check = null;
            }
            cover = new ImageView(c);
            cover.setScaleType(ImageView.ScaleType.CENTER_CROP);
            cover.setBackground(Ui.round(Ui.c("card_head"), 4, Ui.c("border_soft")));
            cover.setClipToOutline(true);
            cover.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            root.addView(cover, Ui.lp(Ui.dp(compact ? 48 : 60), Ui.dp(compact ? 68 : 86)));
            LinearLayout col = Ui.col(c);
            col.setPadding(Ui.dp(12), 0, 0, 0);
            title = Ui.title(c, "");
            title.setMaxLines(2);
            title.setEllipsize(TextUtils.TruncateAt.END);
            col.addView(title);
            author = Ui.oneLine(Ui.muted(c, ""));
            col.addView(author);
            chips = Ui.row(c);
            chips.setPadding(0, Ui.dp(3), 0, Ui.dp(2));
            col.addView(chips);
            meta = Ui.oneLine(Ui.muted(c, ""));
            col.addView(meta);
            desc = Ui.body(c, "");
            desc.setMaxLines(compact ? 1 : 2);
            desc.setEllipsize(TextUtils.TruncateAt.END);
            col.addView(desc);
            state = Ui.oneLine(Ui.text(c, "", Ui.SMALL, "warn"));
            state.setVisibility(View.GONE);
            col.addView(state);
            bar = new ProgressBar(c, null, android.R.attr.progressBarStyleHorizontal);
            bar.setMax(1000);
            bar.setProgressTintList(android.content.res.ColorStateList.valueOf(Ui.c("accent")));
            bar.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(Ui.c("progress_bg")));
            col.addView(bar, Ui.margins(-1, Ui.dp(4), 0, 4, 0, 0));
            root.addView(col, new LinearLayout.LayoutParams(0, -2, 1));
            root.setTag(this);
        }

        void bind(LibraryStore lib, Map<String, Object> s, boolean archived, String stateText) {
            Context c = root.getContext();
            String t = Json.str(s, "title");
            title.setText(t.isEmpty() ? "Story " + Json.lng(s, "id") : t);
            author.setText("by " + Json.str(s, "author"));
            chips.removeAllViews();
            String rating = Json.str(s, "rating");
            if (!rating.isEmpty()) chips.addView(Ui.chip(c, rating, Ui.ratingColour(rating), 0xffffffff));
            String status = Json.str(s, "status");
            if (!status.isEmpty()) {
                TextView st = Ui.chip(c, status, Ui.c("card_head"), Ui.c("muted"));
                LinearLayout.LayoutParams lp = Ui.lp(-2, -2);
                lp.setMargins(Ui.dp(4), 0, 0, 0);
                chips.addView(st, lp);
            }
            if (Json.bool(s, "favourite")) {
                TextView fav = Ui.chip(c, "★", Ui.c("warn"), 0xffffffff);
                LinearLayout.LayoutParams lp = Ui.lp(-2, -2);
                lp.setMargins(Ui.dp(4), 0, 0, 0);
                chips.addView(fav, lp);
            }
            long ch = Json.lng(s, "chapters");
            meta.setText(Ui.words(Json.lng(s, "words")) + (ch > 0 ? " · " + ch + (ch == 1 ? " chapter" : " chapters") : "")
                    + (archived ? "" : " · not downloaded"));
            String d = Json.str(s, "short_description");
            if (d.isEmpty()) d = Json.str(s, "description");
            desc.setText(d);
            desc.setVisibility(d.isEmpty() ? View.GONE : View.VISIBLE);
            if (stateText != null && !stateText.isEmpty()) { state.setText(stateText); state.setVisibility(View.VISIBLE); }
            else state.setVisibility(View.GONE);
            double pct = Json.dbl(Json.obj(s, "reading"), "percent");
            bar.setProgress((int) Math.round(pct * 10));
            bar.setVisibility(archived && pct > 0 ? View.VISIBLE : View.GONE);
            String cp = Json.str(s, "cover_path");
            Ui.loadImage(cover, cp.isEmpty() ? null : lib.file(cp), Ui.dp(60), Ui.dp(86));
            root.setContentDescription(title.getText() + ", " + author.getText() + (pct > 0 ? ", " + Math.round(pct) + " percent read" : ""));
            root.setAlpha(archived ? 1f : 0.75f);
        }
    }

    static View empty(Context c, String msg) { return MainActivity.centered(c, msg); }

    static String plural(long n, String one) { return n + " " + one + (n == 1 ? "" : "s"); }

    static String stories(long n) { return n + (n == 1 ? " story" : " stories"); }

    static TextView sectionTitle(Context c, String s) { return Ui.heading(c, s); }

    static void bold(TextView t) { t.setTypeface(Typeface.DEFAULT_BOLD); }

    static File fileOrNull(LibraryStore lib, String rel) { return rel == null || rel.isEmpty() ? null : lib.file(rel); }

    static String join(List<String> l, int max) {
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < l.size() && i < max; i++) { if (b.length() > 0) b.append(", "); b.append(l.get(i)); }
        if (l.size() > max) b.append(", +").append(l.size() - max);
        return b.toString();
    }
}
