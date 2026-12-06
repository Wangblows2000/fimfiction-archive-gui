package net.fag.reader;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.text.TextUtils;
import android.util.LruCache;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import net.fag.core.Json;
import net.fag.core.Themes;

import java.io.File;
import java.util.Locale;
import java.util.Map;

/**
 * Design tokens and small widget factory. Colours come from the active fag-theme (app colours), text sizes from the
 * interface text-size preference (default 14sp body: slightly more zoomed-out than the old reader's 16-18sp) while every
 * touch target stays at least 48dp.
 */
final class Ui {
    private Ui() { }

    static Map<String, Object> colours = Themes.appColours(Themes.builtIns().get(0));
    static Map<String, Object> theme = Themes.builtIns().get(0);
    static float uiScale = 1f;
    static float density = 1f;

    static final String[] RATING = {"Everyone", "#78ac40", "Teen", "#e8a121", "Mature", "#c03d2f"};

    static void init(Context c) {
        App app = App.get(c);
        theme = app.themes.get(app.prefs.getString("theme", "fimfiction-light"));
        colours = Themes.appColours(theme);
        uiScale = app.prefs.getFloat("ui_scale", 1f);
        density = c.getResources().getDisplayMetrics().density;
    }

    static boolean dark() { return "dark".equals(Json.str(theme, "base")); }

    static int c(String key) {
        try { return Color.parseColor(Json.str(colours, key)); } catch (RuntimeException e) { return Color.MAGENTA; }
    }

    static int parse(String hex, int def) {
        try { return Color.parseColor(hex); } catch (RuntimeException e) { return def; }
    }

    static int dp(float v) { return Math.round(v * density); }

    static int ratingColour(String r) {
        for (int i = 0; i < RATING.length; i += 2) if (RATING[i].equals(r)) return Color.parseColor(RATING[i + 1]);
        return Color.GRAY;
    }

    // ---------------------------------------------------------------- text
    static final float BODY = 14, SMALL = 12, TITLE = 16, HEAD = 18;

