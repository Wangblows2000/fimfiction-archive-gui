package net.fag.core;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Downloads one story (port of StoryDownloader in app/downloader/engine.py):
 * <ol>
 * <li>optional metadata refresh from the story page;</li>
 * <li>stream the HTML export into {@code stories/.story-<id>.part};</li>
 * <li>validate it (length, HTML structure, chapter count, not a login/challenge/error page);</li>
 * <li>rename the validated file to {@code <story dir>/story.html} (atomic on one volume);</li>
 * <li>fetch the cover, write metadata.json and library.json atomically, read them back.</li>
 * </ol>
 * A .part file is never promoted without passing validation; leftovers are removed when the library opens.
 */
public class Downloader {
    public static final String EXPORT_PATH = "/story/download/%d/html";

    public interface Progress { void update(String phase, double percent, long bytes); }

    public interface Blacklist { List<String> hits(long sid); }

    public static class Outcome {
        public boolean skipped;
        public long bytes;
        public int chapters;
        public String source = "fimfiction";
    }

    final LibraryStore lib;
    final Http http;
    final Settings settings;

    public Downloader(LibraryStore lib, Http http, Settings settings) {
        this.lib = lib;
        this.http = http;
        this.settings = settings;
    }

    public boolean fallbackEnabled() {
        return settings.getBool("fallback_fimfetch", true) && !settings.getString("fimfetch_url", "").isEmpty();
    }

    /** Re-read the story page; for an archived story, live counts go to remote_* and set update_available. */
    public Map<String, Object> refreshMetadata(long sid, Cancel cancel) throws IOException {
        String[] fin = new String[1];
        String text = http.getText(http.baseUrl() + "/story/" + sid, cancel, fin);
        Map<String, Object> meta = Parser.parseStoryPage(text, fin[0]);
        meta.put("url", Parser.noQuery(fin[0]));
        meta.put("date_checked", Util.nowIso());
        if (lib.isArchived(sid)) {
            Map<String, Object> st = lib.story(sid);
            long rc = Json.lng(meta, "chapters"), rw = Json.lng(meta, "words");
            meta.remove("chapters");
            meta.remove("words");
            meta.remove("chapter_titles");
            meta.put("remote_chapters", rc);
            meta.put("remote_words", rw);
            boolean newer = (rc > 0 && rc > Json.lng(st, "chapters")) || (rw > 0 && Json.lng(st, "words") > 0 && rw > Json.lng(st, "words") * 1.01);
            meta.put("update_available", newer);
            lib.upsertStory(sid, meta, false);
            lib.upsertStory(sid, Json.map("update_available", newer), true);
        } else {
            lib.upsertStory(sid, meta, false);
        }
        return meta;
    }

    public Outcome download(long sid, Cancel cancel, Progress progress, boolean force, boolean allowFallback, Blacklist blacklist) throws IOException {
        Outcome out = new Outcome();
        if (!force && settings.getBool("skip_existing", true) && lib.isArchived(sid)) { out.skipped = true; return out; }
        if (!lib.hasStory(sid)) lib.upsertStory(sid, Json.map("url", http.baseUrl() + "/story/" + sid), false);
        report(progress, "metadata", 0, 0);
        FetchError metaError = null;
        if (settings.getBool("fetch_story_page", true)) {
            try {
                refreshMetadata(sid, cancel);
            } catch (FetchError e) {
                if (e instanceof FetchError.Cancelled) throw e;
                metaError = e;
            }
        }
        if (blacklist != null) {          // tags may only be known after the story page was read
            List<String> hit = blacklist.hits(sid);
            if (!hit.isEmpty()) throw new FetchError("excluded", "Excluded by tag blacklist: " + Util.join(hit, ", "));
        }
        Map<String, Object> st = lib.story(sid);
        String url = http.baseUrl() + String.format(EXPORT_PATH, sid);
        File part = new File(lib.storiesDir, ".story-" + sid + "." + Thread.currentThread().getId() + ".part");
        byte[] data;
        Map<String, Object> info;
        try {
            try {
                if (metaError != null && metaError.needsBrowser() && !fallbackEnabled()) throw metaError;
                if (metaError != null && ("not_found".equals(metaError.code) || "unavailable".equals(metaError.code)) && !fallbackEnabled()) throw metaError;
                data = fetchExport(url, part, (int) Json.lng(st, "chapters"), Json.lng(st, "words"), cancel, progress);
            } catch (FetchError e) {
                if (e instanceof FetchError.Cancelled || !fallbackEnabled() || (e.retryable() && !allowFallback)) throw e;
                String fb = settings.getString("fimfetch_url", "").replaceAll("/+$", "") + "/download_story.php?story=" + sid + "&html";
                report(progress, "fimfetch fallback", 0, 0);
                try {
                    // an archive snapshot may be older than the live story: the chapter count is not enforced
                    data = fetchExport(fb, part, 0, 0, cancel, progress);
                } catch (FetchError e2) {
                    if (e2 instanceof FetchError.Cancelled) throw e2;
                    throw new FetchError(e.code, e.userMessage() + " | fimfetch fallback: " + e2.userMessage(), e.status);
                }
                out.source = "fimfetch";
            }
            info = Parser.parseExport(new String(data, Util.UTF8));
            if (Json.arr(info, "chapters").isEmpty()) throw new FetchError("invalid", "export contains no chapters");
            finalize(sid, st, part, data, info, out, cancel, progress);
        } finally {
            if (part.exists()) part.delete();
        }
        return out;
    }

