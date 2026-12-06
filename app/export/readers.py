"""Standalone offline readers written into exports.

  html     index.html + reader/  - ES5 JavaScript reader (no network, no server). Runs in any browser from
           about 2012 on: Windows XP (Firefox ESR / Chrome 49 / IE9+ under Vista), Vista+, Windows 10/11,
           Linux old and new, FreeBSD, Android, macOS. Search, sort, filters, folders/groups/authors,
           covers, reading progress + bookmarks (browser localStorage).
  static   legacy/  - plain HTML 3.2-style pages, no JavaScript or CSS needed. Windows 9x (IE4+/Netscape),
           old Linux, text browsers (Lynx, Links, DOS Arachne).
  dos      DOS/  - 8.3 file names, plain-text stories (CP437), INDEX.TXT, READ.BAT and PAGER.COM (own pager,
           works in MS-DOS, FreeDOS and DOSBox, which has no MORE).
  android  android/FAG-Reader.apk  - the Android reader app (imports this archive).
None of the readers download, log in or index anything.
"""
from __future__ import annotations

import html as _html
import os
import re
import textwrap
from typing import Any, Dict

from .. import paths

READERS = {
    "html": "Modern HTML reader (Windows XP+ with a modern browser, Vista, 10/11, Linux, FreeBSD, Android, macOS)",
    "static": "Legacy static HTML (Windows 9x, old Linux, text browsers; no JavaScript)",
    "dos": "DOS text reader (MS-DOS / FreeDOS: 8.3 names, READ.BAT)",
    "android": "Android reader app (APK)",
}


def write_reader(kind: str, sink, data: Dict[str, Any]) -> None:
    {"html": _html_reader, "static": _static_reader, "dos": _dos_reader, "android": _android}[kind](sink, data)


# ---------------------------------------------------------------- modern html
def _html_reader(sink, data):
    from . import themepack
    default = themepack.write_themes(sink, getattr(sink, "settings", None))
    sink.add_bytes(INDEX_HTML.replace("{default}", default).encode("utf-8"), "index.html")
    sink.add_bytes(READER_JS.encode("utf-8"), "reader/reader.js")
    _read_copies(sink, data, default)


def _read_copies(sink, data, default):
    """read.html: a COPY of each story with the reader bar and theme injected; story.html itself stays untouched."""
    if getattr(sink, "_fag_read_copies", False):
        return
    sink._fag_read_copies = True
    sink.add_bytes(READER_CSS.encode("utf-8"), "reader/reader.css")
    sink.add_bytes(PAGE_JS.encode("utf-8"), "reader/page.js")
    for st in data["stories"]:
        rel = st.get("html_path")
        if not rel:
            continue
        src = _story_bytes(sink, rel)
        if src is None:
            continue
        depth = "../" * (rel.count("/") + 1)
        inj = ('<link rel="stylesheet" href="{d}reader/reader.css"><link rel="stylesheet" id="fagtheme" href="{d}themes/{t}.css">'
               '<script>var FAG_ID={id},FAG_ROOT="{d}";</script><script src="{d}themes/themes.js"></script>'
               '<script src="{d}themes/theme.js"></script><script src="{d}reader/page.js"></script>'
               .format(d=depth, t=default, id=int(st["id"]))).encode()
        cov = st.get("cover_path") or ""
        if cov and cov.rsplit("/", 1)[0] == rel.rsplit("/", 1)[0]:
            # the original page points at the cover on fimfiction.net; the copy uses the archived one (offline)
            src = re.sub(rb'(<img[^>]*class="cover"[^>]*src=")[^"]*(")',
                         lambda m: m.group(1) + cov.rsplit("/", 1)[1].encode("utf-8") + m.group(2), src, count=1)
        # mark the copy so the theme CSS applies even without JavaScript (Dillo, IE3/4 with scripts off, ...)
        src = re.sub(rb"<html(?![^>]*class=)", b'<html class="fagstory"', src, count=1, flags=re.I)
        low = src.lower()
        i = low.find(b"</head>")
        out = src[:i] + inj + src[i:] if i >= 0 else inj + src
        sink.add_bytes(out, "stories/" + rel.rsplit("/", 1)[0] + "/read.html")


def _story_bytes(sink, rel):
    """Original story bytes from the library (the archive copy is identical)."""
    p = os.path.join(sink.src_root, *rel.split("/"))
    return open(p, "rb").read() if os.path.isfile(p) else None


