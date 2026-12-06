package net.fag.reader;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.TextWatcher;
import android.util.LruCache;
import android.view.Gravity;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Offline library: browse, search, sort, filter; collections; import archives. */
public class MainActivity extends Activity {
    static final int REQ_IMPORT = 1;
    Library lib;
    final List<Library.Story> shown = new ArrayList<>();
    String query = "", sort = "title", rating = "";
    Library.Folder folder;
    Adapter adapter;
    TextView header;
    final ExecutorService pool = Executors.newFixedThreadPool(2);
    final Handler ui = new Handler(Looper.getMainLooper());
    final LruCache<String, Bitmap> covers = new LruCache<String, Bitmap>(16 * 1024 * 1024) {
        @Override protected int sizeOf(String k, Bitmap b) { return b.getByteCount(); }
    };
    SharedPreferences prefs;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = getSharedPreferences("fag", MODE_PRIVATE);
        lib = new Library(this);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#ece6db"));
        EditText search = new EditText(this);
        search.setHint("Search titles, authors, tags…");
        search.setSingleLine(true);
        search.addTextChangedListener(new TextWatcher() {
            public void beforeTextChanged(CharSequence s, int a, int c, int d) {}
            public void onTextChanged(CharSequence s, int a, int c, int d) {}
            public void afterTextChanged(Editable e) { query = e.toString().toLowerCase(Locale.ROOT); refresh(); }
        });
        root.addView(search);
        header = new TextView(this);
        header.setPadding(dp(12), dp(4), dp(12), dp(4));
        header.setTextColor(Color.parseColor("#7d7466"));
        root.addView(header);
        ListView list = new ListView(this);
        adapter = new Adapter();
        list.setAdapter(adapter);
        list.setOnItemClickListener((p, v, pos, id) -> open(shown.get(pos)));
        root.addView(list, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        sort = prefs.getString("sort", "title");
        reload();
        Intent in = getIntent();
        if (in != null && in.getData() != null && Intent.ACTION_VIEW.equals(in.getAction())) importUri(in.getData());
    }

    int dp(int v) { return (int) (v * getResources().getDisplayMetrics().density); }

    void reload() {
        lib.load();
        refresh();
        if (lib.stories.isEmpty()) header.setText("No archive yet. Menu → Import archive (.fagz/.zip exported by FAG on your computer).");
    }

    void refresh() {
        shown.clear();
        Set<Long> members = null;
        if (folder != null) members = new HashSet<>(folder.members);
        String[] terms = query.trim().isEmpty() ? new String[0] : query.trim().split("\\s+");
        for (Library.Story s : lib.stories.values()) {
            if (members != null && !members.contains(s.id)) continue;
            if (!rating.isEmpty() && !rating.equals(s.rating)) continue;
            boolean ok = true;
            for (String t : terms) if (!s.hay.contains(t)) { ok = false; break; }
            if (ok) shown.add(s);
        }
        Collections.sort(shown, (a, b) -> {
            switch (sort) {
                case "words": return Integer.compare(b.words, a.words);
                case "author": return a.author.compareToIgnoreCase(b.author);
                case "updated": return b.updated.compareTo(a.updated);
                case "progress": return Float.compare(progress(b), progress(a));
                default: return a.title.compareToIgnoreCase(b.title);
            }
        });
        header.setText((folder != null ? folder.name + " · " : "") + shown.size() + " stories" + (rating.isEmpty() ? "" : " · " + rating));
        adapter.notifyDataSetChanged();
    }

    float progress(Library.Story s) { return prefs.getFloat("pos-" + s.id, 0f); }

    void open(Library.Story s) {
        Intent i = new Intent(this, ReaderActivity.class);
        i.putExtra("id", s.id);
        i.putExtra("html", s.html().getAbsolutePath());
        i.putExtra("title", s.title);
        i.putStringArrayListExtra("chapters", new ArrayList<>(s.chapterTitles));
        startActivity(i);
    }

