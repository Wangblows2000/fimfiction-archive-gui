package net.fag.core;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Themes inside an exported HTML library: the same files the desktop writes (app/export/themepack.py):
 * <pre>
 *   themes/themes.js   FAG_THEMES + FAG_DEFAULT_THEME      themes/theme.js   bootstrap (from the desktop, synced asset)
 *   themes/&lt;id&gt;.css     colours for the library page and the read.html copies
 *   themes/&lt;id&gt;/bg.*  reader background                  themes/&lt;id&gt;/logo.png   reader logo
 *   themes/packages/&lt;id&gt;.fagtheme   the theme, importable on desktop or Android
 * </pre>
 * The CSS generator is a line-for-line port of themepack.theme_css so both platforms produce the same pages.
 * Unlike the desktop, the background image is copied as-is (opacity and overlay are not baked in).
 */
public final class ThemePack {
    private ThemePack() { }

    /** Where the exporter gets themes from (the app's theme store and the current theme). */
    public interface Source {
        List<Map<String, Object>> list();
        String defaultId();
        File asset(String id, String rel) throws IOException;
        byte[] packageBytes(String id) throws IOException;
    }

    static int[] rgb(String c) {
        String h = Themes.norm(c).substring(1);
        return new int[]{Integer.parseInt(h.substring(0, 2), 16), Integer.parseInt(h.substring(2, 4), 16), Integer.parseInt(h.substring(4, 6), 16)};
    }

    static String mix(String a, String b, double t) {
        int[] x = rgb(a), y = rgb(b);
        return String.format(Locale.ROOT, "#%02x%02x%02x", Math.round(x[0] + (y[0] - x[0]) * t), Math.round(x[1] + (y[1] - x[1]) * t),
                Math.round(x[2] + (y[2] - x[2]) * t));
    }

    static String rgba(String c, double a) {
        int[] x = rgb(c);
        return String.format(Locale.ROOT, "rgba(%d,%d,%d,%.2f)", x[0], x[1], x[2], a);
    }

    private static String num(Map<String, Object> r, String k, double def) {
        Object v = r.get(k);
        double d = v instanceof Number ? ((Number) v).doubleValue() : def;
        return d == Math.rint(d) && !(v instanceof Double) ? String.valueOf((long) d) : String.valueOf(d);
    }

    private static int intOf(Map<String, Object> r, String k, int def) {
        Object v = r.get(k);
        return v instanceof Number ? ((Number) v).intValue() : def;
    }