    static TextView text(Context ctx, String s, float sp, String colour) {
        TextView t = new TextView(ctx);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp * uiScale);
        t.setTextColor(c(colour));
        return t;
    }

    static TextView body(Context ctx, String s) { return text(ctx, s, BODY, "text"); }

    static TextView muted(Context ctx, String s) { return text(ctx, s, SMALL, "muted"); }

    static TextView title(Context ctx, String s) {
        TextView t = text(ctx, s, TITLE, "link");
        t.setTypeface(Typeface.DEFAULT_BOLD);
        return t;
    }

    static TextView heading(Context ctx, String s) {
        TextView t = text(ctx, s.toUpperCase(Locale.ROOT), SMALL, "muted");
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setLetterSpacing(0.06f);
        t.setPadding(dp(16), dp(14), dp(16), dp(6));
        return t;
    }

    static TextView oneLine(TextView t) {
        t.setSingleLine(true);
        t.setEllipsize(TextUtils.TruncateAt.END);
        return t;
    }

    // ------------------------------------------------------------ surfaces
    static GradientDrawable round(int fill, float radiusDp, int stroke) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        g.setCornerRadius(dp(radiusDp));
        if (stroke != 0) g.setStroke(Math.max(1, dp(1)), stroke);
        return g;
    }

    static Drawable ripple(Drawable content) {
        int rc = dark() ? 0x33ffffff : 0x22000000;
        return new RippleDrawable(ColorStateList.valueOf(rc), content, content == null ? new GradientDrawable() : null);
    }

    static Drawable card() { return round(c("card"), 8, c("border_soft")); }

    static void clickable(View v, String description) {
        v.setClickable(true);
        v.setFocusable(true);
        Drawable bg = v.getBackground();
        v.setBackground(ripple(bg));
        if (description != null) v.setContentDescription(description);
    }

    /** A 48dp-high button; primary buttons use the theme accent. */
    static TextView button(Context ctx, String label, boolean primary, View.OnClickListener l) {
        TextView b = text(ctx, label, BODY, primary ? "accent_text" : "button_text");
        b.setTypeface(Typeface.DEFAULT_BOLD);
        b.setGravity(Gravity.CENTER);
        b.setMinHeight(dp(48));
        b.setMinWidth(dp(48));
        b.setPadding(dp(16), dp(6), dp(16), dp(6));
        b.setBackground(ripple(round(primary ? c("accent") : c("button"), 6, primary ? 0 : c("border"))));
        b.setClickable(true);
        b.setFocusable(true);
        b.setContentDescription(label);
        b.setOnClickListener(l);
        return b;
    }

    static ImageView icon(Context ctx, int res, String colour, String description, View.OnClickListener l) {
        ImageView iv = new ImageView(ctx);
        iv.setImageResource(res);
        iv.setColorFilter(c(colour));
        iv.setScaleType(ImageView.ScaleType.CENTER);
        iv.setMinimumWidth(dp(48));
        iv.setMinimumHeight(dp(48));
        iv.setContentDescription(description);
        if (l != null) {
            iv.setOnClickListener(l);
            iv.setBackground(ripple(null));
        }
        return iv;
    }

    /** Overflow ("more") icon in the top bar's text colour (API 23+; older versions keep the platform default). */
    static void tintOverflow(android.widget.Toolbar t) {
        if (android.os.Build.VERSION.SDK_INT >= 23 && t.getOverflowIcon() != null) t.getOverflowIcon().setTint(c("top_text"));
    }

    static TextView chip(Context ctx, String s, int fill, int textColour) {
        TextView t = new TextView(ctx);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11 * uiScale);
        t.setTextColor(textColour);
        t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setPadding(dp(6), dp(1), dp(6), dp(1));
        t.setBackground(round(fill, 4, 0));
        t.setSingleLine(true);
        return t;
    }

    static LinearLayout row(Context ctx) {
        LinearLayout l = new LinearLayout(ctx);
        l.setOrientation(LinearLayout.HORIZONTAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        return l;
    }

    static LinearLayout col(Context ctx) {
        LinearLayout l = new LinearLayout(ctx);
        l.setOrientation(LinearLayout.VERTICAL);
        return l;
    }

    static LinearLayout.LayoutParams lp(int w, int h) { return new LinearLayout.LayoutParams(w, h); }

    static LinearLayout.LayoutParams weight(float w) { return new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, w); }

    static LinearLayout.LayoutParams margins(int w, int h, int l, int t, int r, int b) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(w, h);
        p.setMargins(dp(l), dp(t), dp(r), dp(b));
        return p;
    }

    static View divider(Context ctx) {
        View v = new View(ctx);
        v.setBackgroundColor(c("border_soft"));
        v.setLayoutParams(new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(1))));
        return v;
    }

    static android.widget.EditText input(Context ctx, String hint) {
        android.widget.EditText e = new android.widget.EditText(ctx);
        e.setHint(hint);
        e.setTextSize(TypedValue.COMPLEX_UNIT_SP, BODY * uiScale);
        e.setTextColor(c("text"));
        e.setHintTextColor(c("muted"));
        e.setMinHeight(dp(48));
        e.setPadding(dp(12), dp(8), dp(12), dp(8));
        e.setBackground(round(c("input"), 6, c("border")));
        e.setContentDescription(hint);
        return e;
    }

    /** A labelled switch row (48dp). */
    static android.widget.Switch toggle(Context ctx, String label, boolean on, android.widget.CompoundButton.OnCheckedChangeListener l) {
        android.widget.Switch sw = new android.widget.Switch(ctx);
        sw.setText(label);
        sw.setTextSize(TypedValue.COMPLEX_UNIT_SP, BODY * uiScale);
        sw.setTextColor(c("text"));
        sw.setMinHeight(dp(48));
        sw.setChecked(on);
        sw.setPadding(dp(16), 0, dp(16), 0);
        sw.setOnCheckedChangeListener(l);
        return sw;
    }

    static String date(String iso) { return iso == null || iso.length() < 10 ? "" : iso.substring(0, 10); }

    static String words(long n) {
        if (n >= 1000000) return String.format(Locale.ROOT, "%.1fM words", n / 1e6);
        if (n >= 10000) return String.format(Locale.ROOT, "%dk words", n / 1000);
        return String.format(Locale.ROOT, "%,d words", n);
    }

    // -------------------------------------------------------------- images
    /** Bounded memory cache for decoded covers and artwork (1/8 of the app heap). */
    static final LruCache<String, Bitmap> CACHE = new LruCache<String, Bitmap>((int) Math.min(48L << 20, Runtime.getRuntime().maxMemory() / 8)) {
        @Override protected int sizeOf(String k, Bitmap b) { return b.getByteCount(); }
    };

    /** Decode a scaled-down bitmap from disk off the UI thread and set it if the view still wants it. */
    static void loadImage(final ImageView iv, final File f, final int reqW, final int reqH) {
        final String key = f == null ? "" : f.getAbsolutePath() + "@" + reqW + "x" + reqH;
        iv.setTag(key);
        Bitmap hit = key.isEmpty() ? null : CACHE.get(key);
        if (hit != null) { iv.setImageBitmap(hit); return; }
        iv.setImageDrawable(null);
        if (f == null || !f.isFile()) return;
        final App app = App.get(iv.getContext());
        app.images.execute(new Runnable() {
            public void run() {
                final Bitmap bm = decode(f, reqW, reqH);
                if (bm == null) return;
                CACHE.put(key, bm);
                app.ui.post(new Runnable() { public void run() { if (key.equals(iv.getTag())) iv.setImageBitmap(bm); } });
            }
        });
    }

    static Bitmap decode(File f, int reqW, int reqH) {
        try {
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(f.getAbsolutePath(), o);
            if (o.outWidth <= 0 || o.outHeight <= 0) return null;
            int s = 1;
            while (o.outWidth / (s * 2) >= reqW && o.outHeight / (s * 2) >= reqH) s *= 2;
            o.inJustDecodeBounds = false;
            o.inSampleSize = s;
            return BitmapFactory.decodeFile(f.getAbsolutePath(), o);
        } catch (OutOfMemoryError | RuntimeException e) {
            return null;     // unreadable image: show the placeholder
        }
    }
}
