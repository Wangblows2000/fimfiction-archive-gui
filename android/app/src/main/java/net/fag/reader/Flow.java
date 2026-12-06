package net.fag.reader;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;

/** Minimal wrapping row: children flow left to right and wrap onto new lines (buttons, tag chips). */
final class Flow extends ViewGroup {
    final int gapH, gapV;

    Flow(Context c, int gapDpH, int gapDpV) {
        super(c);
        gapH = Ui.dp(gapDpH);
        gapV = Ui.dp(gapDpV);
    }

    @Override
    protected void onMeasure(int wSpec, int hSpec) {
        int maxW = MeasureSpec.getMode(wSpec) == MeasureSpec.UNSPECIFIED ? Integer.MAX_VALUE : MeasureSpec.getSize(wSpec);
        int avail = maxW - getPaddingLeft() - getPaddingRight();
        int x = 0, y = 0, lineH = 0, widest = 0;
        for (int i = 0; i < getChildCount(); i++) {
            View ch = getChildAt(i);
            if (ch.getVisibility() == GONE) continue;
            ch.measure(MeasureSpec.makeMeasureSpec(Math.max(0, avail), MeasureSpec.AT_MOST), MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
            int cw = ch.getMeasuredWidth(), chh = ch.getMeasuredHeight();
            if (x > 0 && x + cw > avail) { x = 0; y += lineH + gapV; lineH = 0; }
            x += cw + gapH;
            widest = Math.max(widest, x - gapH);
            lineH = Math.max(lineH, chh);
        }
        int h = y + lineH + getPaddingTop() + getPaddingBottom();
        int w = MeasureSpec.getMode(wSpec) == MeasureSpec.EXACTLY ? maxW : Math.min(maxW, widest + getPaddingLeft() + getPaddingRight());
        setMeasuredDimension(w, resolveSize(h, hSpec));
    }

    @Override
    protected void onLayout(boolean changed, int l, int t, int r, int b) {
        int avail = r - l - getPaddingLeft() - getPaddingRight();
        int x = 0, y = 0, lineH = 0;
        for (int i = 0; i < getChildCount(); i++) {
            View ch = getChildAt(i);
            if (ch.getVisibility() == GONE) continue;
            int cw = ch.getMeasuredWidth(), chh = ch.getMeasuredHeight();
            if (x > 0 && x + cw > avail) { x = 0; y += lineH + gapV; lineH = 0; }
            ch.layout(getPaddingLeft() + x, getPaddingTop() + y, getPaddingLeft() + x + cw, getPaddingTop() + y + chh);
            x += cw + gapH;
            lineH = Math.max(lineH, chh);
        }
    }

    static Flow of(Context c, View... views) {
        Flow f = new Flow(c, 8, 8);
        f.setPadding(Ui.dp(16), Ui.dp(6), Ui.dp(16), Ui.dp(6));
        for (View v : views) if (v != null) f.addView(v, new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT));
        return f;
    }
}
