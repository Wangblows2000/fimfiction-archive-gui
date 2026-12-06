"""Theme presets and the portable .fagtheme format."""
from __future__ import annotations

import json
import os
import zipfile

import pytest


@pytest.fixture()
def th(tmp_path, monkeypatch):
    monkeypatch.setenv("FFA_HOME", str(tmp_path))
    from app import themes
    return themes


EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "themes", "midnight-library.fagtheme")


def test_builtins_and_colors(th):
    ids = [t["id"] for t in th.list_themes()]
    assert ids[:2] == ["fimfiction-light", "fimfiction-dark"]
    assert th.app_colors(th.get("fimfiction-dark"))["bg"] == th.DARK["bg"]
    assert th.get("light")["id"] == "fimfiction-light"            # legacy setting value
    assert th.get("does-not-exist")["id"] == "fimfiction-light"   # safe fallback
    assert th.parse_color("rgb(59, 104, 175)") == "#3b68af"
    assert th.parse_color("#ABC") == "#aabbcc"
    assert th.parse_color("300,0,0") is None
    assert round(th.contrast("#000000", "#ffffff"), 1) == 21.0


def test_save_edit_duplicate_rename_delete(th):
    tid = th.save({"name": "My Theme", "base": "light", "app": {"bg": "#101010", "text": "#fafafa", "nope": "#000"}})
    assert tid == "my-theme"
    t = th.load(tid)
    assert t["app"] == {"bg": "#101010", "text": "#fafafa"}
    assert th.app_colors(t)["button_text"] == "#fafafa"          # derived from text
    dup = th.duplicate(tid)
    assert dup != tid and th.load(dup)["app"]["bg"] == "#101010"
    th.rename(dup, "Renamed")
    assert th.load(dup)["name"] == "Renamed"
    with pytest.raises(th.ThemeError):
        th.delete("fimfiction-light")
    with pytest.raises(th.ThemeError):
        th.rename("fimfiction-dark", "x")
    th.delete(dup)
    assert dup not in [x["id"] for x in th.list_themes()]


def test_example_import_export_roundtrip(th, tmp_path):
    tid, warns = th.import_package(EXAMPLE)
    assert tid == "midnight-library" and warns == []
    t = th.load(tid)
    assert th.asset_path(t, t["reader"]["bg_image"]).endswith("background.jpg")
    assert th.asset_path(t, t["logos"]["app"])
    # importing again never overwrites: a new id is used
    tid2, _ = th.import_package(EXAMPLE)
    assert tid2 == "midnight-library-2"
    out = th.export_package(tid, str(tmp_path / "x.fagtheme"))
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        data = json.loads(z.read("theme.json"))
    assert {"theme.json", "assets/background.jpg", "assets/logo-app.png"} <= names
    assert not any(n.startswith("/") or ".." in n for n in names)
    assert data["format"] == "fag-theme" and data["version"] == 1
    assert not any(os.sep in str(v) and os.path.isabs(str(v)) for v in data["reader"].values())
    # built-ins export as an explicit editable theme
    b = th.export_package("fimfiction-dark", str(tmp_path / "d.fagtheme"))
    tid3, _ = th.import_package(b)
    assert th.app_colors(th.load(tid3)) == th.app_colors(th.get("fimfiction-dark"))


def _pkg(path, theme, files=None):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("theme.json", json.dumps(theme))
        for n, d in (files or {}).items():
            z.writestr(n, d)
    return path


