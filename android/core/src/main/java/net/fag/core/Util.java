package net.fag.core;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.Charset;
import java.security.MessageDigest;
import java.text.Normalizer;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/** File helpers shared by the archiver: atomic writes, hashing, safe names. Only APIs available on Android 21. */
public final class Util {
    public static final Charset UTF8 = Charset.forName("UTF-8");

    private Util() { }

    public static String nowIso() {
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.ROOT);
        return f.format(new Date());
    }

    public static String isoUtc(long epochSeconds) {
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.ROOT);
        f.setTimeZone(TimeZone.getTimeZone("UTC"));
        return f.format(new Date(epochSeconds * 1000L));
    }

    public static byte[] readBytes(File f) throws IOException {
        try (InputStream in = new FileInputStream(f)) { return readAll(in, Long.MAX_VALUE); }
    }

    public static String readText(File f) throws IOException { return new String(readBytes(f), UTF8); }

    /** Read a stream fully, refusing more than {@code limit} bytes. */
    public static byte[] readAll(InputStream in, long limit) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        byte[] buf = new byte[65536];
        long n = 0;
        int r;
        while ((r = in.read(buf)) > 0) {
            n += r;
            if (n > limit) throw new IOException("data larger than " + limit + " bytes");
            b.write(buf, 0, r);
        }
        return b.toByteArray();
    }

    public static long copy(InputStream in, OutputStream out) throws IOException {
        byte[] buf = new byte[65536];
        long n = 0;
        int r;
        while ((r = in.read(buf)) > 0) { out.write(buf, 0, r); n += r; }
        return n;
    }

    /** Write to a temp file in the same directory, fsync, then rename over the target (atomic on one volume). */
    public static void atomicWrite(File target, byte[] data) throws IOException {
        File dir = target.getAbsoluteFile().getParentFile();
        if (dir != null && !dir.isDirectory() && !dir.mkdirs() && !dir.isDirectory()) throw new IOException("cannot create " + dir);
        File tmp = new File(dir, "." + target.getName() + "." + Thread.currentThread().getId() + ".tmp");
        try {
            try (FileOutputStream o = new FileOutputStream(tmp)) {
                o.write(data);
                o.flush();
                o.getFD().sync();
            }
            if (!tmp.renameTo(target)) {
                // some file systems refuse rename-over; fall back to delete + rename (still never a partial target)
                File bak = new File(dir, "." + target.getName() + ".old");
                bak.delete();
                if (target.exists() && !target.renameTo(bak)) throw new IOException("cannot replace " + target);
                if (!tmp.renameTo(target)) { bak.renameTo(target); throw new IOException("cannot rename " + tmp); }
                bak.delete();
            }
        } finally {
            if (tmp.exists()) tmp.delete();
        }
    }

    public static void atomicWrite(File target, String text) throws IOException { atomicWrite(target, text.getBytes(UTF8)); }

    public static String hex(byte[] d) {
        StringBuilder b = new StringBuilder(d.length * 2);
        for (byte x : d) b.append(Character.forDigit((x >> 4) & 15, 16)).append(Character.forDigit(x & 15, 16));
        return b.toString();
    }

    public static MessageDigest digest(String alg) {
        try { return MessageDigest.getInstance(alg); } catch (Exception e) { throw new IllegalStateException(e); }
    }

    public static String sha1(String s) { return hex(digest("SHA-1").digest(s.getBytes(UTF8))); }

    public static String sha256(byte[] d) { return hex(digest("SHA-256").digest(d)); }

    public static String sha256(File f) throws IOException {
        MessageDigest md = digest("SHA-256");
        try (InputStream in = new FileInputStream(f)) {
            byte[] buf = new byte[1 << 16];
            int r;
            while ((r = in.read(buf)) > 0) md.update(buf, 0, r);
        }
        return hex(md.digest());
    }

    public static void deleteTree(File f) {
        if (f == null) return;
        File[] c = f.listFiles();
        if (c != null) for (File x : c) deleteTree(x);
        f.delete();
    }

    public static long treeSize(File f) {
        if (f == null || !f.exists()) return 0;
        if (f.isFile()) return f.length();
        long n = 0;
        File[] c = f.listFiles();
        if (c != null) for (File x : c) n += treeSize(x);
        return n;
    }

    /** A file/directory name that is valid on FAT/exFAT/NTFS and ext4 (the same rules as the desktop app). */
    public static String safeName(String name) {
        String n = name == null ? "" : Normalizer.normalize(name, Normalizer.Form.NFC);
        n = n.replaceAll("[\\\\/:*?\"<>|\\x00-\\x1f]", "_").replaceAll("\\s+", " ").trim();
        while (n.endsWith(".") || n.endsWith(" ")) n = n.substring(0, n.length() - 1);
        if (n.isEmpty()) n = "Story";
        String up = n.toUpperCase(Locale.ROOT);
        if (up.matches("(CON|PRN|AUX|NUL|COM\\d|LPT\\d)(\\..*)?")) n = "_" + n;
        if (n.length() > 80) n = n.substring(0, 80).trim();
        return n;
    }

    /** True when {@code rel} is a safe relative archive path (no absolute paths, '..', drive letters or backslashes). */
    public static boolean safeRelPath(String rel) {
        if (rel == null || rel.isEmpty() || rel.length() > 1024) return false;
        if (rel.startsWith("/") || rel.startsWith("\\") || rel.contains("\\") || rel.contains("\u0000")) return false;
        if (rel.matches("^[A-Za-z]:.*")) return false;
        for (String part : rel.split("/")) if (part.equals("..") || part.equals(".")) return false;
        return true;
    }

    /** Resolve {@code rel} below {@code root}, refusing anything that escapes it (zip-slip guard). */
    public static File inside(File root, String rel) throws IOException {
        if (!safeRelPath(rel)) throw new IOException("unsafe path in archive: " + rel);
        File f = new File(root, rel);
        String r = root.getCanonicalPath() + File.separator;
        if (!f.getCanonicalPath().startsWith(r)) throw new IOException("path escapes the archive: " + rel);
        return f;
    }

    public static String imageExt(byte[] b) {
        if (b.length >= 8 && (b[0] & 0xff) == 0x89 && b[1] == 'P' && b[2] == 'N' && b[3] == 'G') return ".png";
        if (b.length >= 4 && b[0] == 'G' && b[1] == 'I' && b[2] == 'F' && b[3] == '8') return ".gif";
        if (b.length >= 12 && b[8] == 'W' && b[9] == 'E' && b[10] == 'B' && b[11] == 'P') return ".webp";
        if (b.length >= 3 && (b[0] & 0xff) == 0xff && (b[1] & 0xff) == 0xd8 && (b[2] & 0xff) == 0xff) return ".jpg";
        return "";
    }

    public static String esc(String s) {
        if (s == null) return "";
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;");
    }

    public static String join(Iterable<?> items, String sep) {
        StringBuilder b = new StringBuilder();
        for (Object o : items) {
            if (b.length() > 0) b.append(sep);
            b.append(o);
        }
        return b.toString();
    }

    public static String formatBytes(long n) {
        if (n < 1024) return n + " B";
        if (n < 1024 * 1024) return String.format(Locale.ROOT, "%.1f KB", n / 1024.0);
        if (n < 1024L * 1024 * 1024) return String.format(Locale.ROOT, "%.1f MB", n / 1048576.0);
        return String.format(Locale.ROOT, "%.2f GB", n / 1073741824.0);
    }
}
