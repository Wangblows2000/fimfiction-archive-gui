package net.fag.core;

/** Cooperative cancellation token (java.util.concurrent-free so it works the same everywhere). */
public class Cancel {
    private volatile boolean set;
    private final Cancel parent;

    public Cancel() { this(null); }

    public Cancel(Cancel parent) { this.parent = parent; }

    public void cancel() {
        synchronized (this) { set = true; notifyAll(); }
    }

    public boolean isSet() { return set || (parent != null && parent.isSet()); }

    public void check() throws FetchError.Cancelled { if (isSet()) throw new FetchError.Cancelled(); }

    /** Sleep up to {@code ms}; throws Cancelled as soon as the token is set. */
    public void sleep(long ms) throws FetchError.Cancelled {
        long end = System.currentTimeMillis() + ms;
        while (true) {
            check();
            long left = end - System.currentTimeMillis();
            if (left <= 0) return;
            synchronized (this) {
                try { wait(Math.min(left, 200)); } catch (InterruptedException e) { Thread.currentThread().interrupt(); throw new FetchError.Cancelled(); }
            }
        }
    }

    public static void sleep(Cancel c, long ms) throws FetchError.Cancelled {
        if (c != null) { c.sleep(ms); return; }
        try { Thread.sleep(ms); } catch (InterruptedException e) { Thread.currentThread().interrupt(); throw new FetchError.Cancelled(); }
    }
}
