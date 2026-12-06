package net.fag.reader;

import android.graphics.drawable.ColorDrawable;
import android.view.View;
import android.widget.AbsListView;
import android.widget.AdapterView;
import android.widget.FrameLayout;
import android.widget.GridView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

/** A screen whose body is a recycling list (or an auto-fit grid on wide screens), loaded off the UI thread. */
abstract class ListScreen extends Screen {
    Rows rows;
    AbsListView list;
    LinearLayout top;
    TextView emptyView;
    private int gen;
    List<Object> lastItems = new ArrayList<>();

    ListScreen(MainActivity a, String route) { super(a, route); }

    boolean grid() { return false; }

    boolean compact() { return false; }

    void buildTop(LinearLayout top) { }

    /** Build the rows (runs on a background thread). */
    abstract List<Object> load();

    String emptyText() { return "Nothing here yet."; }

    void loaded(List<Object> items) { }

    void onStory(long id) { a.push("story:" + id); }

    @Override
    View build() {
        LinearLayout root = Ui.col(ctx());
        root.setBackgroundColor(Ui.c("bg"));
        top = Ui.col(ctx());
        buildTop(top);
        root.addView(top, Ui.lp(-1, -2));
        rows = new Rows(app().lib, compact());
        if (grid() && a.wide) {
            GridView g = new GridView(ctx());
            g.setNumColumns(GridView.AUTO_FIT);
            g.setColumnWidth(Ui.dp(330));
            g.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);
            g.setHorizontalSpacing(Ui.dp(10));
            g.setVerticalSpacing(Ui.dp(10));
            g.setPadding(Ui.dp(12), Ui.dp(4), Ui.dp(12), Ui.dp(24));
            list = g;
        } else {
            ListView l = new ListView(ctx());
            l.setDivider(new ColorDrawable(Ui.c("border_soft")));
            l.setDividerHeight(Math.max(1, Ui.dp(1)));
            l.setHeaderDividersEnabled(false);
            list = l;
        }
        list.setSelector(Ui.ripple(null));
        list.setClipToPadding(false);
        if (!(list instanceof GridView)) list.setPadding(0, 0, 0, Ui.dp(24));
        list.setAdapter(rows);
        list.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            public void onItemClick(AdapterView<?> p, View v, int pos, long id) {
                Object o = rows.getItem(pos);
                if (o instanceof Rows.Story) onStory(((Rows.Story) o).id);
            }
        });
        FrameLayout frame = new FrameLayout(ctx());
        frame.addView(list, new FrameLayout.LayoutParams(-1, -1));
        emptyView = MainActivity.centered(ctx(), "Loading…");
        frame.addView(emptyView, new FrameLayout.LayoutParams(-1, -2));
        root.addView(frame, new LinearLayout.LayoutParams(-1, 0, 1));
        reload();
        return root;
    }

    @Override void refresh() { reload(); }

    void reload() {
        final int g = ++gen;
        final App app = app();
        app.query.execute(new Runnable() {
            public void run() {
                List<Object> items;
                String err = null;
                try { items = load(); } catch (RuntimeException e) { items = new ArrayList<>(); err = "Could not load: " + e; }
                final List<Object> fi = items;
                final String fe = err;
                app.ui.post(new Runnable() {
                    public void run() {
                        if (g != gen || a.current != ListScreen.this || a.isFinishing()) return;
                        lastItems = fi;
                        rows.set(fi);
                        boolean empty = true;
                        for (Object o : fi) if (!(o instanceof Rows.Header)) { empty = false; break; }
                        emptyView.setText(fe != null ? fe : emptyText());
                        emptyView.setVisibility(empty || fe != null ? View.VISIBLE : View.GONE);
                        loaded(fi);
                    }
                });
            }
        });
    }
}
