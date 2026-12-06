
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
