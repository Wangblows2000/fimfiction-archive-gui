package net.fag.reader;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.Drawable;
import android.text.Html;
import android.text.Spanned;
import android.text.method.LinkMovementMethod;
import android.view.Gravity;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import net.fag.core.Json;
import net.fag.core.LibraryStore;

import java.io.File;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Groups and authors overviews, a group page with its nested folders, folder pages and author pages. */
final class CollectionScreens {
    private CollectionScreens() { }

    /** Render a bbcode/HTML description; "ffa-local:" images are decoded from the library (on the calling thread). */
    static Spanned html(final LibraryStore lib, String html, final int maxW) {
        if (html == null || html.isEmpty()) return null;
        android.text.SpannableStringBuilder sb = new android.text.SpannableStringBuilder(Html.fromHtml(html, new Html.ImageGetter() {
            public Drawable getDrawable(String src) {
                if (src == null || !src.startsWith("ffa-local:")) return null;
                File f = lib.file(src.substring("ffa-local:".length()));
                if (!f.isFile()) return null;
                Bitmap b = Ui.decode(f, maxW, maxW);
                if (b == null) return null;
                BitmapDrawable d = new BitmapDrawable(null, b);
                int w = Math.min(maxW, Ui.dp(b.getWidth() / 2f + 1));
                int h = (int) ((long) w * b.getHeight() / Math.max(1, b.getWidth()));
                d.setBounds(0, 0, w, h);
                return d;
            }
        }, null));
        int end = sb.length();
        while (end > 0 && Character.isWhitespace(sb.charAt(end - 1))) end--;   // Html adds blank lines after the last paragraph
        sb.delete(end, sb.length());
        return sb;
    }

    static TextView htmlView(Context c, Spanned sp) {
        TextView d = Ui.body(c, "");
        d.setText(sp);
        d.setLinkTextColor(Ui.c("link"));
        d.setMovementMethod(LinkMovementMethod.getInstance());
        d.setPadding(Ui.dp(16), Ui.dp(4), Ui.dp(16), Ui.dp(8));
        return d;
    }

    static ImageView image(Context c, File f, int w, int h, String desc) {
        ImageView iv = new ImageView(c);
        iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
        iv.setBackground(Ui.round(Ui.c("card_head"), 6, Ui.c("border_soft")));
        iv.setClipToOutline(true);
        iv.setContentDescription(desc);
        Ui.loadImage(iv, f, w > 0 ? w : Ui.dp(400), h);
        return iv;
    }

    /** A clickable row: optional image, title, subtitle; 56dp min height. */
    static View navRow(Context c, File img, int iconRes, String title, String sub, int indent, View.OnClickListener l) {
        LinearLayout r = Ui.row(c);
        r.setMinimumHeight(Ui.dp(56));
        r.setPadding(Ui.dp(16 + indent * 18), Ui.dp(6), Ui.dp(8), Ui.dp(6));
        if (img != null || iconRes == 0) {
            r.addView(image(c, img, Ui.dp(44), Ui.dp(44), null), Ui.lp(Ui.dp(44), Ui.dp(44)));
        } else {
            ImageView ic = new ImageView(c);
            ic.setImageResource(iconRes);
            ic.setColorFilter(Ui.c("muted"));
            r.addView(ic, Ui.lp(Ui.dp(24), Ui.dp(24)));
        }
        LinearLayout col = Ui.col(c);
        col.setPadding(Ui.dp(12), 0, 0, 0);
        TextView t = Ui.text(c, title, Ui.BODY + 1, "link");
        Screens.bold(t);
        t.setMaxLines(2);
        col.addView(t);
        if (sub != null && !sub.isEmpty()) {
            TextView s = Ui.muted(c, sub);
            s.setMaxLines(2);
            col.addView(s);
        }
        r.addView(col, new LinearLayout.LayoutParams(0, -2, 1));
        ImageView chev = new ImageView(c);
        chev.setImageResource(R.drawable.ic_next);
        chev.setColorFilter(Ui.c("muted"));
        chev.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        r.addView(chev, Ui.lp(Ui.dp(24), Ui.dp(24)));
        r.setOnClickListener(l);
        Ui.clickable(r, title + (sub == null ? "" : ", " + sub));
        return r;
    }

