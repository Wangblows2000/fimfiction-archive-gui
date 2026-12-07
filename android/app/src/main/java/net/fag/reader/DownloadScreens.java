package net.fag.reader;

import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.res.ColorStateList;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import net.fag.core.Archiver;
import net.fag.core.Json;
import net.fag.core.LibraryStore;
import net.fag.core.Parser;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/** The downloader: URL entry with auto-detection, the persistent queue with live progress, and index results. */
final class DownloadScreens {
    private DownloadScreens() { }

    static String kindLabel(Parser.Kind k) {
        switch (k.kind) {
            case "story": return "Story " + k.id;
            case "group": return "Group " + k.id + " (all folders)";
            case "group_folder": return "Group folder " + k.id + " in group " + k.groupId;
            case "author": return "Author " + k.id + " (their own stories)";
            case "listing": return "Story list / bookshelf / search page";
            default: return "";
        }
    }

    static String stateLabel(String s) {
        switch (s) {
            case Archiver.Q: return "Queued";
            case Archiver.RUN: return "Running";
            case Archiver.INDEXED: return "Indexed – choose what to download";
            case Archiver.DONE: return "Done";
            case Archiver.FAILED: return "Failed";
            case Archiver.CANCELLED: return "Cancelled";
            case Archiver.SKIPPED: return "Skipped";
            case Archiver.EXCLUDED: return "Excluded";
            default: return s;
        }
    }

    static String stateColour(String s) {
        if (Archiver.FAILED.equals(s)) return "danger";
        if (Archiver.DONE.equals(s)) return "ok";
        if (Archiver.RUN.equals(s) || Archiver.INDEXED.equals(s)) return "link";
        if (Archiver.EXCLUDED.equals(s)) return "warn";
        return "muted";
    }

    // ================================================================ Download
    static final class Download extends ListScreen {
        EditText url;
        TextView detected;
        LinearLayout actions;
        LinearLayout notice;
        boolean warnedThisSession;
        String typed = "";

        Download(MainActivity a, String route) { super(a, route); }

        @Override String title() { return "Download"; }

        @Override
        void buildTop(LinearLayout top) {
            final Context c = ctx();
            notice = Ui.col(c);
            top.addView(notice, Ui.lp(-1, -2));
            fillNotice();
            LinearLayout bar = Ui.row(c);
            bar.setPadding(Ui.dp(12), Ui.dp(10), Ui.dp(4), Ui.dp(2));
            url = Ui.input(c, "Fimfiction link: story, author, group or folder");
            url.setSingleLine(true);
            url.setImeOptions(EditorInfo.IME_ACTION_GO);
            url.setInputType(android.text.InputType.TYPE_TEXT_VARIATION_URI | android.text.InputType.TYPE_CLASS_TEXT);
            url.setText(typed);
            url.addTextChangedListener(new TextWatcher() {
                public void beforeTextChanged(CharSequence s, int x, int y, int z) { }
                public void onTextChanged(CharSequence s, int x, int y, int z) { }
                public void afterTextChanged(Editable e) { typed = e.toString(); detect(); }
            });
            url.setOnEditorActionListener((v, id, ev) -> { submit("none"); return true; });
            bar.addView(url, new LinearLayout.LayoutParams(0, -2, 1));
            bar.addView(Ui.icon(c, R.drawable.ic_paste, "text", "Paste link", v -> paste()));
            top.addView(bar, Ui.lp(-1, -2));
            detected = Ui.muted(c, "");
            detected.setPadding(Ui.dp(16), Ui.dp(4), Ui.dp(16), 0);
            top.addView(detected);
            actions = Ui.col(c);
            top.addView(actions);
            detect();
        }

        @Override void refresh() { fillNotice(); super.refresh(); }

