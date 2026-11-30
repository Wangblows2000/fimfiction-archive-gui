"""Fimfiction authentication.

Three legitimate ways to get a logged-in session (needed for mature stories
and for stories that require an account):

1. Browser login (recommended): log in on fimfiction.net inside the built-in
   browser window; its cookies are shared with the downloader.
2. Username/password: posts the site's own login form endpoint
   (``/ajax/login``) - best effort, the site may change it or require a
   browser check.  The password is never stored; only session cookies are.
3. Cookie import: a Netscape ``cookies.txt`` export or a ``name=value; ...``
   cookie header from your normal browser.
"""
from __future__ import annotations

import logging
from typing import Optional, Tuple

import requests

from ..downloader.http import FetchError, HttpClient
from ..metadata.parser import is_logged_in

log = logging.getLogger(__name__)


def check_login(client: HttpClient) -> Optional[str]:
    """Return the logged-in username (or 'user'), or None when anonymous."""
    text, _ = client.get_text(client.base_url + "/")
    return is_logged_in(text)


def login_with_password(client: HttpClient, username: str, password: str, remember: bool = True) -> Tuple[bool, str]:
    url = client.base_url + "/ajax/login"
    try:
        client.limiter.wait()
        r = client.session.post(url, data={"username": username, "password": password,
                                           "keep_logged_in": "true" if remember else "false"},
                                headers={"X-Requested-With": "XMLHttpRequest", "Referer": client.base_url + "/"},
                                timeout=30)
    except requests.exceptions.RequestException as e:
        return False, "Network error: %s" % e
    msg = ""
    try:
        j = r.json()
        if isinstance(j, dict) and j.get("error"):
            return False, str(j.get("error"))
    except ValueError:
        if "just a moment" in r.text[:3000].lower():
            return False, "Fimfiction requested a browser check. Use 'Log in with browser' instead."
    if r.status_code >= 400:
        return False, "Login failed (HTTP %d)" % r.status_code
    try:
        user = check_login(client)
    except FetchError as e:
        return False, e.user_message()
    if user:
        client.save_cookies()
        return True, user
    return False, msg or "Login was not accepted (check username/password, or use browser login)."


def logout(client: HttpClient) -> None:
    client.clear_cookies()