    static int[] counts(LibraryStore.Snapshot s, Set<Long> ids) {
        int arch = 0;
        for (long id : ids) if (s.archived.contains(id)) arch++;
        return new int[]{arch, ids.size()};
    }

    static String countText(int[] c) {
        return c[1] == 0 ? "No stories indexed" : c[0] + " of " + Screens.stories(c[1]) + " downloaded";
    }

    static Set<Long> folderStories(LibraryStore.Snapshot s, Set<Long> folders) {
        Set<Long> ids = new LinkedHashSet<>();
        for (long f : folders) { List<Long> m = s.members.get(f); if (m != null) ids.addAll(m); }
        return ids;
    }

    static Set<Long> groupFolderIds(LibraryStore.Snapshot s, long gid) {
        Set<Long> out = new LinkedHashSet<>();
        for (Map.Entry<Long, Map<String, Object>> e : s.folders.entrySet())
            if (e.getValue().get("group_id") != null && Json.lng(e.getValue(), "group_id") == gid) out.add(e.getKey());
        return out;
    }

    static Set<Long> subtree(LibraryStore.Snapshot s, long root) {
        Set<Long> out = new LinkedHashSet<>();
        List<Long> todo = new ArrayList<>();
        todo.add(root);
        while (!todo.isEmpty()) {
            long f = todo.remove(todo.size() - 1);
            if (!out.add(f)) continue;
            for (Map.Entry<Long, Map<String, Object>> e : s.folders.entrySet())
                if (e.getValue().get("parent_id") != null && Json.lng(e.getValue(), "parent_id") == f) todo.add(e.getKey());
        }
        return out;
    }

    static List<Long> children(LibraryStore.Snapshot s, Long parent, Set<Long> within) {
        List<Long> out = new ArrayList<>();
        for (long f : within) {
            Map<String, Object> m = s.folders.get(f);
            Object p = m.get("parent_id");
            boolean root = p == null || !within.contains(Json.lng(m, "parent_id"));
            if (parent == null ? root : (p != null && Json.lng(m, "parent_id") == parent)) out.add(f);
        }
        final LibraryStore.Snapshot fs = s;
        Collections.sort(out, new Comparator<Long>() {
            public int compare(Long x, Long y) {
                int r = Long.compare(Json.lng(fs.folders.get(x), "position"), Json.lng(fs.folders.get(y), "position"));
                return r != 0 ? r : Json.str(fs.folders.get(x), "name").compareToIgnoreCase(Json.str(fs.folders.get(y), "name"));
            }
        });
        return out;
    }

    static Set<Long> authorStories(LibraryStore.Snapshot s, long uid) {
        Set<Long> ids = new LinkedHashSet<>();
        for (Map.Entry<Long, Map<String, Object>> e : s.stories.entrySet())
            if (LibraryScreens.authorId(Json.str(e.getValue(), "author_url")) == uid) ids.add(e.getKey());
        return ids;
    }

    static List<Object> storyRows(LibraryStore.Snapshot s, Set<Long> ids, String sort) {
        List<Rows.Story> l = new ArrayList<>();
        for (long id : ids) l.add(Rows.story(s, id));
        LibraryScreens.sort(l, sort);
        return new ArrayList<Object>(l);
    }

    static View actions(Context c, View... buttons) { return Flow.of(c, buttons); }

    // ================================================================ Groups
    static final class Groups extends ListScreen {
        Groups(MainActivity a, String route) { super(a, route); }

        @Override String title() { return "Groups"; }

