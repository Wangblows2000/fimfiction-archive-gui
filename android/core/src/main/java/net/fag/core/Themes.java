package net.fag.core;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

/**
 * fag-theme v1 (docs/THEME_FORMAT.md): built-in themes, validation, .fagtheme import/export and an on-disk store.
 * Image decoding (PNG/JPEG check, GIF to PNG, logo scaling) is delegated to an {@link ImageCheck} so Android can use
 * BitmapFactory while the JVM tests use a header check.
 */
public final class Themes {
    private Themes() { }

    public static final int VERSION = 1;
    public static final long MAX_ASSET = 8L * 1024 * 1024, MAX_PACKAGE = 24L * 1024 * 1024;
    public static final List<String> APP_KEYS = Arrays.asList("top", "top_text", "side", "side_hover", "side_sel", "accent", "accent_text",
            "bg", "panel", "card", "card_head", "text", "muted", "border", "border_soft", "button", "button_text", "link", "link_hover",
            "select", "hover", "input", "danger", "ok", "warn", "progress_bg", "top_input", "shadow");
    public static final List<String> READER_COLOURS = Arrays.asList("bg", "fg", "head", "link", "muted", "rule", "mark", "page_bg", "overlay");

    /** Returns cleaned image bytes (PNG/JPEG; GIF converted to PNG; logos scaled) or null if it does not decode. */
    public interface ImageCheck { byte[] check(String path, byte[] data, boolean isLogo); }

    /** Header-only check used on the JVM: PNG and JPEG pass, everything else is dropped. */
    public static final ImageCheck HEADER_CHECK = new ImageCheck() {
        public byte[] check(String path, byte[] data, boolean isLogo) {
            String ext = Util.imageExt(data);
            return ext.equals(".png") || ext.equals(".jpg") ? data : null;
        }
    };

    public static final Map<String, Object> LIGHT = Json.map(
            "bg", "#ece6db", "panel", "#f8f5ee", "card", "#fdfbf7", "card_head", "#f1ece2", "border", "#d6cdbd", "border_soft", "#e4ddd0",
            "text", "#333333", "muted", "#7d7466", "link", "#3b68af", "link_hover", "#29528f", "accent", "#3b68af", "accent_text", "#ffffff",
            "top", "#3b5480", "top_text", "#f4f1ea", "top_input", "#4d6794", "side", "#e2dacb", "side_hover", "#d6ccba", "side_sel", "#c9d6ea",
            "select", "#dde7f5", "hover", "#f3eee4", "danger", "#b8433b", "ok", "#4b8f3a", "warn", "#c98a1b", "progress_bg", "#e3dccf",
            "input", "#ffffff", "shadow", "#cfc6b5", "button", "#f1ece2", "button_text", "#333333");
    public static final Map<String, Object> DARK = Json.map(
            "bg", "#1f2226", "panel", "#272b30", "card", "#2c3036", "card_head", "#33383f", "border", "#41474f", "border_soft", "#383d44",
            "text", "#e3e0da", "muted", "#9c978d", "link", "#7fa7e6", "link_hover", "#a3c1f0", "accent", "#4f7cc2", "accent_text", "#ffffff",
            "top", "#1b2a42", "top_text", "#eae7e0", "top_input", "#2a3c5a", "side", "#24272c", "side_hover", "#30343a", "side_sel", "#2f4466",
            "select", "#2f4466", "hover", "#32363d", "danger", "#e0675e", "ok", "#7cc36b", "warn", "#e3a948", "progress_bg", "#3a3f46",
            "input", "#1d2024", "shadow", "#15171a", "button", "#33383f", "button_text", "#e3e0da");
    public static final Map<String, Object> READER_LIGHT = Json.map("bg", "#fbfaf7", "fg", "#2b2b2b", "head", "#1f2a3d", "link", "#3b68af",
            "muted", "#7d7466", "rule", "#d6cdbd", "mark", "#fff2a8", "font_family", "serif", "line_height", 1.6, "paragraph_spacing", 0.8,
            "text_width", 720L, "margin", 18L, "indent", false);
    public static final Map<String, Object> READER_DARK = Json.map("bg", "#1b1d20", "fg", "#d6d2ca", "head", "#e8e2d4", "link", "#7fa7e6",
            "muted", "#9c978d", "rule", "#41474f", "mark", "#5a4b1d", "font_family", "serif", "line_height", 1.6, "paragraph_spacing", 0.8,
            "text_width", 720L, "margin", 18L, "indent", false);

