"""Página aberta no celular. Fica em texto Python para entrar no EXE sem arquivo extra."""
import json

from palettes import GROUPS

_NAMED = {name: colour for _, _, colours in GROUPS for name, colour in colours}
SWATCHES = [(name, _NAMED[name]) for name in ('Vermelho', 'Laranja', 'Âmbar', 'Lima', 'Verde', 'Ciano',
                                              'Azul', 'Violeta', 'Magenta', 'Rosa', 'Vela', 'Gelo')]


def page(nonce):
    return _PAGE.replace('__NONCE__', nonce).replace('__SWATCHES__', json.dumps(SWATCHES, ensure_ascii=False))


_PAGE = r'''<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Controle LED</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0d111a">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='8' fill='%23161c29'/%3E%3Ccircle cx='16' cy='16' r='8' fill='%23c6a0ff'/%3E%3C/svg%3E">
<style>
:root{color-scheme:dark;--bg:#0d111a;--card:#161c29;--line:#1f283a;--ink:#f2f4fa;--soft:#c3cadb;--mute:#a5afc4;--accent:#c6a0ff;--on:#1a1030;--warn:#ffbf5e}
*{box-sizing:border-box;min-width:0;-webkit-tap-highlight-color:transparent}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.4 "Segoe UI",system-ui,-apple-system,Roboto,sans-serif;overflow-x:clip}
[hidden]{display:none!important}
button{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer;min-height:44px;touch-action:manipulation;-webkit-user-select:none;user-select:none}
button:active{opacity:.75}
:focus-visible{outline:3px solid #7ab8ff;outline-offset:2px}
main{max-width:460px;margin:auto;padding:16px 16px 32px;display:flex;flex-direction:column;gap:18px}
header{display:flex;justify-content:space-between;align-items:center;gap:12px}
h1{font-size:20px;font-weight:600;margin:0}
#status{margin:2px 0 0;font-size:14px;color:var(--mute)}#status.bad{color:var(--warn)}
#power{width:52px;height:52px;flex:none;border-radius:50%;display:grid;place-items:center;background:#1d2536}
#power[aria-pressed=true]{background:var(--accent);color:var(--on)}
#panel{display:flex;flex-direction:column;gap:18px;transition:opacity .2s}#panel[inert]{opacity:.45}
svg{display:block;width:100%}
.seg{display:flex;background:var(--card);border-radius:12px;padding:4px}
.seg button{flex:1 1 auto;border-radius:9px;color:var(--mute);font-size:15px;padding:0 5px}
.seg.five button{font-size:14px;padding:0 3px}
.seg [aria-pressed=true],.fx [aria-pressed=true]{background:var(--accent);color:var(--on);font-weight:600}
.sw{display:grid;grid-template-columns:repeat(6,1fr);gap:10px}
.sw button{aspect-ratio:1;border-radius:12px;min-height:0}
.sw [aria-pressed=true]{box-shadow:0 0 0 3px var(--bg),0 0 0 6px #fff}
.row{display:flex;justify-content:space-between;font-size:15px;color:var(--soft)}
.fx{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.fx button{background:var(--card);border-radius:12px;text-align:left;padding:8px 12px;min-height:52px;line-height:1.25;overflow-wrap:anywhere}
h2.grp{font-size:16px;font-weight:600;margin:10px 0 -8px}h2.grp small{font-size:14px;font-weight:400;color:var(--mute)}
.msg{background:var(--card);border-radius:14px;padding:18px}.msg p{margin:6px 0 0;color:var(--soft)}
.msg h2{font-size:18px;font-weight:600;margin:0}
input[type=range]{-webkit-appearance:none;appearance:none;width:100%;height:44px;margin:0;background:none;cursor:pointer;touch-action:pan-y}
input[type=range]::-webkit-slider-runnable-track{height:10px;border-radius:5px;background:var(--t)}
input[type=range]::-moz-range-track{height:10px;border-radius:5px;background:var(--t)}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:28px;height:28px;border-radius:50%;background:#fff;margin-top:-9px;box-shadow:0 1px 4px #0008}
input[type=range]::-moz-range-thumb{width:28px;height:28px;border-radius:50%;background:#fff;border:0}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style></head><body><main>
<header><div><h1>Controle LED</h1><p id="status" role="status">Conectando ao PC…</p></div>
<button id="power" aria-label="Ligar ou desligar" hidden><svg width="26" height="26" style="width:26px" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M12 3v8M6.600 6.600a8 8 0 1 0 10.800 0"/></svg></button></header>
<div class="msg" id="msg" hidden><h2></h2><p></p></div>
<div id="panel" hidden></div>
</main><script nonce="__NONCE__">{
const $=q=>document.querySelector(q),SW=__SWATCHES__,panel=$('#panel'),power=$('#power');
const esc=s=>String(s).replace(/[&<>"']/g,c=>`&#${c.charCodeAt()};`);
let token=location.hash.slice(1);
try{if(token)localStorage.setItem('led-token',token);else token=localStorage.getItem('led-token')||''}catch{}
let S=null,tgt='all',tab='',drag=false,wait=0,until=0,offline=false,closed=false,sending=0,line=Promise.resolve(),timer=0,failed='';
const parts=()=>tgt=='all'?S.parts:S.parts.filter(p=>p.key==tgt);
const cur=()=>parts()[0],same=(k,v)=>parts().every(p=>p[k]===v);
const lit=()=>parts().some(p=>p.on===true);
const rgb=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const hue=h=>{const[r,g,b]=rgb(h),M=Math.max(r,g,b),d=M-Math.min(r,g,b);if(!d)return 0;const x=M==r?(g-b)/d:M==g?2+(b-r)/d:4+(r-g)/d;return Math.round((x*60+360)%360)%360};
const fromHue=h=>'#'+[5,3,1].map(n=>{const k=(n+h/60)%6;return Math.round(255*(1-Math.max(0,Math.min(k,4-k,1)))).toString(16).padStart(2,'0')}).join('');
const warm=t=>'#'+[[255,170,90],[225,238,255]].reduce((a,b)=>a.map((v,i)=>v+(b[i]-v)*t/1000)).map(v=>Math.round(v).toString(16).padStart(2,'0')).join('');
const btn=(a,v,html,on,x='')=>`<button data-${a}="${esc(v)}" aria-pressed="${!!on}" ${x}>${html}</button>`;
const range=(id,label,v,min,max,t,show)=>`<div><label class="row" for="${id}"><span>${label}</span><span>${show(v)}</span></label><input type="range" id="${id}" min="${min}" max="${max}" value="${v}" aria-valuetext="${show(v)}" style="--t:${t}"></div>`;
const SHOW={brightness:v=>v+'%',speed:v=>v+'%',hue:v=>v+'°',temperature:v=>v<350?'Quente':v>650?'Frio':'Neutro'};
const swatches=v=>`<div class="sw">${SW.map(([n,c])=>btn('colour',c,'',v==c,`aria-label="${esc(n)}" style="background:${c}"`)).join('')}</div>`;
function drawing(){
 const get=k=>S.parts.find(p=>p.key==k),G=[];
 const paint=k=>{const p=get(k);if(!p||p.on===false)return'#232b3b';const b=.3+.7*p.brightness/100,c=(p.mode=='white'?[warm(p.temperature)]:p.light).map(h=>`rgb(${rgb(h).map(v=>Math.round(v*b))})`);
  if(c.length==1)return c[0];G.push(`<linearGradient id="g-${k}" gradientUnits="userSpaceOnUse" x1="14" y1="0" x2="314" y2="150">${c.map((x,i)=>`<stop offset="${i/(c.length-1)}" stop-color="${x}"/>`).join('')}</linearGradient>`);return`url(#g-${k})`};
 const dim=k=>tgt=='all'||tgt==k?1:.4,o=get('other'),n=Math.min(8,S.sticks),step=94/n,w=Math.min(17,step*.72);let s='';
 if(get('strip'))s+=`<rect x="14" y="14" width="300" height="9" rx="4.500" fill="${paint('strip')}" opacity="${dim('strip')}"/>`;
 s+=`<g opacity="${dim('board')}"><rect x="14" y="36" width="190" height="126" rx="8" fill="#1f283a"/><rect x="84" y="56" width="66" height="62" rx="6" fill="#2d3850"/>${get('board')?`<rect x="26" y="48" width="10" height="102" rx="3" fill="${paint('board')}"/><rect x="50" y="136" width="142" height="10" rx="3" fill="${paint('board')}"/>`:''}</g>`;
 if(get('ram'))s+=`<g opacity="${dim('ram')}" fill="${paint('ram')}">${[...Array(n)].map((_,i)=>`<rect x="${220+i*step}" y="36" width="${w}" height="126" rx="4"/>`).join('')}</g>`;
 if(o)s+=`<rect x="64" y="176" width="200" height="22" rx="6" fill="${paint('other')}" opacity="${dim('other')}"/>`;
 return`<svg viewBox="0 0 328 ${o?212:176}" role="img" aria-label="${esc(S.parts.map(p=>p.name+(p.on===false?' desligada':p.on?' ligada':'')).join(', '))}"><defs>${G.join('')}</defs><rect width="328" height="${o?212:176}" rx="14" fill="#161c29"/>${s}</svg>`}
function draw(){
 if(!S)return;
 if(tgt!='all'&&!parts().length)tgt='all';
 if(S.parts.length==1)tgt=S.parts[0].key;
 const none=!S.parts.length;power.hidden=none;panel.hidden=none;
 if(none)return note('Nada para controlar','No PC, abra Opções → Configurações e configure a fita Tuya ou ative a placa-mãe e as memórias.');
 note();
 const p0=cur(),mode=tab||p0.mode,p=mode=='effect'&&parts().find(q=>q.mode=='effect')||p0,f=document.activeElement,keep=f&&panel.contains(f)&&(f.id?'#'+f.id:Object.entries(f.dataset).map(([k,v])=>`[data-${k}="${v}"]`)[0]);
 const fx=S.effects.filter(e=>tgt=='all'||e.parts.includes(tgt)),now=mode=='effect'&&p.mode=='effect'&&fx.find(e=>e.key==p.effect);
 power.setAttribute('aria-pressed',lit());power.setAttribute('aria-label','Energia: '+(tgt=='all'?'tudo':p.name));
 const bright=range('brightness','Brilho',p.brightness,1,100,`linear-gradient(90deg,#1d2536,${p.mode=='white'?warm(p.temperature):now&&!now.colour?'#c3cadb':p.colour})`,SHOW.brightness);
 let h=drawing();
 if(S.parts.length>1)h+=`<div class="seg${S.parts.length>3?' five':''}" role="group" aria-label="O que controlar">${btn('t','all','Tudo',tgt=='all')+S.parts.map(q=>btn('t',q.key,esc(q.name),tgt==q.key)).join('')}</div>`;
 h+=`<div class="seg" role="group" aria-label="Tipo de luz">${[['colour','Cor'],['white','Branco'],['effect','Efeito']].map(m=>btn('m',m[0],m[1],mode==m[0])).join('')}</div>`;
 const one=same('mode','colour')&&same('colour',p.colour)?p.colour:'';
 if(mode=='colour')h+=swatches(one)+range('hue','Cor exata',hue(p.colour),0,359,'linear-gradient(90deg,red,#ff0,lime,cyan,blue,#f0f,red)',SHOW.hue)+bright;
 else if(mode=='white')h+=range('temperature','Do quente ao frio',p.temperature,0,1000,'linear-gradient(90deg,#ffaa5a,#e1eeff)',SHOW.temperature)+bright;
 else h+=(now?bright+range('speed','Velocidade',p.speed,0,100,'#2d3850',SHOW.speed):'')+(now&&now.colour?swatches(p.colour):'')+[...new Set(fx.map(e=>e.group))].map(g=>{const list=fx.filter(e=>e.group==g),out=tgt=='all'?S.parts.filter(q=>!list[0].parts.includes(q.key)).map(q=>q.name):[];
  return`<h2 class="grp">${esc(g)}${out.length?` <small>não muda: ${esc(out.join(', '))}</small>`:''}</h2><div class="fx">${list.map(e=>btn('fx',e.key,esc(e.name),now==e)).join('')}</div>`}).join('');
 panel.innerHTML=h;if(keep)panel.querySelector(keep)?.focus({preventScroll:true})}
function note(title,text){$('#msg').hidden=!title;if(title){$('#msg h2').textContent=title;$('#msg p').textContent=text}}
function status(){const e=failed||(S&&S.error),busy=sending||wait,t=offline?'Sem conexão com o PC':busy?'Enviando…':e||'Conectado ao PC',s=$('#status');
 if(s.textContent!=t)s.textContent=t;s.className=offline||(e&&!busy)?'bad':'';panel.inert=power.disabled=offline;
 if(offline)note('Sem conexão com o PC','Confira se o PC está ligado, com o Controle LED aberto, e se o celular está na mesma rede. A tela volta sozinha.');else if(!S||S.parts.length)note()}
function shut(){closed=true;clearTimeout(timer);panel.hidden=power.hidden=true;$('#status').textContent='Desconectado';$('#status').className='bad';note('Acesso encerrado','Para entrar de novo, escaneie o QR Code no PC: Opções → Controlar pelo celular.')}
async function call(path,body){const c=new AbortController,k=setTimeout(()=>c.abort(),6000);
 try{const r=await fetch(path,{method:body?'POST':'GET',headers:{'X-Token':token},body:body&&JSON.stringify(body),signal:c.signal,cache:'no-store'});if(r.status==401){shut();return null}return{ok:r.ok,data:await r.json()}}finally{clearTimeout(k)}}
async function poll(){clearTimeout(timer);if(closed||document.hidden)return;
 try{const r=await call('/api/state');if(!r)return;if(!r.ok)throw 0;offline=false;
  if(wait&&(r.data.done>=wait||Date.now()>until))wait=0;
  if(!drag&&!wait&&!sending){const old=JSON.stringify(S);if(old!=JSON.stringify(r.data)){S=r.data;draw()}}}
 catch{offline=true}
 if(!closed){status();clearTimeout(timer);timer=setTimeout(poll,wait?350:1500)}}
async function send(on,change){
 const body={part:tgt};if(on!=null)body.on=on;if(change)body.change=change;
 for(const p of parts()){if(change?.effect&&!S.effects.find(e=>e.key==change.effect)?.parts.includes(p.key))continue;
  if(change&&!change.mode&&tgt=='all'&&p.mode!='effect'&&change.brightness==null)continue;
  Object.assign(p,change,{on:on??true});if(change?.colour||change?.mode)p.light=[p.colour]}
 failed='';sending++;draw();status();
 const turn=line;let next;line=new Promise(r=>next=r);await turn;  // um de cada vez, na ordem dos toques
 try{const r=await call('/api/apply',body);if(r&&r.ok){wait=r.data.seq;until=Date.now()+25000}else if(r)failed='O PC recusou o pedido. Atualize a página.'}
 catch{offline=true}
 sending--;next();if(!closed){status();clearTimeout(timer);timer=setTimeout(poll,150)}}
power.onclick=()=>send(!lit());
panel.onclick=e=>{const b=e.target.closest('button');if(!b)return;const d=b.dataset;
 if(d.t){tgt=d.t;tab='';draw()}
 if(d.m){if(d.m=='effect'){tab='effect';draw()}else{tab='';const p=cur();send(null,d.m=='white'?{mode:'white',temperature:p.temperature}:{mode:'colour'})}}
 if(d.colour){const m=tab||cur().mode;send(null,m=='effect'?{colour:d.colour}:{mode:'colour',colour:d.colour})}
 if(d.fx){tab='effect';send(null,{mode:'effect',effect:d.fx})}};
panel.oninput=e=>{const i=e.target,t=SHOW[i.id](+i.value);drag=true;i.previousElementSibling.lastElementChild.textContent=t;i.setAttribute('aria-valuetext',t)};
panel.onchange=e=>{const i=e.target,v=+i.value;drag=false;send(null,i.id=='hue'?{mode:'colour',colour:fromHue(v)}:i.id=='temperature'?{mode:'white',temperature:v}:{[i.id]:v})};
for(const n of['pointerup','pointercancel'])addEventListener(n,()=>setTimeout(()=>drag=false,0));
document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll()});
addEventListener('hashchange',()=>{if(location.hash.length>9)location.reload()});
if(token)poll();else shut();
}</script></body></html>
'''
