package net.fag.reader;

import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.text.Editable;
import android.text.Html;
import android.text.TextWatcher;
import android.text.method.LinkMovementMethod;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import net.fag.core.Json;
import net.fag.core.LibraryStore;
import net.fag.core.Parser;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/** Library (search, sort, filters), story details and the Reading section. */
final class LibraryScreens {
    private LibraryScreens() { }

    static final String[] SORTS = {"title", "author", "added", "updated", "words", "last_read", "rating"};
    static final String[] SORT_LABELS = {"Title", "Author", "Recently downloaded", "Recently updated", "Length (words)", "Recently read", "Rating"};
    static final String[] RATINGS = {"Everyone", "Teen", "Mature"};
    static final String[] STATUSES = {"Complete", "Incomplete", "On Hiatus", "Cancelled"};
    static final String[] READ = {"unread", "reading", "finished"};
    static final String[] READ_LABELS = {"Unread", "Reading", "Finished"};

    static String readStatus(Map<String, Object> s) {
        Map<String, Object> r = Json.obj(s, "reading");
        String st = Json.str(r, "status");
        return st.isEmpty() ? "unread" : st;
    }

    // ================================================================= Library
    static final class Library extends ListScreen {
        EditText search;
        TextView summary;
        String query = "";

        Library(MainActivity a, String route) { super(a, route); }

        @Override String title() { return "Library"; }

        @Override boolean grid() { return true; }

        SharedPreferences prefs() { return app().prefs; }

