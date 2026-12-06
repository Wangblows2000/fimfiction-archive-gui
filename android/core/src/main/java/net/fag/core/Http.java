package net.fag.core;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import javax.net.ssl.SSLException;

/**
 * HTTP client on {@link HttpURLConnection} (port of the desktop app/downloader/http.py).
 *
 * <ul>
 * <li>TLS: the platform's default certificate and host-name validation is used unchanged. Nothing here installs a
 * trust manager or host-name verifier.</li>
 * <li>Redirects are followed manually (max 10) and only to http/https URLs.</li>
 * <li>A global delay between requests (shared by every thread), retries with exponential backoff, and HTTP 429
 * handling that honours Retry-After.</li>
 * <li>Cloudflare challenges, firewall blocks and login pages are reported as {@link FetchError}s with the codes
 * "challenge", "blocked" and "login_required" - never as success.</li>
 * <li>Cookies come from a pluggable {@link CookieJar}: on Android it is backed by the WebView CookieManager, so a
 * check or login the user completed in the in-app browser is reused by the archiver.</li>
 * </ul>
 */
public class Http {
    public interface CookieJar {
        /** Value for the Cookie header for this URL, or null. */
        String cookieHeader(String url);

        /** Store one Set-Cookie header received from {@code url}. */
        void store(String url, String setCookie);
    }

    public interface Progress { void bytes(long n, long expected); }

    public static class Response {
        public byte[] body;
        public String finalUrl, contentType;
        public int status;

        public String text() {
            Matcher m = Pattern.compile("charset=([\\w-]+)").matcher(contentType == null ? "" : contentType);
            try { return new String(body, m.find() ? m.group(1) : "UTF-8"); } catch (Exception e) { return new String(body, Util.UTF8); }
        }
    }

    public static class Result {
        public long written, expected = -1;
        public String contentType = "", finalUrl = "";
    }

    public final Settings settings;
    public CookieJar cookies;
    private final Object rateLock = new Object();
    private long nextAt;
    /** Listener called when a page needs the user's attention in a browser (challenge / login). */
    public volatile Listener listener;

    public interface Listener { void needsBrowser(String url, String code); }

    public Http(Settings settings, CookieJar jar) {
        this.settings = settings;
        this.cookies = jar != null ? jar : new MemoryJar(null);
    }

    public String baseUrl() {
        String b = settings.getString("base_url", "https://www.fimfiction.net");
        while (b.endsWith("/")) b = b.substring(0, b.length() - 1);
        return b;
    }

    public String domain() {
        try { return new URL(baseUrl()).getHost(); } catch (Exception e) { return "www.fimfiction.net"; }
    }

    /**
     * Set to the WebView's user agent on Android: a Cloudflare clearance cookie obtained in the in-app browser is only
     * valid together with the browser's user agent.
     */
    public volatile String userAgentOverride;

    public String userAgent() {
        String o = userAgentOverride;
        return o != null && !o.isEmpty() ? o : "FAG-Android/" + Settings.APP_VERSION + " (personal offline archiver)";
    }

    // ------------------------------------------------------------- limiter
    void waitTurn(Cancel cancel) throws FetchError.Cancelled {
        long delay = Math.max(0, settings.getLong("request_delay_ms", 1000));
        long at;
        synchronized (rateLock) {
            long now = System.currentTimeMillis();
            at = Math.max(now, nextAt);
            nextAt = at + delay;
        }
        long left = at - System.currentTimeMillis();
        if (left > 0) Cancel.sleep(cancel, left);
    }

    // ------------------------------------------------------------- requests
    private boolean isMainHost(String url) {
        try {
            String h = new URL(url).getHost();
            return h == null || h.isEmpty() || h.equalsIgnoreCase(domain());
        } catch (Exception e) {
            return false;
        }
    }

