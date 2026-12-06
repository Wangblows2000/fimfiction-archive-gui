package net.fag.core;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Persistent archiving queue (port of app/downloader/manager.py, single worker).
 *
 * <p>State lives in {@code .fag/jobs.json}, rewritten atomically on every transition. Index jobs always run before
 * downloads, and a job only queues downloads after its index completed ("index fully before any download"). After the
 * process is killed the queue is reloaded: jobs and downloads that were running go back to "queued", and an index job
 * resumes from its saved cursor.</p>
 *
 * <p>Tag blacklist: disabled by default. Excluded stories stay visible in the index result (with the matching tags)
 * and can be queued anyway with an override. Nothing here ever deletes an archived file.</p>
 */
public class Archiver {
    public interface Listener {
        void changed();

        void needsBrowser(String url, String code);
    }

    public static final String Q = "queued", RUN = "running", INDEXED = "indexed", DONE = "done", FAILED = "failed",
            CANCELLED = "cancelled", SKIPPED = "skipped", EXCLUDED = "excluded";

    public final LibraryStore lib;
    public final Http http;
    public final Settings settings;
    public final Indexer indexer;
    public final Downloader downloader;
    private final File file;
    private final List<Map<String, Object>> jobs = new ArrayList<>();
    private final List<Map<String, Object>> downloads = new ArrayList<>();
    private final List<Listener> listeners = new CopyOnWriteArrayList<>();
    private boolean paused;
    private long nextId = 1;
    private Thread worker;
    private volatile boolean shutdown;
    private Cancel current;
    private Object currentKey;
    private volatile boolean pauseRequested;
    /** Live progress of the running item: phase, percent, bytes, message. */
    public volatile Map<String, Object> live = new LinkedHashMap<>();

    public Archiver(LibraryStore lib, Http http, Settings settings) {
        this.lib = lib;
        this.http = http;
        this.settings = settings;
        this.indexer = new Indexer(lib, http);
        this.downloader = new Downloader(lib, http, settings);
        this.file = new File(lib.privDir, "jobs.json");
        load();
    }

    public void addListener(Listener l) { listeners.add(l); }

    public void removeListener(Listener l) { listeners.remove(l); }

    private void fire() { for (Listener l : listeners) try { l.changed(); } catch (RuntimeException ignored) { } }

    // ----------------------------------------------------------- persistence
    private synchronized void load() {
        if (!file.isFile()) return;
        try {
            Map<String, Object> j = Json.parseObject(Util.readText(file));
            paused = Json.bool(j, "paused");
            nextId = Math.max(1, Json.lng(j, "next_id"));
            jobs.addAll(Json.objs(j, "jobs"));
            downloads.addAll(Json.objs(j, "downloads"));
        } catch (Exception e) {
            File bad = new File(lib.privDir, "jobs.json.damaged-" + System.currentTimeMillis());
            file.renameTo(bad);
        }
        // recovery after a crash / kill: whatever was running goes back to the queue
        for (Map<String, Object> jb : jobs) if (RUN.equals(Json.str(jb, "state"))) jb.put("state", Q);
        for (Map<String, Object> d : downloads) if (RUN.equals(Json.str(d, "state"))) d.put("state", Q);
        save();
    }

    private synchronized void save() {
        Map<String, Object> j = Json.map("format", "fag-android-queue", "version", 1L, "paused", paused, "next_id", nextId,
                "jobs", new ArrayList<Object>(jobs), "downloads", new ArrayList<Object>(downloads));
        try { Util.atomicWrite(file, Json.write(j)); } catch (IOException ignored) { }
    }

