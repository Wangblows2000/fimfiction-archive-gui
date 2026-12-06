/* FAG theme bootstrap - ES3, works from IE4/Netscape 4 to current browsers. */
var FAG_THEME = (function () {
  var id = null, m;
  try { if (window.localStorage) { id = window.localStorage.getItem('fag-theme'); } } catch (e) {}
  if (!id && document.cookie) { m = document.cookie.match(/(^|; )fagtheme=([^;]*)/); if (m) { id = unescape(m[2]); } }
  var ok = false, i;
  if (window.FAG_THEMES) { for (i = 0; i < FAG_THEMES.length; i++) { if (FAG_THEMES[i].id == id) { ok = true; } } }
  return ok ? id : (window.FAG_DEFAULT_THEME || 'fimfiction-light');
})();
function fagThemeLink() { return document.getElementById ? document.getElementById('fagtheme') : (document.all ? document.all.fagtheme : null); }
function fagApplyTheme(id) {
  var l = fagThemeLink();
  if (l) { l.href = (window.FAG_ROOT || '') + 'themes/' + id + '.css'; }
}
function fagSetTheme(id) {
  FAG_THEME = id;
  try { if (window.localStorage) { window.localStorage.setItem('fag-theme', id); } } catch (e) {}
  var d = new Date(); d.setTime(d.getTime() + 400 * 86400000);
  document.cookie = 'fagtheme=' + escape(id) + '; expires=' + d.toGMTString() + '; path=/';
  fagApplyTheme(id);
}
function fagThemeSelect(cls) {
  var s = '<select class="' + (cls || '') + '" onchange="fagSetTheme(this.options[this.selectedIndex].value)" title="Theme">', i, t;
  if (!window.FAG_THEMES) { return ''; }
  for (i = 0; i < FAG_THEMES.length; i++) {
    t = FAG_THEMES[i];
    s += '<option value="' + t.id + '"' + (t.id == FAG_THEME ? ' selected' : '') + '>' + t.name + '</option>';
  }
  return s + '</select>';
}
if (window.FAG_ID && document.documentElement && (' ' + document.documentElement.className + ' ').indexOf(' fagstory ') < 0) { document.documentElement.className += ' fagstory'; }
fagApplyTheme(FAG_THEME);
