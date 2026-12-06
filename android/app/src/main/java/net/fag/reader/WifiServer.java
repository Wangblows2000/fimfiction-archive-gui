package net.fag.reader;

import net.fag.core.ArchiveIO;
import net.fag.core.Cancel;
import net.fag.core.LibraryStore;
import net.fag.core.Util;

import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.ServerSocket;
import java.net.Socket;
import java.security.SecureRandom;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Opt-in local Wi-Fi transfer. A tiny HTTP server that only runs while the Wi-Fi transfer screen is open. Every URL
 * contains a random 128-bit token, so other devices on the network cannot use it without the address shown on screen.
 * It offers the library as a .fagz download and accepts .fagz/.zip/.fagtheme uploads (merged/imported like a file
 * opened on the phone). Plain HTTP on the local network: the token keeps strangers out but traffic is not encrypted.
 */
final class WifiServer {
    interface Log { void line(String s); }

    final App app;
    final String token;
    private ServerSocket ss;
    private Thread acceptor;
    private final ExecutorService pool = Executors.newFixedThreadPool(2);
    private volatile boolean running;
    final Log log;

    WifiServer(App app, Log log) {
        this.app = app;
        this.log = log;
        byte[] b = new byte[16];
        new SecureRandom().nextBytes(b);
        token = Util.hex(b);
    }

    int start() throws IOException {
        ss = new ServerSocket(0, 8);
        running = true;
        acceptor = new Thread(new Runnable() {
            public void run() {
                while (running) {
                    try {
                        final Socket s = ss.accept();
                        s.setSoTimeout(60000);
                        pool.execute(new Runnable() { public void run() { handle(s); } });
                    } catch (IOException e) {
                        if (!running) return;
                    }
                }
            }
        }, "fag-wifi");
        acceptor.start();
        return ss.getLocalPort();
    }

    void stop() {
        running = false;
        try { if (ss != null) ss.close(); } catch (IOException ignored) { }
        pool.shutdownNow();
    }

    /** Site-local IPv4 address of this device (Wi-Fi or hotspot), or null. */
    static String localAddress() {
        try {
            for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) continue;
                for (InetAddress ad : Collections.list(ni.getInetAddresses()))
                    if (ad instanceof Inet4Address && ad.isSiteLocalAddress()) return ad.getHostAddress();
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    // ------------------------------------------------------------------ http
    void handle(Socket s) {
        try (Socket sock = s; InputStream in = sock.getInputStream(); OutputStream out = new BufferedOutputStream(sock.getOutputStream(), 1 << 16)) {
            String head = readHead(in);
            if (head == null) return;
            String[] lines = head.split("\r\n");
            String[] req = lines[0].split(" ");
            if (req.length < 2) { simple(out, 400, "Bad request"); return; }
            Map<String, String> h = new LinkedHashMap<>();
            for (int i = 1; i < lines.length; i++) {
                int c = lines[i].indexOf(':');
                if (c > 0) h.put(lines[i].substring(0, c).trim().toLowerCase(Locale.ROOT), lines[i].substring(c + 1).trim());
            }
            String method = req[0], path = req[1];
            String base = "/" + token + "/";
            if (!path.startsWith(base)) {
                Thread.sleep(300);           // slow down guessing; the token is 128 bits anyway
                simple(out, 404, "Not found");
                return;
            }
            String rest = path.substring(base.length());
            if ("GET".equals(method) && rest.isEmpty()) { page(out, null); return; }
            if ("GET".equals(method) && rest.startsWith("library.fagz")) { archive(out); return; }
            if ("POST".equals(method) && rest.startsWith("upload")) { upload(in, out, h); return; }
            simple(out, 404, "Not found");
        } catch (Exception e) {
            if (log != null) log.line("Connection error: " + e.getMessage());
        }
    }

    static String readHead(InputStream in) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        int state = 0, c;
        while ((c = in.read()) >= 0) {
            b.write(c);
            if (b.size() > 16384) return null;
            state = (c == '\r' && (state == 0 || state == 2)) ? state + 1 : (c == '\n' && (state == 1 || state == 3)) ? state + 1 : 0;
            if (state == 4) return new String(b.toByteArray(), "ISO-8859-1");
        }
        return null;
    }

    static void simple(OutputStream out, int code, String msg) throws IOException {
        byte[] body = msg.getBytes("UTF-8");
        out.write(("HTTP/1.1 " + code + " " + msg + "\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: " + body.length
                + "\r\nConnection: close\r\n\r\n").getBytes("ISO-8859-1"));
        out.write(body);
        out.flush();
    }

