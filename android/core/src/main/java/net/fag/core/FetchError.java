package net.fag.core;

import java.io.IOException;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;

/** A classified network/validation failure (same codes as the desktop app's FetchError). */
public class FetchError extends IOException {
    public static final Set<String> RETRYABLE = new HashSet<>(Arrays.asList(
            "network", "server_error", "rate_limited", "incomplete", "invalid", "timeout"));
    static final Map<String, String> MESSAGES = new HashMap<>();
    static {
        MESSAGES.put("challenge", "Fimfiction asked for a browser check (Cloudflare). Open the page in the in-app browser and complete it.");
        MESSAGES.put("login_required", "This page requires you to be logged in. Log in with the in-app browser.");
        MESSAGES.put("forbidden", "Access denied by the server (HTTP 403).");
        MESSAGES.put("not_found", "Not found (HTTP 404) - it may have been deleted or unpublished.");
        MESSAGES.put("unavailable", "Story is not available.");
        MESSAGES.put("mature_gate", "Mature content is hidden. Enable mature content in Settings and log in.");
        MESSAGES.put("rate_limited", "Rate limited by server (HTTP 429).");
        MESSAGES.put("server_error", "Server error.");
        MESSAGES.put("network", "Network error.");
        MESSAGES.put("timeout", "Request timed out.");
        MESSAGES.put("incomplete", "Incomplete download.");
        MESSAGES.put("invalid", "Downloaded file failed validation.");
        MESSAGES.put("cancelled", "Cancelled.");
        MESSAGES.put("excluded", "Excluded by tag blacklist.");
        MESSAGES.put("blocked", "Request was blocked by the website firewall.");
        MESSAGES.put("storage", "Not enough free storage space.");
    }

    public final String code;
    public final int status;
    public final String detail;
    /** Seconds the server asked us to wait (Retry-After), or 0. */
    public long retryAfter;

    public FetchError(String code, String detail) { this(code, detail, 0); }

    public FetchError(String code, String detail, int status) {
        super(detail == null || detail.isEmpty() ? message(code) : detail);
        this.code = code;
        this.detail = detail == null ? "" : detail;
        this.status = status;
    }

    public static String message(String code) {
        String m = MESSAGES.get(code);
        return m == null ? code : m;
    }

    public boolean retryable() { return RETRYABLE.contains(code); }

    /** True when the user has to act in a browser (Cloudflare check or login). */
    public boolean needsBrowser() { return "challenge".equals(code) || "login_required".equals(code) || "mature_gate".equals(code); }

    public String userMessage() {
        String base = message(code);
        if (("incomplete".equals(code) || "invalid".equals(code) || "excluded".equals(code)) && !detail.isEmpty())
            return Character.toUpperCase(detail.charAt(0)) + detail.substring(1);
        if (!detail.isEmpty() && !base.contains(detail)) return base + " " + detail;
        return base;
    }

    public static class Cancelled extends FetchError {
        public Cancelled() { super("cancelled", ""); }
    }
}
