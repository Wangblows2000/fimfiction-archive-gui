package net.fag.core;

import java.io.File;
import java.io.FileOutputStream;
import java.util.Map;

/**
 * Command-line driver for the archiver core (used by the JVM tests, e.g. the kill-and-resume test, and to build demo
 * archives). Usage:
 * <pre>
 *   Cli &lt;library dir&gt; &lt;base url&gt; &lt;delay ms&gt; submit &lt;url&gt; [none|all|new]
 *   Cli &lt;library dir&gt; &lt;base url&gt; &lt;delay ms&gt; resume
 *   Cli &lt;library dir&gt; &lt;base url&gt; &lt;delay ms&gt; export &lt;out.fagz&gt;
 * </pre>
 */
public final class Cli {
    private Cli() { }

    public static void main(String[] a) throws Exception {
        File root = new File(a[0]);
        LibraryStore lib = new LibraryStore(root);
        Settings s = new Settings(new File(lib.privDir, "settings.json"));
        s.put("base_url", a[1]).put("fimfetch_url", a[1]).put("request_delay_ms", Long.parseLong(a[2])).put("retry_base_ms", 50L).save();
        Http http = new Http(s, new Http.MemoryJar(new File(lib.privDir, "cookies.json")));
        Archiver arch = new Archiver(lib, http, s);
        String cmd = a[3];
        if (cmd.equals("export")) {
            try (FileOutputStream o = new FileOutputStream(a[4])) {
                Map<String, Object> man = ArchiveIO.writeArchive(lib, ArchiveIO.select(lib, "all", null), o, null, "cli", null, null);
                System.out.println("exported " + Json.lng(Json.obj(man, "counts"), "stories") + " stories");
            }
            return;
        }
        if (cmd.equals("submit")) arch.submit(a[4], a.length > 5 ? a[5] : "all");
        arch.start();
        // wait for the queued index job to queue its downloads, then for the queue to drain
        while (!arch.waitIdle(500)) { }
        Thread.sleep(300);
        while (!arch.waitIdle(500)) { }
        arch.shutdown();
        System.out.println("idle: archived=" + lib.archivedIds().size() + " counts=" + arch.counts());
    }
}