    // -------------------------------------------------------------- queries
    public synchronized List<Map<String, Object>> jobs() {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> j : jobs) out.add(Json.copy(j));
        return out;
    }

    public synchronized Map<String, Object> job(long id) {
        Map<String, Object> j = findJob(id);
        return j == null ? null : Json.copy(j);
    }

    public synchronized List<Map<String, Object>> downloads() {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> d : downloads) out.add(Json.copy(d));
        return out;
    }

    public synchronized boolean isPaused() { return paused; }

    /** True while there is queued or running work. */
    public synchronized boolean hasWork() {
        for (Map<String, Object> j : jobs) if (Q.equals(Json.str(j, "state")) || RUN.equals(Json.str(j, "state"))) return true;
        for (Map<String, Object> d : downloads) if (Q.equals(Json.str(d, "state")) || RUN.equals(Json.str(d, "state"))) return true;
        return false;
    }

    public synchronized Map<String, Integer> counts() {
        Map<String, Integer> c = new LinkedHashMap<>();
        for (Map<String, Object> d : downloads) {
            String s = Json.str(d, "state");
            Integer n = c.get(s);
            c.put(s, n == null ? 1 : n + 1);
        }
        return c;
    }

    private Map<String, Object> findJob(long id) {
        for (Map<String, Object> j : jobs) if (Json.lng(j, "id") == id) return j;
        return null;
    }

    private Map<String, Object> findDownload(long sid) {
        for (Map<String, Object> d : downloads) if (Json.lng(d, "sid") == sid) return d;
        return null;
    }

    // ---------------------------------------------------------------- submit
    /**
     * Add a URL (story, author, group, group folder, bookshelf/listing) or a bare story id.
     * {@code then}: "none" (index only, user picks what to download), "all" or "new" (queue after a complete index).
     * Returns the job id, or -1 for an unrecognised URL.
     */
    public synchronized long submit(String url, String then) {
        Parser.Kind k = Parser.classifyUrl(url);
        String u = url.trim();
        if (!u.matches("(?i)^https?://.*") && !"story".equals(k.kind)) u = http.baseUrl() + "/" + u.replaceFirst("^/+", "");
        if ("unknown".equals(k.kind)) return -1;
        long id = nextId++;
        Map<String, Object> j = Json.map("id", id, "kind", k.kind, "url", u, "target_id", k.id, "group_id", k.groupId,
                "state", Q, "error", "", "then", then == null ? "none" : then, "created", Util.nowIso(), "title", "",
                "cursor", null, "result", null, "pages", 0L, "found", 0L);
        if ("story".equals(k.kind)) {
            j.put("state", DONE);
            j.put("title", "Story " + k.id);
            List<Object> ids = new ArrayList<>();
            ids.add(k.id);
            j.put("result", Json.map("story_ids", ids, "excluded", new LinkedHashMap<String, Object>()));
            jobs.add(j);
            enqueueLocked(k.id, false, false, id);
        } else {
            jobs.add(j);
        }
        save();
        wake();
        fire();
        return id;
    }

    /** Queue stories found by an indexed job. mode: "all", "new" or "selected" (with {@code selected}). */
    public synchronized int queueFromJob(long jobId, String mode, Collection<Long> selected, Collection<Long> override) {
        Map<String, Object> j = findJob(jobId);
        if (j == null || Json.obj(j, "result") == null) return 0;
        Map<String, Object> res = Json.obj(j, "result");
        Map<String, Object> excl = Json.obj(res, "excluded");
        Set<Long> ov = override == null ? new HashSet<Long>() : new HashSet<>(override);
        int n = 0;
        for (long sid : Json.longs(res, "story_ids")) {
            if ("selected".equals(mode) && (selected == null || !selected.contains(sid))) continue;
            if ("new".equals(mode) && lib.isArchived(sid)) continue;
            boolean isExcluded = excl != null && excl.containsKey(String.valueOf(sid));
            if (isExcluded && !ov.contains(sid)) {
                Map<String, Object> d = upsertDownload(sid, jobId);
                d.put("state", EXCLUDED);
                d.put("error", "Excluded by tag blacklist: " + Util.join(Json.strs(excl, String.valueOf(sid)), ", "));
                continue;
            }
            if (enqueueLocked(sid, false, ov.contains(sid), jobId)) n++;
        }
        j.put("state", DONE);
        j.put("queued", (long) n);
        save();
        wake();
        fire();
        return n;
    }

    /** Queue arbitrary story ids (e.g. "download new stories of this folder"). */
    public synchronized int queueStories(Collection<Long> ids, boolean onlyNew, Collection<Long> override) {
        int n = 0;
        for (long sid : ids) {
            if (onlyNew && lib.isArchived(sid)) continue;
            boolean ov = override != null && override.contains(sid);
            List<String> hit = ov ? new ArrayList<String>() : blacklistHits(sid);
            if (!hit.isEmpty()) {
                Map<String, Object> d = upsertDownload(sid, 0);
                d.put("state", EXCLUDED);
                d.put("error", "Excluded by tag blacklist: " + Util.join(hit, ", "));
                continue;
            }
            if (enqueueLocked(sid, false, ov, 0)) n++;
        }
        save();
        wake();
        fire();
        return n;
    }

    private Map<String, Object> upsertDownload(long sid, long jobId) {
        Map<String, Object> d = findDownload(sid);
        if (d == null) {
            d = Json.map("sid", sid, "state", Q, "error", "", "attempts", 0L, "force", false, "override", false, "job", jobId,
                    "title", Json.str(lib.story(sid), "title"), "author", Json.str(lib.story(sid), "author"));
            downloads.add(d);
        }
        return d;
    }

    private boolean enqueueLocked(long sid, boolean force, boolean override, long jobId) {
        Map<String, Object> d = findDownload(sid);
        if (d != null && (Q.equals(Json.str(d, "state")) || RUN.equals(Json.str(d, "state")))) return false;
        d = upsertDownload(sid, jobId);
        if (!force && settings.getBool("skip_existing", true) && lib.isArchived(sid)) {
            d.put("state", SKIPPED);
            d.put("error", "already archived");
            return false;
        }
        d.put("state", Q);
        d.put("error", "");
        d.put("force", force);
        d.put("override", override || Json.bool(d, "override"));
        d.put("attempts", 0L);
        if (jobId > 0) d.put("job", jobId);
        lib.setState(sid, Q, null);
        return true;
    }

    public List<String> blacklistHits(long sid) {
        List<String> out = new ArrayList<>();
        if (!settings.getBool("tag_blacklist_enabled", false)) return out;
        Set<String> bl = new HashSet<>();
        for (String t : settings.getList("tag_blacklist")) bl.add(t.toLowerCase(Locale.ROOT));
        Map<String, Object> st = lib.story(sid);
        for (String t : Json.strs(st, "tags")) if (bl.contains(t.toLowerCase(Locale.ROOT))) out.add(t);
        return out;
    }

    // ------------------------------------------------------------- controls
    public synchronized void pause() {
        paused = true;
        pauseRequested = true;
        if (current != null) current.cancel();
        save();
        fire();
    }

    public synchronized void resume() {
        paused = false;
        pauseRequested = false;
        save();
        wake();
        fire();
    }

    public synchronized void cancelDownload(long sid) {
        Map<String, Object> d = findDownload(sid);
        if (d == null) return;
        String s = Json.str(d, "state");
        if (Q.equals(s)) { d.put("state", CANCELLED); d.put("error", "Cancelled"); lib.setState(sid, CANCELLED, null); }
        if (RUN.equals(s) && current != null && Long.valueOf(sid).equals(currentKey)) current.cancel();
        save();
        fire();
    }

    public synchronized void cancelJob(long id) {
        Map<String, Object> j = findJob(id);
        if (j == null) return;
        String s = Json.str(j, "state");
        if (Q.equals(s)) j.put("state", CANCELLED);
        if (RUN.equals(s) && current != null && ("job" + id).equals(currentKey)) current.cancel();
        for (Map<String, Object> d : downloads)
            if (Json.lng(d, "job") == id && Q.equals(Json.str(d, "state"))) { d.put("state", CANCELLED); d.put("error", "Cancelled"); }
        save();
        fire();
    }

    public synchronized void cancelAll() {
        for (Map<String, Object> j : jobs) if (Q.equals(Json.str(j, "state"))) j.put("state", CANCELLED);
        for (Map<String, Object> d : downloads) if (Q.equals(Json.str(d, "state"))) { d.put("state", CANCELLED); d.put("error", "Cancelled"); }
        if (current != null) current.cancel();
        save();
        fire();
    }

    public synchronized boolean retry(long sid) {
        Map<String, Object> d = findDownload(sid);
        boolean ok = enqueueLocked(sid, false, d != null && Json.bool(d, "override"), d == null ? 0 : Json.lng(d, "job"));
        save();
        wake();
        fire();
        return ok;
    }

    /** Download an archived story again (the old copy is kept under versions/ until the new one verifies). */
    public synchronized boolean redownload(long sid) {
        boolean ok = enqueueLocked(sid, true, true, 0);
        save();
        wake();
        fire();
        return ok;
    }

    /** Re-queue a failed/cancelled index job (resumes from its cursor). */
    public synchronized void retryJob(long id) {
        Map<String, Object> j = findJob(id);
        if (j == null) return;
        String s = Json.str(j, "state");
        if (FAILED.equals(s) || CANCELLED.equals(s)) { j.put("state", Q); j.put("error", ""); }
        save();
        wake();
        fire();
    }

    public synchronized int retryFailed() {
        int n = 0;
        for (Map<String, Object> d : new ArrayList<>(downloads)) {
            String s = Json.str(d, "state");
            if (FAILED.equals(s) || CANCELLED.equals(s)) n += enqueueLocked(Json.lng(d, "sid"), false, Json.bool(d, "override"), Json.lng(d, "job")) ? 1 : 0;
        }
        for (Map<String, Object> j : jobs) if (FAILED.equals(Json.str(j, "state"))) { j.put("state", Q); n++; }
        save();
        wake();
        fire();
        return n;
    }

    public synchronized void clearFinished() {
        for (int i = downloads.size() - 1; i >= 0; i--) {
            String s = Json.str(downloads.get(i), "state");
            if (DONE.equals(s) || SKIPPED.equals(s) || CANCELLED.equals(s)) downloads.remove(i);
        }
        for (int i = jobs.size() - 1; i >= 0; i--) {
            String s = Json.str(jobs.get(i), "state");
            if (DONE.equals(s) || CANCELLED.equals(s)) jobs.remove(i);
        }
        save();
        fire();
    }

    // --------------------------------------------------------------- worker
    public synchronized void start() {
        shutdown = false;
        if (worker != null && worker.isAlive()) return;
        worker = new Thread(new Runnable() { public void run() { loop(); } }, "fag-archiver");
        worker.setDaemon(true);
        worker.start();
    }

    public void shutdown() {
        synchronized (this) {
            shutdown = true;
            if (current != null) current.cancel();
            notifyAll();
        }
        Thread w = worker;
        if (w != null) try { w.join(10000); } catch (InterruptedException ignored) { }
    }

    private synchronized void wake() { notifyAll(); }

    /** Block until there is no queued work (or the timeout passes). For tests and the command-line tool. */
    public boolean waitIdle(long timeoutMs) throws InterruptedException {
        long end = System.currentTimeMillis() + timeoutMs;
        while (System.currentTimeMillis() < end) {
            synchronized (this) {
                if (!hasWork() && current == null) return true;
                wait(200);
            }
        }
        return false;
    }

    private void loop() {
        while (true) {
            Map<String, Object> job = null, dl = null;
            Cancel token;
            synchronized (this) {
                while (!shutdown) {
                    if (!paused) {
                        job = nextJob();
                        if (job == null) dl = nextDownload();
                        if (job != null || dl != null) break;
                    }
                    notifyAll();
                    try { wait(1000); } catch (InterruptedException e) { return; }
                }
                if (shutdown) return;
                token = new Cancel();
                current = token;
                if (job != null) { job.put("state", RUN); currentKey = "job" + Json.lng(job, "id"); }
                else { dl.put("state", RUN); currentKey = Json.lng(dl, "sid"); lib.setState(Json.lng(dl, "sid"), RUN, null); }
                save();
            }
            fire();
            try {
                if (job != null) runJob(job, token); else runDownload(dl, token);
            } catch (RuntimeException e) {
                synchronized (this) {
                    Map<String, Object> x = job != null ? job : dl;
                    x.put("state", FAILED);
                    x.put("error", "Internal error: " + e);
                }
            } finally {
                synchronized (this) {
                    current = null;
                    currentKey = null;
                    live = new LinkedHashMap<>();
                    save();
                    notifyAll();
                }
                fire();
            }
        }
    }

    private Map<String, Object> nextJob() {
        for (Map<String, Object> j : jobs) if (Q.equals(Json.str(j, "state"))) return j;
        return null;
    }

    private Map<String, Object> nextDownload() {
        for (Map<String, Object> d : downloads) if (Q.equals(Json.str(d, "state"))) return d;
        return null;
    }

    private void setLive(Object... kv) {
        Map<String, Object> m = new LinkedHashMap<>(live);
        for (int i = 0; i + 1 < kv.length; i += 2) m.put((String) kv[i], kv[i + 1]);
        live = m;
        fire();
    }

    /** What happens to an item interrupted by pause/shutdown: back to the queue. */
    private boolean requeueOnStop() { return pauseRequested || shutdown; }

    private void runJob(final Map<String, Object> job, Cancel cancel) {
        final long id = Json.lng(job, "id");
        String kind = Json.str(job, "kind"), url = Json.str(job, "url");
        Indexer.Cursor cursor = new Indexer.Cursor() {
            public Map<String, Object> load() { synchronized (Archiver.this) { return Json.copy(Json.obj(job, "cursor")); } }

            public void save(Map<String, Object> c) { synchronized (Archiver.this) { job.put("cursor", c); Archiver.this.save(); } }
        };
        Indexer.Progress prog = new Indexer.Progress() {
            public void update(String msg, int pages, int found) {
                synchronized (Archiver.this) { job.put("pages", (long) pages); job.put("found", (long) found); }
                setLive("kind", "index", "job", id, "message", msg, "pages", pages, "found", found);
            }
        };
        setLive("kind", "index", "job", id, "message", "Indexing " + url, "pages", 0, "found", 0);
        try {
            Indexer.Result r;
            if ("author".equals(kind)) r = indexer.indexAuthor(url, cancel, cursor, prog);
            else if ("group".equals(kind)) r = indexer.indexGroup(url, 0, null, cancel, cursor, prog);
            else if ("group_folder".equals(kind)) r = indexer.indexGroup(http.baseUrl() + "/group/" + Json.lng(job, "group_id"), Json.lng(job, "target_id"), url, cancel, cursor, prog);
            else r = indexer.indexListing(url, cancel, cursor, prog, null, "fimfiction", null, null, -1);
            Map<String, Object> excluded = new LinkedHashMap<>();
            for (long sid : r.storyIds) {
                List<String> hit = blacklistHits(sid);
                if (!hit.isEmpty()) excluded.put(String.valueOf(sid), new ArrayList<Object>(hit));
            }
            synchronized (this) {
                job.put("result", Json.map("story_ids", new ArrayList<Object>(r.storyIds), "excluded", excluded,
                        "folder_ids", new ArrayList<Object>(r.folderIds), "folder_id", r.folderId, "group_id", r.groupId,
                        "author_id", r.authorId, "failed_folders", new ArrayList<Object>(r.failedFolders), "complete", r.complete));
                job.put("title", r.title);
                job.put("found", (long) r.storyIds.size());
                job.put("state", INDEXED);
                job.put("error", r.complete ? "" : "Not downloaded: " + r.failedFolders.size() + " folder(s) could not be indexed. Index again to resume.");
                String then = Json.str(job, "then");
                if (r.complete && ("all".equals(then) || "new".equals(then))) queueFromJob(id, then, null, null);
                save();
            }
            lib.fire();
        } catch (FetchError.Cancelled c) {
            synchronized (this) { job.put("state", requeueOnStop() ? Q : CANCELLED); }
        } catch (FetchError e) {
            synchronized (this) {
                job.put("state", FAILED);
                job.put("error", e.userMessage());
                job.put("code", e.code);
            }
            if (e.needsBrowser()) for (Listener l : listeners) l.needsBrowser(url, e.code);
        } catch (IOException e) {
            synchronized (this) { job.put("state", FAILED); job.put("error", "Storage error: " + e.getMessage()); }
        }
    }

    private void runDownload(final Map<String, Object> d, Cancel cancel) {
        final long sid = Json.lng(d, "sid");
        int retries = (int) Math.max(0, settings.getLong("retry_count", 3));
        int attempt = 0;
        Downloader.Blacklist bl = Json.bool(d, "override") ? null : new Downloader.Blacklist() {
            public List<String> hits(long s) { return blacklistHits(s); }
        };
        while (true) {
            try {
                setLive("kind", "download", "sid", sid, "phase", "starting", "percent", 0.0, "bytes", 0L,
                        "title", Json.str(lib.story(sid), "title"));
                Downloader.Outcome o = downloader.download(sid, cancel, new Downloader.Progress() {
                    public void update(String phase, double pct, long bytes) {
                        setLive("phase", phase, "percent", pct, "bytes", bytes, "title", Json.str(lib.story(sid), "title"));
                    }
                }, Json.bool(d, "force"), attempt >= retries, bl);
                synchronized (this) {
                    d.put("state", o.skipped ? SKIPPED : DONE);
                    d.put("error", o.skipped ? "already archived" : "fimfetch".equals(o.source) ? "archived (from fimfetch.net)" : "");
                    d.put("title", Json.str(lib.story(sid), "title"));
                    d.put("author", Json.str(lib.story(sid), "author"));
                    d.put("bytes", o.bytes);
                }
                lib.fire();
                return;
            } catch (FetchError.Cancelled c) {
                synchronized (this) {
                    boolean requeue = requeueOnStop();
                    d.put("state", requeue ? Q : CANCELLED);
                    d.put("error", requeue ? "" : "Cancelled");
                    lib.setState(sid, requeue ? Q : CANCELLED, null);
                }
                return;
            } catch (FetchError e) {
                if ("excluded".equals(e.code)) {
                    synchronized (this) { d.put("state", EXCLUDED); d.put("error", e.userMessage()); lib.setState(sid, EXCLUDED, e.userMessage()); }
                    return;
                }
                if (e.retryable() && attempt < retries) {
                    attempt++;
                    long wait = Math.min(60000, (1L << attempt) * settings.getLong("retry_base_ms", 1000) * ("rate_limited".equals(e.code) ? 5 : 1));
                    if (e.retryAfter > 0) wait = Math.max(wait, e.retryAfter * 1000);
                    synchronized (this) { d.put("attempts", (long) attempt); d.put("error", e.userMessage()); }
                    setLive("phase", "retry " + attempt + "/" + retries + " in " + (wait / 1000) + "s");
                    try {
                        cancel.sleep(wait);
                    } catch (FetchError.Cancelled c) {
                        synchronized (this) { boolean rq = requeueOnStop(); d.put("state", rq ? Q : CANCELLED); d.put("error", rq ? "" : "Cancelled"); }
                        return;
                    }
                    continue;
                }
                synchronized (this) {
                    d.put("state", FAILED);
                    d.put("error", e.userMessage());
                    d.put("code", e.code);
                    lib.setState(sid, FAILED, e.userMessage());
                }
                try { lib.save(); } catch (IOException ignored) { }
                if (e.needsBrowser()) for (Listener l : listeners) l.needsBrowser(http.baseUrl() + "/story/" + sid, e.code);
                return;
            } catch (IOException e) {
                synchronized (this) {
                    d.put("state", FAILED);
                    d.put("error", "Storage error: " + e.getMessage());
                    lib.setState(sid, FAILED, e.getMessage());
                }
                return;
            }
        }
    }
}
