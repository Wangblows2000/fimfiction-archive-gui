# Decisions

1. **Stack**: Python + PySide6 (Qt 6.8) + QtWebEngine + SQLite + PyInstaller (modern build). A Qt shim (`app/qt.py`) also allows PySide2 for the legacy build.
2. **Portable layout**: all data sits next to the exe (stories/, database/, settings/, logs/, backups/). FFA_HOME overrides it for tests.
3. **Atomic downloads**: the export streams into a `.part` file. It is validated (Content-Length, UTF-8 tail, `</html>`, balanced `<article>`, chapter count, not a login/Cloudflare/error page), then written with temp file + `os.replace`. A `.part` file is never renamed into place unvalidated. Leftover `.part` files are deleted at startup.
4. **Pagination**: links are discovered from the page (pagination containers, rel=next/prev, page-like parameters, /page/N), followed breadth-first. Page URLs are normalised, and a content fingerprint skips duplicate pages. Sort-order links are ignored. The cursor is persisted in `jobs` so interrupted indexing resumes.
5. **Cloudflare**: the container's IP gets a Cloudflare challenge from fimfiction.net, so live testing ran against a local mock reproducing Fimfiction markup. The app does not bypass Cloudflare. The user completes any check in the built-in browser, and requests can then run through that browser session (same-origin fetch). TLS verification is never disabled; certifi supplies the CA bundle.
6. **Fallback**: on user request, fimfetch.net is a secondary source. Its copy is validated the same way, except the chapter count (the archive copy may be older), and it is recorded in `stories.source`.
7. **Reading position**: stored as chapter index + fraction within the chapter (robust to font/width changes), polled every second and saved at most every few seconds.
8. **Windows XP**: not feasible. See README "Windows compatibility".