    public static List<Map<String, Object>> builtIns() {
        List<Map<String, Object>> out = new ArrayList<>();
        out.add(Json.map("format", "fag-theme", "version", 1L, "id", "fimfiction-light", "name", "Fimfiction Light", "description",
                "The default light theme.", "author", "FAG", "base", "light", "app", new LinkedHashMap<String, Object>(), "reader",
                new LinkedHashMap<String, Object>(), "builtin", true));
        out.add(Json.map("format", "fag-theme", "version", 1L, "id", "fimfiction-dark", "name", "Fimfiction Dark", "description",
                "The default dark theme.", "author", "FAG", "base", "dark", "app", new LinkedHashMap<String, Object>(), "reader",
                new LinkedHashMap<String, Object>(), "builtin", true));
        out.add(Json.map("format", "fag-theme", "version", 1L, "id", "sepia", "name", "Sepia reader", "description",
                "Warm paper colours for reading.", "author", "FAG", "base", "light", "app", new LinkedHashMap<String, Object>(),
                "reader", Json.map("bg", "#f4ecd8", "fg", "#433422", "head", "#3b2c18", "link", "#8a5a2b", "muted", "#7d6a4f",
                        "rule", "#d8c8a8", "mark", "#f1d78a"), "builtin", true));
        return out;
    }

    /** Full app colour map: base + overrides. */
    public static Map<String, Object> appColours(Map<String, Object> theme) {
        Map<String, Object> out = new LinkedHashMap<>("dark".equals(Json.str(theme, "base")) ? DARK : LIGHT);
        Map<String, Object> app = Json.obj(theme, "app");
        if (app != null) for (Map.Entry<String, Object> e : app.entrySet()) if (validColour(e.getValue())) out.put(e.getKey(), norm((String) e.getValue()));
        return out;
    }

    /** Full reader settings: base + overrides. */
    public static Map<String, Object> readerSettings(Map<String, Object> theme) {
        Map<String, Object> out = new LinkedHashMap<>("dark".equals(Json.str(theme, "base")) ? READER_DARK : READER_LIGHT);
        Map<String, Object> r = Json.obj(theme, "reader");
        if (r != null) out.putAll(r);
        if (!out.containsKey("page_bg")) out.put("page_bg", out.get("bg"));
        return out;
    }

    public static boolean validColour(Object v) { return v instanceof String && ((String) v).trim().matches("#?[0-9a-fA-F]{6}|#?[0-9a-fA-F]{3}"); }

    public static String norm(String c) {
        String s = c.trim().toLowerCase(Locale.ROOT);
        if (!s.startsWith("#")) s = "#" + s;
        if (s.length() == 4) s = "#" + s.charAt(1) + s.charAt(1) + s.charAt(2) + s.charAt(2) + s.charAt(3) + s.charAt(3);
        return s;
    }