        @Override
        void buildTop(LinearLayout top) {
            Context c = ctx();
            LinearLayout bar = Ui.row(c);
            bar.setPadding(Ui.dp(12), Ui.dp(8), Ui.dp(4), Ui.dp(4));
            search = Ui.input(c, "Search title, author, tag");
            search.setSingleLine(true);
            search.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
            search.setText(query);
            search.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int a1, int b, int c1) { }
                public void onTextChanged(CharSequence s, int a1, int b, int c1) { }
                public void afterTextChanged(Editable e) { query = e.toString(); reload(); }
            });
            bar.addView(search, new LinearLayout.LayoutParams(0, -2, 1));
            bar.addView(Ui.icon(c, R.drawable.ic_sort, "text", "Sort", new View.OnClickListener() {
                public void onClick(View v) { chooseSort(); }
            }));
            bar.addView(Ui.icon(c, R.drawable.ic_filter, "text", "Filters", new View.OnClickListener() {
                public void onClick(View v) { chooseFilters(); }
            }));
            top.addView(bar, Ui.lp(-1, -2));
            summary = Ui.muted(c, "");
            summary.setPadding(Ui.dp(16), Ui.dp(2), Ui.dp(16), Ui.dp(8));
            top.addView(summary, Ui.lp(-1, -2));
        }

        @Override
        boolean onBack() {
            if (!query.isEmpty()) { search.setText(""); return true; }
            return false;
        }

        void chooseSort() {
            int cur = Arrays.asList(SORTS).indexOf(prefs().getString("lib_sort", "added"));
            new AlertDialog.Builder(a).setTitle("Sort by").setSingleChoiceItems(SORT_LABELS, cur, (d, w) -> {
                prefs().edit().putString("lib_sort", SORTS[w]).apply();
                d.dismiss();
                reload();
            }).show();
        }

        void chooseFilters() {
            Context c = ctx();
            final SharedPreferences p = prefs();
            ScrollView sv = new ScrollView(c);
            LinearLayout box = Ui.col(c);
            box.setPadding(Ui.dp(8), Ui.dp(8), Ui.dp(8), Ui.dp(8));
            sv.addView(box);
            final List<CheckBox> boxes = new ArrayList<>();
            final List<String> keys = new ArrayList<>();
            addChecks(box, "Rating", RATINGS, RATINGS, "lib_rating", boxes, keys);
            addChecks(box, "Status", STATUSES, STATUSES, "lib_status", boxes, keys);
            addChecks(box, "Read status", READ, READ_LABELS, "lib_read", boxes, keys);
            box.addView(Ui.heading(c, "Tags (comma separated, all must match)"));
            final EditText tags = Ui.input(c, "e.g. Adventure, Slice of Life");
            tags.setText(p.getString("lib_tags", ""));
            box.addView(tags, Ui.margins(-1, -2, 8, 0, 8, 8));
            final CheckBox all = check(c, "Also show indexed stories that are not downloaded", p.getBoolean("lib_all", false));
            box.addView(all);
            new AlertDialog.Builder(a).setTitle("Filter library").setView(sv).setPositiveButton("Apply", (d, w) -> {
                SharedPreferences.Editor e = p.edit();
                Map<String, Set<String>> sets = new java.util.LinkedHashMap<>();
                for (int i = 0; i < boxes.size(); i++) {
                    String[] kv = keys.get(i).split("\u0000");
                    if (!sets.containsKey(kv[0])) sets.put(kv[0], new HashSet<String>());
                    if (boxes.get(i).isChecked()) sets.get(kv[0]).add(kv[1]);
                }
                for (Map.Entry<String, Set<String>> en : sets.entrySet()) e.putStringSet(en.getKey(), en.getValue());
                e.putString("lib_tags", tags.getText().toString().trim());
                e.putBoolean("lib_all", all.isChecked());
                e.apply();
                reload();
            }).setNeutralButton("Clear", (d, w) -> {
                p.edit().remove("lib_rating").remove("lib_status").remove("lib_read").remove("lib_tags").remove("lib_all").apply();
                reload();
            }).setNegativeButton("Cancel", null).show();
        }

        void addChecks(LinearLayout box, String title, String[] values, String[] labels, String key, List<CheckBox> boxes, List<String> keys) {
            box.addView(Ui.heading(ctx(), title));
            Set<String> cur = prefs().getStringSet(key, Collections.<String>emptySet());
            Flow f = new Flow(ctx(), 4, 0);
            f.setPadding(Ui.dp(8), 0, Ui.dp(8), 0);
            for (int i = 0; i < values.length; i++) {
                CheckBox cb = check(ctx(), labels[i], cur.contains(values[i]));
                f.addView(cb);
                boxes.add(cb);
                keys.add(key + "\u0000" + values[i]);
            }
            box.addView(f);
        }

        @Override
        List<Object> load() {
            SharedPreferences p = prefs();
            LibraryStore.Snapshot s = app().lib.snapshot();
            Set<String> ratings = p.getStringSet("lib_rating", Collections.<String>emptySet());
            Set<String> statuses = p.getStringSet("lib_status", Collections.<String>emptySet());
            Set<String> reads = p.getStringSet("lib_read", Collections.<String>emptySet());
            List<String> tags = new ArrayList<>();
            for (String t : p.getString("lib_tags", "").split(",")) if (!t.trim().isEmpty()) tags.add(t.trim().toLowerCase(Locale.ROOT));
            boolean all = p.getBoolean("lib_all", false);
            String q = query.trim().toLowerCase(Locale.ROOT);
            List<Rows.Story> out = new ArrayList<>();
            for (Map.Entry<Long, Map<String, Object>> e : s.stories.entrySet()) {
                boolean arch = s.archived.contains(e.getKey());
                Map<String, Object> st = e.getValue();
                if (!arch && !all) continue;
                if (!ratings.isEmpty() && !ratings.contains(Json.str(st, "rating"))) continue;
                if (!statuses.isEmpty() && !statuses.contains(Json.str(st, "status"))) continue;
                if (!reads.isEmpty() && !reads.contains(readStatus(st))) continue;
                List<String> stTags = new ArrayList<>();
                for (String t : Json.strs(st, "tags")) stTags.add(t.toLowerCase(Locale.ROOT));
                if (!stTags.containsAll(tags)) continue;
                if (!q.isEmpty()) {
                    String hay = (Json.str(st, "title") + "\n" + Json.str(st, "author") + "\n" + net.fag.core.Util.join(stTags, "\n") + "\n"
                            + Json.str(st, "short_description")).toLowerCase(Locale.ROOT);
                    boolean ok = true;
                    for (String w : q.split("\\s+")) if (!hay.contains(w)) { ok = false; break; }
                    if (!ok) continue;
                }
                out.add(new Rows.Story(e.getKey(), st, arch, Rows.stateText(s.states.get(e.getKey()), null, arch)));
            }
            sort(out, p.getString("lib_sort", "added"));
            final int total = s.archived.size();
            final int shown = out.size();
            final int filters = ratings.size() + statuses.size() + reads.size() + tags.size() + (all ? 1 : 0);
            final String sortLabel = SORT_LABELS[Math.max(0, Arrays.asList(SORTS).indexOf(p.getString("lib_sort", "added")))];
            app().ui.post(new Runnable() {
                public void run() {
                    if (summary != null) summary.setText(shown + " of " + total + (total == 1 ? " downloaded story" : " downloaded stories")
                            + " · " + sortLabel + (filters > 0 ? " · " + Screens.plural(filters, "filter") : ""));
                }
            });
            return new ArrayList<Object>(out);
        }

        @Override
        String emptyText() {
            return query.isEmpty() ? "Your library is empty.\n\nOpen Download to archive a story, author or group from Fimfiction, or import a .fagz archive from the menu."
                    : "No stories match “" + query + "”.";
        }
    }

    static CheckBox check(Context c, String label, boolean on) {
        CheckBox cb = new CheckBox(c);
        cb.setText(label);
        cb.setChecked(on);
        cb.setTextColor(Ui.c("text"));
        cb.setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, Ui.BODY * Ui.uiScale);
        cb.setMinHeight(Ui.dp(48));
        cb.setButtonTintList(android.content.res.ColorStateList.valueOf(Ui.c("accent")));
        return cb;
    }

    static void sort(List<Rows.Story> l, final String by) {
        Collections.sort(l, new Comparator<Rows.Story>() {
            public int compare(Rows.Story x, Rows.Story y) {
                Map<String, Object> a = x.data, b = y.data;
                int r;
                switch (by) {
                    case "author": r = Json.str(a, "author").compareToIgnoreCase(Json.str(b, "author")); break;
                    case "added": r = Json.str(b, "date_downloaded").compareTo(Json.str(a, "date_downloaded")); break;
                    case "updated": r = Json.str(b, "updated").compareTo(Json.str(a, "updated")); break;
                    case "words": r = Long.compare(Json.lng(b, "words"), Json.lng(a, "words")); break;
                    case "last_read": r = Json.str(Json.obj(b, "reading"), "last_opened").compareTo(Json.str(Json.obj(a, "reading"), "last_opened")); break;
                    case "rating": r = Integer.compare(Arrays.asList(RATINGS).indexOf(Json.str(a, "rating")), Arrays.asList(RATINGS).indexOf(Json.str(b, "rating"))); break;
                    default: r = 0;
                }
                return r != 0 ? r : Json.str(a, "title").compareToIgnoreCase(Json.str(b, "title"));
            }
        });
    }

    // =================================================================== Story
    static final class Story extends Screen {
        ScrollView scroll;

        Story(MainActivity a, String route) { super(a, route); }

        @Override String title() {
            Map<String, Object> s = app().lib.story(arg());
            return s == null ? "Story" : Json.str(s, "title");
        }

        @Override
        View build() {
            scroll = new ScrollView(ctx());
            scroll.setBackgroundColor(Ui.c("bg"));
            fill();
            return scroll;
        }

        @Override void refresh() {
            int y = scroll.getScrollY();
            fill();
            scroll.scrollTo(0, y);
        }

        void fill() {
            final Context c = ctx();
            final App app = app();
            final long id = arg();
            final Map<String, Object> s = app.lib.story(id);
            scroll.removeAllViews();
            if (s == null) { scroll.addView(Screens.empty(c, "This story is not in your library.")); return; }
            final boolean arch = app.lib.isArchived(id);
            LinearLayout col = Ui.col(c);
            col.setPadding(0, 0, 0, Ui.dp(32));
            scroll.addView(col);

            LinearLayout head = Ui.row(c);
            head.setGravity(Gravity.TOP);
            head.setPadding(Ui.dp(16), Ui.dp(16), Ui.dp(16), Ui.dp(8));
            ImageView cover = new ImageView(c);
            cover.setScaleType(ImageView.ScaleType.CENTER_CROP);
            cover.setBackground(Ui.round(Ui.c("card_head"), 6, Ui.c("border_soft")));
            cover.setClipToOutline(true);
            cover.setContentDescription("Cover art");
            head.addView(cover, Ui.lp(Ui.dp(110), Ui.dp(156)));
            Ui.loadImage(cover, Screens.fileOrNull(app.lib, Json.str(s, "cover_path")), Ui.dp(110), Ui.dp(156));
            LinearLayout info = Ui.col(c);
            info.setPadding(Ui.dp(14), 0, 0, 0);
            TextView t = Ui.text(c, Json.str(s, "title"), Ui.HEAD + 2, "text");
            Screens.bold(t);
            info.addView(t);
            final long uid = authorId(Json.str(s, "author_url"));
            TextView au = Ui.text(c, "by " + Json.str(s, "author"), Ui.BODY, uid > 0 ? "link" : "muted");
            au.setMinHeight(Ui.dp(32));
            au.setGravity(Gravity.CENTER_VERTICAL);
            if (uid > 0) {
                au.setOnClickListener(v -> a.push("author:" + uid));
                Ui.clickable(au, "Author: " + Json.str(s, "author"));
            }
            info.addView(au);
            Flow chips = new Flow(c, 4, 4);
            String rating = Json.str(s, "rating");
            if (!rating.isEmpty()) chips.addView(Ui.chip(c, rating, Ui.ratingColour(rating), 0xffffffff));
            if (!Json.str(s, "status").isEmpty()) chips.addView(Ui.chip(c, Json.str(s, "status"), Ui.c("card_head"), Ui.c("muted")));
            chips.addView(Ui.chip(c, arch ? "Downloaded" : "Not downloaded", arch ? Ui.c("ok") : Ui.c("card_head"), arch ? 0xffffffff : Ui.c("muted")));
            info.addView(chips);
            long ch = Json.lng(s, "chapters");
            String stats = Ui.words(Json.lng(s, "words")) + (ch > 0 ? " · " + Screens.plural(ch, "chapter") : "")
                    + (Json.lng(s, "likes") > 0 ? "\n▲ " + Json.lng(s, "likes") + "  ▼ " + Json.lng(s, "dislikes") : "")
                    + (Json.str(s, "published").isEmpty() ? "" : "\nPublished " + Ui.date(Json.str(s, "published")))
                    + (Json.str(s, "updated").isEmpty() ? "" : " · updated " + Ui.date(Json.str(s, "updated")))
                    + (Json.str(s, "date_downloaded").isEmpty() ? "" : "\nDownloaded " + Ui.date(Json.str(s, "date_downloaded")));
            TextView st = Ui.muted(c, stats);
            st.setPadding(0, Ui.dp(6), 0, 0);
            info.addView(st);
            head.addView(info, new LinearLayout.LayoutParams(0, -2, 1));
            col.addView(head);

            // state / error
            String state = app.lib.storyState(id);
            String err = app.lib.storyError(id);
            String stext = Rows.stateText(state, err, arch);
            if (!stext.isEmpty()) {
                TextView w = Ui.text(c, stext, Ui.BODY, "failed".equals(state) ? "danger" : "warn");
                w.setPadding(Ui.dp(16), Ui.dp(4), Ui.dp(16), Ui.dp(4));
                col.addView(w);
            }

            // actions
            final Map<String, Object> reading = Json.obj(s, "reading");
            double pct = Json.dbl(reading, "percent");
            TextView read = null;
            if (arch) {
                String label = pct > 0 && pct < 99 ? "Continue (" + Math.round(pct) + "%)" : pct >= 99 ? "Read again" : "Read";
                read = Ui.button(c, label, true, v -> ReaderActivity.open(a, id, -1, -1));
            }
            TextView dl;
            if (!arch) dl = Ui.button(c, "Download", !arch, v -> { app.archiver.queueStories(Collections.singletonList(id), false, Collections.singletonList(id)); a.startWork(); a.toast("Queued for download"); });
            else dl = Ui.button(c, "Download again", false, v -> new AlertDialog.Builder(a).setTitle("Download again?")
                    .setMessage("FAG downloads a fresh copy. The current copy is kept until the new one has been saved and verified.")
                    .setPositiveButton("Download", (d, w) -> { app.archiver.redownload(id); a.startWork(); }).setNegativeButton("Cancel", null).show());
            final boolean fav = Json.bool(s, "favourite");
            TextView favB = Ui.button(c, fav ? "★ Favourite" : "☆ Favourite", false, v -> { app.lib.setFavourite(id, !fav); app.lib.saveAndNotifyQuietly(); fill(); });
            TextView web = Ui.button(c, "Open on Fimfiction", false, v -> a.openBrowser(Json.str(s, "url").isEmpty() ? app.http.baseUrl() + "/story/" + id : Json.str(s, "url")));
            TextView ex = arch ? Ui.button(c, "Export", false, v -> a.push("export:stories:" + id)) : null;
            TextView retry = "failed".equals(state) ? Ui.button(c, "Retry", false, v -> { app.archiver.retry(id); a.startWork(); }) : null;
            col.addView(Flow.of(c, read, retry, dl, favB, ex, web));

            // description
            String desc = Json.str(s, "description");
            if (desc.isEmpty()) desc = Json.str(s, "short_description");
            if (!desc.isEmpty()) {
                col.addView(Screens.sectionTitle(c, "Description"));
                TextView d = Ui.body(c, "");
                d.setText(desc.contains("<") ? Html.fromHtml(desc) : desc);
                d.setLinkTextColor(Ui.c("link"));
                d.setPadding(Ui.dp(16), 0, Ui.dp(16), Ui.dp(4));
                d.setTextIsSelectable(true);
                col.addView(d);
            }
            List<String> tags = Json.strs(s, "tags");
            if (!tags.isEmpty()) {
                col.addView(Screens.sectionTitle(c, "Tags"));
                Flow f = new Flow(c, 6, 6);
                f.setPadding(Ui.dp(16), 0, Ui.dp(16), Ui.dp(4));
                for (String tag : tags) f.addView(Ui.chip(c, tag, Ui.c("card_head"), Ui.c("text")));
                col.addView(f);
            }

            // chapters
            List<String> chapters = Json.strs(s, "chapter_titles");
            if (arch && !chapters.isEmpty()) {
                col.addView(Screens.sectionTitle(c, "Chapters"));
                long curCh = Json.lng(reading, "chapter");
                for (int i = 0; i < chapters.size(); i++) {
                    final int idx = i;
                    TextView row = Ui.body(c, (i + 1) + ".  " + chapters.get(i));
                    row.setMinHeight(Ui.dp(48));
                    row.setGravity(Gravity.CENTER_VERTICAL);
                    row.setPadding(Ui.dp(16), 0, Ui.dp(16), 0);
                    if (pct > 0 && i == curCh) { row.setTextColor(Ui.c("link")); Screens.bold(row); }
                    row.setOnClickListener(v -> ReaderActivity.open(a, id, idx, 0));
                    Ui.clickable(row, "Read chapter " + (i + 1) + ": " + chapters.get(i));
                    col.addView(row, Ui.lp(-1, -2));
                }
            }

            // bookmarks
            List<Map<String, Object>> bms = Json.objs(s, "bookmarks");
            if (!bms.isEmpty()) {
                col.addView(Screens.sectionTitle(c, "Bookmarks"));
                for (int i = 0; i < bms.size(); i++) {
                    final int idx = i;
                    final Map<String, Object> b = bms.get(i);
                    LinearLayout r = Ui.row(c);
                    r.setPadding(Ui.dp(16), 0, 0, 0);
                    String label = "Chapter " + (Json.lng(b, "chapter") + 1) + " · " + Math.round(Json.dbl(b, "chapter_frac") * 100) + "%"
                            + (Json.str(b, "text").isEmpty() ? "" : "\n“" + Json.str(b, "text") + "”");
                    TextView bt = Ui.body(c, label);
                    bt.setMaxLines(3);
                    bt.setMinHeight(Ui.dp(48));
                    bt.setGravity(Gravity.CENTER_VERTICAL);
                    bt.setOnClickListener(v -> ReaderActivity.open(a, id, (int) Json.lng(b, "chapter"), Json.dbl(b, "chapter_frac")));
                    Ui.clickable(bt, "Open bookmark: " + label);
                    r.addView(bt, new LinearLayout.LayoutParams(0, -2, 1));
                    r.addView(Ui.icon(c, R.drawable.ic_close, "muted", "Remove bookmark", v -> {
                        app.lib.removeBookmark(id, idx);
                        app.lib.saveAndNotifyQuietly();
                        fill();
                    }));
                    col.addView(r);
                }
            }

            // folders
            LibraryStore.Snapshot snap = app.lib.snapshot();
            List<Long> in = new ArrayList<>();
            for (Map.Entry<Long, List<Long>> e : snap.members.entrySet()) if (e.getValue().contains(id)) in.add(e.getKey());
            if (!in.isEmpty()) {
                col.addView(Screens.sectionTitle(c, "In folders"));
                for (final long fid : in) {
                    Map<String, Object> f = snap.folders.get(fid);
                    if (f == null) continue;
                    String gname = f.get("group_id") == null ? "" : Json.str(snap.groups.get(Json.lng(f, "group_id")), "name");
                    TextView ft = Ui.text(c, (gname.isEmpty() ? "" : gname + " › ") + Json.str(f, "name"), Ui.BODY, "link");
                    ft.setMinHeight(Ui.dp(48));
                    ft.setGravity(Gravity.CENTER_VERTICAL);
                    ft.setPadding(Ui.dp(16), 0, Ui.dp(16), 0);
                    ft.setOnClickListener(v -> a.push("folder:" + fid));
                    Ui.clickable(ft, "Folder " + Json.str(f, "name"));
                    col.addView(ft, Ui.lp(-1, -2));
                }
            }
            a.updateToolbar();
        }
    }

    static long authorId(String url) {
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("/user/(\\d+)").matcher(url == null ? "" : url);
        return m.find() ? Parser.parseInt(m.group(1)) : 0;
    }

    // ================================================================= Reading
    static final class Reading extends ListScreen {
        Reading(MainActivity a, String route) { super(a, route); }

        @Override String title() { return "Reading"; }

        @Override
        List<Object> load() {
            LibraryStore.Snapshot s = app().lib.snapshot();
            List<Rows.Story> cont = new ArrayList<>(), hist = new ArrayList<>(), marked = new ArrayList<>();
            for (long id : s.archived) {
                Map<String, Object> st = s.stories.get(id);
                Map<String, Object> r = Json.obj(st, "reading");
                String opened = Json.str(r, "last_opened");
                String when = opened.isEmpty() ? "" : "Last read " + Ui.date(opened);
                if ("reading".equals(Json.str(r, "status"))) cont.add(new Rows.Story(id, st, true, ""));
                else if (!opened.isEmpty()) hist.add(new Rows.Story(id, st, true, ""));
                if (!Json.objs(st, "bookmarks").isEmpty())
                    marked.add(new Rows.Story(id, st, true, Screens.plural(Json.objs(st, "bookmarks").size(), "bookmark")));
                if (!when.isEmpty()) { /* shown via progress bar and sort order */ }
            }
            sort(cont, "last_read");
            sort(hist, "last_read");
            List<Object> out = new ArrayList<>();
            if (!cont.isEmpty()) { out.add(new Rows.Header("Continue reading")); out.addAll(cont); }
            if (!marked.isEmpty()) { out.add(new Rows.Header("Bookmarked")); out.addAll(marked); }
            if (!hist.isEmpty()) { out.add(new Rows.Header("History")); out.addAll(hist.subList(0, Math.min(100, hist.size()))); }
            return out;
        }

        @Override void onStory(long id) { ReaderActivity.open(a, id, -1, -1); }

        @Override String emptyText() { return "Nothing read yet.\n\nStories you open appear here with your progress, so you can pick up where you left off."; }
    }
}
