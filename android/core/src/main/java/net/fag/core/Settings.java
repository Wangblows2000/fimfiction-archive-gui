package net.fag.core;

import java.io.File;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Archiver settings, stored as JSON next to the library (atomic writes). */
public class Settings {
    public static final String APP_VERSION = "2.0.2";
    private final File file;
    private final Map<String, Object> m;

    public Settings(File file) {
        this.file = file;
        Map<String, Object> loaded = null;
        if (file != null && file.isFile()) {
            try { loaded = Json.parseObject(Util.readText(file)); } catch (Exception ignored) { }
        }
        m = loaded != null ? loaded : new LinkedHashMap<String, Object>();
    }

    public static Map<String, Object> defaults() {
        return Json.map(
                "base_url", "https://www.fimfiction.net",
                "request_delay_ms", 1000L,
                "retry_count", 3L,
                "retry_base_ms", 1000L,
                "timeout_ms", 60000L,
                "view_mature", true,
                "fetch_story_page", true,
                "download_covers", true,
                "skip_existing", true,
                "fallback_fimfetch", true,
                "fimfetch_url", "https://fimfetch.net",
                "tag_blacklist_enabled", false,
                "tag_blacklist", new ArrayList<Object>());
    }

    public synchronized Object get(String k) {
        if (m.containsKey(k)) return m.get(k);
        return defaults().get(k);
    }

    public synchronized String getString(String k, String def) {
        Object v = get(k);
        return v == null ? def : String.valueOf(v);
    }

    public synchronized long getLong(String k, long def) {
        Object v = get(k);
        if (v instanceof Number) return ((Number) v).longValue();
        try { return v == null ? def : Long.parseLong(String.valueOf(v)); } catch (NumberFormatException e) { return def; }
    }

    public synchronized boolean getBool(String k, boolean def) {
        Object v = get(k);
        if (v instanceof Boolean) return (Boolean) v;
        if (v instanceof Number) return ((Number) v).longValue() != 0;
        return v == null ? def : "true".equals(String.valueOf(v));
    }

    public synchronized List<String> getList(String k) {
        List<String> out = new ArrayList<>();
        Object v = get(k);
        if (v instanceof List) for (Object o : (List<?>) v) if (o != null && !String.valueOf(o).trim().isEmpty()) out.add(String.valueOf(o).trim());
        return out;
    }

    public synchronized Settings put(String k, Object v) {
        m.put(k, v);
        return this;
    }

    public synchronized void save() {
        if (file == null) return;
        try { Util.atomicWrite(file, Json.pretty(m)); } catch (Exception ignored) { }
    }
}
