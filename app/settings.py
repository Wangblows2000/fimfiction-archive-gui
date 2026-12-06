"""JSON settings with defaults, atomic save, and corruption recovery."""
from __future__ import annotations

import copy
import json
import logging
import os
import threading

from . import paths

log = logging.getLogger(__name__)

DEFAULTS = {
    "base_url": "https://www.fimfiction.net",
    "stories_dir": "",            # empty = <app>/stories
    "concurrency": 2,
    "retry_count": 3,
    "request_delay": 1.0,         # seconds between requests (global)
    "timeout": 60,
    "transport": "auto",          # auto | direct | browser
    "view_mature": True,          # send Fimfiction's view_mature cookie
    "download_covers": True,
    "fetch_story_page": True,     # fetch /story/<id> for full metadata
    "skip_existing": True,
    "tag_blacklist_enabled": False,
    "tag_blacklist": [],
    "fallback_fimfetch": True,    # use fimfetch.net when Fimfiction fails
    "fimfetch_url": "https://fimfetch.net",
    "sidebar_collapsed": False,
    "theme": "fimfiction-light",  # app theme id (app/themes.py); old values light | dark are migrated
    "ui_scale": 1.0,
    "library_sort": "title",
    "library_sort_desc": False,
    "library_view": "cards",
    "folder_sorts": {},           # folder_id -> [key, desc]
    "reader": {
        "font_family": "Georgia",
        "font_size": 19,
        "line_height": 1.6,
        "paragraph_spacing": 0.9,
        "text_width": 760,
        "theme": "sepia",         # light | dark | sepia
        "indent": True,
    },
    "window_geometry": "",
    "auto_backup": True,
}


class Settings:
    def __init__(self, path: str | None = None):
        self.path = path or paths.settings_path()
        self._lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        if not os.path.exists(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                for k, v in loaded.items():
                    if k == "reader" and isinstance(v, dict):
                        self.data["reader"].update(v)
                    else:
                        self.data[k] = v
            if self.data.get("theme") in ("light", "dark"):      # 2.0.1 and older
                self.data["theme"] = "fimfiction-" + self.data["theme"]
        except Exception as e:  # corrupt settings: keep a copy and continue with defaults
            log.error("Settings file unreadable (%s); using defaults", e)
            try:
                os.replace(self.path, self.path + ".corrupt")
            except OSError:
                pass

    def save(self) -> None:
        with self._lock:
            paths.atomic_write_text(self.path, json.dumps(self.data, indent=2, sort_keys=True))

    def get(self, key, default=None):
        with self._lock:
            return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key, value, save: bool = True) -> None:
        with self._lock:
            self.data[key] = value
        if save:
            self.save()

    def reader(self) -> dict:
        with self._lock:
            r = copy.deepcopy(DEFAULTS["reader"])
            r.update(self.data.get("reader") or {})
            return r

    def set_reader(self, **kw) -> None:
        with self._lock:
            self.data.setdefault("reader", {}).update(kw)
        self.save()

    def stories_dir(self) -> str:
        d = self.get("stories_dir") or ""
        if not d:
            return paths.default_stories_dir()
        if not os.path.isabs(d):
            d = os.path.join(paths.base_dir(), d)
        os.makedirs(d, exist_ok=True)
        return d
