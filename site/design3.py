# Design 3 (1 Dec): the approved wireframe layout + Gloot colours.
# Ideas as a grid of cards; tapping a card opens the idea in a panel (big video, swipe between examples,
# open line, insights, previous/next idea). Filter bar All / Gloot / Other brands above a full-width grid
# (like onform-viral-hq). The benefits and Best practices open as panels from two buttons in the title band;
# no side column, and the "What works in the best ones" row is not shown (the user, 1 Dec). Two colours per page: Gloot pink for
# the brand (logo, My link, GLOOT badge) and the product's own colour (band behind the title, selected tab).
# No idea number pills on the cards (the user, 1 Dec). Videos stay our own files and play on our page.
# CSS/JS only, scoped under html.d3 (added by the script): without JavaScript the page looks as before.
# No wording changes: every node is moved into the panel and back, never rewritten.
# Exec'd by nav.py, which adds D3_CSS to the first <style> and D3_JS before </body>.

D3_CSS = """/* design3 (the user, 1 Dec) */
:root{--pinkd:#c9285f;--onp:#fff;--onacc:#fff}
@media (prefers-color-scheme:dark){:root{--pinkd:#ff6f9f;--onp:#22101a;--onacc:#0d1513}}
html.d3 body{--teal:var(--pinkd);--tint:var(--pinktint)}  /* every page in Gloot pink, like Unboxing (the user, 1 Dec) */
html.d3 .d3hide{display:none!important}
html.d3 .topbar a.login{background:var(--pinkd);border-color:var(--pinkd);color:var(--onp);font-weight:700}
html.d3 .tabs a[aria-current=page]{background:var(--teal);border-color:var(--teal);color:var(--onacc)}
html.d3 .topbar .logo{background:var(--pink)}
html.d3 header{position:relative;isolation:isolate;max-width:none;padding-block:26px 24px}
html.d3 header::before{content:"";position:absolute;top:0;bottom:0;left:calc(50% - 50vw);right:calc(50% - 50vw);background:var(--tint);z-index:-1}
html.d3 header .eyebrow{background:none;padding:0;color:var(--teal);letter-spacing:.09em}
html.d3 header h1{font-size:clamp(28px,6vw,46px);margin-top:6px;max-width:760px}
html.d3 header h1 .pink{color:inherit}
html.d3 header .lede{max-width:680px}
html.d3 .d3count{display:none;margin:10px 0 0;font-size:12px;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:var(--teal)}
html.d3 .d3facts{display:flex;flex-wrap:wrap;gap:6px;margin-top:14px}
html.d3 .d3facts span{background:var(--surface);color:var(--teal);font-weight:600;font-size:13px;padding:5px 11px;border-radius:999px}
html.d3 #ideas{padding-top:0;display:block}
html.d3 header .benefits{display:none}
html.d3 #ideas>.sec-title,html.d3 .ideanav,html.d3 .toideas{display:none}
html.d3 .d3main{min-width:0}
html.d3 .d3docs{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
html.d3 .d3docs button{display:inline-flex;align-items:center;gap:6px;min-height:38px;padding:0 16px;border-radius:999px;border:1.5px solid var(--teal);background:transparent;color:var(--teal);font:700 13.5px var(--body);cursor:pointer;transition:background .15s,color .15s}
html.d3 .d3docs button:hover{background:var(--teal);color:var(--onacc)}
html.d3 .d3bar{position:relative;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px 16px;padding:14px 0}
html.d3 .d3bar::after{content:"";position:absolute;bottom:0;left:calc(50% - 50vw);right:calc(50% - 50vw);border-bottom:1px solid var(--line)}
html.d3 .d3filt{display:inline-flex;gap:2px;padding:4px;border:1px solid var(--line);border-radius:999px;background:var(--surface);max-width:100%;overflow-x:auto;scrollbar-width:none}
html.d3 .d3filt::-webkit-scrollbar{display:none}
html.d3 .d3filt button{display:inline-flex;align-items:center;gap:6px;min-height:36px;padding:0 15px;border-radius:999px;border:0;background:none;color:var(--fg);font:600 14px var(--body);white-space:nowrap;cursor:pointer}
html.d3 .d3filt button small{font-size:12px;font-weight:600;opacity:.55}
html.d3 .d3filt button[aria-pressed=true]{background:var(--fg);color:var(--bg)}
html.d3 .d3filt button[aria-pressed=true] small{opacity:.75}
html.d3 .d3meta{margin:0;font-size:11.5px;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
html.d3 .d3grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:18px}
html.d3 .d3card{display:flex;flex-direction:column;min-width:0;padding:0;text-align:left;background:var(--surface);color:var(--fg);font:inherit;border:1px solid var(--line);border-radius:16px;overflow:hidden;cursor:pointer;transition:border-color .15s,transform .15s}
html.d3 .d3card:hover{border-color:var(--fg)}
html.d3 .d3card:active{transform:scale(.985)}
html.d3 .d3th{position:relative;aspect-ratio:3/4;background:var(--soft);overflow:hidden}
html.d3 .d3th img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
html.d3 .d3th::after{content:"";position:absolute;left:0;right:0;bottom:0;height:45%;background:linear-gradient(transparent,rgba(0,0,0,.55));pointer-events:none}
html.d3 .d3play{position:absolute;left:50%;top:50%;width:46px;height:46px;margin:-23px 0 0 -23px;border-radius:999px;background:rgba(255,255,255,.95);box-shadow:0 2px 10px rgba(0,0,0,.25);z-index:1}
html.d3 .d3play::after{content:"";position:absolute;left:18px;top:14px;border-left:14px solid #1c1726;border-top:9px solid transparent;border-bottom:9px solid transparent}
html.d3 .d3num,html.d3 .d3src,html.d3 .d3more{position:absolute;z-index:1;font-size:10.5px;font-weight:700;letter-spacing:.05em;border-radius:999px;padding:3px 8px;background:rgba(255,255,255,.95);color:#1c1726}
html.d3 .d3num{top:8px;left:8px}
html.d3 .d3src{top:8px;right:8px;text-transform:uppercase}
html.d3 .d3src.g{background:var(--pinkd);color:#fff}
html.d3 .d3more{bottom:9px;right:8px}
html.d3 .d3views{position:absolute;left:10px;bottom:8px;z-index:1;color:#fff;font:800 18px/1 var(--display);text-shadow:0 1px 4px rgba(0,0,0,.4)}
html.d3 .d3views small{display:block;font:700 9.5px var(--body);letter-spacing:.09em;margin-top:3px;opacity:.9}
html.d3 .d3cb{display:grid;gap:5px;padding:10px 12px 13px}
html.d3 .d3cb h3{margin:0;font-size:15px;line-height:1.25;letter-spacing:-.01em}
html.d3 .d3q{font-size:13px;line-height:1.4;color:var(--muted);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
html.d3 .d3none{margin-top:12px;color:var(--muted)}
@media (min-width:700px){html.d3 .d3grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}}
@media (min-width:1100px){html.d3 .d3grid{grid-template-columns:repeat(4,minmax(0,1fr));gap:18px}}
html.d3 .d3ov{position:fixed;inset:0;z-index:50;display:flex;align-items:flex-end;justify-content:center;background:rgba(12,8,16,.55)}
html.d3 .d3ov[hidden]{display:none}
html.d3 .d3pan{position:relative;width:100%;max-width:560px;max-height:calc(100% - 20px - env(safe-area-inset-top,0px));overflow-y:auto;overscroll-behavior:contain;background:var(--bg);border-radius:22px 22px 0 0;padding:8px max(16px,env(safe-area-inset-left,0px)) calc(20px + env(safe-area-inset-bottom,0px)) max(16px,env(safe-area-inset-right,0px));box-shadow:0 -10px 40px -10px rgba(0,0,0,.35)}
@media (min-width:700px){html.d3 .d3ov{align-items:center;padding:24px}html.d3 .d3pan{border-radius:22px;max-height:calc(100vh - 48px)}}
html.d3 .d3top{position:sticky;top:-8px;z-index:3;display:grid;grid-template-columns:1fr auto;align-items:center;gap:10px;margin:-8px -16px 8px;padding:8px 16px 8px;background:var(--bg);touch-action:none}
html.d3 .d3top::before{content:"";grid-column:1/-1;justify-self:center;width:42px;height:5px;border-radius:9px;background:var(--line)}
html.d3 .d3top b{font-size:12px;letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
html.d3 .d3x{width:44px;height:44px;border-radius:999px;border:0;background:var(--soft);color:var(--fg);font:700 17px var(--body);cursor:pointer}
html.d3 .d3pan .idea{display:flex;flex-direction:column;margin:0;padding:0;border:0;box-shadow:none;background:none}
html.d3 .d3pan .idea>h3{order:1;font-size:21px;margin:14px 0 0}
html.d3 .d3pan .idea>h3 .num{display:none}
html.d3 .d3pan .idea>.refs{order:0}
html.d3 .d3pan .idea>.say{order:2}
html.d3 .d3pan .idea>.why{order:3}
html.d3 .d3pan .idea>.keys{order:4}
html.d3 .d3pan .idea>*:not(h3):not(.refs):not(.say):not(.why):not(.keys){order:5}
html.d3 .d3wrapv{position:relative}
html.d3 .d3pan .refs{display:flex;gap:10px;overflow-x:auto;overflow-y:hidden;scroll-snap-type:x mandatory;padding:0;margin:0;scrollbar-width:none;animation:none}
html.d3 .d3pan .refs::-webkit-scrollbar{display:none}
html.d3 .d3pan .refs .ref{flex:0 0 100%;min-width:0;margin:0;scroll-snap-align:center;position:relative}
html.d3 .d3pan .refs .ref video{display:block;width:100%;height:min(62vh,640px);object-fit:contain;background:#000;border-radius:16px}
html.d3 .d3pan .refs .ref .badge{top:10px;left:10px}
html.d3 .d3pan .refs .ref .badge.o{display:none}
html.d3 .d3pan .refs .ref .who{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline;font-size:13px;margin-top:8px}
html.d3 .d3pan .refs .ref .who span{display:inline}
html.d3 .d3arr{position:absolute;top:calc(min(62vh,640px)/2 - 22px);z-index:2;width:44px;height:44px;border-radius:999px;border:0;background:rgba(255,255,255,.92);color:#1c1726;font:700 18px var(--body);box-shadow:0 2px 8px rgba(0,0,0,.25);cursor:pointer}
html.d3 .d3arr.l{left:8px}html.d3 .d3arr.r{right:8px}
html.d3 .d3dots{display:flex;justify-content:center;gap:6px;margin-top:10px}
html.d3 .d3dots i{width:7px;height:7px;border-radius:9px;background:var(--line);transition:width .2s}
html.d3 .d3dots i.on{width:20px;background:var(--fg)}
html.d3 .d3steps{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:20px}
html.d3 .d3steps button{min-height:46px;border-radius:12px;border:1.5px solid var(--fg);background:var(--surface);color:var(--fg);font:700 14px var(--body);cursor:pointer}
html.d3 .d3steps button:disabled{opacity:.35;cursor:default}
html.d3 .d3pan .gtk-body,html.d3 .d3pan .benefits{display:block;margin:0}
html.d3 .d3pan .benefits .b{margin-top:0}
html.d3 .d3pan .benefits .b+.b{margin-top:12px}
html.d3 .d3pan>h2{font-size:22px;margin:4px 0 12px}
html.d3 body.d3lock{overflow:hidden}
html.d3 .d3card:focus-visible,html.d3 .d3docs button:focus-visible,html.d3 .d3filt button:focus-visible,html.d3 .d3x:focus-visible,html.d3 .d3arr:focus-visible,html.d3 .d3steps button:focus-visible{outline:2px solid var(--pinkd);outline-offset:2px}
@media (prefers-reduced-motion:reduce){html.d3 .d3card{transition:none}}
"""

