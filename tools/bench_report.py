"""Turn the output of a benchmark session into Markdown tables (used for docs/PERFORMANCE.md).

  python tools/bench_report.py RESULTS.txt > tables.md

RESULTS.txt contains blocks headed "== OLD <n>", "== OLDF <n>", "== NEW <n>", "== NEWF <n>", "== OLD covers" and
"== NEW covers", each followed by the JSON printed by `tools/bench.py run` (OLD = previous release, NEW = this one;
the F blocks ran on a library with story files on disk).
"""
from __future__ import annotations

import json
import re
import sys

ROWS = [
    ("Start-up and GUI (fresh process, offscreen)", "gui", [
        ("startup_total", "Start-up to window ready (imports + window)"),
        ("library_reload", "Library reload (all stories)"),
        ("search_ui", "Search as you type (one term, UI)"),
        ("back_to_all", "Clear search, back to all stories"),
        ("folder_nav", "Open a folder"),
        ("scroll_10_pages", "Scroll 10 pages"),
        ("story_open", "Open a story in the reader"),
        ("reading_dashboard", "Reading dashboard"),
        ("peak_rss_mb", "Peak memory (MB)"),
    ]),
    ("Database", "db", [
        ("db_open", "Open database"),
        ("library_all", "Library query, all stories (as the UI uses it)"),
        ("library_all_full_rows", "Library query, all stories as full records"),
        ("search_1term", "Search, one term"),
        ("search_3terms", "Search, three terms"),
        ("filter_tag", "Filter by tag"),
        ("filter_combo", "Tag + rating + status filter"),
        ("smart_counts", "Automatic collection counts"),
        ("list_folders", "List folders"),
        ("folder_open", "Folder contents"),
        ("filter_choices", "Filter panel choices"),
        ("get_story_x200", "200 single-story reads"),
        ("peak_rss_mb", "Peak memory (MB)"),
    ]),
    ("Export, import and indexing (story files on disk)", "files", [
        ("export.export_zip_html", "ZIP export with HTML + legacy readers"),
        ("export.size_mb", "ZIP size (MB)"),
        ("export.verify", "Verify ZIP checksums"),
        ("import.export_zip_plain", "ZIP export, no readers"),
        ("import.import_into_empty", "Import that ZIP into an empty library"),
        ("reindex.reindex_from_disk", "Rebuild library index from disk (metadata indexing)"),
    ]),
]
SIZE_KEYS = {"peak_rss_mb", "export.size_mb"}


def parse(path):
    blocks, cur, buf = {}, None, []
    for line in open(path, encoding="utf-8"):
        m = re.match(r"^== (OLDF?|NEWF?) (\w+)", line)
        if m or line.startswith("ALL DONE"):
            if cur:
                blocks[cur] = json.loads("".join(buf))
            cur, buf = (m.group(1), m.group(2)) if m else None, []
        elif cur and (buf or line.startswith("{")):
            buf.append(line)
    if cur and buf:
        blocks[cur] = json.loads("".join(buf))
    return blocks


def val(block, section, key):
    if section == "files":
        sec, _, k = key.partition(".")
        d = block.get(sec) or {}
        return d.get(k)
    return (block.get(section) or {}).get(key)


def fmt(v):
    if v is None:
        return "—"
    return "{:,.0f}".format(v) if v >= 100 else "{:,.1f}".format(v)


def change(old, new, key):
    if old is None or new is None or old <= 0 or new <= 0:
        return ""
    if key in SIZE_KEYS:
        return "same" if abs(new - old) / old < 0.03 else "{:+.0f} %".format((new - old) / old * 100)
    r = old / new
    if 0.9 <= r <= 1.1:
        return "about the same"
    return "%.1f× faster" % r if r > 1 else "%.1f× slower" % (1 / r)


def main(path):
    b = parse(path)
    sizes = [s for s in ("1000", "10000", "25000", "50000") if ("NEW", s) in b]
    out = []
    for title, section, rows in ROWS:
        out.append("### %s\n" % title)
        out.append("| Measurement | " + " | ".join("%s stories: 2.0.1 → 2.0.2" % "{:,}".format(int(s)) for s in sizes) + " |")
        out.append("|---|" + "---|" * len(sizes))
        for key, label in rows:
            cells = []
            for s in sizes:
                ob = b.get(("OLDF" if section == "files" else "OLD", s), {})
                nb = b.get(("NEWF" if section == "files" else "NEW", s), {})
                o, n = val(ob, section, key), val(nb, section, key)
                if o is None and n is None:
                    cells.append("—")
                    continue
                c = change(o, n, key)
                cells.append("%s → **%s**%s" % (fmt(o), fmt(n), (" (%s)" % c) if c else ""))
            out.append("| %s | %s |" % (label, " | ".join(cells)))
        out.append("")
    oc, nc = (b.get(("OLD", "covers")) or {}).get("covers") or {}, (b.get(("NEW", "covers")) or {}).get("covers") or {}
    if oc or nc:
        out.append("### Grid view with covers (1,000 stories, 400 JPEG covers)\n")
        out.append("| Measurement | 2.0.1 | 2.0.2 | Change |")
        out.append("|---|---|---|---|")
        for k in sorted(set(oc) | set(nc)):
            if k == "n":
                continue
            out.append("| %s | %s | %s | %s |" % (k.replace("_", " "), fmt(oc.get(k)), fmt(nc.get(k)), change(oc.get(k), nc.get(k), k)))
        out.append("")
    errs = ["%s %s %s: %s" % (k[0], k[1], sec, str(v.get("error"))[:200]) for k, blk in b.items() for sec, v in blk.items()
            if isinstance(v, dict) and v.get("error")]
    if errs:
        out.append("Steps that could not run:\n")
        out += ["* `%s`" % e.replace("\n", " ") for e in errs]
    print("\n".join(out))


if __name__ == "__main__":
    main(sys.argv[1])