    public static String slug(String s) {
        String x = s == null ? "" : s.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]+", "-").replaceAll("^-+|-+$", "");
        if (x.length() > 48) x = x.substring(0, 48).replaceAll("-+$", "");
        return x.isEmpty() ? "theme" : x;
    }

    static boolean safeAssetPath(String p) {
        return p != null && p.startsWith("assets/") && Util.safeRelPath(p) && !p.contains(":") && p.length() > 7;
    }

    /** Validate and normalise a theme.json map in place; returns warnings. Throws for fatal problems. */
    public static List<String> validate(Map<String, Object> t) throws IOException {
        List<String> w = new ArrayList<>();
        if (!"fag-theme".equals(Json.str(t, "format"))) throw new IOException("not a fag-theme (format is '" + Json.str(t, "format") + "')");
        if (Json.lng(t, "version") > VERSION) throw new IOException("theme version " + Json.lng(t, "version") + " is newer than this app supports");
        t.put("id", slug(Json.str(t, "id").isEmpty() ? Json.str(t, "name") : Json.str(t, "id")));
        if (Json.str(t, "name").trim().isEmpty()) t.put("name", Json.str(t, "id"));
        if (!"dark".equals(Json.str(t, "base"))) t.put("base", "light");
        for (String sec : new String[]{"app", "reader"}) {
            Map<String, Object> m = Json.obj(t, sec);
            if (m == null) { t.put(sec, new LinkedHashMap<String, Object>()); continue; }
            for (String k : new ArrayList<>(m.keySet())) {
                boolean colour = sec.equals("app") || READER_COLOURS.contains(k);
                if (colour) {
                    if (validColour(m.get(k))) m.put(k, norm((String) m.get(k)));
                    else { m.remove(k); w.add(sec + "." + k + " is not a #rrggbb colour; ignored"); }
                }
            }
            if (sec.equals("reader")) {
                Object img = m.get("bg_image");
                if (img != null && !safeAssetPath(String.valueOf(img))) { m.remove("bg_image"); w.add("reader.bg_image path refused"); }
                for (String k : new String[]{"page_opacity", "bg_opacity", "overlay_opacity"})
                    if (m.containsKey(k)) m.put(k, Math.max(0.0, Math.min(1.0, Json.dbl(m, k))));
            }
        }
        Map<String, Object> logos = Json.obj(t, "logos");
        if (logos != null) for (String k : new ArrayList<>(logos.keySet()))
            if (!safeAssetPath(Json.str(logos, k))) { logos.remove(k); w.add("logos." + k + " path refused"); }
        if (t.get("preview") != null && !safeAssetPath(Json.str(t, "preview"))) { t.remove("preview"); w.add("preview path refused"); }
        t.remove("builtin");
        return w;
    }

    public static class Package {
        public Map<String, Object> theme;
        public final Map<String, byte[]> assets = new LinkedHashMap<>();
        public final List<String> warnings = new ArrayList<>();
    }

    /** Read and check a .fagtheme package; the id is made unique against {@code existingIds} (-2, -3...). */
    public static Package read(InputStream in, Set<String> existingIds, ImageCheck images) throws IOException {
        Package p = new Package();
        Map<String, byte[]> raw = new LinkedHashMap<>();
        long total = 0;
        try (ZipInputStream z = new ZipInputStream(in)) {
            ZipEntry e;
            while ((e = z.getNextEntry()) != null) {
                String name = e.getName();
                if (e.isDirectory()) continue;
                if (!name.equals("theme.json") && !safeAssetPath(name)) { p.warnings.add("ignored file outside assets/: " + name); continue; }
                byte[] data = readCapped(z, MAX_ASSET);
                if (data == null) { p.warnings.add("file larger than 8 MB dropped: " + name); continue; }
                total += data.length;
                if (total > MAX_PACKAGE) throw new IOException("theme package larger than 24 MB");
                raw.put(name, data);
            }
        }
        byte[] tj = raw.get("theme.json");
        if (tj == null) throw new IOException("theme.json missing");
        try { p.theme = Json.parseObject(new String(tj, Util.UTF8)); } catch (IllegalArgumentException ex) { throw new IOException("theme.json is not valid JSON"); }
        p.warnings.addAll(validate(p.theme));
        Set<String> referenced = new TreeSet<>();
        Map<String, Object> logos = Json.obj(p.theme, "logos");
        if (logos != null) for (Object v : logos.values()) referenced.add(String.valueOf(v));
        if (!Json.str(Json.obj(p.theme, "reader"), "bg_image").isEmpty()) referenced.add(Json.str(Json.obj(p.theme, "reader"), "bg_image"));
        if (!Json.str(p.theme, "preview").isEmpty()) referenced.add(Json.str(p.theme, "preview"));
        for (Map.Entry<String, byte[]> e : raw.entrySet()) {
            if (e.getKey().equals("theme.json")) continue;
            boolean logo = logos != null && logos.containsValue(e.getKey());
            byte[] ok = images.check(e.getKey(), e.getValue(), logo);
            if (ok == null) { p.warnings.add("asset does not decode as PNG/JPEG, dropped: " + e.getKey()); continue; }
            String name = e.getKey();
            if (name.toLowerCase(Locale.ROOT).endsWith(".gif") && Util.imageExt(ok).equals(".png")) {
                String png = name.substring(0, name.length() - 4) + ".png";
                renameRef(p.theme, name, png);
                name = png;
            }
            p.assets.put(name, ok);
        }
        for (String r : referenced) if (!p.assets.containsKey(r) && !p.assets.containsKey(r.replaceAll("(?i)\\.gif$", ".png"))) {
            dropRef(p.theme, r);
            p.warnings.add("missing asset ignored: " + r);
        }
        String id = Json.str(p.theme, "id");
        if (existingIds != null && existingIds.contains(id)) {
            int n = 2;
            while (existingIds.contains(id + "-" + n)) n++;
            p.theme.put("id", id + "-" + n);
        }
        return p;
    }

    static byte[] readCapped(InputStream in, long cap) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        byte[] buf = new byte[65536];
        long n = 0;
        int r;
        while ((r = in.read(buf)) > 0) {
            n += r;
            if (n > cap) return null;
            b.write(buf, 0, r);
        }
        return b.toByteArray();
    }

    static void renameRef(Map<String, Object> t, String from, String to) {
        Map<String, Object> logos = Json.obj(t, "logos");
        if (logos != null) for (String k : logos.keySet()) if (from.equals(logos.get(k))) logos.put(k, to);
        Map<String, Object> r = Json.obj(t, "reader");
        if (r != null && from.equals(r.get("bg_image"))) r.put("bg_image", to);
        if (from.equals(t.get("preview"))) t.put("preview", to);
    }

    static void dropRef(Map<String, Object> t, String path) {
        Map<String, Object> logos = Json.obj(t, "logos");
        if (logos != null) for (String k : new ArrayList<>(logos.keySet())) if (path.equals(logos.get(k))) logos.remove(k);
        Map<String, Object> r = Json.obj(t, "reader");
        if (r != null && path.equals(r.get("bg_image"))) r.remove("bg_image");
        if (path.equals(t.get("preview"))) t.remove("preview");
    }

    /** Build a .fagtheme ZIP. */
    public static byte[] write(Map<String, Object> theme, Map<String, byte[]> assets) throws IOException {
        Map<String, Object> t = Json.copy(theme);
        t.remove("builtin");
        t.put("format", "fag-theme");
        t.put("version", (long) VERSION);
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        try (ZipOutputStream z = new ZipOutputStream(b)) {
            z.putNextEntry(new ZipEntry("theme.json"));
            z.write(Json.pretty(t).getBytes(Util.UTF8));
            z.closeEntry();
            if (assets != null) for (Map.Entry<String, byte[]> e : assets.entrySet()) {
                if (!safeAssetPath(e.getKey())) continue;
                z.putNextEntry(new ZipEntry(e.getKey()));
                z.write(e.getValue());
                z.closeEntry();
            }
        }
        return b.toByteArray();
    }

    // ------------------------------------------------------------------ store
    /** Installed themes: dir/&lt;id&gt;/theme.json + assets/. Built-ins are never written. */
    public static class Store {
        public final File dir;

        public Store(File dir) { this.dir = dir; dir.mkdirs(); }

        public List<Map<String, Object>> list() {
            List<Map<String, Object>> out = builtIns();
            File[] ds = dir.listFiles();
            if (ds != null) {
                Arrays.sort(ds);
                for (File d : ds) {
                    File tj = new File(d, "theme.json");
                    if (!tj.isFile()) continue;
                    try { out.add(Json.parseObject(Util.readText(tj))); } catch (Exception ignored) { }
                }
            }
            return out;
        }

        public Set<String> ids() {
            Set<String> s = new TreeSet<>();
            for (Map<String, Object> t : list()) s.add(Json.str(t, "id"));
            return s;
        }

        public Map<String, Object> get(String id) {
            for (Map<String, Object> t : list()) if (Json.str(t, "id").equals(id)) return t;
            return builtIns().get(0);
        }

        public File assetFile(String id, String rel) throws IOException { return Util.inside(new File(dir, slug(id)), rel); }

        public String install(Package p) throws IOException {
            String id = Json.str(p.theme, "id");
            File d = new File(dir, id);
            File tmp = new File(dir, "." + id + ".installing");
            Util.deleteTree(tmp);
            for (Map.Entry<String, byte[]> e : p.assets.entrySet()) Util.atomicWrite(Util.inside(tmp, e.getKey()), e.getValue());
            Util.atomicWrite(new File(tmp, "theme.json"), Json.pretty(p.theme));
            if (d.exists()) { Util.deleteTree(tmp); throw new IOException("theme " + id + " already exists"); }
            if (!tmp.renameTo(d)) throw new IOException("cannot install theme");
            return id;
        }

        public String importPackage(InputStream in, ImageCheck images, List<String> warnings) throws IOException {
            Package p = read(in, ids(), images);
            if (warnings != null) warnings.addAll(p.warnings);
            return install(p);
        }

        /** Save an edited (non-built-in) theme; editing a built-in creates a copy with a new id. */
        public String save(Map<String, Object> theme) throws IOException {
            Map<String, Object> t = Json.copy(theme);
            boolean builtin = Json.bool(t, "builtin");
            validate(t);
            Set<String> builtinIds = new TreeSet<>();
            for (Map<String, Object> b : builtIns()) builtinIds.add(Json.str(b, "id"));
            if (builtin || builtinIds.contains(Json.str(t, "id"))) {
                String base = slug(Json.str(t, "name") + "-custom");
                String id = base;
                int n = 2;
                while (ids().contains(id)) id = base + "-" + n++;
                t.put("id", id);
                if (builtin) t.put("name", Json.str(t, "name") + " (custom)");
            }
            if (Json.str(t, "created").isEmpty()) t.put("created", Util.nowIso());
            Util.atomicWrite(new File(new File(dir, Json.str(t, "id")), "theme.json"), Json.pretty(t));
            return Json.str(t, "id");
        }

        public byte[] export(String id) throws IOException {
            Map<String, Object> t = get(id);
            Map<String, byte[]> assets = new LinkedHashMap<>();
            File ad = new File(new File(dir, slug(id)), "assets");
            File[] fs = ad.listFiles();
            if (fs != null) for (File f : fs) if (f.isFile()) assets.put("assets/" + f.getName(), Util.readBytes(f));
            return write(t, assets);
        }

        public void delete(String id) {
            for (Map<String, Object> b : builtIns()) if (Json.str(b, "id").equals(id)) return;
            Util.deleteTree(new File(dir, slug(id)));
        }
    }

    public static Package read(byte[] data, Set<String> existing, ImageCheck images) throws IOException {
        return read(new ByteArrayInputStream(data), existing, images);
    }
}