        /** Until Fimfiction has been opened in the in-app browser, say so prominently; afterwards keep a small link. */
        void fillNotice() {
            if (notice == null) return;
            final Context c = ctx();
            notice.removeAllViews();
            final String home = app().http.baseUrl();
            if (!app().browserVisited()) {
                LinearLayout card = Ui.col(c);
                card.setBackground(Ui.round(Ui.c("card"), 8, Ui.c("warn")));
                card.setPadding(Ui.dp(14), Ui.dp(10), Ui.dp(14), Ui.dp(8));
                TextView h = Ui.title(c, "First: open Fimfiction in the browser");
                h.setTextColor(Ui.c("text"));
                card.addView(h);
                TextView b = Ui.body(c, "Fimfiction shows a browser check (Cloudflare) before it lets an app download. Open it here once, "
                        + "wait for the Fimfiction home page (log in if you want mature or private stories), then tap Done. "
                        + "Downloads use that browser's cookies.");
                b.setPadding(0, Ui.dp(4), 0, Ui.dp(6));
                card.addView(b);
                card.addView(Flow.of(c, Ui.button(c, "Open Fimfiction", true, v -> a.openBrowser(home))));
                LinearLayout wrap = Ui.col(c);
                wrap.setPadding(Ui.dp(12), Ui.dp(10), Ui.dp(12), 0);
                wrap.addView(card, Ui.lp(-1, -2));
                notice.addView(wrap, Ui.lp(-1, -2));
            } else {
                LinearLayout r = Ui.row(c);
                r.setPadding(Ui.dp(16), Ui.dp(8), Ui.dp(8), 0);
                TextView t = Ui.muted(c, "Downloads use the in-app browser's cookies. If Fimfiction asks for a check again:");
                r.addView(t, new LinearLayout.LayoutParams(0, -2, 1));
                r.addView(Ui.button(c, "Open browser", false, v -> a.openBrowser(home)));
                notice.addView(r, Ui.lp(-1, -2));
            }
        }

        void paste() {
            ClipboardManager cm = (ClipboardManager) a.getSystemService(Context.CLIPBOARD_SERVICE);
            ClipData d = cm == null ? null : cm.getPrimaryClip();
            if (d != null && d.getItemCount() > 0 && d.getItemAt(0).getText() != null) url.setText(d.getItemAt(0).getText().toString().trim());
        }

        void detect() {
            Context c = ctx();
            actions.removeAllViews();
            String u = typed.trim();
            if (u.isEmpty()) { detected.setText("Paste a link from fimfiction.net. Groups and authors are indexed fully first; you then choose what to download."); return; }
            Parser.Kind k = Parser.classifyUrl(u);
            String label = kindLabel(k);
            detected.setText(label.isEmpty() ? "Not a Fimfiction story, author, group or folder link." : "Detected: " + label);
            detected.setTextColor(Ui.c(label.isEmpty() ? "danger" : "muted"));
            if (label.isEmpty()) return;
            if ("story".equals(k.kind)) {
                actions.addView(Flow.of(c, Ui.button(c, "Download story", true, v -> submit("none"))));
            } else {
                actions.addView(Flow.of(c,
                        Ui.button(c, "Index", true, v -> submit("none")),
                        Ui.button(c, "Index + download new", false, v -> submit("new")),
                        Ui.button(c, "Index + download all", false, v -> submit("all"))));
            }
        }

        void submit(final String then) {
            String u = typed.trim();
            if (u.isEmpty()) return;
            if (!app().browserVisited() && !warnedThisSession && Parser.classifyUrl(u) != null && !kindLabel(Parser.classifyUrl(u)).isEmpty()) {
                new AlertDialog.Builder(a).setTitle("Open Fimfiction in the browser first?")
                        .setMessage(MainActivity.BROWSER_WHY + "\n\nYou have not opened Fimfiction in the in-app browser yet, so this "
                                + "will probably fail. Open it, wait for the home page, tap Done, then come back and tap the button again.")
                        .setPositiveButton("Open Fimfiction", (d, w) -> a.openBrowser(app().http.baseUrl()))
                        .setNegativeButton("Try anyway", (d, w) -> { warnedThisSession = true; submit(then); })
                        .show();
                return;
            }
            long id = app().archiver.submit(u, then);
            if (id < 0) { a.toast("That link is not a Fimfiction story, author, group or folder."); return; }
            typed = "";
            url.setText("");
            a.startWork();
            reload();
        }

