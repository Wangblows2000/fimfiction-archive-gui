"""HTTP client: cookies, rate limiting, error classification, two transports.

* direct  - ``requests`` session (default).  TLS certificates are verified
            against certifi's CA bundle; verification is never disabled.
* browser - requests are executed inside the embedded Chromium (QtWebEngine)
            profile, sharing its cookies.  Used when Fimfiction answers the
            direct client with a Cloudflare browser check: the user completes
            the check once in the built-in browser window, then downloads run
            through that same browser session.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from http.cookiejar import MozillaCookieJar
from typing import Callable, Optional, Tuple
from urllib.parse import urlsplit

import requests

from .. import APP_VERSION, paths
from ..metadata.parser import detect_problem_page

log = logging.getLogger(__name__)

USER_AGENT = "FAG/%s (personal offline reader; Windows)" % APP_VERSION

RETRYABLE = {"network", "server_error", "rate_limited", "incomplete", "invalid", "timeout"}
MESSAGES = {
    "challenge": "Fimfiction asked for a browser check (Cloudflare). Open Settings > Account > Browser and complete it.",
    "login_required": "This story requires you to be logged in (Settings > Account).",
    "forbidden": "Access denied by the server (HTTP 403).",
    "not_found": "Story not found (HTTP 404) - it may have been deleted or unpublished.",
    "unavailable": "Story is not available.",
    "mature_gate": "Mature content is hidden. Enable mature content in Settings and log in.",
    "rate_limited": "Rate limited by server (HTTP 429).",
    "server_error": "Server error.",
    "network": "Network error.",
    "timeout": "Request timed out.",
    "incomplete": "Incomplete download.",
    "invalid": "Downloaded file failed validation.",
    "cancelled": "Cancelled.",
    "excluded": "Excluded by tag blacklist.",
    "blocked": "Request was blocked by the website firewall.",
}


class FetchError(Exception):
    def __init__(self, code: str, detail: str = "", status: int = 0):
        self.code = code
        self.status = status
        self.detail = detail
        super().__init__(detail or MESSAGES.get(code, code))

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE

    def user_message(self) -> str:
        base = MESSAGES.get(self.code, self.code)
        if self.code in ("incomplete", "invalid", "excluded") and self.detail:
            return self.detail[:1].upper() + self.detail[1:]
        if self.detail and self.detail not in base:
            return "%s %s" % (base, self.detail)
        return base


class Cancelled(FetchError):
    def __init__(self):
        super().__init__("cancelled")


class RateLimiter:
    def __init__(self, delay: float):
        self.delay = max(0.0, float(delay))
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self, cancel: Optional[threading.Event] = None) -> None:
        with self._lock:
            now = time.monotonic()
            at = max(now, self._next)
            self._next = at + self.delay
        while True:
            left = at - time.monotonic()
            if left <= 0:
                return
            if cancel is not None and cancel.wait(min(left, 0.25)):
                raise Cancelled()
            elif cancel is None:
                time.sleep(min(left, 0.25))


def _ca_bundle() -> Optional[str]:
    try:
        import certifi
        p = certifi.where()
        return p if os.path.exists(p) else None
    except Exception:
        return None


class HttpClient:
    def __init__(self, settings, cookie_file: Optional[str] = None):
        self.settings = settings
        self.cookie_file = cookie_file or paths.cookies_path()
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.8"})
        ca = _ca_bundle()
        if ca:
            self.session.verify = ca
        self.limiter = RateLimiter(settings.get("request_delay", 1.0))
        self.browser = None              # set by UI: object with fetch(url, binary, timeout, cancel)
        self.browser_preferred = settings.get("transport") == "browser"
        self.challenge_listeners = []    # callables invoked when a browser check is required
        self._lock = threading.Lock()
        self.load_cookies()
        self.apply_mature_cookie()

    # ---------------------------------------------------------------- config
    @property
    def base_url(self) -> str:
        return (self.settings.get("base_url") or "https://www.fimfiction.net").rstrip("/")

    def reconfigure(self) -> None:
        self.limiter.delay = max(0.0, float(self.settings.get("request_delay", 1.0)))
        self.browser_preferred = self.settings.get("transport") == "browser"
        self.apply_mature_cookie()

    def domain(self) -> str:
        return urlsplit(self.base_url).hostname or "www.fimfiction.net"

    def apply_mature_cookie(self) -> None:
        dom = self.domain()
        if self.settings.get("view_mature", True):
            self.session.cookies.set("view_mature", "true", domain=dom, path="/")
        else:
            try:
                self.session.cookies.clear(dom, "/", "view_mature")
            except KeyError:
                pass

    # --------------------------------------------------------------- cookies
    def load_cookies(self) -> None:
        if not os.path.exists(self.cookie_file):
            return
        try:
            with open(self.cookie_file, "r", encoding="utf-8") as f:
                items = json.load(f)
            for c in items:
                self.session.cookies.set(c["name"], c["value"], domain=c.get("domain", ""), path=c.get("path", "/"))
        except Exception as e:
            log.warning("Could not load cookies: %s", e)

    def save_cookies(self) -> None:
        items = [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path, "expires": c.expires}
                 for c in self.session.cookies]
        paths.atomic_write_text(self.cookie_file, json.dumps(items, indent=1))

    def clear_cookies(self) -> None:
        self.session.cookies.clear()
        self.apply_mature_cookie()
        self.save_cookies()

    def import_cookies(self, text_or_path: str) -> int:
        """Import cookies from a Netscape cookies.txt file or a 'a=b; c=d' header string."""
        n = 0
        if os.path.exists(text_or_path):
            jar = MozillaCookieJar()
            jar.load(text_or_path, ignore_discard=True, ignore_expires=True)
            for c in jar:
                if "fimfiction" in c.domain or c.domain.lstrip(".") in self.domain():
                    self.session.cookies.set(c.name, c.value, domain=c.domain, path=c.path)
                    n += 1
        else:
            for part in re.split(r";\s*", text_or_path.strip()):
                if "=" in part:
                    k, v = part.split("=", 1)
                    if k.strip():
                        self.session.cookies.set(k.strip(), v.strip(), domain=self.domain(), path="/")
                        n += 1
        self.save_cookies()
        return n

    def set_cookie(self, name: str, value: str, domain: str, path: str = "/") -> None:
        self.session.cookies.set(name, value, domain=domain, path=path)

    # ------------------------------------------------------------- requests
    def _use_browser(self) -> bool:
        return self.browser is not None and (self.browser_preferred or self.settings.get("transport") == "browser")

    def _notify_challenge(self, url: str) -> None:
        for cb in list(self.challenge_listeners):
            try:
                cb(url)
            except Exception:
                log.exception("challenge listener failed")

    def _classify(self, status: int, text: str, final_url: str) -> None:
        problem = detect_problem_page(text, status)
        if problem is None and re.search(r"/(login|signin)(?:[/?#]|$)", urlsplit(final_url).path):
            problem = "login_required"
        if problem:
            raise FetchError(problem, "(HTTP %d, %s)" % (status, final_url), status)
        if status >= 400:
            raise FetchError("server_error" if status >= 500 else "forbidden", "(HTTP %d)" % status, status)

    def _is_main_host(self, url: str) -> bool:
        h = (urlsplit(url).hostname or "").lower()
        return not h or h == self.domain().lower()   # CDN images (cdn-img.fimfiction.net) go direct

    def get(self, url: str, cancel: Optional[threading.Event] = None, binary: bool = False,
            check: bool = True) -> Tuple[bytes, str, str, int]:
        """Fetch a whole response.  Returns (body, final_url, content_type, status)."""
        self.limiter.wait(cancel)
        main = self._is_main_host(url)
        if main and self._use_browser():
            return self._browser_get(url, cancel, binary, check)
        timeout = float(self.settings.get("timeout", 60))
        try:
            r = self.session.get(url, timeout=(min(20, timeout), timeout), allow_redirects=True)
            body = r.content
        except requests.exceptions.SSLError as e:
            raise FetchError("network", "TLS/certificate error: %s" % e)
        except requests.exceptions.Timeout:
            raise FetchError("timeout", url)
        except requests.exceptions.RequestException as e:
            raise FetchError("network", str(e))
        ctype = r.headers.get("Content-Type", "")
        if check:
            text = "" if binary and r.status_code < 400 else body.decode(r.encoding or "utf-8", "replace")
            try:
                self._classify(r.status_code, text, r.url)
            except FetchError as e:
                if main and e.code == "challenge" and self.settings.get("transport", "auto") == "auto" and self.browser is not None:
                    log.info("Cloudflare check on direct request; switching to browser transport")
                    self.browser_preferred = True
                    return self._browser_get(url, cancel, binary, check)
                if e.code == "challenge" and main:
                    self._notify_challenge(url)
                raise
        return body, r.url, ctype, r.status_code

    def get_text(self, url: str, cancel: Optional[threading.Event] = None) -> Tuple[str, str]:
        body, final, ctype, _ = self.get(url, cancel)
        m = re.search(r"charset=([\w-]+)", ctype or "")
        return body.decode(m.group(1) if m else "utf-8", "replace"), final

    def _browser_get(self, url, cancel, binary, check):
        timeout = float(self.settings.get("timeout", 60)) * 2
        status, final, ctype, body = self.browser.fetch(url, binary=binary, timeout=timeout, cancel=cancel)
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if status == 0:
            raise FetchError("network", "browser fetch failed: %s" % (body[:200].decode("utf-8", "replace") if body else ""))
        if check:
            text = "" if binary and status < 400 else body.decode("utf-8", "replace")
            try:
                self._classify(status, text, final)
            except FetchError as e:
                if e.code == "challenge":
                    self._notify_challenge(url)
                raise
        return body, final, ctype, status

    def download(self, url: str, fp, progress: Optional[Callable[[int, Optional[int]], None]] = None,
                 cancel: Optional[threading.Event] = None) -> Tuple[int, Optional[int], str]:
        """Stream ``url`` into the open binary file ``fp``.

        Returns (bytes_written, expected_length_or_None, content_type).  Raises
        FetchError('incomplete') if the connection ends early.
        """
        self.limiter.wait(cancel)
        main = self._is_main_host(url)
        if main and self._use_browser():
            body, final, ctype, status = self._browser_get(url, cancel, False, True)
            fp.write(body)
            if progress:
                progress(len(body), len(body))
            return len(body), len(body), ctype
        timeout = float(self.settings.get("timeout", 60))
        try:
            r = self.session.get(url, stream=True, timeout=(min(20, timeout), timeout), allow_redirects=True,
                                 headers={"Accept-Encoding": "identity"})
        except requests.exceptions.Timeout:
            raise FetchError("timeout", url)
        except requests.exceptions.RequestException as e:
            raise FetchError("network", str(e))
        with r:
            ctype = r.headers.get("Content-Type", "")
            if r.status_code >= 400 or "html" in ctype.lower() and r.status_code != 200:
                text = r.content[:200000].decode("utf-8", "replace")
                try:
                    self._classify(r.status_code, text, r.url)
                except FetchError as e:
                    if main and e.code == "challenge" and self.settings.get("transport", "auto") == "auto" and self.browser is not None:
                        self.browser_preferred = True
                        return self.download(url, fp, progress, cancel)
                    if e.code == "challenge" and main:
                        self._notify_challenge(url)
                    raise
            encoded = bool(r.headers.get("Content-Encoding", "").strip() not in ("", "identity"))
            cl = r.headers.get("Content-Length")
            expected = int(cl) if (cl and cl.isdigit() and not encoded) else None
            written = 0
            first = b""
            try:
                for chunk in r.iter_content(65536):
                    if cancel is not None and cancel.is_set():
                        raise Cancelled()
                    if not chunk:
                        continue
                    if len(first) < 20000:
                        first += chunk[:20000 - len(first)]
                    fp.write(chunk)
                    written += len(chunk)
                    if progress:
                        progress(written, expected)
            except FetchError:
                raise
            except (requests.exceptions.ChunkedEncodingError, requests.exceptions.ConnectionError) as e:
                log.info("Transfer of %s interrupted: %s", url, e)
                raise FetchError("incomplete", "incomplete download: the connection closed before the whole file arrived"
                                 + (" (expected %d bytes)" % expected if expected else ""))
            except requests.exceptions.RequestException as e:
                raise FetchError("network", str(e))
            # login/challenge pages served with 200
            problem = detect_problem_page(first.decode("utf-8", "replace"), r.status_code)
            if problem is None and re.search(r"/(login|signin)(?:[/?#]|$)", urlsplit(r.url).path):
                problem = "login_required"
            if problem:
                if main and problem == "challenge" and self.settings.get("transport", "auto") == "auto" and self.browser is not None:
                    self.browser_preferred = True
                    fp.seek(0)
                    fp.truncate()
                    return self.download(url, fp, progress, cancel)
                if problem == "challenge" and main:
                    self._notify_challenge(url)
                raise FetchError(problem, "(HTTP %d)" % r.status_code, r.status_code)
            if encoded and cl and cl.isdigit():
                raw_read = getattr(r.raw, "tell", lambda: None)()
                if raw_read is not None and raw_read < int(cl):
                    raise FetchError("incomplete", "received %d of %s compressed bytes" % (raw_read, cl))
            return written, expected, ctype
