package net.fag.core;

import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.jsoup.nodes.Entities;
import org.jsoup.nodes.TextNode;
import org.jsoup.select.Elements;

import java.io.File;
import java.io.IOException;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/** EPUB 3 with an EPUB 2 NCX fallback from an archived story.html (port of app/export/epub.py). */
public final class Epub {
    private Epub() { }

    static final String CSS = "body{font-family:serif;line-height:1.5;margin:0 4%}h1{text-align:center}p{text-indent:1.4em;margin:0 0 .5em}"
            + "p.double,blockquote p{text-indent:0}footer{border-top:1px dashed #999;margin-top:2em;font-size:.9em}";

    static String e(String s) { return Util.esc(s); }

    static String xhtml(String title, String body) {
        return "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<!DOCTYPE html>\n<html xmlns=\"http://www.w3.org/1999/xhtml\" "
                + "xmlns:epub=\"http://www.idpf.org/2007/ops\"><head><meta charset=\"utf-8\"/><title>" + e(title) + "</title>"
                + "<link rel=\"stylesheet\" type=\"text/css\" href=\"style.css\"/></head><body>" + body + "</body></html>";
    }

    static String clean(Element tag) {
        for (Element t : new ArrayList<>(tag.getAllElements())) {
            if (t == tag || t.parent() == null) continue;
            String n = t.tagName();
            if (n.equals("script") || n.equals("iframe") || n.equals("object") || n.equals("embed") || n.equals("form")) { t.remove(); continue; }
            List<String> drop = new ArrayList<>();
            for (org.jsoup.nodes.Attribute a : t.attributes()) if (a.getKey().toLowerCase(Locale.ROOT).startsWith("on") || a.getKey().equals("style")) drop.add(a.getKey());
            for (String a : drop) t.removeAttr(a);
            if (n.equals("img")) t.replaceWith(new TextNode(t.attr("alt")));     // remote images are not embedded
        }
        return tag.html();
    }