    /** CSS for one theme; {@code bgFile} is the background's file name inside themes/&lt;id&gt;/ or null. */
    public static String css(Map<String, Object> t, String bgFile, boolean hasLogo) {
        Map<String, Object> c = Themes.appColours(t), r = Themes.readerSettings(t);
        String id = Json.str(t, "id");
        String s;
        String barBorder = mix(Json.str(c, "top"), Json.str(c, "top_text"), 0.35);
        String page = Json.str(r, "page_bg").isEmpty() ? Json.str(r, "bg") : Json.str(r, "page_bg");
        double po = r.containsKey("page_opacity") ? Json.dbl(r, "page_opacity") : 1.0;
        String size = Json.str(r, "bg_size").isEmpty() ? "cover" : Json.str(r, "bg_size");
        String rep = "tile".equals(size) || Json.bool(r, "bg_repeat") ? "repeat" : "no-repeat";
        String cssSize = "tile".equals(size) ? "auto" : size;
        String bp = Json.str(r, "bg_position");
        String pos = "top".equals(bp) ? "center top" : "bottom".equals(bp) ? "center bottom" : "left".equals(bp) ? "left center"
                : "right".equals(bp) ? "right center" : "center center";
        String bgDecl = bgFile != null
                ? "background-color:" + Json.str(r, "bg") + ";background-image:url(" + id + "/" + bgFile + ");background-repeat:" + rep
                  + ";background-position:" + pos + ";background-attachment:fixed;background-size:" + cssSize + ";"
                : "background-color:" + Json.str(r, "bg") + ";";
        String font = (Json.str(r, "font_family").isEmpty() ? "Georgia" : Json.str(r, "font_family")).replace("\"", "");
        String name = (Json.str(t, "name").isEmpty() ? id : Json.str(t, "name")).replace("*/", "");
        StringBuilder o = new StringBuilder();
        o.append("/* FAG theme: ").append(name).append(" */\n");
        o.append("body.lib{background:").append(c.get("bg")).append(";color:").append(c.get("text")).append("}\n");
        o.append("#top{background:").append(c.get("top")).append(";color:").append(c.get("top_text")).append("}#top input,#top select{background:")
                .append(c.get("input")).append(";color:").append(c.get("text")).append(";border:1px solid ").append(c.get("border")).append("}\n");
        o.append("#side{background:").append(c.get("panel")).append(";border-right-color:").append(c.get("border")).append("}#side a{color:")
                .append(c.get("link")).append("}#side a.sel{background:").append(c.get("select")).append("}#side .h{color:").append(c.get("muted")).append("}\n");
        o.append(".card{background:").append(c.get("card")).append(";border-color:").append(c.get("border")).append("}.card .hd{background:")
                .append(c.get("card_head")).append(";border-bottom-color:").append(c.get("border_soft")).append("}.card .hd a{color:").append(c.get("link")).append("}\n");
        o.append(".card .by,.meta,#side .h{color:").append(c.get("muted")).append("}.card img{border-color:").append(c.get("border"))
                .append("}.tag{background:").append(c.get("card_head")).append(";border-color:").append(c.get("border")).append(";color:").append(c.get("text")).append("}\n");
        o.append(".bar{background:").append(c.get("progress_bg")).append("}.bar i{background:").append(c.get("accent")).append("}#list a{color:")
                .append(c.get("link")).append("}\n");
        o.append("#logo{display:inline-block;width:28px;height:28px;vertical-align:middle;margin-right:8px;")
                .append(hasLogo ? "background:url(" + id + "/logo.png) no-repeat center;background-size:contain" : "display:none").append("}\n");
        o.append("#fagbar{background:").append(c.get("top")).append(";color:").append(c.get("top_text")).append(";border-bottom:1px solid ").append(barBorder).append("}\n");
        o.append("#fagbar a,#fagbar button,#fagbar select{color:").append(c.get("top_text")).append(";background:").append(c.get("top"))
                .append(";border:1px solid ").append(barBorder).append("}\n");
        o.append("html.fagstory{").append(bgDecl).append("}\n");
        o.append("html.fagstory body{background:").append(page).append(";background:").append(rgba(page, po)).append(";color:").append(r.get("fg"))
                .append("!important;font-family:\"").append(font).append("\",Georgia,serif;font-size:").append(intOf(r, "font_size", 19))
                .append("px;line-height:").append(num(r, "line_height", 1.6)).append(";max-width:").append(intOf(r, "text_width", 760))
                .append("px;margin:0 auto!important;padding-left:").append(intOf(r, "margin", 40)).append("px!important;padding-right:")
                .append(intOf(r, "margin", 40)).append("px!important;min-height:100%}\n");
        o.append("html.fagstory body a{color:").append(r.get("link")).append("}html.fagstory body h1,html.fagstory body h2,html.fagstory body h3{color:")
                .append(r.get("head")).append("}html.fagstory body hr{border:0;border-top:1px solid ").append(r.get("rule")).append("}\n");
        boolean indent = !r.containsKey("indent") || Json.bool(r, "indent");
        o.append("html.fagstory body img.cover{max-width:300px;height:auto}html.fagstory body p{margin:0 0 ")
                .append(num(r, "paragraph_spacing", 0.9)).append("em 0;text-indent:").append(indent ? "1.6em" : "0").append("}\n");
        o.append("body.legacy{background:").append(c.get("bg")).append(";color:").append(c.get("text")).append("}body.legacy a{color:")
                .append(c.get("link")).append("}body.legacy th{background:").append(c.get("card_head")).append(";color:").append(c.get("text"))
                .append("}body.legacy td{border-color:").append(c.get("border")).append("}\n");
        s = o.toString();
        return s;
    }

    interface Out { void add(byte[] data, String arc) throws IOException; }

    /** Writes the theme files; returns the default theme id. */
    static String write(Source src, ArchiveIO.ReaderAssets reader, Out out) throws IOException {
        List<Map<String, Object>> lst = src.list();
        String def = src.defaultId();
        boolean found = false;
        List<Object> entries = new ArrayList<>();
        for (Map<String, Object> t : lst) {
            String id = Json.str(t, "id");
            if (id.isEmpty() || !Util.safeRelPath(id)) continue;
            if (id.equals(def)) found = true;
            Map<String, Object> r = Themes.readerSettings(t);
            String bgFile = null;
            String bgRel = Json.str(r, "bg_image");
            if (!bgRel.isEmpty()) {
                File f = src.asset(id, bgRel);
                if (f != null && f.isFile()) {
                    String ext = bgRel.toLowerCase(Locale.ROOT).replaceAll("^.*\\.", "");
                    bgFile = "bg." + (ext.matches("png|jpg|jpeg|gif|webp") ? ext : "jpg");
                    out.add(Util.readBytes(f), "themes/" + id + "/" + bgFile);
                }
            }
            boolean hasLogo = false;
            String lg = Json.str(Json.obj(t, "logos"), "reader");
            if (!lg.isEmpty()) {
                File f = src.asset(id, lg);
                if (f != null && f.isFile()) { out.add(Util.readBytes(f), "themes/" + id + "/logo.png"); hasLogo = true; }
            }
            out.add(css(t, bgFile, hasLogo).getBytes(Util.UTF8), "themes/" + id + ".css");
            try {
                byte[] pkg = src.packageBytes(id);
                if (pkg != null) out.add(pkg, "themes/packages/" + id + ".fagtheme");
            } catch (IOException ignored) { /* the theme still works in the reader */ }
            entries.add(Json.map("id", id, "name", Json.str(t, "name").isEmpty() ? id : Json.str(t, "name")));
        }
        if (!found) def = "fimfiction-light";
        String js = "window.FAG_THEMES = " + Json.write(entries) + ";\nwindow.FAG_DEFAULT_THEME = " + Json.write(def) + ";\n";
        out.add(js.getBytes(Util.UTF8), "themes/themes.js");
        out.add(reader.read("themes/theme.js"), "themes/theme.js");
        return def;
    }
}