    @Override protected void onResume() { super.onResume(); if (adapter != null) adapter.notifyDataSetChanged(); }

    // ------------------------------------------------------------------ menu
    @Override
    public boolean onCreateOptionsMenu(Menu m) {
        m.add(0, 1, 0, "Collections");
        m.add(0, 2, 0, "Sort");
        m.add(0, 3, 0, "Rating filter");
        m.add(0, 4, 0, "Import archive (file)");
        m.add(0, 5, 0, "Import from desktop (Wi-Fi)");
        m.add(0, 6, 0, "Remove all archives");
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem it) {
        switch (it.getItemId()) {
            case 1: collections(); return true;
            case 2: choose("Sort by", new String[]{"Title", "Author", "Words", "Updated", "Reading progress"},
                    new String[]{"title", "author", "words", "updated", "progress"}, v -> { sort = v; prefs.edit().putString("sort", v).apply(); refresh(); });
                return true;
            case 3: choose("Rating", new String[]{"Any", "Everyone", "Teen", "Mature"}, new String[]{"", "Everyone", "Teen", "Mature"},
                    v -> { rating = v; refresh(); });
                return true;
            case 4: {
                Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("*/*");
                startActivityForResult(i, REQ_IMPORT);
                return true;
            }
            case 5: fromDesktop(); return true;
            case 6:
                new AlertDialog.Builder(this).setMessage("Remove every imported archive from this device?")
                        .setPositiveButton("Remove", (d, w) -> { Library.deleteTree(lib.baseDir()); folder = null; reload(); })
                        .setNegativeButton("Cancel", null).show();
                return true;
        }
        return super.onOptionsItemSelected(it);
    }

    interface Pick { void pick(String v); }

    void choose(String title, String[] labels, String[] values, Pick p) {
        new AlertDialog.Builder(this).setTitle(title).setItems(labels, (d, w) -> p.pick(values[w])).show();
    }

    void collections() {
        List<Library.Folder> tree = lib.tree();
        String[] labels = new String[tree.size() + 1];
        labels[0] = "All stories (" + lib.stories.size() + ")";
        for (int i = 0; i < tree.size(); i++) {
            Library.Folder f = tree.get(i);
            String prefix = new String(new char[f.depth]).replace("\0", "   ");
            String grp = (f.depth == 0 && f.groupId != 0 && lib.groups.containsKey(f.groupId)) ? lib.groups.get(f.groupId) + " › " : "";
            String kind = "author".equals(f.kind) ? "Author: " : "";
            labels[i + 1] = prefix + kind + grp + f.name + " (" + f.members.size() + ")";
        }
        new AlertDialog.Builder(this).setTitle("Collections").setItems(labels, (d, w) -> {
            folder = w == 0 ? null : tree.get(w - 1);
            refresh();
        }).show();
    }