        @Override
        List<Object> load() {
            final LibraryStore.Snapshot s = app().lib.snapshot();
            List<Map<String, Object>> gs = new ArrayList<>(s.groups.values());
            Collections.sort(gs, new Comparator<Map<String, Object>>() {
                public int compare(Map<String, Object> x, Map<String, Object> y) { return Json.str(x, "name").compareToIgnoreCase(Json.str(y, "name")); }
            });
            List<Object> out = new ArrayList<>();
            for (final Map<String, Object> g : gs) {
                final long gid = Json.lng(g, "id");
                Set<Long> fids = groupFolderIds(s, gid);
                final int[] cnt = counts(s, folderStories(s, fids));
                final String sub = (Json.str(g, "founder").isEmpty() ? "" : "Founded by " + Json.str(g, "founder") + "\n")
                        + Screens.plural(fids.size(), "folder") + " · " + countText(cnt);
                final File icon = Screens.fileOrNull(app().lib, Json.str(g, "icon_path"));
                out.add(new Rows.Custom() {
                    public View make(Context c) {
                        return navRow(c, icon, 0, Json.str(g, "name").isEmpty() ? "Group " + gid : Json.str(g, "name"), sub, 0, v -> a.push("group:" + gid));
                    }
                });
            }
            return out;
        }

        @Override String emptyText() { return "No groups yet.\n\nPaste a group link in Download to index all of its folders (including nested ones). Only stories you choose are downloaded."; }
    }

    // ================================================================= Group
    static final class Group extends ListScreen {
        Group(MainActivity a, String route) { super(a, route); }

        @Override String title() {
            Map<String, Object> g = app().lib.group(arg());
            return g == null || Json.str(g, "name").isEmpty() ? "Group" : Json.str(g, "name");
        }

        @Override
        List<Object> load() {
            final App app = app();
            final LibraryStore.Snapshot s = app.lib.snapshot();
            final long gid = arg();
            final Map<String, Object> g = s.groups.get(gid);
            List<Object> out = new ArrayList<>();
            if (g == null) return out;
            final Set<Long> fids = groupFolderIds(s, gid);
            final Set<Long> all = folderStories(s, fids);
            final int[] cnt = counts(s, all);
            final Spanned desc = html(app.lib, Json.str(g, "description_html"), Ui.dp(320));
            out.add(new Rows.Custom() {
                public View make(Context c) {
                    LinearLayout col = Ui.col(c);
                    File banner = Screens.fileOrNull(app.lib, Json.str(g, "banner_path"));
                    if (banner != null && banner.isFile()) {
                        ImageView b = image(c, banner, Ui.dp(600), Ui.dp(120), "Group banner");
                        b.setBackground(null);
                        col.addView(b, Ui.lp(-1, Ui.dp(120)));
                    }
                    LinearLayout head = Ui.row(c);
                    head.setPadding(Ui.dp(16), Ui.dp(12), Ui.dp(16), Ui.dp(4));
                    head.addView(image(c, Screens.fileOrNull(app.lib, Json.str(g, "icon_path")), Ui.dp(64), Ui.dp(64), "Group icon"), Ui.lp(Ui.dp(64), Ui.dp(64)));
                    LinearLayout info = Ui.col(c);
                    info.setPadding(Ui.dp(12), 0, 0, 0);
                    TextView name = Ui.text(c, Json.str(g, "name"), Ui.HEAD + 2, "text");
                    Screens.bold(name);
                    info.addView(name);
                    if (!Json.str(g, "founder").isEmpty()) info.addView(Ui.muted(c, "Founded by " + Json.str(g, "founder")));
                    Map<String, Object> stats = Json.obj(g, "stats");
                    StringBuilder sb = new StringBuilder(Screens.plural(fids.size(), "folder") + " · " + countText(cnt));
                    if (stats != null) for (Map.Entry<String, Object> e : stats.entrySet()) sb.append("\n").append(e.getValue()).append(" ").append(e.getKey());
                    info.addView(Ui.muted(c, sb.toString()));
                    if (!Json.str(g, "date_indexed").isEmpty()) info.addView(Ui.muted(c, "Indexed " + Ui.date(Json.str(g, "date_indexed"))));
                    head.addView(info, new LinearLayout.LayoutParams(0, -2, 1));
                    col.addView(head);
                    col.addView(actions(c,
                            Ui.button(c, "Download new", true, v -> {
                                int n = app.archiver.queueStories(new ArrayList<>(all), true, null);
                                a.toast(n == 0 ? "Everything is already downloaded" : Screens.stories(n) + " queued");
                                if (n > 0) a.startWork();
                            }),
                            Ui.button(c, "Re-index", false, v -> {
                                app.archiver.submit(Json.str(g, "url").isEmpty() ? app.http.baseUrl() + "/group/" + gid : Json.str(g, "url"), "none");
                                a.startWork();
                                a.toast("Indexing started – see Download");
                            }),
                            Ui.button(c, "Export", false, v -> a.push("export:group:" + gid)),
                            Ui.button(c, "Open on Fimfiction", false, v -> a.openBrowser(Json.str(g, "url").isEmpty() ? app.http.baseUrl() + "/group/" + gid : Json.str(g, "url")))));
                    if (desc != null) col.addView(htmlView(c, desc));
                    return col;
                }
            });
            out.add(new Rows.Header("Folders"));
            addTree(out, s, null, fids, 0);
            return out;
        }