# ---------------------------------------------------------------- static html
def _static_reader(sink, data):
    """HTML 3.2-style pages: readable with no JavaScript or CSS (Windows 9x, IE4+, Netscape, Lynx).  The export's
    default theme is applied with <body> attributes; browsers with JavaScript can switch themes (themes.html)."""
    from . import themepack
    e = _html.escape
    default = themepack.write_themes(sink, getattr(sink, "settings", None))
    _read_copies(sink, data, default)
    ent = sink._fag_theme_entries.get(default, {})
    bg_attr = (' background="../themes/%s"' % ent["legacy_bg"]) if ent.get("legacy_bg") else ""
    stories = sorted(data["stories"], key=lambda s: (s.get("title") or "").lower())
    head = (('<html><head><meta http-equiv="Content-Type" content="text/html; charset=utf-8">'
            '<title>%s</title><link rel="stylesheet" id="fagtheme" href="../themes/' + default + '.css">'
            '<script language="JavaScript" src="../themes/themes.js"></script>'
            '<script language="JavaScript">var FAG_ROOT="../";</script>'
            '<script language="JavaScript" src="../themes/theme.js"></script></head>'
            '<body class="legacy" bgcolor="%s" text="%s" link="%s" vlink="%s"%s>')
            % ("%s", ent.get("bg", "#f4ecd8"), ent.get("text", "#333333"), ent.get("link", "#3b68af"),
               ent.get("link", "#29528f"), bg_attr))
    nav = '<p><a href="index.html">All stories</a> | <a href="folders.html">Folders</a> | <a href="themes.html">Themes</a></p>'

    def read_link(s):
        from urllib.parse import quote
        return quote("../stories/" + s["html_path"].rsplit("/", 1)[0] + "/read.html")
    rows = []
    for s in stories:
        rows.append('<tr><td><a href="%s">%s</a></td><td>%s</td><td>%s</td><td align="right">%s</td><td>%s</td></tr>'
                    % (e(read_link(s)), e(s.get("title") or ""), e(s.get("author") or ""), e(s.get("rating") or ""),
                       "{:,}".format(s.get("words") or 0), e(", ".join((s.get("tags") or [])[:6]))))
    body = (head % "FAG archive") + '<h1>FAG archive</h1><p>%d stories.</p>%s' % (len(stories), nav)
    body += '<table border="1" cellpadding="3" cellspacing="0"><tr><th>Title</th><th>Author</th><th>Rating</th><th>Words</th><th>Tags</th></tr>'
    body += "\n".join(rows) + "</table></body></html>"
    sink.add_bytes(body.encode("utf-8"), "legacy/index.html")
    by_id = {s["id"]: s for s in data["stories"]}
    f_out = (head % "Folders") + '<h1>Folders</h1>%s<ul>' % nav
    for f in data["folders"]:
        mem = [by_id[i] for i in data["memberships"].get(str(f["id"]), []) if i in by_id]
        page = "folder-%d.html" % f["id"]
        f_out += '<li><a href="%s">%s</a> (%d)</li>' % (page, e(f["name"]), len(mem))
        p = (head % e(f["name"])) + '<h1>%s</h1>%s<ul>' % (e(f["name"]), nav)
        p += "".join('<li><a href="%s">%s</a> by %s</li>' % (e(read_link(s)), e(s["title"] or ""), e(s.get("author") or ""))
                     for s in mem)
        sink.add_bytes((p + "</ul></body></html>").encode("utf-8"), "legacy/" + page)
    sink.add_bytes((f_out + "</ul></body></html>").encode("utf-8"), "legacy/folders.html")
    th = (head % "Themes") + "<h1>Themes</h1>%s" % nav
    th += ("<p>This archive was exported with the <b>%s</b> theme. With JavaScript switched on you can pick another "
           "one below; your choice is remembered in a cookie. Without JavaScript the export theme is used.</p><ul>"
           % e(ent.get("name") or default))
    for tid, en in sink._fag_theme_entries.items():
        th += ('<li><a href="index.html" onclick="fagSetTheme(\'%s\'); return true;">%s</a></li>' % (tid, e(en["name"])))
    th += "</ul><p>Theme files: <a href=\"../themes/packages/\">themes/packages</a> (.fagtheme, importable in FAG on " \
          "Windows, Linux and Android).</p></body></html>"
    sink.add_bytes(th.encode("utf-8"), "legacy/themes.html")


