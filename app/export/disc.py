"""Optical-disc preparation: capacity planning, multi-volume split, ISO 9660:1999
+ Rock Ridge + UDF 2.60 images (pycdlib, pure Python, works on Windows/Linux),
post-build verification, and hand-off to the OS burner.

Building an image is not burning a disc: burn_image() only launches the
platform's burning tool; FAG cannot confirm the physical result.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional

from . import archive

MB = 1000 * 1000
CAPACITIES = {                      # usable bytes (2048-byte sectors) for common recordable media
    "CD-R (700 MB)": 360000 * 2048,
    "DVD-R (4.7 GB)": 2295104 * 2048,
    "DVD-DL (8.5 GB)": 4173824 * 2048,
    "BD-R (25 GB)": 12219392 * 2048,
    "BD-XL (100 GB)": 48878592 * 2048,
    "BD-XL (128 GB)": 62500864 * 2048,
}
READER_RESERVE = {"html": 400_000, "static": 50_000, "dos": 0, "android": 8 * MB}


def _story_size(db, settings, sid) -> int:
    st = db.get_story(sid)
    root = settings.stories_dir()
    n = 0
    for rel in (st.get("html_path"), st.get("cover_path")):
        if rel and os.path.isfile(os.path.join(root, rel)):
            n += os.path.getsize(os.path.join(root, rel))
    if "dos" in (settings.get("_disc_readers") or []):
        n += n // 2
    return n * (2 if "html" in (settings.get("_disc_readers") or []) else 1) + 8192   # read.html copy + fs overhead


def plan(db, settings, sel, capacity: int, readers=()) -> List[Dict[str, Any]]:
    """Split a selection into volumes; a story's files never span two discs."""
    settings.data["_disc_readers"] = list(readers)
    base = 2 * MB + sum(READER_RESERVE.get(r, 0) for r in readers)       # library.json, manifest, readers, fs
    per_story_meta = 3000
    if capacity <= base:
        raise ValueError("capacity too small")
    vols, cur, used = [], [], base
    for sid in sel["story_ids"]:
        need = _story_size(db, settings, sid) + per_story_meta
        if need + base > capacity:
            raise ValueError("story %d (%d bytes) does not fit on one disc of this size" % (sid, need))
        if used + need > capacity and cur:
            vols.append(cur)
            cur, used = [], base
        cur.append(sid)
        used += need
    if cur:
        vols.append(cur)
    out = []
    for i, ids in enumerate(vols, 1):
        est = base + sum(_story_size(db, settings, s) + per_story_meta for s in ids)
        out.append({"number": i, "of": len(vols), "story_ids": ids, "estimate": est})
    settings.data.pop("_disc_readers", None)
    return out


class IsoSink:
    """archive.Sink-compatible writer that lays files out in an ISO image."""

    def __init__(self, vol_ident: str):
        import pycdlib
        self.iso = pycdlib.PyCdlib()
        self.iso.new(interchange_level=4, rock_ridge="1.09", udf="2.60", vol_ident=vol_ident[:32])
        self.dirs = {""}
        self.files: List[Dict[str, Any]] = []
        self.fps = []
        self.as_zip = False

    def _mkdirs(self, arc):
        parts = arc.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            d = "/".join(parts[:i])
            if d not in self.dirs:
                self.iso.add_directory("/" + d, rr_name=parts[i - 1], udf_path="/" + d)
                self.dirs.add(d)

    def _add(self, fp, length, arc):
        self._mkdirs(arc)
        self.iso.add_fp(fp, length, "/" + arc, rr_name=arc.rsplit("/", 1)[-1], udf_path="/" + arc)

    def add_file(self, src, arc, record=True):
        h = hashlib.sha256()
        with open(src, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        fp = open(src, "rb")
        self.fps.append(fp)
        size = os.path.getsize(src)
        self._add(fp, size, arc)
        if record:
            self.files.append({"path": arc, "size": size, "sha256": h.hexdigest()})

    def add_bytes(self, data, arc, record=True):
        self._add(io.BytesIO(data), len(data), arc)
        if record:
            self.files.append({"path": arc, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    def close(self, ok=True):
        pass

    def write(self, path):
        tmp = path + ".part"
        self.iso.write(tmp)
        self.iso.close()
        for fp in self.fps:
            fp.close()
        os.replace(tmp, path)


def build(db, settings, sel, out_dir: str, capacity: int, readers=(), label: str = "FAG",
          progress: Optional[Callable[[int, int, str], None]] = None, cancel=None) -> List[Dict[str, Any]]:
    """Create one verified ISO per volume. Returns [{path, size, verified, ...}]."""
    os.makedirs(out_dir, exist_ok=True)
    vols = plan(db, settings, sel, capacity, readers)
    results = []
    for v in vols:
        if cancel is not None and cancel.is_set():
            raise archive.ExportCancelled()
        name = "%s_%02d_of_%02d.iso" % (label, v["number"], v["of"])
        sink = IsoSink("%s_%d" % (label.upper()[:24], v["number"]))
        sub = {"story_ids": v["story_ids"], "folder_ids": sel["folder_ids"]}
        man = archive.write_archive(db, settings, sub, None, readers=readers, sink=sink,
                                    progress=(lambda n, t, s, v=v: progress and progress(n, t, "Disc %d/%d: %s" % (v["number"], v["of"], s))),
                                    cancel=cancel, volume={"number": v["number"], "of": v["of"], "label": label})
        path = os.path.join(out_dir, name)
        sink.write(path)
        size = os.path.getsize(path)
        ver = verify_iso(path)
        results.append({"path": path, "size": size, "fits": size <= capacity, "verified": ver["ok"],
                        "checked": ver["checked"], "stories": len(v["story_ids"]), "number": v["number"], "of": v["of"]})
        with open(path + ".sha256", "w") as f:
            f.write("%s  %s\n" % (_sha_file(path), name))
    with open(os.path.join(out_dir, "%s_volumes.json" % label), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=1)
    return results


def _sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_iso(path: str) -> Dict[str, Any]:
    """Read every file back out of the image and compare with its manifest checksum."""
    import pycdlib
    iso = pycdlib.PyCdlib()
    iso.open(path)
    try:
        b = io.BytesIO()
        iso.get_file_from_iso_fp(b, udf_path="/fag-archive.json")
        man = json.loads(b.getvalue())
        bad = []
        for e in man["files"]:
            h = hashlib.sha256()
            buf = io.BytesIO()
            try:
                iso.get_file_from_iso_fp(buf, udf_path="/" + e["path"])
            except Exception:
                bad.append(e["path"])
                continue
            h.update(buf.getvalue())
            if h.hexdigest() != e["sha256"]:
                bad.append(e["path"])
        return {"ok": not bad, "bad": bad, "checked": len(man["files"]), "manifest": man}
    finally:
        iso.close()


def burn_image(path: str) -> str:
    """Hand the image to the operating system's burner. Returns what was launched."""
    if sys.platform == "win32":
        tool = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "isoburn.exe")
        if os.path.exists(tool):
            subprocess.Popen([tool, "/Q", path])
            return "Windows Disc Image Burner"
        os.startfile(path)  # type: ignore[attr-defined]
        return "the default program for .iso files"
    for tool in ("brasero", "k3b", "xfburn"):
        exe = shutil.which(tool)
        if exe:
            subprocess.Popen([exe, path])
            return tool
    raise RuntimeError("No burning program found. Burn %s with e.g.: xorriso -as cdrecord -v dev=/dev/sr0 %s"
                       % (path, path))