    private HttpURLConnection open(String url, Cancel cancel, List<String> chain) throws IOException {
        String cur = url;
        for (int hop = 0; hop < 10; hop++) {
            if (cancel != null) cancel.check();
            URL u = new URL(cur);
            String proto = u.getProtocol().toLowerCase(Locale.ROOT);
            if (!proto.equals("http") && !proto.equals("https")) throw new FetchError("invalid", "refusing non-HTTP URL " + cur);
            HttpURLConnection c = (HttpURLConnection) u.openConnection();
            c.setInstanceFollowRedirects(false);
            int timeout = (int) settings.getLong("timeout_ms", 60000);
            c.setConnectTimeout(Math.min(20000, timeout));
            c.setReadTimeout(timeout);
            c.setRequestProperty("User-Agent", userAgent());
            c.setRequestProperty("Accept-Language", "en-US,en;q=0.8");
            c.setRequestProperty("Accept-Encoding", "identity");      // exact lengths for validation
            String ck = cookieHeader(cur);
            if (ck != null && !ck.isEmpty()) c.setRequestProperty("Cookie", ck);
            int st;
            try {
                st = c.getResponseCode();
            } catch (SSLException e) {
                c.disconnect();
                throw new FetchError("network", "TLS/certificate error: " + e.getMessage());
            } catch (SocketTimeoutException e) {
                c.disconnect();
                throw new FetchError("timeout", cur);
            } catch (IOException e) {
                c.disconnect();
                throw new FetchError("network", e.getMessage() == null ? e.toString() : e.getMessage());
            }
            storeCookies(cur, c);
            chain.add(cur);
            if (st == 301 || st == 302 || st == 303 || st == 307 || st == 308) {
                String loc = c.getHeaderField("Location");
                c.disconnect();
                if (loc == null) throw new FetchError("server_error", "redirect without Location", st);
                cur = new URL(new URL(cur), loc).toString();
                continue;
            }
            return c;
        }
        throw new FetchError("network", "too many redirects for " + url);
    }

    private String cookieHeader(String url) {
        StringBuilder b = new StringBuilder();
        String jar = cookies == null ? null : cookies.cookieHeader(url);
        if (jar != null) b.append(jar);
        if (settings.getBool("view_mature", true) && isMainHost(url) && (jar == null || !jar.contains("view_mature="))) {
            if (b.length() > 0) b.append("; ");
            b.append("view_mature=true");
        }
        return b.toString();
    }

    private void storeCookies(String url, HttpURLConnection c) {
        if (cookies == null) return;
        Map<String, List<String>> h = c.getHeaderFields();
        if (h == null) return;
        for (Map.Entry<String, List<String>> e : h.entrySet()) {
            if (e.getKey() != null && e.getKey().equalsIgnoreCase("Set-Cookie") && e.getValue() != null)
                for (String v : e.getValue()) cookies.store(url, v);
        }
    }

    private void classify(int status, String text, String finalUrl, HttpURLConnection c) throws FetchError {
        String problem = Parser.detectProblemPage(text, status);
        if (problem == null && finalUrl.matches("(?i)^https?://[^/]+/(login|signin)([/?#].*)?$")) problem = "login_required";
        if (problem != null) {
            FetchError e = new FetchError(problem, "(HTTP " + status + ", " + finalUrl + ")", status);
            if ("rate_limited".equals(problem) && c != null) e.retryAfter = parseRetryAfter(c.getHeaderField("Retry-After"));
            if (e.needsBrowser() && isMainHost(finalUrl) && listener != null) listener.needsBrowser(finalUrl, problem);
            throw e;
        }
        if (status >= 400) throw new FetchError(status >= 500 ? "server_error" : "forbidden", "(HTTP " + status + ")", status);
    }

    static long parseRetryAfter(String v) {
        if (v == null) return 0;
        try { return Math.max(0, Math.min(3600, Long.parseLong(v.trim()))); } catch (NumberFormatException e) { return 30; }
    }