def test_import_rejects_bad_packages(th, tmp_path):
    good = {"format": "fag-theme", "version": 1, "name": "X"}
    with pytest.raises(th.ThemeError):
        th.import_package(_pkg(str(tmp_path / "a.fagtheme"), dict(good, version=9)))
    with pytest.raises(th.ThemeError):
        th.import_package(_pkg(str(tmp_path / "b.fagtheme"), {"format": "other"}))
    (tmp_path / "c.fagtheme").write_bytes(b"not a zip")
    with pytest.raises(th.ThemeError):
        th.import_package(str(tmp_path / "c.fagtheme"))
    # zip-slip and junk files are ignored, missing assets reported, colours sanitised
    png = zipfile.ZipFile(EXAMPLE).read("assets/logo-app.png")
    tid, warns = th.import_package(_pkg(str(tmp_path / "d.fagtheme"),
                                        dict(good, app={"bg": "javascript:alert(1)", "text": "#123456"},
                                             reader={"bg_image": "../../evil.png"}, logos={"app": "assets/l.png"}),
                                        {"../evil.png": png, "assets/l.png": png, "assets/notimage.png": b"hello"}))
    t = th.load(tid)
    assert t["app"] == {"text": "#123456"}
    assert "bg_image" not in t["reader"]
    assert t["logos"]["app"] == "assets/l.png"
    assert any("evil" in w for w in warns) and any("notimage" in w for w in warns)
    assert not os.path.exists(os.path.join(str(tmp_path), "evil.png"))
    assert not os.path.exists(os.path.join(th.themes_dir(), "evil.png"))


def test_contrast_warnings(th):
    bad = {"base": "light", "app": {"text": "#dddddd", "bg": "#eeeeee"}, "reader": {"fg": "#999999", "page_bg": "#aaaaaa"}}
    w = th.warnings_for(bad)
    assert any("Main text on the window background" in x for x in w)
    assert any("Reader text" in x for x in w)
    assert th.warnings_for(th.get("fimfiction-light")) == []


def test_settings_migration(tmp_path, monkeypatch):
    monkeypatch.setenv("FFA_HOME", str(tmp_path))
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"theme": "dark"}))
    from app.settings import Settings
    assert Settings(str(p)).get("theme") == "fimfiction-dark"


def test_install_examples_once(th, tmp_path):
    from app.settings import Settings
    s = Settings(str(tmp_path / "s.json"))
    assert th.install_examples(s) == ["midnight-library"]
    assert th.install_examples(s) == []                # never reinstalled over the user's copy


class _Sink:
    """Collects what the reader writers emit, like archive's sink."""
    def __init__(self):
        self.files = {}

    def add_bytes(self, data, arc, record=True):
        assert arc not in self.files, "written twice: " + arc
        self.files[arc] = data

    def add_file(self, src, arc, record=True):
        with open(src, "rb") as f:
            self.add_bytes(f.read(), arc)


def test_exported_reader_themes(th, tmp_path):
    import shutil
    import subprocess
    from app.export import readers, themepack
    from app.settings import Settings
    tid = th.import_package(EXAMPLE)[0]
    s = Settings(str(tmp_path / "s.json"))
    s.data["theme"] = tid
    root = tmp_path / "src"
    (root / "Story").mkdir(parents=True)
    orig = (b'<html><head><title>T</title></head><body><img class="cover" src="https://cdn.example/c.png" />'
            b'<p>Hello</p></body></html>')
    (root / "Story" / "story.html").write_bytes(orig)
    (root / "Story" / "cover.png").write_bytes(b"png")
    sink = _Sink()
    sink.src_root = str(root)
    sink.settings = s
    data = {"stories": [{"id": 7, "title": "T", "author": "A", "html_path": "Story/story.html",
                         "cover_path": "Story/cover.png", "tags": [], "words": 1}], "folders": [], "memberships": {}}
    readers.write_reader("html", sink, data)
    readers.write_reader("static", sink, data)      # second reader: theme files are not written twice
    f = sink.files
    for n in ("themes/themes.js", "themes/theme.js", "themes/%s.css" % tid, "themes/%s/bg.jpg" % tid,
              "themes/%s/logo.png" % tid, "themes/packages/%s.fagtheme" % tid, "themes/fimfiction-dark.css",
              "legacy/themes.html", "reader/page.js"):
        assert n in f, n
    assert b'FAG_DEFAULT_THEME = "%s"' % tid.encode() in f["themes/themes.js"]
    assert b'href="themes/%s.css"' % tid.encode() in f["index.html"]
    read = f["stories/Story/read.html"]
    assert read.startswith(b'<html class="fagstory">') and b'src="cover.png"' in read
    assert b"themes/theme.js" in read and "stories/Story/story.html" not in f     # the original is never rewritten
    assert b'bgcolor="%s"' % th.app_colors(th.get(tid))["bg"].encode() in f["legacy/index.html"]
    css = f["themes/%s.css" % tid].decode()
    assert "background-image:url(%s/bg.jpg)" % tid in css and "background:url" not in css.split("#logo")[0]
    # the package inside the export imports again
    p = tmp_path / "p.fagtheme"
    p.write_bytes(f["themes/packages/%s.fagtheme" % tid])
    assert th.load(th.import_package(str(p))[0])["name"] == th.load(tid)["name"]
    # ES3 syntax (old browsers) when node + acorn are available
    acorn = "/opt/node-tools/node_modules/acorn"
    if shutil.which("node") and os.path.isdir(acorn):
        for name, ver in (("themes/theme.js", 3), ("themes/themes.js", 3), ("reader/page.js", 3)):
            js = tmp_path / "x.js"
            js.write_bytes(f[name])
            r = subprocess.run(["node", "-e", "require(%r).parse(require('fs').readFileSync(%r,'utf8'),{ecmaVersion:%d})"
                                % (acorn, str(js), ver)], capture_output=True, text=True)
            assert r.returncode == 0, (name, r.stderr)


