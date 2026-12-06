package net.fag.reader;

import android.app.Activity;
import android.app.Dialog;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Looper;
import android.view.View;

import org.robolectric.shadows.ShadowDialog;

import java.io.File;
import java.io.FileOutputStream;

import static org.robolectric.Shadows.shadowOf;

/** Helpers for the JVM-rendered (Robolectric native graphics) screenshots. */
final class Shots {
    private Shots() { }

    /** Let background loaders (library queries, image decoding) finish and run their UI callbacks. */
    static void settle() {
        for (int i = 0; i < 40; i++) {
            shadowOf(Looper.getMainLooper()).idle();
            try { Thread.sleep(15); } catch (InterruptedException ignored) { }
        }
        shadowOf(Looper.getMainLooper()).idle();
    }

    static File dir() {
        File d = new File(System.getProperty("fag.shots", "build/shots"));
        d.mkdirs();
        return d;
    }

    static Bitmap render(View v) {
        Bitmap b = Bitmap.createBitmap(Math.max(1, v.getWidth()), Math.max(1, v.getHeight()), Bitmap.Config.ARGB_8888);
        v.draw(new Canvas(b));
        return b;
    }

    static File save(Bitmap b, String name) throws Exception {
        File f = new File(dir(), name + ".png");
        try (FileOutputStream o = new FileOutputStream(f)) { b.compress(Bitmap.CompressFormat.PNG, 100, o); }
        return f;
    }

    static File shot(Activity a, String name) throws Exception {
        settle();
        View v = a.getWindow().getDecorView();
        return save(render(v), name);
    }

    /** The activity with the latest dialog drawn on top (dialogs are separate windows, so they are composited here). */
    static File shotWithDialog(Activity a, String name) throws Exception {
        settle();
        View root = a.getWindow().getDecorView();
        Bitmap base = render(root);
        Dialog d = ShadowDialog.getLatestDialog();
        if (d == null) return save(base, name);
        View dv = d.getWindow().getDecorView();
        int w = Math.min(root.getWidth() - Ui.dp(32), Ui.dp(400));
        dv.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(root.getHeight() - Ui.dp(48), View.MeasureSpec.AT_MOST));
        dv.layout(0, 0, dv.getMeasuredWidth(), dv.getMeasuredHeight());
        Canvas c = new Canvas(base);
        c.drawColor(0x99000000);
        c.save();
        c.translate((root.getWidth() - dv.getMeasuredWidth()) / 2f, (root.getHeight() - dv.getMeasuredHeight()) / 2f);
        dv.draw(c);
        c.restore();
        return save(base, name);
    }
}