    void page(OutputStream out, String message) throws IOException {
        LibraryStore lib = app.lib;
        int n = lib.archivedIds().size();
        String html = "<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
                + "<title>FAG Wi-Fi transfer</title><style>body{font:16px sans-serif;max-width:40em;margin:2em auto;padding:0 1em;background:#ece6db;color:#333}"
                + "a.b,button{display:inline-block;background:#3b68af;color:#fff;padding:.7em 1.2em;border-radius:6px;text-decoration:none;border:0;font-size:16px}"
                + ".card{background:#fdfbf7;border:1px solid #d6cdbd;border-radius:8px;padding:1em;margin:1em 0}.msg{background:#e7f2df;padding:1em;border-radius:6px}</style></head><body>"
                + "<h1>FAG on your phone</h1>"
                + (message == null ? "" : "<p class=msg>" + Util.esc(message).replace("\n", "<br>") + "</p>")
                + "<div class=card><h2>Download the library</h2><p>" + n + " downloaded stories. The archive is built while it downloads; keep the "
                + "Wi-Fi transfer screen open on the phone.</p><p><a class=b href='library.fagz'>Download library.fagz</a></p></div>"
                + "<div class=card><h2>Send to the phone</h2><p>A .fagz / .zip archive is merged into the phone's library (stories already there are kept). "
                + "A .fagtheme file is installed as a theme.</p><form method=post action='upload' enctype='multipart/form-data'>"
                + "<input type=file name=file accept='.fagz,.zip,.fagtheme' required> <button>Upload</button></form></div></body></html>";
        byte[] body = html.getBytes("UTF-8");
        out.write(("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nContent-Length: " + body.length
                + "\r\nConnection: close\r\n\r\n").getBytes("ISO-8859-1"));
        out.write(body);
        out.flush();
    }

    void archive(OutputStream out) throws IOException {
        if (log != null) log.line("Sending library.fagz…");
        out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/zip\r\nContent-Disposition: attachment; filename=\"library.fagz\"\r\n"
                + "Cache-Control: no-store\r\nConnection: close\r\n\r\n").getBytes("ISO-8859-1"));
        ArchiveIO.Selection sel = ArchiveIO.select(app.lib, "all", null);
        Cancel cancel = new Cancel();
        ArchiveIO.writeArchive(app.lib, sel, out, null, "Sent over Wi-Fi from FAG for Android", null, cancel);
        out.flush();
        if (log != null) log.line("Sent library.fagz (" + sel.storyIds.size() + " stories)");
    }

    void upload(InputStream in, OutputStream out, Map<String, String> h) throws Exception {
        String ct = h.get("content-type");
        String len = h.get("content-length");
        if (ct == null || !ct.contains("boundary=") || len == null) { simple(out, 400, "Expected a multipart upload with Content-Length"); return; }
        String boundary = ct.substring(ct.indexOf("boundary=") + 9).replace("\"", "").trim();
        int semi = boundary.indexOf(';');
        if (semi >= 0) boundary = boundary.substring(0, semi);
        long total = Long.parseLong(len.trim());
        File dir = new File(app.lib.privDir, "tmp");
        dir.mkdirs();
        if (total <= 0 || total > dir.getUsableSpace() - ArchiveIO.SPACE_MARGIN) { simple(out, 413, "Not enough free space on the phone"); return; }
        File raw = new File(dir, "wifi-raw-" + System.currentTimeMillis());
        File part = new File(dir, "wifi-upload-" + System.currentTimeMillis());
        String msg;
        try {
            if (log != null) log.line("Receiving " + Util.formatBytes(total) + "…");
            try (OutputStream o = new FileOutputStream(raw)) {
                byte[] buf = new byte[1 << 16];
                long left = total;
                while (left > 0) {
                    int r = in.read(buf, 0, (int) Math.min(buf.length, left));
                    if (r < 0) throw new IOException("upload interrupted");
                    o.write(buf, 0, r);
                    left -= r;
                }
            }
            extractFirstPart(raw, part, boundary);
            msg = MainActivity.importFile(app, part);
            if (msg.startsWith("theme:")) {
                app.prefs.edit().putString("theme", msg.substring(6).split(" ")[0]).apply();
                msg = "Theme installed and selected: " + msg.substring(6) + ". Reopen the app screen to see it.";
            }
            app.lib.saveAndNotifyQuietly();
        } catch (Exception e) {
            msg = "Upload failed: " + e.getMessage();
        } finally {
            raw.delete();
            part.delete();
        }
        if (log != null) log.line(msg);
        page(out, msg);
    }

    /** Copy the body of the first multipart part (the file) from {@code raw} to {@code dst}. */
    static void extractFirstPart(File raw, File dst, String boundary) throws IOException {
        byte[] delim = ("\r\n--" + boundary).getBytes("ISO-8859-1");
        try (RandomAccessFile f = new RandomAccessFile(raw, "r")) {
            long n = f.length();
            byte[] head = new byte[(int) Math.min(n, 16384)];
            f.readFully(head);
            int start = -1;
            for (int i = 0; i + 3 < head.length; i++)
                if (head[i] == '\r' && head[i + 1] == '\n' && head[i + 2] == '\r' && head[i + 3] == '\n') { start = i + 4; break; }
            if (start < 0) throw new IOException("malformed upload");
            int tailLen = (int) Math.min(n, delim.length + 512);
            byte[] tail = new byte[tailLen];
            f.seek(n - tailLen);
            f.readFully(tail);
            int at = -1;
            for (int i = tailLen - delim.length; i >= 0; i--) {
                boolean m = true;
                for (int k = 0; k < delim.length && m; k++) m = tail[i + k] == delim[k];
                if (m) { at = i; break; }
            }
            if (at < 0) throw new IOException("malformed upload (no closing boundary)");
            long end = n - tailLen + at;
            if (end < start) throw new IOException("empty upload");
            f.seek(start);
            try (OutputStream o = new FileOutputStream(dst)) {
                byte[] buf = new byte[1 << 16];
                long left = end - start;
                while (left > 0) {
                    int r = f.read(buf, 0, (int) Math.min(buf.length, left));
                    if (r < 0) break;
                    o.write(buf, 0, r);
                    left -= r;
                }
            }
        }
    }
}