# ---------------------------------------------------------------------- dos
def _dos_text(raw: bytes) -> str:
    t = raw.decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style|head).*?</\1>", "", t)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</h\d>|</li>|<hr[^>]*>", "\n", t)
    t = re.sub(r"(?i)<h\d[^>]*>", "\n\n", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = _html.unescape(t)
    t = t.replace("—", "--").replace("–", "-").replace("’", "'").replace("‘", "'") \
        .replace("“", '"').replace("”", '"').replace("…", "...")
    out = []
    for para in re.split(r"\n\s*\n|\n", t):
        para = " ".join(para.split())
        out.append(textwrap.fill(para, 78) if para else "")
    return re.sub(r"\n{3,}", "\n\n", "\r\n".join(out))


def _dos_reader(sink, data):
    lines = ["FAG ARCHIVE - STORY INDEX", "Type READ nnnn to read a story (e.g. READ 0001).", ""]
    for n, s in enumerate(sorted(data["stories"], key=lambda s: (s.get("title") or "").lower()), 1):
        raw = _story_bytes(sink, s["html_path"])
        if raw is None:
            continue
        name = "S%04d.TXT" % n
        txt = _dos_text(raw)
        sink.add_bytes(txt.encode("cp437", "replace").replace(b"\n", b"\n"), "DOS/" + name)
        title = (s.get("title") or "").encode("cp437", "replace").decode("cp437")
        lines.append("%04d  %-50.50s %s" % (n, title, (s.get("author") or "")[:20]))
    sink.add_bytes("\r\n".join(lines).encode("cp437", "replace"), "DOS/INDEX.TXT")
    # own pager: DOSBox and some DOS versions have no MORE command
    sink.add_file(paths.asset("dos", "PAGER.COM"), "DOS/PAGER.COM")
    bat = ("@ECHO OFF\r\nIF \"%1\"==\"\" GOTO IDX\r\nIF NOT EXIST S%1.TXT GOTO IDX\r\nPAGER S%1.TXT\r\nGOTO END\r\n"
           ":IDX\r\nPAGER INDEX.TXT\r\nECHO Type READ followed by a story number, e.g. READ 0001\r\n:END\r\n")
    sink.add_bytes(bat.encode("ascii"), "DOS/READ.BAT")


# ------------------------------------------------------------------ android
def _android(sink, data):
    apk = paths.asset("readers", "FAG-Reader.apk")
    if os.path.isfile(apk):
        sink.add_file(apk, "android/FAG-Reader.apk")
    else:
        sink.add_bytes(b"The Android reader APK was not bundled with this build of FAG.\n", "android/README.txt")


# ------------------------------------------------------------- web assets
INDEX_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>FAG archive</title><link rel="stylesheet" href="reader/reader.css">
<link rel="stylesheet" id="fagtheme" href="themes/{default}.css">
<script src="themes/themes.js"></script><script src="themes/theme.js"></script></head>
<body class="lib"><div id="top"><span id="logo"></span><b>FAG archive</b>
<input id="q" placeholder="Search titles, authors, tags, characters..." autocomplete="off">
<select id="sort"><option value="title">Title</option><option value="author">Author</option>
<option value="words">Words</option><option value="updated">Updated</option><option value="progress">Progress</option></select>
<select id="rating"><option value="">Any rating</option><option>Everyone</option><option>Teen</option><option>Mature</option></select>
<span id="count"></span> <span id="themesel"></span></div>
<div id="wrap"><div id="side"></div><div id="list"></div></div>
<noscript><p>JavaScript is off. Open <a href="legacy/index.html">legacy/index.html</a> if it was exported.</p></noscript>
<script src="library.js"></script><script src="reader/reader.js"></script></body></html>
"""

READER_CSS = r"""
body{margin:0;font-family:"Segoe UI",Tahoma,Verdana,sans-serif;font-size:14px;color:#333;background:#ece6db}
#top{background:#3b5480;color:#f4f1ea;padding:8px 12px}#top input{width:40%;padding:4px;margin:0 8px}
#top select{padding:3px}#count{margin-left:10px;opacity:.85}
#wrap{display:table;width:100%}#side{display:table-cell;width:230px;vertical-align:top;background:#f8f5ee;
border-right:1px solid #d6cdbd;padding:8px}#list{display:table-cell;vertical-align:top;padding:8px 12px}
#side a{display:block;padding:3px 4px;color:#3b68af;text-decoration:none;border-radius:3px}
#side a.sel{background:#dde7f5}#side .h{font-size:11px;font-weight:bold;color:#7d7466;margin:10px 0 3px}
#side .sub{padding-left:14px}
.card{background:#fdfbf7;border:1px solid #d6cdbd;border-radius:5px;margin:0 0 10px;overflow:hidden}
.card .hd{background:#f1ece2;padding:6px 10px;border-bottom:1px solid #e4ddd0}
.card .hd a{font-size:16px;font-weight:bold;color:#3b68af;text-decoration:none}
.card .by{color:#7d7466}.card .bd{padding:8px 10px}.card img{float:left;width:90px;height:128px;object-fit:cover;
margin:0 12px 6px 0;border:1px solid #d6cdbd;border-radius:3px}
.r{display:inline-block;color:#fff;border-radius:3px;padding:0 5px;margin-right:6px;font-weight:bold;font-size:11px}
.rE{background:#78ac40}.rT{background:#e8a121}.rM{background:#c03d2f}
.tag{display:inline-block;background:#f1ece2;border:1px solid #d6cdbd;border-radius:3px;padding:0 5px;margin:2px 3px 2px 0;font-size:11px}
.meta{color:#7d7466;font-size:12px;clear:both;padding-top:4px}.bar{height:5px;background:#e3dccf;border-radius:3px;width:200px;display:inline-block}
.bar i{display:block;height:5px;background:#3b68af;border-radius:3px}
#fagbar{position:fixed;top:0;left:0;right:0;background:#3b5480;color:#fff;padding:5px 10px;font:13px Tahoma,sans-serif;z-index:9}
#fagbar a,#fagbar button{color:#fff;background:none;border:1px solid #6d86b3;border-radius:3px;margin-right:6px;padding:1px 6px;cursor:pointer;text-decoration:none}
body.story{padding-top:34px}#fagbar select{padding:1px 2px;margin-right:6px}
#top select.th{margin-left:8px}
@media (max-width:700px){#side{display:none}#top input{width:90%}}
"""

READER_JS = r"""
(function(){
var L=window.FAG_LIBRARY||{stories:[],folders:[],memberships:{},groups:[],authors:[]};
function $(id){return document.getElementById(id);}
function esc(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function store(k,v){try{if(v===undefined){return JSON.parse(localStorage.getItem(k)||'null');}localStorage.setItem(k,JSON.stringify(v));}catch(e){return null;}}
var current=null; // folder id or null
function progress(s){var p=store('fag-pos-'+s.id);return p?p.pct:((s.reading&&s.reading.percent)||0);}
function hay(s){return (s.title+' '+s.author+' '+(s.description||'')+' '+(s.tags||[]).join(' ')+' '+(s.characters||[]).join(' ')).toLowerCase();}
for(var i=0;i<L.stories.length;i++){L.stories[i]._h=hay(L.stories[i]);}
function side(){
 var h='<a href="#" data-f="" class="'+(current===null?'sel':'')+'">All stories ('+L.stories.length+')</a>';
 var kids={};for(var i=0;i<L.folders.length;i++){var f=L.folders[i];var p=f.parent_id||0;(kids[p]=kids[p]||[]).push(f);}
 function tree(pid,depth){var a=kids[pid]||[],o='';a.sort(function(x,y){return x.name<y.name?-1:1;});
  for(var j=0;j<a.length;j++){var f=a[j];o+='<a href="#" data-f="'+f.id+'" class="'+(current===f.id?'sel ':'')+(depth?'sub':'')+'" style="padding-left:'+(4+depth*14)+'px">'+esc(f.name)+' ('+(L.memberships[f.id]||[]).length+')</a>'+tree(f.id,depth+1);}
  return o;}
 var gs={};for(var g=0;g<L.groups.length;g++){gs[L.groups[g].id]=L.groups[g];}
 var top=kids[0]||[];var byGroup={},authors=[],plain=[];
 for(var k=0;k<top.length;k++){var t=top[k];if(t.group_id){(byGroup[t.group_id]=byGroup[t.group_id]||[]).push(t);}else if(t.kind==='author'){authors.push(t);}else{plain.push(t);}}
 for(var gid in byGroup){h+='<div class="h">'+esc((gs[gid]||{}).name||('Group '+gid))+'</div>';var save=kids[0];kids[0]=byGroup[gid];h+=tree(0,0);kids[0]=save;}
 if(authors.length){h+='<div class="h">AUTHORS</div>';var s2=kids[0];kids[0]=authors;h+=tree(0,0);kids[0]=s2;}
 if(plain.length){h+='<div class="h">FOLDERS</div>';var s3=kids[0];kids[0]=plain;h+=tree(0,0);kids[0]=s3;}
 $('side').innerHTML=h;
 var as=$('side').getElementsByTagName('a');for(var n=0;n<as.length;n++){as[n].onclick=function(){var v=this.getAttribute('data-f');current=v?parseInt(v,10):null;side();render();return false;};}
}
function render(){
 var q=$('q').value.toLowerCase().split(/\s+/),rt=$('rating').value,so=$('sort').value,out=[];
 var mem=null;if(current!==null){mem={};var m=L.memberships[current]||[];for(var i=0;i<m.length;i++){mem[m[i]]=1;}}
 for(var j=0;j<L.stories.length;j++){var s=L.stories[j],ok=true;if(mem&&!mem[s.id])continue;if(rt&&s.rating!==rt)continue;
  for(var k=0;k<q.length;k++){if(q[k]&&s._h.indexOf(q[k])<0){ok=false;break;}}if(ok)out.push(s);}
 out.sort(function(a,b){if(so==='words')return (b.words||0)-(a.words||0);if(so==='updated')return (b.updated||'')<(a.updated||'')?-1:1;
  if(so==='progress')return progress(b)-progress(a);var x=(a[so]||'').toLowerCase(),y=(b[so]||'').toLowerCase();return x<y?-1:x>y?1:0;});
 $('count').innerHTML=out.length+' stories';
 var h=[];for(var n=0;n<Math.min(out.length,600);n++){var s=out[n],dir=s.html_path.replace(/\/[^\/]*$/,'');
  var tags='';for(var t=0;t<(s.tags||[]).length&&t<8;t++){tags+='<span class="tag">'+esc(s.tags[t])+'</span>';}
  var pct=Math.round(progress(s));
  h.push('<div class="card"><div class="hd"><span class="r r'+esc((s.rating||' ').charAt(0))+'">'+esc((s.rating||'?').charAt(0))+'</span><a href="stories/'+esc(dir)+'/read.html">'+esc(s.title)+'</a> <span class="by">by '+esc(s.author)+'</span></div><div class="bd">'+
   (s.cover_path?'<img src="stories/'+esc(s.cover_path)+'" alt="">':'')+esc((s.short_description||s.description||'').slice(0,400))+'<div>'+tags+'</div>'+
   '<div class="meta">'+(s.words||0).toLocaleString()+' words &middot; '+(s.chapters||0)+' chapters &middot; '+esc(s.status||'')+' &middot; <span class="bar"><i style="width:'+pct+'%"></i></span> '+pct+'%</div></div></div>');}
 if(out.length>600){h.push('<p>Showing the first 600 - refine the search.</p>');}
 $('list').innerHTML=h.join('');
}
$('q').onkeyup=render;$('sort').onchange=render;$('rating').onchange=render;side();render();
if(window.fagThemeSelect){$('themesel').innerHTML=fagThemeSelect('th');}
})();
"""

PAGE_JS = r"""
(function(){
function st(k,v){try{if(v===undefined)return JSON.parse(localStorage.getItem(k)||'null');localStorage.setItem(k,JSON.stringify(v));}catch(e){return null;}}
var key='fag-pos-'+FAG_ID,prefs=st('fag-prefs')||{size:0};
function apply(){if(prefs.size){document.body.style.fontSize=prefs.size+'px';}document.body.className='story';st('fag-prefs',prefs);}
function cur(){var v=parseInt((window.getComputedStyle?getComputedStyle(document.body,null).fontSize:'')||'19',10);return v||19;}
window.onload=function(){
 var b=document.createElement('div');b.id='fagbar';
 b.innerHTML='<a href="'+FAG_ROOT+'index.html">&#8592; Library</a><button id="fs-">A-</button><button id="fs+">A+</button>'+
  (window.fagThemeSelect?fagThemeSelect('th'):'')+'<button id="bm">Bookmark</button><button id="gb">Go to bookmark</button><span id="pc"></span>';
 document.body.insertBefore(b,document.body.firstChild);apply();
 document.getElementById('fs-').onclick=function(){prefs.size=Math.max(12,(prefs.size||cur())-1);apply();};
 document.getElementById('fs+').onclick=function(){prefs.size=Math.min(34,(prefs.size||cur())+1);apply();};
 document.getElementById('bm').onclick=function(){st(key+'-bm',frac());alert('Bookmarked');};
 document.getElementById('gb').onclick=function(){var f=st(key+'-bm');if(f!==null)go(f);};
 var p=st(key);if(p)setTimeout(function(){go(p.frac);},50);
 setInterval(function(){var f=frac();st(key,{frac:f,pct:Math.round(f*100)});document.getElementById('pc').innerHTML=' '+Math.round(f*100)+'%';},2000);
};
function max(){return Math.max(1,(document.documentElement.scrollHeight||document.body.scrollHeight)-window.innerHeight);}
function frac(){return Math.min(1,(window.pageYOffset||document.documentElement.scrollTop)/max());}
function go(f){window.scrollTo(0,f*max());}
})();
"""
