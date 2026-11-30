# TODO

## Done in v1.1 (UI/UX polish)
- [x] Design tokens (theme.py: SPACE/RADIUS/ICON/CONTROL_H/FONT/COVER_RATIO); neutral parchment fallback cover
- [x] Sidebar: accent bar for active section, focus ring, arrow-key navigation, collapse state saved immediately
- [x] Downloader: Index / Download all / Clear; discovered-stories table with check boxes and Download selected; clickable stat tiles filter the queue; success rate; queue filter, search, sort, select all, retry and remove selected; error details pane
- [x] Library: detailed/grid/compact views (remembered); nested folders; smart collections; favourites; right-side filter panel (with chapter range and date range) plus active-filter chips; random story; single-click open; designed empty states
- [x] Reading: Continue Reading hero, horizontal shelves with arrows, empty states with actions, statistics (time, words read, finished, monthly chart, session history)
- [x] Reader: bookmarks, highlights with notes (inline marks), collapsible contents/notes panel, distraction-free mode, separate chapter and story progress, throttled saves
- [x] Update check (remote_* columns, "New chapters" badge, smart collection); previous story.html kept in versions/ on re-download
- [x] Export JSON/CSV; full backup/restore zip; validate all archived files
- [x] Portable SQL function replaces JSON1 (Python 3.8 SQLite lacks it)

## Open / nice to have
- [ ] Drag-and-drop of folders onto folders (nesting currently uses the context menu "Move into")
- [ ] Inline highlights in the QTextBrowser fallback reader
- [ ] Code signing of the exe (needs a certificate)
