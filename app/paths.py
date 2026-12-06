"""Filesystem layout.  Everything lives next to the executable (portable app).

    <base>/stories/   <base>/database/library.db   <base>/settings/settings.json
    <base>/logs/application.log   <base>/backups/
The base directory can be overridden with FFA_HOME (used by tests).
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from typing import List


def base_dir() -> str:
    env = os.environ.get("FFA_HOME")
    if env:
        return os.path.abspath(env)
    if os.environ.get("APPIMAGE"):          # AppImage mounts read-only: keep data next to the .AppImage
        return os.path.dirname(os.path.abspath(os.environ["APPIMAGE"]))
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_dir() -> str:
    """Read-only bundled resources (assets/)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS  # type: ignore[attr-defined]
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def asset(*parts: str) -> str:
    return os.path.join(resource_dir(), "assets", *parts)


def sub(name: str) -> str:
    p = os.path.join(base_dir(), name)
    os.makedirs(p, exist_ok=True)
    return p


def database_path() -> str:
    return os.path.join(sub("database"), "library.db")


def settings_path() -> str:
    return os.path.join(sub("settings"), "settings.json")


def cookies_path() -> str:
    return os.path.join(sub("settings"), "cookies.json")


def log_path() -> str:
    return os.path.join(sub("logs"), "application.log")


def backups_dir() -> str:
    return sub("backups")


def default_stories_dir() -> str:
    return sub("stories")


_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}


def safe_name(name: str, max_len: int = 80) -> str:
    """Windows-safe directory name."""
    n = _BAD.sub("_", name or "").strip().rstrip(". ")
    n = re.sub(r"\s+", " ", n)[:max_len].rstrip(". ")
    if not n:
        n = "Untitled"
    if n.upper() in _RESERVED:
        n = "_" + n
    return n


def atomic_write_bytes(path: str, data: bytes, fsync: bool = True) -> None:
    """Write via a temporary file and os.replace, so `path` is never left half-written.
    With fsync=False the caller must call sync_files() on the written paths before relying on them
    (used by bulk imports: one flush per batch instead of one per file)."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            if fsync:
                os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sync_files(paths: List[str]) -> None:
    """Make files written with atomic_write_bytes(fsync=False) durable. POSIX: one os.sync() for the batch;
    elsewhere (Windows): flush each file."""
    if not paths:
        return
    if hasattr(os, "sync"):
        os.sync()
        return
    for p in paths:
        try:
            with open(p, "r+b") as f:
                os.fsync(f.fileno())
        except OSError:
            pass


def atomic_write_text(path: str, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))