D3_JS = r"""<script id="d3">(function(){
var sec=document.getElementById('ideas');if(!sec)return;
var ideas=[].slice.call(sec.querySelectorAll('.idea'));if(!ideas.length)return;
var R=document.documentElement;R.classList.add('d3');
document.querySelectorAll('.idea h3 .num').forEach(function(n){var t=n.nextSibling;if(t&&t.nodeType===3)t.nodeValue=t.nodeValue.replace(/^\s*·\s*/,'');});
var hdr=document.querySelector('header');
function el(t,c,txt){var e=document.createElement(t);if(c)e.className=c;if(txt!=null)e.textContent=txt;return e;}
function refsOf(d){return [].slice.call(d.querySelectorAll('.refs .ref'));}
function kind(r){var b=r.querySelector('.badge');return b&&b.classList.contains('g')?'g':'o';}
function titleOf(d){var h=d.querySelector('h3');return h?h.textContent.replace(/^\s*Idea\s*\d+\s*[·:\-]?\s*/,'').trim():'';}
var nv=0;ideas.forEach(function(d){nv+=refsOf(d).length;});
/* header: title for pages without one, counts, facts */
if(hdr){
 var b1=hdr.querySelectorAll('.benefits .b');
 if(!hdr.querySelector('h1')&&b1.length){var h=el('h1',null,b1[0].querySelector('b').textContent);hdr.insertBefore(h,hdr.firstChild);}
 var cnt=el('p','d3count',ideas.length+' video idea'+(ideas.length!==1?'s':'')+' · '+nv+' example'+(nv!==1?'s':''));
 var after=hdr.querySelector('.lede')||hdr.querySelector('h1');
 if(after)after.insertAdjacentElement('afterend',cnt);else hdr.appendChild(cnt);
 if(b1.length===1){var bf=b1[0].querySelector('.bf');if(bf){var fx=el('div','d3facts');bf.textContent.split('·').forEach(function(t){t=t.trim();if(t)fx.appendChild(el('span',null,t));});cnt.insertAdjacentElement('afterend',fx);}}
}
/* panels: The benefits + Best practices ("What works in the best ones" not shown, the user 1 Dec) */
var docs=[];
var ben=hdr&&hdr.querySelector('.benefits');
if(ben){var bl=ben.querySelector('.bl2:nth-of-type(2)');docs.push({t:'The benefits',n:ben});}
var prep=document.querySelector('.prep');
document.querySelectorAll('details.gtk').forEach(function(g){var h=g.querySelector('summary h2');var t=h?h.textContent.trim():'More';var body=g.querySelector('.gtk-body');if(body&&!/what works/i.test(t))docs.push({t:t,n:body,g:g});g.classList.add('d3hide');});
if(prep)prep.classList.add('d3hide');
/* layout */
var wrap=el('div','d3'),side=el('div','d3docs'),main=el('div','d3main');
docs.forEach(function(x){var b=el('button',null,x.t+' ›');b.type='button';
 b.addEventListener('click',function(){openDoc(x,b);});side.appendChild(b);});
var filt=el('div','d3filt');filt.setAttribute('role','group');filt.setAttribute('aria-label','Show videos from');
var F='all';
function nFor(f){return ideas.filter(function(d){return f==='all'||refsOf(d).some(function(r){return kind(r)===f;});}).length;}
[['all','All'],['g','Gloot'],['o','Other brands']].forEach(function(p){var b=el('button',null,p[1]);b.appendChild(el('small',null,String(nFor(p[0]))));b.type='button';b.dataset.f=p[0];b.setAttribute('aria-pressed',p[0]===F?'true':'false');
 b.addEventListener('click',function(){F=p[0];[].forEach.call(filt.children,function(c){c.setAttribute('aria-pressed',c===b?'true':'false');});render();});filt.appendChild(b);});
var meta=el('p','d3meta'),grid=el('div','d3grid'),none=el('p','d3none d3hide','No ideas with this kind of video yet.');
var bar=el('div','d3bar');bar.appendChild(filt);bar.appendChild(meta);
main.appendChild(bar);main.appendChild(grid);main.appendChild(none);
if(docs.length){if(hdr)hdr.appendChild(side);else main.insertBefore(side,bar);}wrap.appendChild(main);
sec.insertBefore(wrap,sec.firstChild);
ideas.forEach(function(d){d.classList.add('d3hide');});
var vis=[];
function match(r){return F==='all'||kind(r)===F;}
function card(d,i){
 var rs=refsOf(d).filter(match),r=rs[0];
 var c=el('button','d3card');c.type='button';
 var th=el('div','d3th');
 if(r){var v=r.querySelector('video');var p=v&&v.getAttribute('poster');if(p){var im=el('img');im.src=p;im.alt='';im.loading='lazy';im.decoding='async';th.appendChild(im);}
  th.appendChild(el('span','d3play'));
  var k=kind(r);if(k==='g')th.appendChild(el('span','d3src g','Gloot'));  /* no "Other brand" tag on videos, filter keeps it (the user, 1 Dec) */
  var w=r.querySelector('.who span');var m=w&&w.textContent.match(/([\d.,]+\s*[KkMmBb]?)\s*views/);
  if(m){var vw=el('span','d3views',m[1].replace(/\s/g,'').toUpperCase());vw.appendChild(el('small',null,'VIEWS'));th.appendChild(vw);}
  if(rs.length>1)th.appendChild(el('span','d3more',rs.length+' videos'));}
 /* no #1, #2 number pill on the cards (the user, 1 Dec) */
 c.appendChild(th);
 var cb=el('div','d3cb');cb.appendChild(el('h3',null,titleOf(d)));
 var q=d.querySelector('.say p')||d.querySelector('.keys li');if(q)cb.appendChild(el('div','d3q',q.textContent.trim()));
 c.appendChild(cb);
 c.setAttribute('aria-label','Idea '+(i+1)+': '+titleOf(d));
 c.addEventListener('click',function(){openIdea(i,c);});
 return c;}
function render(){grid.innerHTML='';vis=[];
 ideas.forEach(function(d,i){if(F!=='all'&&!refsOf(d).some(match))return;vis.push(i);grid.appendChild(card(d,i));});
 meta.textContent=F==='all'?ideas.length+' idea'+(ideas.length!==1?'s':'')+' · '+nv+' video'+(nv!==1?'s':''):vis.length+' of '+ideas.length+' ideas';
 none.classList.toggle('d3hide',vis.length>0);}
render();
/* one video at a time, anywhere on the page */
document.addEventListener('play',function(e){document.querySelectorAll('video').forEach(function(v){if(v!==e.target&&!v.paused)v.pause();});},true);
/* panel */
var ov=el('div','d3ov');ov.hidden=true;ov.setAttribute('role','dialog');ov.setAttribute('aria-modal','true');
var pan=el('div','d3pan');var top=el('div','d3top');var lab=el('b');var x=el('button','d3x','✕');x.type='button';x.setAttribute('aria-label','Close');
top.appendChild(lab);top.appendChild(x);pan.appendChild(top);var body=el('div');pan.appendChild(body);ov.appendChild(pan);document.body.appendChild(ov);
ov.setAttribute('aria-labelledby','d3lab');lab.id='d3lab';
var moved=null,opener=null,pushed=false;
function restore(){
 document.querySelectorAll('.d3pan video').forEach(function(v){v.pause();});
 if(moved){var n=moved.n;n.classList.remove('d3open');
  if(moved.refs){moved.refs.forEach(function(r){r.classList.remove('d3hide');});}
  if(moved.vw&&moved.rl){moved.vw.parentNode.insertBefore(moved.rl,moved.vw);moved.vw.remove();}
  moved.ph.parentNode.insertBefore(n,moved.ph);moved.ph.remove();if(moved.idea)n.classList.add('d3hide');moved=null;}
 body.innerHTML='';}
function show(){if(ov.hidden){ov.hidden=false;document.body.classList.add('d3lock');if(!pushed){try{history.pushState({d3:1},'');pushed=true;}catch(e){}}}
 pan.scrollTop=0;x.focus({preventScroll:true});}
function close(fromPop){if(ov.hidden)return;restore();ov.hidden=true;document.body.classList.remove('d3lock');
 if(pushed&&!fromPop){pushed=false;try{history.back();}catch(e){}}pushed=fromPop?false:pushed;
 if(opener&&document.contains(opener))opener.focus({preventScroll:true});}
function take(n){var ph=document.createComment('d3');n.parentNode.insertBefore(ph,n);body.appendChild(n);return ph;}
function openDoc(xd,b){restore();opener=b;lab.textContent=xd.t;var ph=take(xd.n);moved={n:xd.n,ph:ph};show();}
function openIdea(i,b){restore();if(b)opener=b;var d=ideas[i];var pos=vis.indexOf(i);
 lab.textContent='Idea '+(i+1)+' of '+ideas.length;
 var ph=take(d);d.classList.remove('d3hide');moved={n:d,ph:ph,idea:true,refs:[]};
 var rl=d.querySelector('.refs');
 if(rl){var all=[].slice.call(rl.querySelectorAll('.ref'));all.forEach(function(r){if(!match(r)){r.classList.add('d3hide');moved.refs.push(r);}});
  var shown=all.filter(function(r){return !r.classList.contains('d3hide');});
  var vw=el('div','d3wrapv');rl.parentNode.insertBefore(vw,rl);vw.appendChild(rl);moved.vw=vw;moved.rl=rl;vw.style.order='0';
  if(shown.length>1){var dots=el('div','d3dots');shown.forEach(function(_,k){dots.appendChild(el('i',k?'':'on'));});
   var l=el('button','d3arr l','‹'),r=el('button','d3arr r','›');l.type=r.type='button';l.setAttribute('aria-label','Previous video');r.setAttribute('aria-label','Next video');
   function cur(){return Math.round(rl.scrollLeft/Math.max(1,rl.clientWidth));}
   function go(k){k=(k+shown.length)%shown.length;rl.scrollTo({left:shown[k].offsetLeft-rl.offsetLeft,behavior:'smooth'});}
   l.addEventListener('click',function(){go(cur()-1);});r.addEventListener('click',function(){go(cur()+1);});
   var last=0;rl.addEventListener('scroll',function(){var c=cur();if(c!==last){last=c;[].forEach.call(dots.children,function(dd,k){dd.className=k===c?'on':'';});rl.querySelectorAll('video').forEach(function(v){v.pause();});}},{passive:true});
   vw.appendChild(l);vw.appendChild(r);vw.appendChild(dots);}
 }
 var st=el('div','d3steps');var pb=el('button',null,'‹ Previous idea'),nb=el('button',null,'Next idea ›');pb.type=nb.type='button';
 pb.disabled=pos<=0;nb.disabled=pos<0||pos>=vis.length-1;
 pb.addEventListener('click',function(){openIdea(vis[pos-1]);});nb.addEventListener('click',function(){openIdea(vis[pos+1]);});
 st.appendChild(pb);st.appendChild(nb);body.appendChild(st);show();}
x.addEventListener('click',function(){close(false);});
ov.addEventListener('click',function(e){if(e.target===ov)close(false);});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!ov.hidden)close(false);});
addEventListener('popstate',function(){if(!ov.hidden){pushed=false;close(true);}});
var ty=null;top.addEventListener('touchstart',function(e){ty=e.touches[0].clientY;},{passive:true});
top.addEventListener('touchend',function(e){if(ty!=null&&e.changedTouches[0].clientY-ty>70)close(false);ty=null;},{passive:true});
})();</script>"""