def test_dreamcast_themes(th, tmp_path):
    from app.export import dreamcast
    from app.settings import Settings
    tid = th.import_package(EXAMPLE)[0]
    s = Settings(str(tmp_path / "s.json"))
    s.data["theme"] = tid
    fag = tmp_path / "FAG"
    fag.mkdir()
    ids = dreamcast.write_themes(s, str(fag))
    lines = (fag / "THEMES.TXT").read_text("utf-8").splitlines()
    assert lines[0] == "default\t" + tid and ids[:2] == ["fimfiction-light", "fimfiction-dark"]
    rows = [l.split("\t") for l in lines[1:]]
    assert all(len(r) == 17 and all(len(c) == 6 for c in r[2:16]) for r in rows)   # what fagread.c parses
    k = ids.index(tid)
    assert rows[k][16] == "1" and (fag / "T" / ("%02d.RAW" % k)).stat().st_size == 640 * 480 * 2
    assert rows[0][16] == "0" and not (fag / "T" / "00.RAW").exists()


ANDROID_EXPORT = os.path.join(os.path.dirname(os.path.dirname(__file__)), "android", "core", "build",
                              "android-exported-midnight-library.fagtheme")


@pytest.mark.skipif(not os.path.isfile(ANDROID_EXPORT), reason="run the Android core tests first (gradle :core:test)")
def test_theme_exported_by_android_imports_on_desktop(th):
    tid, warn = th.import_package(ANDROID_EXPORT)
    t = th.load(tid)
    src = json.loads(zipfile.ZipFile(EXAMPLE).read("theme.json"))
    assert tid == "midnight-library" and not warn
    assert t["app"] == src["app"] and t["reader"]["page_bg"] == src["reader"]["page_bg"]
    assert th.asset_path(t, t["reader"]["bg_image"]) and th.asset_path(t, t["logos"]["reader"])


ANDROID_CSS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "android", "core", "build",
                           "android-midnight-library.css")


@pytest.mark.skipif(not os.path.isfile(ANDROID_CSS), reason="run the Android core tests first (gradle :core:test)")
def test_android_html_export_css_matches_desktop(th):
    """ThemePack.java is a port of themepack.theme_css: the same theme must give the same CSS on both platforms."""
    from app.export import themepack
    tid = th.import_package(EXAMPLE)[0]
    desktop = themepack.theme_css(th.load(tid), True, True)
    with open(ANDROID_CSS, encoding="utf-8") as f:
        assert f.read() == desktop
