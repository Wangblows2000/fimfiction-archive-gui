package net.fag.reader;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;

import net.fag.core.Archiver;
import net.fag.core.Json;

import java.util.Map;

/**
 * Foreground service (type dataSync) that keeps the archiver running while the app is in the background, with a
 * progress notification offering Pause / Resume / Cancel. It stops itself when the queue is empty or paused.
 */
public class ArchiveService extends Service implements Archiver.Listener {
    static final String CHANNEL = "archive", ALERTS = "alerts";
    static final int ID = 1, ID_DONE = 2;
    App app;
    NotificationManager nm;
    PowerManager.WakeLock lock;
    long lastPost;
    boolean foreground;
    final Runnable tick = new Runnable() { public void run() { update(); } };

    @Override public IBinder onBind(Intent i) { return null; }

    @Override
    public void onCreate() {
        super.onCreate();
        app = App.get(this);
        nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        channels(this);
        app.archiver.addListener(this);
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        if (pm != null) {
            lock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "fag:archive");
            lock.setReferenceCounted(false);
        }
    }

    static void channels(Context c) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;
        NotificationChannel ch = new NotificationChannel(CHANNEL, "Archiving progress", NotificationManager.IMPORTANCE_LOW);
        ch.setDescription("Shows download and indexing progress while FAG archives in the background.");
        nm.createNotificationChannel(ch);
        NotificationChannel al = new NotificationChannel(ALERTS, "Archiving finished", NotificationManager.IMPORTANCE_DEFAULT);
        al.setDescription("Tells you when the queue finished or needs your attention.");
        nm.createNotificationChannel(al);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String act = intent == null ? null : intent.getAction();
        if ("pause".equals(act)) app.archiver.pause();
        else if ("resume".equals(act)) app.archiver.resume();
        else if ("cancel".equals(act)) app.archiver.cancelAll();
        goForeground();
        if (!app.archiver.isPaused()) app.archiver.start();
        update();
        return START_STICKY;
    }

    void goForeground() {
        Notification n = build();
        try {
            if (Build.VERSION.SDK_INT >= 29) startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            else startForeground(ID, n);
            foreground = true;
            if (lock != null) lock.acquire(6 * 60 * 60 * 1000L);
        } catch (RuntimeException e) {
            // Android refused a foreground start (e.g. from the background on 12+). Work continues while the app is open.
            foreground = false;
        }
    }

    PendingIntent action(String a, int code) {
        Intent i = new Intent(this, ArchiveService.class).setAction(a);
        int fl = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
        return Build.VERSION.SDK_INT >= 26 ? PendingIntent.getForegroundService(this, code, i, fl) : PendingIntent.getService(this, code, i, fl);
    }

    PendingIntent openApp() {
        Intent i = new Intent(this, MainActivity.class).putExtra("section", 1).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        int fl = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0);
        return PendingIntent.getActivity(this, 0, i, fl);
    }

    @SuppressWarnings("deprecation")
    Notification.Builder builder(String channel) {
        return Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, channel) : new Notification.Builder(this);
    }

    @SuppressWarnings("deprecation")
    Notification build() {
        Archiver ar = app.archiver;
        Map<String, Integer> c = ar.counts();
        int waiting = n(c, Archiver.Q) + n(c, Archiver.RUN), done = n(c, Archiver.DONE), failed = n(c, Archiver.FAILED);
        Map<String, Object> live = ar.live;
        boolean index = "index".equals(Json.str(live, "kind"));
        String title = ar.isPaused() ? "Archiving paused" : index ? "Indexing" : waiting > 0 ? "Downloading " + waiting + " stor" + (waiting == 1 ? "y" : "ies") : "Archiving";
        String text = index ? Json.str(live, "message") : Json.str(live, "title");
        if (text.isEmpty()) text = done + " done" + (failed > 0 ? ", " + failed + " failed" : "");
        Notification.Builder b = builder(CHANNEL).setSmallIcon(R.drawable.ic_notify).setContentTitle(title).setContentText(text)
                .setOngoing(true).setOnlyAlertOnce(true).setContentIntent(openApp()).setShowWhen(false);
        b.setCategory(Notification.CATEGORY_PROGRESS);
        double pct = Json.dbl(live, "percent");
        b.setProgress(100, (int) pct, pct <= 0 && !ar.isPaused());
        if (ar.isPaused()) b.addAction(new Notification.Action.Builder(R.drawable.ic_play, "Resume", action("resume", 2)).build());
        else b.addAction(new Notification.Action.Builder(R.drawable.ic_pause, "Pause", action("pause", 1)).build());
        b.addAction(new Notification.Action.Builder(R.drawable.ic_close, "Cancel all", action("cancel", 3)).build());
        return b.build();
    }

    static int n(Map<String, Integer> m, String k) { Integer v = m.get(k); return v == null ? 0 : v; }

    void update() {
        app.ui.removeCallbacks(tick);
        long now = System.currentTimeMillis();
        if (now - lastPost < 1000) { app.ui.postDelayed(tick, 1000); return; }
        lastPost = now;
        Archiver ar = app.archiver;
        if (!ar.hasWork() || ar.isPaused()) { finishUp(); return; }
        try { nm.notify(ID, build()); } catch (RuntimeException ignored) { }
    }

    @SuppressWarnings("deprecation")
    void finishUp() {
        Map<String, Integer> c = app.archiver.counts();
        int done = n(c, Archiver.DONE), failed = n(c, Archiver.FAILED);
        boolean paused = app.archiver.isPaused();
        if (Build.VERSION.SDK_INT >= 24) stopForeground(STOP_FOREGROUND_REMOVE); else stopForeground(true);
        foreground = false;
        if (lock != null && lock.isHeld()) lock.release();
        Notification.Builder b = builder(ALERTS).setSmallIcon(R.drawable.ic_notify).setContentIntent(openApp()).setAutoCancel(true)
                .setContentTitle(paused ? "Archiving paused" : "Archiving finished")
                .setContentText(paused ? "Tap Resume to continue." : done + " downloaded" + (failed > 0 ? ", " + failed + " failed – tap to review" : ""));
        if (paused) b.addAction(new Notification.Action.Builder(R.drawable.ic_play, "Resume", action("resume", 2)).build());
        try { nm.notify(ID_DONE, b.build()); } catch (RuntimeException ignored) { }
        stopSelf();
    }

    // Archiver.Listener (worker thread)
    @Override public void changed() { app.ui.post(tick); }

    @Override public void needsBrowser(String url, String code) { app.ui.post(tick); }

    /** Android 15+: dataSync services get a daily time budget; pause cleanly when it runs out. */
    public void onTimeout(int startId, int fgsType) {
        app.archiver.pause();
        finishUp();
    }

    @Override
    public void onDestroy() {
        app.archiver.removeListener(this);
        app.ui.removeCallbacks(tick);
        if (lock != null && lock.isHeld()) lock.release();
        super.onDestroy();
    }
}
