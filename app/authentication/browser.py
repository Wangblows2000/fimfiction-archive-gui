"""Embedded-browser session (QtWebEngine).

* ``BrowserSession`` owns a persistent Chromium profile.  Its cookies are
  mirrored into the ``requests`` session so a browser login also logs in the
  direct downloader.
* ``BrowserSession.fetch`` lets worker threads execute a request inside the
  browser (same-origin ``fetch()`` with credentials) - the "browser
  transport" used when Fimfiction requires a browser check.  The check itself
  is always completed by the user in the visible ``BrowserDialog``.
"""
from __future__ import annotations

import base64
import itertools
import json
import logging
import os
import threading
from typing import Optional

from .. import paths
from ..qt import (HAS_WEBENGINE, QWebEnginePage, QWebEngineProfile, QWebEngineView, QtCore, QtWidgets, Qt,
                  QUrl, Signal, Slot)

log = logging.getLogger(__name__)

FETCH_JS = r"""
(function(id, url, binary){
  window.__ffa = window.__ffa || {};
  window.__ffa[id] = null;
  fetch(url, {credentials: 'include', redirect: 'follow'}).then(function(r){
    return r.arrayBuffer().then(function(buf){
      var bytes = new Uint8Array(buf), chunk = 0x8000, parts = [];
      for (var i = 0; i < bytes.length; i += chunk)
        parts.push(String.fromCharCode.apply(null, bytes.subarray(i, i + chunk)));
      window.__ffa[id] = {status: r.status, url: r.url, ctype: r.headers.get('content-type') || '', b64: btoa(parts.join(''))};
    });
  }).catch(function(e){ window.__ffa[id] = {status: 0, url: url, ctype: '', b64: btoa(String(e))}; });
  return true;
})(%s, %s, %s);
"""