        void addTree(List<Object> out, final LibraryStore.Snapshot s, Long parent, Set<Long> within, final int depth) {
            for (final long f : children(s, parent, within)) {
                final Map<String, Object> m = s.folders.get(f);
                final int[] cnt = counts(s, folderStories(s, subtree(s, f)));
                final String sub = countText(cnt) + (Json.lng(m, "removed") > 0 ? " · " + Json.lng(m, "removed") + " no longer listed" : "");
                out.add(new Rows.Custom() {
                    public View make(Context c) { return navRow(c, null, R.drawable.ic_folder, Json.str(m, "name"), sub, depth, v -> a.push("folder:" + f)); }
                });
                if (depth < 8) addTree(out, s, f, within, depth + 1);
            }
        }

        @Override String emptyText() { return "This group is not in your library."; }
    }

    // ================================================================ Folder
    static final class Folder extends ListScreen {
        Folder(MainActivity a, String route) { super(a, route); }

        @Override String title() {
            Map<String, Object> f = app().lib.folder(arg());
            return f == null ? "Folder" : Json.str(f, "name");
        }

        @Override
        List<Object> load() {
            final App app = app();
            final LibraryStore.Snapshot s = app.lib.snapshot();
            final long fid = arg();
            final Map<String, Object> f = s.folders.get(fid);
            List<Object> out = new ArrayList<>();
            if (f == null) return out;
            final Set<Long> direct = new LinkedHashSet<>();
            if (s.members.get(fid) != null) direct.addAll(s.members.get(fid));
            final Set<Long> deep = folderStories(s, subtree(s, fid));
            final int[] cnt = counts(s, deep);
            final Map<String, Object> g = f.get("group_id") == null ? null : s.groups.get(Json.lng(f, "group_id"));
            final Map<String, Object> parent = f.get("parent_id") == null ? null : s.folders.get(Json.lng(f, "parent_id"));
            final Spanned desc = html(app.lib, Json.str(f, "description_html"), Ui.dp(320));
            out.add(new Rows.Custom() {
                public View make(Context c) {
                    LinearLayout col = Ui.col(c);
                    LinearLayout head = Ui.row(c);
                    head.setPadding(Ui.dp(16), Ui.dp(12), Ui.dp(16), Ui.dp(4));
                    File img = Screens.fileOrNull(app.lib, Json.str(f, "image_path"));
                    if (img != null && img.isFile()) head.addView(image(c, img, Ui.dp(64), Ui.dp(64), "Folder image"), Ui.lp(Ui.dp(64), Ui.dp(64)));
                    LinearLayout info = Ui.col(c);
                    info.setPadding(img != null && img.isFile() ? Ui.dp(12) : 0, 0, 0, 0);
                    if (g != null || parent != null) {
                        final long target = parent != null ? Json.lng(parent, "id") : Json.lng(g, "id");
                        final boolean toFolder = parent != null;
                        TextView crumb = Ui.text(c, (g != null ? Json.str(g, "name") : "") + (parent != null ? (g != null ? " › " : "") + Json.str(parent, "name") : ""), Ui.SMALL, "link");
                        crumb.setMinHeight(Ui.dp(32));
                        crumb.setGravity(Gravity.CENTER_VERTICAL);
                        crumb.setOnClickListener(v -> a.push((toFolder ? "folder:" : "group:") + target));
                        Ui.clickable(crumb, "Up to " + crumb.getText());
                        info.addView(crumb);
                    }
                    TextView name = Ui.text(c, Json.str(f, "name"), Ui.HEAD + 2, "text");
                    Screens.bold(name);
                    info.addView(name);
                    info.addView(Ui.muted(c, countText(cnt) + (Json.lng(f, "removed") > 0 ? "\n" + Json.lng(f, "removed")
                            + " stories are no longer listed on Fimfiction (kept in your library)" : "")));
                    head.addView(info, new LinearLayout.LayoutParams(0, -2, 1));
                    col.addView(head);
                    final String src = Json.str(f, "source_url");
                    col.addView(actions(c,
                            Ui.button(c, "Download new", true, v -> {
                                int n = app.archiver.queueStories(new ArrayList<>(deep), true, null);
                                a.toast(n == 0 ? "Everything is already downloaded" : Screens.stories(n) + " queued");
                                if (n > 0) a.startWork();
                            }),
                            src.isEmpty() ? null : Ui.button(c, "Re-index", false, v -> { app.archiver.submit(src, "none"); a.startWork(); a.toast("Indexing started – see Download"); }),
                            Ui.button(c, "Export", false, v -> a.push("export:folder:" + fid))));
                    if (desc != null) col.addView(htmlView(c, desc));
                    return col;
                }
            });
            Set<Long> sub = new LinkedHashSet<>(subtree(s, fid));
            List<Long> kids = children(s, fid, sub);
            if (!kids.isEmpty()) {
                out.add(new Rows.Header("Subfolders"));
                for (final long k : kids) {
                    final Map<String, Object> m = s.folders.get(k);
                    final String st = countText(counts(s, folderStories(s, subtree(s, k))));
                    out.add(new Rows.Custom() {
                        public View make(Context c) { return navRow(c, null, R.drawable.ic_folder, Json.str(m, "name"), st, 0, v -> a.push("folder:" + k)); }
                    });
                }
            }
            if (!direct.isEmpty()) {
                out.add(new Rows.Header("Stories"));
                out.addAll(storyRows(s, direct, "title"));
            }
            return out;
        }

