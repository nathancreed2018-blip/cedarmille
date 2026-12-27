(()=>{
const say=(t,ms=3500)=>window.war53?.say?war53.say(t,ms):status(t);
const NEED=t=>{throw Error(t)};
const KINDS=['Clear','Cloudy','Rain','Snow'];
const COLOR={Clear:'#f2c230',Cloudy:'#8c9aa6',Rain:'#2f7fd1',Snow:'#cfe6ff'};
let zones=[],mapRef=state.map,show=true,drawing=null,nextId=1;
const boxOf=pts=>({x0:Math.min(...pts.map(p=>p.x)),y0:Math.min(...pts.map(p=>p.y)),x1:Math.max(...pts.map(p=>p.x)),y1:Math.max(...pts.map(p=>p.y))});
function inside(p,z){
  const b=z.box;if(p.x<b.x0||p.x>b.x1||p.y<b.y0||p.y>b.y1)return false;
  let hit=false;const q=z.points;
  for(let i=0,j=q.length-1;i<q.length;j=i++){const a=q[i],c=q[j];if((a.y>p.y)!==(c.y>p.y)&&p.x<(c.x-a.x)*(p.y-a.y)/(c.y-a.y)+a.x)hit=!hit}
  return hit;
}
function at(p){if(!p||!zones.length)return null;for(let i=zones.length-1;i>=0;i--){const z=zones[i];if(z.on&&inside(p,z))return z}return null}
function add(points,kind,name){
  if(points.length<3)NEED('A weather zone needs at least 3 points.');
  if(!KINDS.includes(kind))NEED('Use Clear, Cloudy, Rain or Snow.');
  const z={id:nextId++,name:name||'Zone '+(zones.length+1),kind,points:points.map(p=>({x:clamp(p.x,0,W),y:clamp(p.y,0,H)})),on:true};z.box=boxOf(z.points);zones.push(z);changed();return z;
}
function changed(){
  try{for(const c of fronts45)c.until=Math.min(c.until,performance.now()+50);progressWeather45(performance.now());showSky45()}catch{}
  repaint();renderList();
}
window.wxz57={
  at,add,list:()=>zones,
  save:()=>zones.map(z=>({name:z.name,kind:z.kind,on:z.on,points:z.points})),
  load(data){
    zones=[];mapRef=state.map;
    if(!Array.isArray(data))return renderList();
    for(const z of data.slice(0,200)){
      if(!z||!KINDS.includes(z.kind)||!Array.isArray(z.points)||z.points.length<3||z.points.length>400)continue;
      const pts=z.points.filter(p=>p&&Number.isFinite(p.x)&&Number.isFinite(p.y)).map(p=>({x:clamp(p.x,0,W),y:clamp(p.y,0,H)}));
      if(pts.length<3)continue;
      const n={id:nextId++,name:typeof z.name==='string'&&z.name?z.name.slice(0,40):'Zone '+(zones.length+1),kind:z.kind,on:z.on!==false,points:pts};n.box=boxOf(pts);zones.push(n);
    }
    renderList();repaint();
  },
  start:startDrawing
};
setInterval(()=>{if(state.map!==mapRef){mapRef=state.map;if(zones.length){zones=[];renderList();repaint()}}},1000);
/* ---------- drawing on the map ---------- */
let kindPick='Rain';
function startDrawing(kind){
  if(kind)kindPick=kind;
  drawing={points:[]};
  document.querySelectorAll('dialog[open]').forEach(d=>d.close());
  if(state.drive)stopDrive();
  if(state.mode!=='pan'&&typeof setMode==='function')setMode('pan');
  say('Click the map to drop points around the area. Click the first point, double-click or press Enter to finish. Backspace removes a point. Escape cancels.',8000);
  repaint();
}
function finish(){
  if(!drawing)return;const pts=drawing.points;drawing=null;
  if(pts.length<3){say('A weather zone needs at least 3 points. Nothing was added.');repaint();return}
  const z=add(pts,kindPick);say(z.name+' added: '+z.kind+' inside the shape you drew.',4500);
}
addEventListener('pointerdown',e=>{
  if(!drawing||e.target!==canvas||e.button!==0)return;
  e.preventDefault();e.stopImmediatePropagation();
  const p=pointer(e),w=world(p),pts=drawing.points;
  if(pts.length>=3&&distance(screen(pts[0]),p)<14){finish();return}
  if(!pts.length||distance(screen(pts.at(-1)),p)>3)pts.push({x:clamp(w.x,0,W),y:clamp(w.y,0,H)});
  repaint();
},true);
addEventListener('dblclick',e=>{if(drawing&&e.target===canvas){e.preventDefault();e.stopImmediatePropagation();finish()}},true);
addEventListener('keydown',e=>{
  if(!drawing)return;
  if(e.key==='Enter'){e.preventDefault();e.stopImmediatePropagation();finish()}
  else if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();drawing=null;say('Weather zone cancelled.');repaint()}
  else if(e.key==='Backspace'){e.preventDefault();e.stopImmediatePropagation();drawing.points.pop();repaint()}
},true);
window.draw57=()=>{
  const s=scale();
  if(show)for(const z of zones){
    const pts=z.points.map(screen);
    ctx.save();ctx.beginPath();pts.forEach((p,i)=>i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));ctx.closePath();
    ctx.globalAlpha=z.on?.16:.06;ctx.fillStyle=COLOR[z.kind];ctx.fill();
    ctx.globalAlpha=z.on?.9:.4;ctx.setLineDash([7,5]);ctx.lineWidth=2;ctx.strokeStyle=z.kind==='Snow'?'#5d8fb8':COLOR[z.kind];ctx.stroke();ctx.restore();
    const c=pts.reduce((a,p)=>({x:a.x+p.x/pts.length,y:a.y+p.y/pts.length}),{x:0,y:0});
    mapLabel(z.name+' · '+z.kind+(z.on?'':' · off'),c,'#16323b');
  }
  if(drawing){
    const pts=drawing.points.map(screen);
    ctx.save();ctx.strokeStyle=COLOR[kindPick]==='#cfe6ff'?'#5d8fb8':COLOR[kindPick];ctx.lineWidth=2.5;ctx.setLineDash([]);
    ctx.beginPath();pts.forEach((p,i)=>i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));ctx.stroke();
    for(const [i,p] of pts.entries()){ctx.fillStyle=i===0?'#ffffff':ctx.strokeStyle;ctx.beginPath();ctx.arc(p.x,p.y,i===0?7:5,0,7);ctx.fill();ctx.strokeStyle='#16323b';ctx.lineWidth=1.5;ctx.stroke();ctx.strokeStyle=COLOR[kindPick]==='#cfe6ff'?'#5d8fb8':COLOR[kindPick]}
    ctx.restore();
    if(pts.length)mapLabel('New '+kindPick.toLowerCase()+' zone · '+pts.length+' point'+(pts.length===1?'':'s'),{x:pts[0].x,y:pts[0].y-18},'#16323b');
  }
};
/* ---------- settings and forecast controls ---------- */
const el=(tag,props={})=>Object.assign(document.createElement(tag),props);
let listBox=null;
function kindSelect(value,onchange){const s=el('select');for(const k of KINDS)s.add(new Option(k,k));s.value=value;s.onchange=()=>onchange(s.value);return s}
function controls(tag='div'){
  const wrap=el(tag,{className:'zones57'});
  const row=el('div',{className:'row57'});
  const pick=kindSelect(kindPick,v=>{kindPick=v});pick.setAttribute('aria-label','Weather inside the new zone');
  const go=el('button',{type:'button',textContent:'Draw a weather zone'});go.onclick=()=>startDrawing(pick.value);
  row.append(pick,go);wrap.append(row);return wrap;
}
function renderList(){
  if(!listBox)return;
  if(!zones.length){listBox.replaceChildren(el('p',{className:'none57',textContent:'No weather zones yet. Pick a weather, choose Draw a weather zone, then click points on the map around the area.'}));return}
  listBox.replaceChildren(...zones.map((z,i)=>{
    const li=el('div',{className:'item57'});
    const on=el('input',{type:'checkbox',checked:z.on});on.setAttribute('aria-label','Turn '+z.name+' on or off');on.onchange=()=>{z.on=on.checked;changed()};
    const name=el('input',{type:'text',value:z.name,maxLength:40});name.setAttribute('aria-label','Zone name');name.onchange=()=>{z.name=name.value.trim().slice(0,40)||'Zone '+(i+1);changed()};
    const kind=kindSelect(z.kind,v=>{z.kind=v;changed()});kind.setAttribute('aria-label','Weather in '+z.name);
    const find=el('button',{type:'button',textContent:'Show'});find.onclick=()=>{document.querySelectorAll('dialog[open]').forEach(d=>d.close());const c={x:(z.box.x0+z.box.x1)/2,y:(z.box.y0+z.box.y1)/2};view.x=view.w/2-c.x*scale();view.y=view.h/2-c.y*scale();boundView?.();repaint()};
    const del=el('button',{type:'button',textContent:'✕'});del.setAttribute('aria-label','Delete '+z.name);del.onclick=()=>{zones.splice(zones.indexOf(z),1);changed()};
    li.append(on,name,kind,find,del);return li;
  }));
}
const style=el('style');style.textContent='.zones57 .row57{display:flex;gap:6px;flex-wrap:wrap;align-items:center}.list57{display:grid;gap:5px;margin-top:6px}.item57{display:flex;gap:5px;align-items:center;flex-wrap:wrap}.item57 input[type=text]{width:120px!important;flex:none}.item57 input[type=checkbox]{width:auto!important;flex:none}.none57{margin:4px 0;font-size:12px;opacity:.85}#settings51 .zrow57{display:block}.zones57 select,.item57 select,.item57 input[type=text]{width:auto!important;min-width:0;flex:none;background:#091e28;color:#fff;border:1px solid #436370;border-radius:8px;padding:5px 8px;font:600 13px system-ui}.item57 input[type=text]{width:130px!important}.zones57 button,.item57 button{flex:none}#settings51 .zrow57>span{display:block;margin-bottom:6px}';document.head.append(style);
const wxSec=[...document.querySelectorAll('#settings51 section')].find(s=>s.dataset.g55==='Weather events');
if(wxSec){
  const label=el('div',{className:'zrow57'});label.style.cssText='padding:10px 0;border-top:1px solid #ffffff22';
  const head=el('span');head.append(el('b',{textContent:'Weather zones'}),el('small',{textContent:' Draw shapes on the map that always have the weather you choose, whatever the districts or forecast say. Later zones win where they overlap. Zones are saved with the map.'}));
  listBox=el('div',{className:'list57'});
  const showRow=el('label');showRow.style.cssText='display:flex;gap:6px;align-items:center;margin-top:6px';const showBox=el('input',{type:'checkbox',checked:true});showBox.style.width='auto';showBox.onchange=()=>{show=showBox.checked;repaint()};showRow.append(showBox,document.createTextNode('Show zones on the map'));
  label.append(head,controls(),listBox,showRow);
  const modeRow=$('wxmode55')?.closest('label');(modeRow||wxSec.querySelector('h3')).after(label);
}
const sky=typeof forecast45!=='undefined'?forecast45:null;
if(sky){const box=controls('section');box.style.cssText='margin:10px 0;padding:8px;border:1px solid #ffffff33;border-radius:8px';box.querySelector('.row57').prepend(el('b',{textContent:'Weather zones'}));const bt=box.querySelector('button');bt.style.cssText='background:#2a8f74;color:#fff;border:0;border-radius:8px;padding:6px 12px;font:600 13px system-ui;cursor:pointer';box.append(el('small',{textContent:' Zones override the districts below. Edit them in Settings > Weather events.'}));const grid=sky.querySelector('div');(grid||sky.lastElementChild).after(box)}
renderList();
/* ---------- Cedar ---------- */
const step=(label,run)=>({action:'do53',key:label,run});
const read0=cedar53.read,check0=cedar53.check,english0=cedar53.english;
const pickZone=n=>{const z=zones[n-1];if(!z)NEED(zones.length?'Choose zones 1 to '+zones.length+'.':'There are no weather zones yet. Use .zone.here(rain,500) or draw one.');return z};
cedar53.read=function(line,cars,count){
  const s=line.trim().replace(/\s+/g,'');let m;
  if(m=s.match(/^\.zone\.here\((clear|cloudy|rain|snow)(?:,(\d+))?\)$/i)){const kind=m[1][0].toUpperCase()+m[1].slice(1).toLowerCase(),size=m[2]?Math.max(50,Math.min(5000,+m[2])):500;return step('zone here',()=>{const p=position45(),r=size/METERS_PER_MAP_PIXEL/2;add([{x:p.x-r,y:p.y-r},{x:p.x+r,y:p.y-r},{x:p.x+r,y:p.y+r},{x:p.x-r,y:p.y+r}],kind);say(kind+' zone added around you, '+size+' m across.')})}
  if(m=s.match(/^\.zone\.draw\((clear|cloudy|rain|snow)\)$/i)){const kind=m[1][0].toUpperCase()+m[1].slice(1).toLowerCase();return step('draw zone',()=>startDrawing(kind))}
  if(m=s.match(/^\.zone\((\d+)\)\.(clear|cloudy|rain|snow|on|off|remove)\(\)$/i)){const n=+m[1],w=m[2].toLowerCase();return step('zone '+n+' '+w,()=>{const z=pickZone(n);if(w==='remove')zones.splice(zones.indexOf(z),1);else if(w==='on'||w==='off')z.on=w==='on';else z.kind=w[0].toUpperCase()+w.slice(1);changed()})}
  if(m=s.match(/^\.zones\.(clear|list|on|off)\(\)$/i)){const w=m[1].toLowerCase();return step('zones '+w,()=>{if(w==='clear')zones=[];else if(w==='list'){say(zones.length?zones.map((z,i)=>(i+1)+' '+z.name+' '+z.kind+(z.on?'':' off')).join(', '):'There are no weather zones.',6000);return}else for(const z of zones)z.on=w==='on';changed()})}
  return read0(line,cars,count);
};
cedar53.check=function(text){
  const e=text.trim().toLowerCase();let m;
  if(e==='inzone')return ()=>!!at(position45());
  if(m=e.match(/^(?:in\s*)?zone\s*\(?(\d+)\)?$/)){const n=+m[1];return ()=>{const z=zones[n-1];return !!z&&z.on&&inside(position45(),z)}}
  return check0(text);
};
cedar53.english=function(line){
  const t=line.trim().toLowerCase().replace(/[.!?]+$/,'');let m;
  if(m=t.match(/^(?:make|add|put) (?:a )?(rain|snow|clear|cloudy|sunny) zone(?: here| around me)?$/))return '.zone.here('+(m[1]==='sunny'?'clear':m[1])+',500)';
  if(m=t.match(/^draw (?:a )?(rain|snow|clear|cloudy|sunny) zone$/))return '.zone.draw('+(m[1]==='sunny'?'clear':m[1])+')';
  if(/^(?:remove|delete|clear) (?:all )?(?:the )?(?:weather )?zones$/.test(t))return '.zones.clear()';
  return english0(line);
};
})();
