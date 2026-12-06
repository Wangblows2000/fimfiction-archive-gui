package net.fag.reader;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Resume unfinished queued work after a reboot or an app update (if the user did not turn that off). */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent i) {
        String a = i == null ? null : i.getAction();
        if (!Intent.ACTION_BOOT_COMPLETED.equals(a) && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)) return;
        App app = App.get(c);
        if (!app.prefs.getBoolean("resume_on_boot", true)) return;
        app.ensureService();
    }
}