        @Override String emptyText() { return "This folder is not in your library."; }
    }

    // =============================================================== Authors
    static final class Authors extends ListScreen {
        Authors(MainActivity a, String route) { super(a, route); }

        @Override String title() { return "Authors"; }

        @Override
        List<Object> load() {
            final LibraryStore.Snapshot s = app().lib.snapshot();
            final Map<Long, String> names = new java.util.LinkedHashMap<>();
            for (Map.Entry<Long, Map<String, Object>> e : s.authors.entrySet()) names.put(e.getKey(), Json.str(e.getValue(), "name"));
            final Map<Long, int[]> cnt = new java.util.HashMap<>();
            for (Map.Entry<Long, Map<String, Object>> e : s.stories.entrySet()) {
                long uid = LibraryScreens.authorId(Json.str(e.getValue(), "author_url"));
                if (uid <= 0) continue;
                if (!names.containsKey(uid) || names.get(uid).isEmpty()) names.put(uid, Json.str(e.getValue(), "author"));
                int[] c = cnt.get(uid);
                if (c == null) cnt.put(uid, c = new int[2]);
                c[1]++;
                if (s.archived.contains(e.getKey())) c[0]++;
            }
            List<Long> ids = new ArrayList<>(names.keySet());
            Collections.sort(ids, new Comparator<Long>() {
                public int compare(Long x, Long y) { return names.get(x).compareToIgnoreCase(names.get(y)); }
            });
            List<Object> out = new ArrayList<>();
            for (final long uid : ids) {
                int[] c = cnt.get(uid);
                if (c == null) c = new int[2];
                if (c[0] == 0 && !s.authors.containsKey(uid)) continue;
                final String sub = countText(c) + (s.authors.containsKey(uid) ? " · indexed" : "");
                final File av = s.authors.containsKey(uid) ? Screens.fileOrNull(app().lib, Json.str(s.authors.get(uid), "avatar_path")) : null;
                final String name = names.get(uid).isEmpty() ? "Author " + uid : names.get(uid);
                out.add(new Rows.Custom() {
                    public View make(Context c) { return navRow(c, av, 0, name, sub, 0, v -> a.push("author:" + uid)); }
                });
            }
            return out;
        }