    // ---------------------------------------------------------------- import
    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req == REQ_IMPORT && res == RESULT_OK && data != null && data.getData() != null) importUri(data.getData());
    }

    void importUri(Uri uri) {
        runImport(() -> getContentResolver().openInputStream(uri));
    }

    interface Opener { InputStream open() throws Exception; }

    @SuppressWarnings("deprecation")
    void runImport(Opener op) {
        ProgressDialog pd = new ProgressDialog(this);
        pd.setMessage("Importing archive…");
        pd.setCancelable(false);
        pd.show();
        pool.execute(() -> {
            String msg;
            try (InputStream in = op.open()) {
                int n = lib.importZip(in, (k, name) -> ui.post(() -> pd.setMessage("Importing… " + k + " files")));
                msg = "Imported " + n + " stories";
            } catch (Exception e) {
                msg = "Import failed: " + e.getMessage();
            }
            String m = msg;
            ui.post(() -> { pd.dismiss(); Toast.makeText(this, m, Toast.LENGTH_LONG).show(); reload(); });
        });
    }

    void fromDesktop() {
        EditText url = new EditText(this);
        url.setHint("http://192.168.1.10:12345/archive.fagz");
        url.setText(prefs.getString("lastUrl", ""));
        new AlertDialog.Builder(this).setTitle("Import from desktop")
                .setMessage("On the computer: FAG → Export → Android archive → Send to Android over Wi-Fi. Enter the address it shows.")
                .setView(url).setPositiveButton("Import", (d, w) -> {
                    String u = url.getText().toString().trim();
                    prefs.edit().putString("lastUrl", u).apply();
                    runImport(() -> {
                        HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
                        c.setConnectTimeout(15000);
                        c.setReadTimeout(60000);
                        return c.getInputStream();
                    });
                }).setNegativeButton("Cancel", null).show();
    }

    // ---------------------------------------------------------------- list
    class Adapter extends BaseAdapter {
        public int getCount() { return shown.size(); }
        public Object getItem(int p) { return shown.get(p); }
        public long getItemId(int p) { return shown.get(p).id; }

        public View getView(int pos, View v, ViewGroup parent) {
            Holder h;
            if (v == null) {
                LinearLayout row = new LinearLayout(MainActivity.this);
                row.setPadding(dp(10), dp(8), dp(10), dp(8));
                row.setGravity(Gravity.CENTER_VERTICAL);
                h = new Holder();
                h.img = new ImageView(MainActivity.this);
                h.img.setScaleType(ImageView.ScaleType.CENTER_CROP);
                row.addView(h.img, new LinearLayout.LayoutParams(dp(56), dp(80)));
                LinearLayout col = new LinearLayout(MainActivity.this);
                col.setOrientation(LinearLayout.VERTICAL);
                col.setPadding(dp(10), 0, 0, 0);
                h.title = new TextView(MainActivity.this);
                h.title.setTextSize(16);
                h.title.setTextColor(Color.parseColor("#3b68af"));
                h.meta = new TextView(MainActivity.this);
                h.meta.setTextColor(Color.parseColor("#7d7466"));
                h.desc = new TextView(MainActivity.this);
                h.desc.setMaxLines(2);
                h.desc.setTextColor(Color.parseColor("#333333"));
                h.bar = new ProgressBar(MainActivity.this, null, android.R.attr.progressBarStyleHorizontal);
                h.bar.setMax(100);
                col.addView(h.title);
                col.addView(h.meta);
                col.addView(h.desc);
                col.addView(h.bar, new LinearLayout.LayoutParams(-1, dp(6)));
                row.addView(col, new LinearLayout.LayoutParams(0, -2, 1));
                row.setTag(h);
                v = row;
            }
            h = (Holder) v.getTag();
            Library.Story s = shown.get(pos);
            h.title.setText(s.title);
            h.meta.setText("by " + s.author + " · " + s.rating + " · " + String.format(Locale.ROOT, "%,d", s.words) + " words · " + s.status);
            h.desc.setText(s.description);
            h.bar.setProgress(Math.round(progress(s) * 100));
            loadCover(h.img, s);
            return v;
        }
    }

    static class Holder { ImageView img; TextView title, meta, desc; ProgressBar bar; }

    void loadCover(ImageView iv, Library.Story s) {
        File f = s.cover();
        String key = f == null ? "" : f.getAbsolutePath();
        iv.setTag(key);
        Bitmap c = key.isEmpty() ? null : covers.get(key);
        if (c != null) { iv.setImageBitmap(c); return; }
        iv.setImageDrawable(null);
        iv.setBackgroundColor(Color.parseColor("#f1ece2"));
        if (f == null || !f.isFile()) return;
        pool.execute(() -> {
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(key, o);
            o.inSampleSize = Math.max(1, Math.min(o.outWidth / 160, o.outHeight / 230));
            o.inJustDecodeBounds = false;
            Bitmap bm = BitmapFactory.decodeFile(key, o);
            if (bm == null) return;
            covers.put(key, bm);
            ui.post(() -> { if (key.equals(iv.getTag())) iv.setImageBitmap(bm); });
        });
    }
}
