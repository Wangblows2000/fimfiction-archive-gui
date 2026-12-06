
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
