package net.fag.reader;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;

import net.fag.core.Themes;
import net.fag.core.Util;

import java.io.ByteArrayOutputStream;

/** Theme asset check on Android: the image must really decode; GIF becomes PNG; logos are scaled to at most 512x512. */
final class AndroidImages implements Themes.ImageCheck {
    public byte[] check(String path, byte[] data, boolean isLogo) {
        String ext = Util.imageExt(data);
        if (!ext.equals(".png") && !ext.equals(".jpg") && !ext.equals(".gif")) return null;
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(data, 0, data.length, o);
        if (o.outWidth <= 0 || o.outHeight <= 0 || (long) o.outWidth * o.outHeight > 40_000_000L) return null;
        Bitmap bm;
        try { bm = BitmapFactory.decodeByteArray(data, 0, data.length); } catch (OutOfMemoryError e) { return null; }
        if (bm == null) return null;
        boolean scale = isLogo && (bm.getWidth() > 512 || bm.getHeight() > 512);
        if (!scale && !ext.equals(".gif")) return data;
        if (scale) {
            float f = 512f / Math.max(bm.getWidth(), bm.getHeight());
            bm = Bitmap.createScaledBitmap(bm, Math.max(1, Math.round(bm.getWidth() * f)), Math.max(1, Math.round(bm.getHeight() * f)), true);
        }
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        boolean png = ext.equals(".png") || ext.equals(".gif");
        bm.compress(png ? Bitmap.CompressFormat.PNG : Bitmap.CompressFormat.JPEG, 90, b);
        return b.toByteArray();
    }
}