        @Override
        List<Object> load() {
            final App app = app();
            final Archiver ar = app.archiver;
            List<Object> out = new ArrayList<>();
            final Map<String, Integer> counts = ar.counts();
            final boolean paused = ar.isPaused();
            final Map<String, Object> live = ar.live;
            out.add(new Rows.Custom() {
                public View make(Context c) { return queueCard(c, ar, counts, paused, live); }
            });
            List<Map<String, Object>> jobs = ar.jobs();
            Collections.reverse(jobs);
            if (!jobs.isEmpty()) out.add(new Rows.Header("Index jobs"));
            for (final Map<String, Object> j : jobs) out.add(new Rows.Custom() {
                public View make(Context c) { return jobRow(c, j); }
            });
            List<Map<String, Object>> dls = ar.downloads();
            List<Map<String, Object>> active = new ArrayList<>(), rest = new ArrayList<>();
            for (Map<String, Object> d : dls) {
                String s = Json.str(d, "state");
                if (Archiver.RUN.equals(s) || Archiver.Q.equals(s)) active.add(d); else rest.add(d);
            }
            Collections.reverse(rest);
            if (!active.isEmpty()) out.add(new Rows.Header("Download queue (" + active.size() + ")"));
            int shown = 0;
            for (final Map<String, Object> d : active) {
                if (shown++ > 200) break;
                out.add(new Rows.Custom() { public View make(Context c) { return downloadRow(c, d, live); } });
            }
            if (!rest.isEmpty()) out.add(new Rows.Header("Finished"));
            shown = 0;
            for (final Map<String, Object> d : rest) {
                if (shown++ > 200) break;
                out.add(new Rows.Custom() { public View make(Context c) { return downloadRow(c, d, live); } });
            }
            return out;
        }

        @Override String emptyText() { return ""; }

        View queueCard(Context c, final Archiver ar, Map<String, Integer> counts, boolean paused, Map<String, Object> live) {
            LinearLayout card = Ui.col(c);
            card.setBackground(Ui.card());
            card.setPadding(Ui.dp(14), Ui.dp(10), Ui.dp(14), Ui.dp(6));
            int q = n(counts, Archiver.Q) + n(counts, Archiver.RUN), done = n(counts, Archiver.DONE), failed = n(counts, Archiver.FAILED);
            TextView h = Ui.title(c, paused ? "Queue paused" : ar.hasWork() ? "Archiving…" : "Queue idle");
            h.setTextColor(Ui.c("text"));
            card.addView(h);
            card.addView(Ui.muted(c, q + " waiting · " + done + " done · " + failed + " failed"
                    + (n(counts, Archiver.EXCLUDED) > 0 ? " · " + n(counts, Archiver.EXCLUDED) + " excluded" : "")
                    + (n(counts, Archiver.SKIPPED) > 0 ? " · " + n(counts, Archiver.SKIPPED) + " already archived" : "")));
            if (!live.isEmpty()) {
                boolean idx = "index".equals(Json.str(live, "kind"));
                String what = idx ? Json.str(live, "message") : Json.str(live, "title");
                TextView lt = Ui.oneLine(Ui.body(c, what.trim().isEmpty() ? "Working…" : what));
                lt.setPadding(0, Ui.dp(6), 0, 0);
                card.addView(lt);
                ProgressBar pb = new ProgressBar(c, null, android.R.attr.progressBarStyleHorizontal);
                double pct = Json.dbl(live, "percent");
                pb.setIndeterminate(pct <= 0);
                pb.setMax(1000);
                pb.setProgress((int) (pct * 10));
                pb.setProgressTintList(ColorStateList.valueOf(Ui.c("accent")));
                card.addView(pb, Ui.lp(-1, -2));
                String phase = Json.str(live, "phase");
                long bytes = Json.lng(live, "bytes");
                if (!idx) card.addView(Ui.muted(c, phase + (bytes > 0 ? " · " + net.fag.core.Util.formatBytes(bytes) : "")
                        + (pct > 0 ? " · " + Math.round(pct) + "%" : "")
                        + (live.containsKey("pages") ? " · page " + Json.lng(live, "pages") + ", " + Json.lng(live, "found") + " stories found" : "")));
            }
            Flow f = new Flow(c, 8, 8);
            f.setPadding(0, Ui.dp(8), 0, Ui.dp(4));
            if (paused) f.addView(Ui.button(c, "Resume", true, v -> { ar.resume(); a.startWork(); }));
            else if (ar.hasWork()) f.addView(Ui.button(c, "Pause", false, v -> ar.pause()));
            if (failed > 0) f.addView(Ui.button(c, "Retry failed", false, v -> { ar.retryFailed(); a.startWork(); }));
            if (q > 0) f.addView(Ui.button(c, "Cancel all", false, v -> new AlertDialog.Builder(a).setTitle("Cancel all queued work?")
                    .setMessage("Queued downloads and index jobs are cancelled. Stories already archived are kept.")
                    .setPositiveButton("Cancel all", (d, w) -> ar.cancelAll()).setNegativeButton("Keep", null).show()));
            f.addView(Ui.button(c, "Clear finished", false, v -> ar.clearFinished()));
            card.addView(f);
            LinearLayout wrap = Ui.col(c);
            wrap.setPadding(Ui.dp(12), Ui.dp(10), Ui.dp(12), Ui.dp(4));
            wrap.addView(card);
            return wrap;
        }