        @Override String emptyText() { return "No authors yet.\n\nAuthors of downloaded stories appear here. Paste an author link in Download to index everything they wrote."; }
    }

    // ================================================================ Author
    static final class Author extends ListScreen {
        Author(MainActivity a, String route) { super(a, route); }

        @Override String title() {
            Map<String, Object> au = app().lib.author(arg());
            if (au != null && !Json.str(au, "name").isEmpty()) return Json.str(au, "name");
            return "Author";
        }

        @Override
        List<Object> load() {
            final App app = app();
            final LibraryStore.Snapshot s = app.lib.snapshot();
            final long uid = arg();
            final Map<String, Object> au = s.authors.get(uid);
            final Set<Long> ids = authorStories(s, uid);
            for (Map.Entry<Long, Map<String, Object>> e : s.folders.entrySet())
                if (e.getValue().get("author_id") != null && Json.lng(e.getValue(), "author_id") == uid && s.members.get(e.getKey()) != null)
                    ids.addAll(s.members.get(e.getKey()));
            final int[] cnt = counts(s, ids);
            String nm = au == null ? "" : Json.str(au, "name");
            if (nm.isEmpty()) for (long id : ids) { nm = Json.str(s.stories.get(id), "author"); if (!nm.isEmpty()) break; }
            final String name = nm.isEmpty() ? "Author " + uid : nm;
            final Spanned desc = au == null ? null : html(app.lib, Json.str(au, "description_html"), Ui.dp(320));
            final String url = au != null && !Json.str(au, "url").isEmpty() ? Json.str(au, "url") : app.http.baseUrl() + "/user/" + uid;
            List<Object> out = new ArrayList<>();
            out.add(new Rows.Custom() {
                public View make(Context c) {
                    LinearLayout col = Ui.col(c);
                    LinearLayout head = Ui.row(c);
                    head.setPadding(Ui.dp(16), Ui.dp(12), Ui.dp(16), Ui.dp(4));
                    head.addView(image(c, au == null ? null : Screens.fileOrNull(app.lib, Json.str(au, "avatar_path")), Ui.dp(64), Ui.dp(64), "Avatar"),
                            Ui.lp(Ui.dp(64), Ui.dp(64)));
                    LinearLayout info = Ui.col(c);
                    info.setPadding(Ui.dp(12), 0, 0, 0);
                    TextView t = Ui.text(c, name, Ui.HEAD + 2, "text");
                    Screens.bold(t);
                    info.addView(t);
                    info.addView(Ui.muted(c, countText(cnt) + (au != null && !Json.str(au, "date_indexed").isEmpty() ? "\nIndexed " + Ui.date(Json.str(au, "date_indexed")) : "")));
                    head.addView(info, new LinearLayout.LayoutParams(0, -2, 1));
                    col.addView(head);
                    col.addView(actions(c,
                            Ui.button(c, "Download new", true, v -> {
                                int n = app.archiver.queueStories(new ArrayList<>(ids), true, null);
                                a.toast(n == 0 ? "Everything is already downloaded" : Screens.stories(n) + " queued");
                                if (n > 0) a.startWork();
                            }),
                            Ui.button(c, au == null ? "Index author" : "Re-index", false, v -> { app.archiver.submit(url, "none"); a.startWork(); a.toast("Indexing started – see Download"); }),
                            Ui.button(c, "Export", false, v -> a.push("export:author:" + uid)),
                            Ui.button(c, "Open on Fimfiction", false, v -> a.openBrowser(url))));
                    if (desc != null) col.addView(htmlView(c, desc));
                    return col;
                }
            });
            if (!ids.isEmpty()) {
                out.add(new Rows.Header("Stories"));
                out.addAll(storyRows(s, ids, "updated"));
            }
            return out;
        }
    }
}