    private static void report(Progress p, String phase, double pct, long bytes) { if (p != null) p.update(phase, pct, bytes); }

    /** Stream into the .part file, fsync, read back, validate. */
    byte[] fetchExport(String url, File part, int expectedChapters, long words, Cancel cancel, final Progress progress) throws IOException {
        long free = lib.storiesDir.getUsableSpace();
        if (free > 0 && free < 20L * 1024 * 1024) throw new FetchError("storage", "less than 20 MB free on the device");
        final long estimate = words > 0 ? Math.max(20000, (long) (words * 6.2)) : -1;
        report(progress, "download", 0, 0);
        Http.Result r;
        try (FileOutputStream fo = new FileOutputStream(part)) {
            r = http.download(url, fo, new Http.Progress() {
                long last;

                public void bytes(long n, long expected) {
                    long now = System.currentTimeMillis();
                    if (now - last < 150 && (expected < 0 || n < expected)) return;
                    last = now;
                    long total = expected >= 0 ? expected : estimate;
                    report(progress, "download", total > 0 ? Math.min(99.0, 100.0 * n / total) : -1, n);
                }
            }, cancel);
            fo.flush();
            fo.getFD().sync();
        } catch (IOException e) {
            part.delete();
            throw e;
        }
        byte[] data = Util.readBytes(part);
        if (data.length != r.written) throw new FetchError("incomplete", "file size " + data.length + " differs from received " + r.written + " bytes");
        String reason = Parser.validateExport(data, r.expected, expectedChapters, r.contentType);
        if (reason != null) {
            part.delete();
            String code = reason.contains("incomplete") ? "incomplete" : "invalid";
            if (reason.contains("login")) code = "login_required";
            else if (reason.contains("challenge")) code = "challenge";
            else if (reason.contains("not found") || reason.contains("unavailable")) code = "not_found";
            throw new FetchError(code, reason);
        }
        return data;
    }

    void finalize(long sid, Map<String, Object> st, File part, byte[] data, Map<String, Object> info, Outcome out, Cancel cancel,
                  Progress progress) throws IOException {
        String title = Json.str(st, "title");
        if (title.isEmpty() || title.startsWith("Story ")) title = Json.str(info, "title").isEmpty() ? "Story " + sid : Json.str(info, "title");
        String relDir = lib.storyDirFor(sid, title);
        File fullDir = new File(lib.storiesDir, relDir);
        File target = new File(fullDir, "story.html");
        if (target.isFile()) {            // keep the previous archived copy (never lose a validated archive)
            byte[] old = Util.readBytes(target);
            if (!java.util.Arrays.equals(old, data)) {
                File vdir = new File(fullDir, "versions");
                Util.atomicWrite(new File(vdir, "story-" + Util.nowIso().replace(":", "").replace("-", "").replace("T", "-") + ".html"), old);
            }
        }
        if (!part.renameTo(target)) Util.atomicWrite(target, data);      // validated bytes only
        report(progress, "finalize", 99.5, data.length);
        String coverUrl = Json.str(info, "cover_url");
        if (coverUrl.isEmpty()) coverUrl = Parser.bestCoverUrl(Json.str(st, "cover_url"));
        String coverRel = "";
        if (settings.getBool("download_covers", true) && !coverUrl.isEmpty()) coverRel = fetchCover(coverUrl, fullDir, relDir, cancel);
        Map<String, Object> upd = new LinkedHashMap<>();
        upd.put("local_dir", relDir);
        upd.put("html_path", relDir + "/story.html");
        upd.put("file_size", (long) data.length);
        upd.put("date_downloaded", Util.nowIso());
        upd.put("source", out.source);
        upd.put("update_available", false);
        List<Object> chapters = Json.arr(info, "chapters");
        upd.put("chapters", (long) (chapters.isEmpty() ? Json.lng(st, "chapters") : chapters.size()));
        upd.put("chapter_titles", new ArrayList<Object>(chapters));
        if (!coverRel.isEmpty()) upd.put("cover_path", coverRel);
        if (!coverUrl.isEmpty()) upd.put("cover_url", coverUrl);
        if (Json.str(st, "title").isEmpty() || Json.str(st, "title").startsWith("Story ")) upd.put("title", title);
        for (String k : new String[]{"author", "author_url", "description", "published", "url"})
            if (Json.str(st, k).isEmpty() && !Json.str(info, k).isEmpty()) upd.put(k, info.get(k));
        if (Json.lng(st, "words") == 0) upd.put("words", (long) countWords(data));
        lib.markArchived(sid, upd, Util.sha256(data));
        out.bytes = data.length;
        out.chapters = chapters.size();
        report(progress, "done", 100, data.length);
    }

    String fetchCover(String url, File fullDir, String relDir, Cancel cancel) throws FetchError.Cancelled {
        try {
            Http.Response r = http.get(url, cancel, true);
            String ext = Util.imageExt(r.body);
            if (ext.isEmpty()) return "";
            for (String old : new String[]{"cover.jpg", "cover.png", "cover.gif", "cover.webp"})
                if (!old.equals("cover" + ext)) new File(fullDir, old).delete();
            Util.atomicWrite(new File(fullDir, "cover" + ext), r.body);
            return relDir + "/cover" + ext;
        } catch (FetchError.Cancelled c) {
            throw c;
        } catch (IOException e) {
            return "";
        }
    }

    static int countWords(byte[] data) {
        String t = new String(data, Util.UTF8).replaceAll("<[^>]+>", " ").trim();
        return t.isEmpty() ? 0 : t.split("\\s+").length;
    }
}