        static int n(Map<String, Integer> m, String k) { Integer v = m.get(k); return v == null ? 0 : v; }

        View jobRow(Context c, final Map<String, Object> j) {
            final Archiver ar = app().archiver;
            final long id = Json.lng(j, "id");
            final String s = Json.str(j, "state");
            LinearLayout r = Ui.row(c);
            r.setPadding(Ui.dp(16), Ui.dp(6), Ui.dp(4), Ui.dp(6));
            r.setMinimumHeight(Ui.dp(56));
            LinearLayout col = Ui.col(c);
            String t = Json.str(j, "title");
            col.addView(Ui.oneLine(Ui.body(c, t.isEmpty() ? Json.str(j, "url") : t)));
            String kind = Json.str(j, "kind").replace('_', ' ');
            TextView st = Ui.text(c, kind + " · " + stateLabel(s)
                    + (Json.lng(j, "found") > 0 ? " · " + Screens.stories(Json.lng(j, "found")) : "")
                    + (Json.lng(j, "queued") > 0 ? " · " + Json.lng(j, "queued") + " queued" : ""), Ui.SMALL, stateColour(s));
            col.addView(st);
            String err = Json.str(j, "error");
            if (!err.isEmpty()) {
                TextView e = Ui.text(c, err, Ui.SMALL, "danger");
                e.setMaxLines(3);
                col.addView(e);
            }
            r.addView(col, new LinearLayout.LayoutParams(0, -2, 1));
            String code = Json.str(j, "code");
            if (Archiver.FAILED.equals(s) && ("challenge".equals(code) || "login_required".equals(code)))
                r.addView(Ui.button(c, "Open browser", false, v -> a.openBrowser(Json.str(j, "url"))));
            if (Archiver.FAILED.equals(s) || Archiver.CANCELLED.equals(s))
                r.addView(Ui.icon(c, R.drawable.ic_retry, "text", "Retry index job", v -> { ar.retryJob(id); a.startWork(); }));
            if (Archiver.Q.equals(s) || Archiver.RUN.equals(s))
                r.addView(Ui.icon(c, R.drawable.ic_close, "muted", "Cancel index job", v -> ar.cancelJob(id)));
            if (Json.obj(j, "result") != null) {
                r.setOnClickListener(v -> a.push("job:" + id));
                Ui.clickable(r, "Open index result: " + (t.isEmpty() ? Json.str(j, "url") : t));
                r.addView(Ui.icon(c, R.drawable.ic_next, "muted", "Open index result", v -> a.push("job:" + id)));
            }
            return r;
        }