    public static void write(Map<String, Object> story, File html, File cover, OutputStream out) throws IOException {
        Document soup = Jsoup.parse(new String(Util.readBytes(html), Util.UTF8));
        soup.outputSettings().syntax(Document.OutputSettings.Syntax.xml).escapeMode(Entities.EscapeMode.xhtml).prettyPrint(false).charset("UTF-8");
        Elements arts = soup.select("article.chapter");
        if (arts.isEmpty()) arts = soup.select("article");
        if (arts.isEmpty()) arts = new Elements(soup.body());
        List<String[]> chapters = new ArrayList<>();
        int i = 0;
        for (Element art : arts) {
            i++;
            Element h = art.selectFirst("h1, h2, h3");
            String title = h != null ? h.text().trim().replaceFirst("^\\d+\\.\\s+", "") : "Chapter " + i;
            chapters.add(new String[]{title, clean(art)});
        }
        long id = Json.lng(story, "id");
        String uid = id > 0 ? "urn:fimfiction:story:" + id : "urn:uuid:" + java.util.UUID.randomUUID();
        String title = Json.str(story, "title").isEmpty() ? "Untitled" : Json.str(story, "title");
        String author = Json.str(story, "author").isEmpty() ? "Unknown" : Json.str(story, "author");
        ZipOutputStream z = new ZipOutputStream(out);
        byte[] mime = "application/epub+zip".getBytes(Util.UTF8);
        ZipEntry me = new ZipEntry("mimetype");
        me.setMethod(ZipEntry.STORED);
        me.setSize(mime.length);
        me.setCompressedSize(mime.length);
        CRC32 crc = new CRC32();
        crc.update(mime);
        me.setCrc(crc.getValue());
        z.putNextEntry(me);
        z.write(mime);
        z.closeEntry();
        put(z, "META-INF/container.xml", "<?xml version=\"1.0\"?><container version=\"1.0\" xmlns=\"urn:oasis:names:tc:opendocument:xmlns:container\">"
                + "<rootfiles><rootfile full-path=\"OEBPS/content.opf\" media-type=\"application/oebps-package+xml\"/></rootfiles></container>");
        put(z, "OEBPS/style.css", CSS);
        StringBuilder manifest = new StringBuilder(), spine = new StringBuilder(), nav = new StringBuilder(), ncx = new StringBuilder();
        String coverItem = "";
        if (cover != null && cover.isFile()) {
            String ext = cover.getName().substring(cover.getName().lastIndexOf('.') + 1).toLowerCase(Locale.ROOT);
            String mt = ext.equals("png") ? "image/png" : ext.equals("gif") ? "image/gif" : ext.equals("webp") ? "image/webp" : "image/jpeg";
            z.putNextEntry(new ZipEntry("OEBPS/cover." + ext));
            z.write(Util.readBytes(cover));
            z.closeEntry();
            manifest.append("<item id=\"cover-img\" href=\"cover.").append(ext).append("\" media-type=\"").append(mt).append("\" properties=\"cover-image\"/>");
            put(z, "OEBPS/cover.xhtml", xhtml(title, "<div style=\"text-align:center\"><img src=\"cover." + ext + "\" alt=\"cover\" style=\"max-width:100%\"/></div>"));
            manifest.append("<item id=\"cover\" href=\"cover.xhtml\" media-type=\"application/xhtml+xml\"/>");
            spine.append("<itemref idref=\"cover\"/>");
            coverItem = "<meta name=\"cover\" content=\"cover-img\"/>";
        }
        put(z, "OEBPS/title.xhtml", xhtml(title, "<h1>" + e(title) + "</h1><p style=\"text-align:center\">by " + e(author) + "</p><p>"
                + e(Json.str(story, "description")) + "</p><p>" + e(Json.str(story, "url")) + "</p>"));
        manifest.append("<item id=\"title\" href=\"title.xhtml\" media-type=\"application/xhtml+xml\"/>");
        spine.append("<itemref idref=\"title\"/>");
        for (int k = 0; k < chapters.size(); k++) {
            int n = k + 1;
            String f = String.format(Locale.ROOT, "ch%04d.xhtml", n);
            put(z, "OEBPS/" + f, xhtml(chapters.get(k)[0], chapters.get(k)[1]));
            manifest.append("<item id=\"ch").append(n).append("\" href=\"").append(f).append("\" media-type=\"application/xhtml+xml\"/>");
            spine.append("<itemref idref=\"ch").append(n).append("\"/>");
            nav.append("<li><a href=\"").append(f).append("\">").append(e(chapters.get(k)[0])).append("</a></li>");
            ncx.append("<navPoint id=\"n").append(n).append("\" playOrder=\"").append(n).append("\"><navLabel><text>").append(e(chapters.get(k)[0]))
                    .append("</text></navLabel><content src=\"").append(f).append("\"/></navPoint>");
        }
        put(z, "OEBPS/nav.xhtml", xhtml("Contents", "<nav epub:type=\"toc\"><h1>Contents</h1><ol>" + nav + "</ol></nav>"));
        put(z, "OEBPS/toc.ncx", "<?xml version=\"1.0\" encoding=\"utf-8\"?><ncx xmlns=\"http://www.daisy.org/z3986/2005/ncx/\" version=\"2005-1\"><head>"
                + "<meta name=\"dtb:uid\" content=\"" + e(uid) + "\"/></head><docTitle><text>" + e(title) + "</text></docTitle><navMap>" + ncx + "</navMap></ncx>");
        StringBuilder subjects = new StringBuilder();
        for (String t : Json.strs(story, "tags")) subjects.append("<dc:subject>").append(e(t)).append("</dc:subject>");
        String opf = "<?xml version=\"1.0\" encoding=\"utf-8\"?><package xmlns=\"http://www.idpf.org/2007/opf\" version=\"3.0\" unique-identifier=\"uid\">"
                + "<metadata xmlns:dc=\"http://purl.org/dc/elements/1.1/\"><dc:identifier id=\"uid\">" + e(uid) + "</dc:identifier><dc:title>" + e(title)
                + "</dc:title><dc:creator>" + e(author) + "</dc:creator><dc:language>en</dc:language><dc:description>" + e(Json.str(story, "description"))
                + "</dc:description><dc:source>" + e(Json.str(story, "url")) + "</dc:source>" + subjects + coverItem
                + "<meta property=\"dcterms:modified\">2000-01-01T00:00:00Z</meta></metadata><manifest>"
                + "<item id=\"nav\" href=\"nav.xhtml\" media-type=\"application/xhtml+xml\" properties=\"nav\"/>"
                + "<item id=\"ncx\" href=\"toc.ncx\" media-type=\"application/x-dtbncx+xml\"/>"
                + "<item id=\"css\" href=\"style.css\" media-type=\"text/css\"/>" + manifest + "</manifest><spine toc=\"ncx\">" + spine + "</spine></package>";
        put(z, "OEBPS/content.opf", opf);
        z.finish();
        z.flush();
    }

    static void put(ZipOutputStream z, String name, String text) throws IOException {
        z.putNextEntry(new ZipEntry(name));
        z.write(text.getBytes(Util.UTF8));
        z.closeEntry();
    }

    /** One EPUB, or a ZIP holding one EPUB per story when several are selected. */
    public static void writeMany(LibraryStore lib, List<Long> ids, OutputStream out, ArchiveIO.Progress progress, Cancel cancel) throws IOException {
        if (ids.size() == 1) {
            Map<String, Object> st = lib.story(ids.get(0));
            write(st, lib.file(Json.str(st, "html_path")), Json.str(st, "cover_path").isEmpty() ? null : lib.file(Json.str(st, "cover_path")), out);
            out.close();
            return;
        }
        ZipOutputStream z = new ZipOutputStream(out);
        java.util.Set<String> used = new java.util.HashSet<>();
        int n = 0;
        for (long id : ids) {
            if (cancel != null) cancel.check();
            Map<String, Object> st = lib.story(id);
            if (st == null || !lib.isArchived(id)) continue;
            String name = Util.safeName(Json.str(st, "title") + " - " + Json.str(st, "author"));
            if (!used.add(name)) name = name + " (" + id + ")";
            z.putNextEntry(new ZipEntry(name + ".epub"));
            java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream();
            write(st, lib.file(Json.str(st, "html_path")), Json.str(st, "cover_path").isEmpty() ? null : lib.file(Json.str(st, "cover_path")), b);
            z.write(b.toByteArray());
            z.closeEntry();
            if (progress != null) progress.update(++n, ids.size(), Json.str(st, "title"));
        }
        z.close();
    }
}