    /** One request, no retries. Returns the whole body (max 64 MB). */
    public Response getOnce(String url, Cancel cancel, boolean binary) throws FetchError {
        waitTurn(cancel);
        List<String> chain = new ArrayList<>();
        HttpURLConnection c = null;
        try {
            c = open(url, cancel, chain);
            int st = c.getResponseCode();
            InputStream in = st >= 400 ? c.getErrorStream() : c.getInputStream();
            byte[] body = in == null ? new byte[0] : readLimited(in, 64L << 20, cancel);
            Response r = new Response();
            r.body = body;
            r.status = st;
            r.finalUrl = chain.get(chain.size() - 1);
            r.contentType = c.getContentType() == null ? "" : c.getContentType();
            String text = binary && st < 400 ? "" : r.text();
            classify(st, text, r.finalUrl, c);
            return r;
        } catch (FetchError e) {
            throw e;
        } catch (SocketTimeoutException e) {
            throw new FetchError("timeout", url);
        } catch (IOException e) {
            throw new FetchError("network", e.getMessage() == null ? e.toString() : e.getMessage());
        } finally {
            if (c != null) c.disconnect();
        }
    }

    private static byte[] readLimited(InputStream in, long limit, Cancel cancel) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        byte[] buf = new byte[65536];
        long n = 0;
        int r;
        try {
            while ((r = in.read(buf)) > 0) {
                if (cancel != null) cancel.check();
                n += r;
                if (n > limit) throw new FetchError("invalid", "response larger than " + limit + " bytes");
                b.write(buf, 0, r);
            }
        } finally {
            in.close();
        }
        return b.toByteArray();
    }

    /** GET with retries and backoff for transient errors (network, 5xx, 429 with Retry-After). */
    public Response get(String url, Cancel cancel, boolean binary) throws FetchError {
        int retries = (int) Math.max(0, settings.getLong("retry_count", 3));
        for (int attempt = 0; ; attempt++) {
            try {
                return getOnce(url, cancel, binary);
            } catch (FetchError e) {
                if (!e.retryable() || attempt >= retries) throw e;
                Cancel.sleep(cancel, backoffMs(e, attempt));
            }
        }
    }

    long backoffMs(FetchError e, int attempt) {
        long base = settings.getLong("retry_base_ms", 1000);
        if ("rate_limited".equals(e.code)) return Math.max(e.retryAfter * 1000, base * 5 * (1L << attempt));
        return Math.min(60000, base * (1L << attempt));
    }

    public String getText(String url, Cancel cancel, String[] finalOut) throws FetchError {
        Response r = get(url, cancel, false);
        if (finalOut != null) finalOut[0] = r.finalUrl;
        return r.text();
    }

    /** Stream a response into {@code out}; detects truncation, challenge and login pages served with HTTP 200. */
    public Result download(String url, OutputStream out, Progress progress, Cancel cancel) throws FetchError {
        waitTurn(cancel);
        List<String> chain = new ArrayList<>();
        HttpURLConnection c = null;
        try {
            c = open(url, cancel, chain);
            int st = c.getResponseCode();
            Result res = new Result();
            res.finalUrl = chain.get(chain.size() - 1);
            res.contentType = c.getContentType() == null ? "" : c.getContentType();
            if (st >= 400) {
                InputStream es = c.getErrorStream();
                byte[] b = es == null ? new byte[0] : readLimited(es, 1 << 20, cancel);
                classify(st, new String(b, Util.UTF8), res.finalUrl, c);
            }
            String enc = c.getHeaderField("Content-Encoding");
            boolean encoded = enc != null && !enc.trim().isEmpty() && !enc.trim().equalsIgnoreCase("identity");
            String cl = c.getHeaderField("Content-Length");
            if (cl != null && cl.trim().matches("\\d+") && !encoded) res.expected = Long.parseLong(cl.trim());
            ByteArrayOutputStream first = new ByteArrayOutputStream();
            InputStream in = c.getInputStream();
            byte[] buf = new byte[65536];
            int r;
            try {
                while ((r = in.read(buf)) > 0) {
                    if (cancel != null) cancel.check();
                    if (first.size() < 20000) first.write(buf, 0, Math.min(r, 20000 - first.size()));
                    out.write(buf, 0, r);
                    res.written += r;
                    if (progress != null) progress.bytes(res.written, res.expected);
                }
            } catch (SocketTimeoutException e) {
                throw new FetchError("timeout", url);
            } catch (FetchError e) {
                throw e;
            } catch (IOException e) {
                throw new FetchError("incomplete", "incomplete download: the connection closed before the whole file arrived"
                        + (res.expected >= 0 ? " (expected " + res.expected + " bytes)" : ""));
            } finally {
                try { in.close(); } catch (IOException ignored) { }
            }
            classify(st, new String(first.toByteArray(), Util.UTF8), res.finalUrl, c);
            return res;
        } catch (FetchError e) {
            throw e;
        } catch (IOException e) {
            throw new FetchError("network", e.getMessage() == null ? e.toString() : e.getMessage());
        } finally {
            if (c != null) c.disconnect();
        }
    }

    // ------------------------------------------------------------- cookie jars
    /** In-memory cookie jar, optionally persisted as JSON (used on the JVM and as a fallback). */
    public static class MemoryJar implements CookieJar {
        private final Map<String, Map<String, String>> byHost = new LinkedHashMap<>();
        private final File file;

        public MemoryJar(File file) {
            this.file = file;
            if (file != null && file.isFile()) {
                try {
                    Map<String, Object> m = Json.parseObject(Util.readText(file));
                    for (Map.Entry<String, Object> e : m.entrySet()) {
                        Map<String, String> c = new LinkedHashMap<>();
                        Map<String, Object> v = Json.obj(m, e.getKey());
                        if (v != null) for (Map.Entry<String, Object> x : v.entrySet()) c.put(x.getKey(), String.valueOf(x.getValue()));
                        byHost.put(e.getKey(), c);
                    }
                } catch (Exception ignored) {
                }
            }
        }

        static String host(String url) {
            try { return new URL(url).getHost().toLowerCase(Locale.ROOT); } catch (Exception e) { return ""; }
        }

        public synchronized String cookieHeader(String url) {
            String h = host(url);
            StringBuilder b = new StringBuilder();
            for (Map.Entry<String, Map<String, String>> e : byHost.entrySet()) {
                String d = e.getKey();
                if (h.equals(d) || h.endsWith("." + d)) {
                    for (Map.Entry<String, String> c : e.getValue().entrySet()) {
                        if (b.length() > 0) b.append("; ");
                        b.append(c.getKey()).append('=').append(c.getValue());
                    }
                }
            }
            return b.toString();
        }

        public synchronized void store(String url, String setCookie) {
            String[] parts = setCookie.split(";");
            int eq = parts[0].indexOf('=');
            if (eq <= 0) return;
            String name = parts[0].substring(0, eq).trim(), value = parts[0].substring(eq + 1).trim();
            String dom = host(url);
            boolean delete = false;
            for (int k = 1; k < parts.length; k++) {
                String p = parts[k].trim().toLowerCase(Locale.ROOT);
                if (p.startsWith("domain=")) {
                    String d = p.substring(7).replaceFirst("^\\.", "");
                    if (dom.equals(d) || dom.endsWith("." + d)) dom = d;      // never accept a cookie for a foreign domain
                }
                if (p.startsWith("max-age=0") || p.startsWith("expires=thu, 01 jan 1970")) delete = true;
            }
            Map<String, String> m = byHost.get(dom);
            if (m == null) { m = new LinkedHashMap<>(); byHost.put(dom, m); }
            if (delete) m.remove(name); else m.put(name, value);
            save();
        }

        public synchronized void clear() { byHost.clear(); save(); }

        private void save() {
            if (file == null) return;
            try { Util.atomicWrite(file, Json.write(byHost)); } catch (IOException ignored) { }
        }
    }
}