        View downloadRow(Context c, final Map<String, Object> d, Map<String, Object> live) {
            final Archiver ar = app().archiver;
            final long sid = Json.lng(d, "sid");
            String s = Json.str(d, "state");
            LinearLayout r = Ui.row(c);
            r.setPadding(Ui.dp(16), Ui.dp(4), Ui.dp(4), Ui.dp(4));
            r.setMinimumHeight(Ui.dp(52));
            LinearLayout col = Ui.col(c);
            String t = Json.str(d, "title");
            col.addView(Ui.oneLine(Ui.body(c, t.isEmpty() ? "Story " + sid : t)));
            String extra = "";
            if (Archiver.RUN.equals(s) && Json.lng(live, "sid") == sid) {
                double pct = Json.dbl(live, "percent");
                extra = " · " + Json.str(live, "phase") + (pct > 0 ? " " + Math.round(pct) + "%" : "");
            }
            String author = Json.str(d, "author");
            col.addView(Ui.oneLine(Ui.text(c, (author.isEmpty() ? "" : author + " · ") + stateLabel(s) + extra, Ui.SMALL, stateColour(s))));
            String err = Json.str(d, "error");
            if (!err.isEmpty() && !Archiver.SKIPPED.equals(s)) {
                TextView e = Ui.text(c, err, Ui.SMALL, Archiver.EXCLUDED.equals(s) ? "warn" : "danger");
                e.setMaxLines(3);
                col.addView(e);
            }
            r.addView(col, new LinearLayout.LayoutParams(0, -2, 1));
            String code = Json.str(d, "code");
            if (Archiver.FAILED.equals(s) && ("challenge".equals(code) || "login_required".equals(code) || "mature_gate".equals(code)))
                r.addView(Ui.button(c, "Open browser", false, v -> a.openBrowser(app().http.baseUrl() + "/story/" + sid)));
            if (Archiver.FAILED.equals(s) || Archiver.CANCELLED.equals(s))
                r.addView(Ui.icon(c, R.drawable.ic_retry, "text", "Retry download", v -> { ar.retry(sid); a.startWork(); }));
            if (Archiver.EXCLUDED.equals(s))
                r.addView(Ui.button(c, "Download anyway", false, v -> {
                    ar.queueStories(Collections.singletonList(sid), false, Collections.singletonList(sid));
                    a.startWork();
                }));
            if (Archiver.Q.equals(s) || Archiver.RUN.equals(s))
                r.addView(Ui.icon(c, R.drawable.ic_close, "muted", "Cancel download", v -> ar.cancelDownload(sid)));
            r.setOnClickListener(v -> a.push("story:" + sid));
            Ui.clickable(r, null);
            return r;
        }
    }

    // ============================================================== JobResult
    /** Stories found by an index job: pick all / only new / selected; excluded stories stay visible and can be overridden. */
    static final class JobResult extends ListScreen {
        final Set<Long> selected = new LinkedHashSet<>();
        boolean initialised;
        TextView info;
        LinearLayout buttons;
        Map<String, Object> excluded;

        JobResult(MainActivity a, String route) { super(a, route); }

        @Override String title() {
            Map<String, Object> j = app().archiver.job(arg());
            String t = j == null ? "" : Json.str(j, "title");
            return t.isEmpty() ? "Index result" : t;
        }

        @Override
        void buildTop(LinearLayout top) {
            info = Ui.muted(ctx(), "");
            info.setPadding(Ui.dp(16), Ui.dp(10), Ui.dp(16), 0);
            top.addView(info);
            buttons = Ui.col(ctx());
            top.addView(buttons);
        }

        @Override
        View build() {
            View v = super.build();
            rows.checked = selected;
            return v;
        }

