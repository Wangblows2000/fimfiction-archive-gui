# TODO (v2 directive) — resume from here

Work in /home/user/fimfiction-archive-gui (the git repo, pushed to GitHub main). Old copy at /home/user/fimfiction_archive is stale.
Builds: /opt/winpy/build_all.sh (paths point to the OLD dir — update before use); Linux: see build/linux/build_linux.sh.

## Phase 1 — group corrections (code written, needs tests)
- [x] parse_group: name from og:title/<title>, canonical id check, icon/banner only with this group id, skip "similar groups" boxes
- [x] GroupIndexer: recursive sub-folders (parse_folder_meta.subfolders), parent links, image cache by URL hash (img-<sha1>), description images localised (ffa-local:)
- [x] Index before download (start_index/start_group queue only after complete index); folder URL -> start_group_folder (keeps group)
- [x] Tag blacklist (settings, manager.enqueue/download, discovered panel, override menu)
- [x] Automatic Collections rename; nested group folders in tree; adaptive description panels + splitters; breadcrumb header
- [x] tests: 17 backend + 9 GUI pass (nested, similar-group, blacklist, folder-url keeps group)
## Phase 2 author archiving  ## Phase 3 archive format  ## Phase 4 export centre + discs
## Phase 5 standalone readers (portable HTML reader = universal; Win/Linux exe reader-only mode)  ## Phase 6 Android