class BrowserSession(QtCore.QObject):
    _request = Signal(int, str, bool)
    login_changed = Signal()

    def __init__(self, client, parent=None):
        super().__init__(parent)
        self.client = client
        self.available = HAS_WEBENGINE
        self._ids = itertools.count(1)
        self._waiters = {}
        self._pending = []
        self._ready = False
        self._loading = False
        if not self.available:
            return
        store = os.path.join(paths.sub("settings"), "webprofile")
        self.profile = QWebEngineProfile("FimfictionArchive", self)
        self.profile.setPersistentStoragePath(store)
        self.profile.setCachePath(os.path.join(store, "cache"))
        try:
            self.profile.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
        except Exception:
            pass
        cs = self.profile.cookieStore()
        cs.cookieAdded.connect(self._cookie_added)
        cs.cookieRemoved.connect(self._cookie_removed)
        cs.loadAllCookies()
        self.page = QWebEnginePage(self.profile, self)
        self.page.loadFinished.connect(self._page_loaded)
        self._request.connect(self._on_request, Qt.QueuedConnection)
        self.poll = QtCore.QTimer(self)
        self.poll.setInterval(150)
        self.poll.timeout.connect(self._poll)
        self._apply_mature_cookie()

    # -------------------------------------------------------------- cookies
    def _apply_mature_cookie(self):
        try:
            from ..qt import QtNetwork  # type: ignore
        except ImportError:
            try:
                from PySide6 import QtNetwork  # type: ignore
            except ImportError:
                from PySide2 import QtNetwork  # type: ignore
        if self.client.settings.get("view_mature", True):
            c = QtNetwork.QNetworkCookie(b"view_mature", b"true")
            c.setDomain(self.client.domain())
            c.setPath("/")
            self.profile.cookieStore().setCookie(c, QUrl(self.client.base_url))

    def _cookie_added(self, c):
        dom = c.domain().lstrip(".")
        if "fimfiction" not in dom and dom not in self.client.domain():
            return
        name = bytes(c.name()).decode("utf-8", "replace")
        val = bytes(c.value()).decode("utf-8", "replace")
        self.client.set_cookie(name, val, c.domain(), c.path() or "/")
        if name in ("session_token", "session", "remember_token") or "session" in name:
            self.client.save_cookies()
            self.login_changed.emit()

    def _cookie_removed(self, c):
        name = bytes(c.name()).decode("utf-8", "replace")
        try:
            self.client.session.cookies.clear(c.domain(), c.path() or "/", name)
        except KeyError:
            pass

    def clear(self):
        if self.available:
            self.profile.cookieStore().deleteAllCookies()
            self._ready = False

    # ---------------------------------------------------------------- fetch
    def fetch(self, url: str, binary: bool = False, timeout: float = 120.0, cancel: Optional[threading.Event] = None):
        """Blocking fetch, callable from worker threads only."""
        if not self.available:
            return 0, url, "", b"browser not available"
        rid = next(self._ids)
        ev = threading.Event()
        self._waiters[rid] = [ev, None]
        self._request.emit(rid, url, binary)
        waited = 0.0
        while not ev.wait(0.25):
            waited += 0.25
            if (cancel is not None and cancel.is_set()) or waited > timeout:
                self._waiters.pop(rid, None)
                return 0, url, "", b"timeout" if waited > timeout else b"cancelled"
        res = self._waiters.pop(rid, [None, None])[1] or {}
        try:
            body = base64.b64decode(res.get("b64") or "")
        except Exception:
            body = b""
        return int(res.get("status") or 0), res.get("url") or url, res.get("ctype") or "", body

    @Slot(int, str, bool)
    def _on_request(self, rid, url, binary):
        self._pending.append((rid, url, binary))
        if not self._ready:
            if not self._loading:
                self._loading = True
                self.page.load(QUrl(self.client.base_url + "/robots.txt"))
            return
        self._flush()

    def _page_loaded(self, ok):
        self._loading = False
        self._ready = True
        self._flush()

    def _flush(self):
        while self._pending:
            rid, url, binary = self._pending.pop(0)
            if rid not in self._waiters:
                continue
            self.page.runJavaScript(FETCH_JS % (json.dumps(str(rid)), json.dumps(url), "true" if binary else "false"), 0)
        if self._waiters and not self.poll.isActive():
            self.poll.start()

    def _poll(self):
        if not self._waiters:
            self.poll.stop()
            return
        for rid in list(self._waiters):
            def cb(v, rid=rid):
                if v and rid in self._waiters:
                    try:
                        self._waiters[rid][1] = json.loads(v)
                    except ValueError:
                        self._waiters[rid][1] = {"status": 0}
                    self._waiters[rid][0].set()
                    self.page.runJavaScript("delete window.__ffa[%s];" % json.dumps(str(rid)), 0)
            self.page.runJavaScript("window.__ffa && window.__ffa[%s] ? JSON.stringify(window.__ffa[%s]) : ''"
                                    % (json.dumps(str(rid)), json.dumps(str(rid))), 0, cb)


class BrowserDialog(QtWidgets.QDialog):
    """Visible browser for logging in or completing a site check."""

    def __init__(self, session: BrowserSession, url: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Fimfiction — browser")
        self.resize(1100, 780)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QtWidgets.QHBoxLayout()
        bar.setContentsMargins(8, 6, 8, 6)
        self.addr = QtWidgets.QLineEdit(url)
        self.addr.returnPressed.connect(lambda: self.view.load(QUrl(self.addr.text())))
        back = QtWidgets.QPushButton("←")
        reload_ = QtWidgets.QPushButton("↻")
        done = QtWidgets.QPushButton("Done")
        done.setProperty("primary", True)
        done.clicked.connect(self.accept)
        info = QtWidgets.QLabel("Log in or complete any check, then press Done. Your password is entered on fimfiction.net only.")
        info.setProperty("muted", True)
        bar.addWidget(back)
        bar.addWidget(reload_)
        bar.addWidget(self.addr, 1)
        bar.addWidget(done)
        lay.addLayout(bar)
        lay.addWidget(info)
        self.view = QWebEngineView(self)
        page = QWebEnginePage(session.profile, self.view)
        self.view.setPage(page)
        back.clicked.connect(self.view.back)
        reload_.clicked.connect(self.view.reload)
        self.view.urlChanged.connect(lambda u: self.addr.setText(u.toString()))
        lay.addWidget(self.view, 1)
        self.view.load(QUrl(url))
        self._session = session

    def done(self, r):
        self._session._ready = False   # reload the hidden page with fresh clearance cookies
        super().done(r)