        @Override
        List<Object> load() {
            Map<String, Object> j = app().archiver.job(arg());
            List<Object> out = new ArrayList<>();
            if (j == null || Json.obj(j, "result") == null) return out;
            Map<String, Object> res = Json.obj(j, "result");
            excluded = Json.obj(res, "excluded");
            LibraryStore.Snapshot s = app().lib.snapshot();
            List<Rows.Story> fresh = new ArrayList<>(), have = new ArrayList<>(), excl = new ArrayList<>();
            for (long sid : Json.longs(res, "story_ids")) {
                Rows.Story st = Rows.story(s, sid);
                if (excluded != null && excluded.containsKey(String.valueOf(sid)) && !s.archived.contains(sid)) {
                    excl.add(new Rows.Story(sid, st.data, false, "Excluded by tag blacklist: " + net.fag.core.Util.join(Json.strs(excluded, String.valueOf(sid)), ", ")
                            + " – tick to download anyway"));
                } else if (s.archived.contains(sid)) have.add(st);
                else fresh.add(st);
            }
            if (!fresh.isEmpty()) { out.add(new Rows.Header("New (" + fresh.size() + ")")); out.addAll(fresh); }
            if (!excl.isEmpty()) { out.add(new Rows.Header("Excluded by blacklist (" + excl.size() + ")")); out.addAll(excl); }
            if (!have.isEmpty()) { out.add(new Rows.Header("Already archived (" + have.size() + ")")); out.addAll(have); }
            return out;
        }

        @Override
        void loaded(List<Object> items) {
            Map<String, Object> j = app().archiver.job(arg());
            if (j == null) return;
            int fresh = 0, total = 0;
            if (!initialised) {
                for (Object o : items) if (o instanceof Rows.Story && !((Rows.Story) o).archived && ((Rows.Story) o).state.isEmpty()) selected.add(((Rows.Story) o).id);
                initialised = true;
            }
            for (Object o : items) if (o instanceof Rows.Story) { total++; if (!((Rows.Story) o).archived) fresh++; }
            Map<String, Object> res = Json.obj(j, "result");
            String err = Json.str(j, "error");
            info.setText(Screens.stories(total) + " found, " + fresh + " not yet downloaded · "
                    + stateLabel(Json.str(j, "state")) + (Json.bool(res, "complete") || res == null ? "" : "\nIndex incomplete: " + err));
            final Context c = ctx();
            buttons.removeAllViews();
            final Archiver ar = app().archiver;
            final long id = arg();
            boolean complete = res != null && Json.bool(res, "complete");
            TextView all = Ui.button(c, "Download all", false, v -> { int n = ar.queueFromJob(id, "all", null, null); done(n); });
            TextView nw = Ui.button(c, "Only new", true, v -> { int n = ar.queueFromJob(id, "new", null, null); done(n); });
            TextView sel = Ui.button(c, "Selected (" + selected.size() + ")", false, v -> {
                Set<Long> ov = new HashSet<>();
                for (Long sid : selected) if (excluded != null && excluded.containsKey(String.valueOf(sid))) ov.add(sid);
                int n = ar.queueFromJob(id, "selected", selected, ov);
                done(n);
            });
            TextView none = Ui.button(c, selected.isEmpty() ? "Select all" : "Select none", false, v -> {
                if (selected.isEmpty()) { for (Object o : lastItems) if (o instanceof Rows.Story) selected.add(((Rows.Story) o).id); }
                else selected.clear();
                rows.notifyDataSetChanged();
                loaded(lastItems);
            });
            TextView again = complete ? null : Ui.button(c, "Index again", false, v -> { ar.retryJob(id); a.startWork(); });
            buttons.addView(Flow.of(c, nw, all, sel, none, again));
        }

        void done(int n) {
            a.toast(n == 0 ? "Nothing new to download" : Screens.stories(n) + " queued");
            if (n > 0) a.startWork();
        }

        @Override
        void onStory(long id) {
            if (!selected.remove(id)) selected.add(id);
            rows.notifyDataSetChanged();
            loaded(lastItems);
        }

        @Override String emptyText() { return "This job has no results yet."; }
    }

}
