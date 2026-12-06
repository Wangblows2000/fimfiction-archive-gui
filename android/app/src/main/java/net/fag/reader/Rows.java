package net.fag.reader;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.TextView;

import net.fag.core.Json;
import net.fag.core.LibraryStore;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Recycling list adapter shared by the screens: section headers, story cards (recycled through convertView) and
 * one-off custom rows (buttons, progress cards) which are not recycled.
 */
final class Rows extends BaseAdapter {
    interface Custom { View make(Context c); }

    static final class Header {
        final String text;
        Header(String t) { text = t; }
    }

    static final class Story {
        final long id;
        final Map<String, Object> data;
        final boolean archived;
        final String state;

        Story(long id, Map<String, Object> data, boolean archived, String state) {
            this.id = id;
            this.data = data;
            this.archived = archived;
            this.state = state;
        }
    }

    final List<Object> items = new ArrayList<>();
    final LibraryStore lib;
    final boolean compact;
    /** When non-null, story rows get a check box reflecting membership in this set. */
    Set<Long> checked;

    Rows(LibraryStore lib, boolean compact) {
        this.lib = lib;
        this.compact = compact;
    }

    void set(List<Object> list) {
        items.clear();
        items.addAll(list);
        notifyDataSetChanged();
    }

    @Override public int getCount() { return items.size(); }

    @Override public Object getItem(int i) { return items.get(i); }

    @Override public long getItemId(int i) {
        Object o = items.get(i);
        return o instanceof Story ? ((Story) o).id : -1 - i;
    }

    @Override public boolean hasStableIds() { return false; }

    @Override public int getViewTypeCount() { return 2; }

    @Override public int getItemViewType(int i) {
        Object o = items.get(i);
        if (o instanceof Header) return 0;
        if (o instanceof Story) return 1;
        return IGNORE_ITEM_VIEW_TYPE;
    }

    @Override public boolean areAllItemsEnabled() { return false; }

    @Override public boolean isEnabled(int i) { return items.get(i) instanceof Story; }

    @Override
    public View getView(int i, View cv, ViewGroup parent) {
        Object o = items.get(i);
        Context c = parent.getContext();
        if (o instanceof Header) {
            TextView t = cv instanceof TextView ? (TextView) cv : Ui.heading(c, "");
            t.setText(((Header) o).text.toUpperCase(java.util.Locale.ROOT));
            return t;
        }
        if (o instanceof Story) {
            Story s = (Story) o;
            Screens.StoryCard card = cv != null && cv.getTag() instanceof Screens.StoryCard ? (Screens.StoryCard) cv.getTag()
                    : new Screens.StoryCard(c, compact, checked != null);
            if ((card.check != null) != (checked != null)) card = new Screens.StoryCard(c, compact, checked != null);
            card.bind(lib, s.data, s.archived, s.state);
            if (parent instanceof android.widget.GridView) card.root.setBackground(Ui.ripple(Ui.card()));
            if (card.check != null) card.check.setChecked(checked.contains(s.id));
            return card.root;
        }
        if (o instanceof Custom) return ((Custom) o).make(c);
        if (o instanceof View) {
            View v = (View) o;
            if (v.getParent() instanceof ViewGroup) ((ViewGroup) v.getParent()).removeView(v);
            return v;
        }
        return Ui.body(c, String.valueOf(o));
    }

    /** State label for a story card ("Queued", "Failed: ...") from the library's per-story state. */
    static String stateText(String state, String error, boolean archived) {
        if (state == null || state.isEmpty() || "done".equals(state)) return archived ? "" : "";
        switch (state) {
            case "queued": return "Queued for download";
            case "running": return "Downloading…";
            case "failed": return "Failed" + (error == null || error.isEmpty() ? "" : ": " + error);
            case "cancelled": return archived ? "" : "Cancelled";
            case "excluded": return "Excluded by tag blacklist";
            default: return "";
        }
    }

    static Story story(LibraryStore.Snapshot s, long id) {
        Map<String, Object> d = s.stories.get(id);
        if (d == null) d = Json.map("id", id, "title", "Story " + id);
        boolean arch = s.archived.contains(id);
        return new Story(id, d, arch, stateText(s.states.get(id), null, arch));
    }
}
