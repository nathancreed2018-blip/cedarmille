(()=>{
const keep=(k,v)=>{try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,String(v))}catch{return null}};
const say=(text,ms=3500)=>window.war53?.say?window.war53.say(text,ms):status(text);
const rand=(a,b)=>a+Math.random()*(b-a);
const opt={
  fuel:keep('cedar.fuel')!=='off',
  stations:keep('cedar.stations')||'auto',
  breaks:keep('cedar.breakdowns')!=='off',
  breakRate:Number(keep('cedar.breakrate')||5),
  nd:keep('cedar.nodestroy')==='on',
  wx:keep('cedar.wxmode')||'auto',
  wxv:(()=>{try{return JSON.parse(keep('cedar.wxv')||'{}')}catch{return {}}})()
};
window.nd55=opt.nd;
const WX=[['clear','Clear skies',6],['cloudy','Cloudy',4],['rain','Rain',4],['snow','Snow',2],['fog','Fog',3],['thunder','Thunderstorms',3],['heat','Heat waves',2],['cold','Cold snaps',2],['dust','Dust storms',2],['tornado','Tornadoes',1],['flood','Floods',2],['storm','Storm zones',2]];
for(const [k,,d] of WX)if(!Number.isFinite(opt.wxv[k]))opt.wxv[k]=d;
/* ---------- fuel ---------- */
const RANGE=name=>{
  if(/tank|siege|artillery|Bison/i.test(name))return 9;
  if(militaryVehicles[name])return 14;
  return ({Scooter:11,Supercar:13,'Rally car':15,'18-wheeler':30,'City bus':26,Pickup:20,'Off-road 4×4':18})[name]??22;
};
let tank=null,lastP=null,lastName='',lowSaid=0,emptyAt=0,brk=null,km=0,stopFor=0,lastTick=performance.now(),noStationSaid=null;
const road=()=>{const d=state.drive;return d?.free&&!d.swim49&&!window.V3?.f&&!V3.ride40?d:null};
const name=()=>$('vehicle').value;
const stations=()=>state.facilities.filter(f=>f.name==='Gas station');
const working=f=>facilityDamage(f)<100;
function newTank(d){tank={drive:d,fuel:1,name:name()};lastP={...d.free.point};lastName=name();brk=null;emptyAt=0;km=0;lowSaid=0}
const engineOff=()=>opt.fuel&&tank&&tank.fuel<=0||brk&&brk.kind!=='flat';
const dv=driveVelocity;
driveVelocity=function(speed,throttle,dt,model){
  const d=road();
  if(d&&tank?.drive===d&&speed===d.speed&&model===name()&&throttle>0){
    if(engineOff())throttle=0;
    else if(brk?.kind==='flat'&&Math.abs(speed)>cap53(model)*.45)throttle=0;
  }else if(d&&tank?.drive===d&&speed===d.speed&&model===name()&&throttle<0&&engineOff())throttle=0;
  return dv(speed,throttle,dt,model);
};
const BREAKS={
  flat:{text:'Flat tire. Top speed is cut. Stop for 10 seconds to change it, or visit a mechanic.',wait:10,needStop:true},
  heat:{text:'The engine overheated. It will cool down in 25 seconds.',wait:25},
  battery:{text:'Dead battery. Roadside help will jump-start you in 20 seconds.',wait:20},
  engine:{text:'Engine failure. A roadside mechanic will arrive in 45 seconds. A nearby mechanic shop fixes it at once.',wait:45}
};
const NAMES={flat:'Flat tire',heat:'Overheated',battery:'Dead battery',engine:'Engine failure'};
function nearShop(p){const list=window.shops53?.working?.()||[];return list.some(s=>distance(s.p,p)<=({'Mechanic shop':600,'Repair shop':300,'Crew depot':1200})[s.name])||state.facilities.some(f=>f.name==='Repair shop'&&working(f)&&distance(f,p)<=300)}
function breakDown(){
  const r=Math.random(),kind=r<.4?'flat':r<.65?'heat':r<.85?'battery':'engine';
  brk={kind,left:BREAKS[kind].wait};say(BREAKS[kind].text,6000);
}
const hud=document.createElement('div');hud.id='fuel55';hud.hidden=true;document.body.append(hud);
function drawHud(d){
  if(!d||(!opt.fuel&&!brk)){hud.hidden=true;return}
  hud.hidden=false;
  const f=tank?Math.max(0,tank.fuel):1,pct=Math.round(f*100),bars=Math.round(f*10);
  let html='';
  if(opt.fuel)html+='<b>Fuel</b> <span class="g55"><i style="width:'+pct+'%;background:'+(f<.1?'#e0443a':f<.25?'#f0a830':'#5fd39a')+'"></i></span> '+pct+'%';
  if(brk)html+=(html?' · ':'')+'<b class="w55">⚠ '+NAMES[brk.kind]+'</b> '+(brk.kind==='flat'&&Math.abs(d.speed)>=2?'stop to fix':Math.ceil(brk.left)+' s');
  else if(opt.fuel&&tank&&tank.fuel<=0)html+=' · <b class="w55">Empty</b> help in '+Math.max(0,Math.ceil(30-(performance.now()-emptyAt)/1000))+' s';
  if(hud.innerHTML!==html)hud.innerHTML=html;
}
setInterval(()=>{
  const now=performance.now(),dt=Math.min(.5,(now-lastTick)/1000);lastTick=now;
  const d=road();
  if(!d||window.V3?.paused){if(!d){tank=null;brk=null}drawHud(V3.paused?d:null);return}
  if(!tank||tank.drive!==d||name()!==lastName)newTank(d);
  if(opt.fuel&&!stations().length&&noStationSaid!==d){noStationSaid=d;say(opt.stations==='auto'?'Gas stations are being added beside the roads.':'There are no gas stations yet. Build one with Add building → Gas station.',6000)}
  const p=d.free.point,moved=Math.min(400,distance(p,lastP))*METERS_PER_MAP_PIXEL;lastP={...p};
  const boost=state.driveKeys?.has('Shift')||state.driveKeys?.has('boost');
  if(opt.fuel&&tank.fuel>0){
    tank.fuel=Math.max(0,tank.fuel-moved/(RANGE(name())*1000)*(boost?1.6:1)-(Math.abs(d.speed)<1&&!engineOff()?dt/3600:0));
    if(tank.fuel<=.2&&lowSaid<1){lowSaid=1;say('Fuel is low (20%). Find a gas station.',5000)}
    if(tank.fuel<=.08&&lowSaid<2){lowSaid=2;say('Fuel is very low. Stop at a gas station soon.',5000)}
    if(tank.fuel<=0){emptyAt=now;say('Out of fuel. Roadside help will bring some in 30 seconds.',6000)}
  }else if(opt.fuel&&tank.fuel<=0&&now-emptyAt>30000){tank.fuel=.2;lowSaid=1;say('Roadside help added 20% fuel. Drive to a gas station.',5000)}
  if(opt.fuel&&Math.abs(d.speed)<2){
    const s=stations().filter(working).find(f=>distance(f,p)<=450);
    if(s&&tank.fuel<1){
      s.stock55??=100;
      if(s.stock55<=0){if(now-(s.said55||0)>8000){s.said55=now;say('This gas station is empty. '+(state.lots.some(l=>l.type==='fuel')?'A fuel tanker is on its way.':'Build a fuel depot so tankers can refill it.'),5000)}}
      else{const add=Math.min(1-tank.fuel,dt*.14);tank.fuel+=add;s.stock55=Math.max(0,s.stock55-add*12);lowSaid=tank.fuel>.25?0:lowSaid;if(now-(s.said55||0)>2500){s.said55=now;say('Refueling · '+Math.round(tank.fuel*100)+'%',2200)}if(tank.fuel>=1)say('Tank full.',2500)}
    }
  }
  if(opt.breaks&&!brk){
    km+=moved/1000;
    const rate=.04*opt.breakRate/5*(1+(typeof damage==='number'?damage:0)*.6+(d.hull50!=null?(100-d.hull50)/60:0));
    if(moved>0&&Math.random()<moved/1000*rate)breakDown();
  }
  if(brk){
    if(nearShop(p)&&Math.abs(d.speed)<2){say('A mechanic fixed your '+NAMES[brk.kind].toLowerCase()+'.',3500);brk=null}
    else if(brk.kind==='flat'){if(Math.abs(d.speed)<2){brk.left-=dt;if(brk.left<=0){brk=null;say('Tire changed. You can drive at full speed again.',3500)}}else brk.left=BREAKS.flat.wait}
    else{brk.left-=dt;if(brk.left<=0){say(({heat:'The engine has cooled. You can drive again.',battery:'Jump-started. You can drive again.',engine:'The roadside mechanic fixed the engine.'})[brk.kind],3500);brk=null}}
  }
  drawHud(d);
},250);
/* ---------- traffic breakdowns ---------- */
const at0=advanceTraffic;
advanceTraffic=function(car,step,now,steer){if(car.broken55&&now<car.broken55)return;return at0(car,step,now,steer)};
setInterval(()=>{
  if(V3.paused||!opt.breaks)return;const now=performance.now();
  for(const car of traffic){
    if(car.crash||!car.point)continue;
    if(car.broken55&&now>=car.broken55)car.broken55=0;
    if(!car.broken55&&Math.random()<.0009*opt.breakRate/5)car.broken55=now+rand(25000,60000);
  }
},5000);
/* ---------- gas stations ---------- */
const drivable=()=>state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.category!=='Bridges'&&l.kind.name!=='Tunnel'&&l.kind.lanes>0&&l.points.length>=2);
function roadSpot(line){const d=roadDistances(line),len=d.at(-1);if(len<200)return null;return roadPose({points:line.points,distances:d,direction:1},rand(80,len-80))}
function placeStation(){
  const roads=drivable();if(!roads.length)return false;
  const towns=state.cities;
  for(let tries=0;tries<40;tries++){
    let pool=roads;
    if(towns.length&&Math.random()<.75){const c=towns[Math.floor(Math.random()*towns.length)];pool=roads.filter(l=>l.points.some(q=>distance(q,c)<2600));if(!pool.length)pool=roads}
    const line=pool[Math.floor(Math.random()*pool.length)],pose=roadSpot(line);if(!pose)continue;
    const side=Math.random()<.5?1:-1,off=line.kind.lanes*18+130,p={x:pose.point.x-Math.sin(pose.angle)*side*off,y:pose.point.y+Math.cos(pose.angle)*side*off};
    if(p.x<150||p.y<150||p.x>W-150||p.y>H-150||wet49(p))continue;
    if(state.lines.some(l=>l.kind.category!=='Boundaries'&&l.points.some((q,i)=>i&&project(p,l.points[i-1],q).distance<90)))continue;
    if(stations().some(f=>distance(f,p)<2400)||state.facilities.some(f=>distance(f,p)<300)||state.lots.some(l=>distance(l,p)<320))continue;
    if(window.solid53&&[[0,0],[40,40],[-40,40],[40,-40],[-40,-40]].some(([x,y])=>solid53.blocks({x:p.x+x,y:p.y+y})))continue;
    state.facilities.push({x:p.x,y:p.y,name:'Gas station',color:'#c9731d',auto55:true,stock55:100});return true;
  }
  return false;
}
let stationAt=0;
setInterval(()=>{
  if(V3.paused)return;const now=performance.now();
  for(const s of stations()){s.stock55??=100;if(Math.random()<.04)s.stock55=Math.max(0,s.stock55-1)}
  if(!opt.fuel||opt.stations!=='auto'||now<stationAt)return;
  const target=clamp(Math.ceil(state.cities.length/2)+1,2,14);
  if(stations().filter(f=>f.auto55).length<target&&drivable().length>3){if(placeStation())repaint();else stationAt=now+20000}
},3000);
/* ---------- vehicle bases ---------- */
const BASE={
  fire:{label:'Fire engine',color:'#c8281e',mark:'#ffffff',len:11,work:14,speed:300},
  police:{label:'Patrol car',color:'#f4f6fa',mark:'#1f4fa0',len:6.5,work:6,speed:320},
  fuel:{label:'Fuel tanker',color:'#d9dde0',mark:'#e07b16',len:14,work:10,speed:240},
  bus:{label:'City bus',color:'#2f8a3c',mark:'#f2e9a0',len:13,work:6,speed:230},
  army:{label:'Army patrol',color:'#5b6a3a',mark:'#2f3a1c',len:7.5,work:5,speed:280}
};
V3.base55=[];
let lotsRef=null;
function randomRoadPoint(near,reach){
  const roads=drivable().filter(l=>!near||l.points.some(q=>distance(q,near)<reach));if(!roads.length)return null;
  const pose=roadSpot(roads[Math.floor(Math.random()*roads.length)]);return pose?.point||null;
}
function send(lot,kind,goals,onArrive){
  const spec=BASE[kind];lot.busy=(lot.busy||0)+1;
  V3.base55.push({kind,spec,lot,x:lot.x,y:lot.y,ang:0,goals,step:0,phase:'drive',work:0,onArrive,born:performance.now()});
}
function pickJob(lot){
  const k=lot.type,here={x:lot.x,y:lot.y},now=performance.now(),taken=t=>V3.base55.some(v=>v.goals.includes(t));
  if(k==='fire'){
    const t=[...state.facilities.filter(f=>facilityDamage(f)>=60&&!(f.fire55>now)),...state.wrecks.filter(w=>!(w.fire55>now)&&now-(w.seen55??(w.seen55=now))<120000)].filter(t=>distance(t,here)<6000&&!taken(t)).sort((a,b)=>distance(a,here)-distance(b,here))[0];
    if(t){send(lot,k,[t],t=>{t.fire55=performance.now()+300000});return true}
  }else if(k==='fuel'){
    const t=stations().filter(s=>(s.stock55??100)<60&&!taken(s)).sort((a,b)=>distance(a,here)-distance(b,here))[0];
    if(t){send(lot,k,[t],t=>{t.stock55=100});return true}
  }else if(k==='police'){
    const w=state.wrecks.find(w=>!(w.police55>now)&&distance(w,here)<5000&&!taken(w));
    if(w){send(lot,k,[w],t=>{t.police55=performance.now()+300000});return true}
    if(Math.random()<.5){const g=[randomRoadPoint(here,3500),randomRoadPoint(here,3500)].filter(Boolean);if(g.length){send(lot,k,g);return true}}
  }else if(k==='bus'){
    const towns=state.cities.filter(c=>distance(c,here)<9000).sort(()=>Math.random()-.5).slice(0,3);
    if(towns.length){send(lot,k,towns.map(c=>({x:c.x,y:c.y})));return true}
  }else if(k==='army'){
    if(Math.random()<.6){const g=[randomRoadPoint(here,6000),randomRoadPoint(here,6000),randomRoadPoint(here,6000)].filter(Boolean);if(g.length){send(lot,k,g);return true}}
  }
  return false;
}
let jobAt=0,lastStep=performance.now();
setInterval(()=>{
  const now=performance.now(),dt=Math.min(.2,(now-lastStep)/1000);lastStep=now;
  if(V3.paused)return;
  if(lotsRef!==state.lots){lotsRef=state.lots;V3.base55=[]}
  const lots=state.lots.filter(l=>BASE[l.type]);
  if(now>=jobAt){jobAt=now+3000;for(const lot of lots){const spec=window.V3?.LOT_TYPES55?.[lot.type];if((lot.busy||0)<(spec?.fleet||1)&&Math.random()<.5)pickJob(lot)}}
  for(const v of V3.base55){
    if(!state.lots.includes(v.lot)){v.phase='done';continue}
    if(v.phase==='drive'){
      const g=v.goals[v.step];
      if(!g||g.removed||(v.kind==='fire'&&!state.wrecks.includes(g)&&!state.facilities.includes(g))){v.phase='return';v.path=null;continue}
      if(V3.driveToward(v,g,dt,v.spec.speed,v.kind==='bus'?400:90)){v.phase='work';v.work=v.spec.work}
    }else if(v.phase==='work'){
      v.work-=dt;if(v.work>0)continue;
      v.onArrive?.(v.goals[v.step]);v.step++;v.path=null;
      v.phase=v.step<v.goals.length?'drive':'return';
    }else if(v.phase==='return'){
      if(V3.driveToward(v,v.lot,dt,v.spec.speed,60)||now-v.born>480000)v.phase='done';
    }
  }
  for(const v of V3.base55)if(v.phase==='done')v.lot.busy=Math.max(0,(v.lot.busy||1)-1);
  V3.base55=V3.base55.filter(v=>v.phase!=='done');
},100);
/* ---------- drawing ---------- */
window.draw55=()=>{
  const s=scale(),now=performance.now(),blink=Math.floor(now/350)%2;
  for(const f of stations()){
    const p=screen(f);if(p.x<-40||p.y<-40||p.x>view.w+40||p.y>view.h+40)continue;
    const u=clamp(s*5,.7,2.2);
    ctx.save();ctx.translate(p.x+16*u,p.y-10*u);
    ctx.fillStyle='#f6e7c8';ctx.strokeStyle='#c9731d';ctx.lineWidth=1.5;ctx.fillRect(-12*u,-8*u,24*u,16*u);ctx.strokeRect(-12*u,-8*u,24*u,16*u);
    ctx.fillStyle='#c9731d';for(const x of [-6,0,6])ctx.fillRect((x-1.6)*u,-3.5*u,3.2*u,7*u);
    ctx.restore();
    if(s>.05&&f.stock55!=null&&f.stock55<99)mapLabel('Fuel left '+Math.round(f.stock55)+'%',{x:p.x+16*u,y:p.y-22*u-6},'#9a5410');
  }
  for(const car of traffic)if(car.broken55&&now<car.broken55&&car.point&&blink){const p=screen(car.point);circle({x:p.x-3,y:p.y},2.2,'#ffb300');circle({x:p.x+3,y:p.y},2.2,'#ffb300')}
  for(const v of V3.base55){
    const q=V3.lanePoint(v),p=screen(q);if(p.x<-40||p.y<-40||p.x>view.w+40||p.y>view.h+40)continue;
    const L=Math.max(5,v.spec.len*10*s),B=Math.max(2.6,L*.42);
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(v.ang||0);
    ctx.fillStyle=v.spec.color;ctx.strokeStyle='#1b2420';ctx.lineWidth=1;ctx.fillRect(-L/2,-B/2,L,B);ctx.strokeRect(-L/2,-B/2,L,B);
    ctx.fillStyle=v.spec.mark;ctx.fillRect(-L/2,-B*.18,L,B*.36);
    if((v.kind==='fire'||v.kind==='police')&&v.phase!=='return'&&blink){ctx.fillStyle=v.kind==='fire'?'#ff3a2a':'#3a7bff';ctx.fillRect(L*.05,-B/2,L*.18,B)}
    ctx.restore();
    if(s>.06)mapLabel(v.spec.label+(v.phase==='work'?' · '+({fire:'putting out fire',fuel:'refilling',police:'on scene',bus:'at stop',army:'checkpoint'})[v.kind]:''),{x:p.x,y:p.y-B-8},'#203431');
  }
};
/* ---------- custom weather ---------- */
const custom=()=>opt.wx==='custom';
const cs0=climateSample51;
climateSample51=function(i,date){
  const o=cs0(i,date);if(!custom())return o;
  const v=opt.wxv,sum=v.clear+v.cloudy+v.rain+v.snow;if(!sum)return {...o,kind:'Clear'};
  const u=clamp((o.wet-.18)/.62,0,1),a=v.clear/sum,b=a+v.cloudy/sum;
  let kind=u<a?'Clear':u<b?'Cloudy':null;
  if(!kind){const wet=v.rain+v.snow;kind=!v.snow?'Rain':!v.rain?'Snow':(o.temp<=1+(v.snow-v.rain)*1.5?'Snow':'Rain');if(!wet)kind='Cloudy'}
  return {...o,kind};
};
const resample=()=>{for(const c of fronts45)c.until=0;try{progressWeather45(performance.now());showSky45()}catch{}};
const next={};
function spawnAnomaly(kind){
  const me=position45();
  for(let tries=0;tries<20;tries++){
    const t=Math.random()*7,d=rand(900,4200),p=Math.random()<.7?worldPoint(me.x+Math.cos(t)*d,me.y+Math.sin(t)*d):{x:rand(500,W-500),y:rand(500,H-500)};
    if(wet49(p))continue;const a=sky53.make(kind,p);if(a)a.mine55=true;return;
  }
}
function spawnZone(kind){
  const me=position45();
  for(let tries=0;tries<20;tries++){
    const t=Math.random()*7,d=rand(700,3800),p=worldPoint(me.x+Math.cos(t)*d,me.y+Math.sin(t)*d);if(wet49(p))continue;
    const now=performance.now(),seconds=kind==='flood'?120+Math.round(Math.random()*120):300+Math.round(Math.random()*300),r=250+Math.random()*450;
    V3.cells.push({kind,x:p.x,y:p.y,r,shape:V3.outline53(p,r,kind==='flood'),deep:.35+Math.random()*1.25,until:now+seconds*1000,seconds,mine55:true});
    status(kind==='flood'?'Floodwater is rising on low ground nearby.':'A storm is slowing traffic in one zone.');repaint();return;
  }
}
setInterval(()=>{
  if(V3.paused||!custom())return;const now=performance.now();
  V3.cellAt=now+1e9;
  const list=sky53.list();for(let i=list.length-1;i>=0;i--)if(!list[i].mine55)list.splice(i,1);
  V3.cells=V3.cells.filter(c=>c.mine55);
  if(!V3.weatherOn||!autoWeather||!state.map)return;
  for(const [k] of WX.slice(4)){
    const v=opt.wxv[k];if(!v){next[k]=0;continue}
    if(!next[k])next[k]=now+rand(.3,1)*600000/v;
    if(now<next[k])continue;next[k]=now+rand(.6,1.4)*600000/v;
    if(k==='flood'||k==='storm'){if(V3.cells.length<5)spawnZone(k)}else if(sky53.list().length<4)spawnAnomaly(k);
  }
},1000);
/* ---------- settings ---------- */
const dialog=document.getElementById('settingsTitle51')?.closest('dialog'),list=dialog?.querySelector('.list51');
if(list){
  const style=document.createElement('style');style.textContent='#fuel55{position:fixed;left:14px;bottom:96px;z-index:2147480000;background:#122e39ee;color:#eff8f7;border:1px solid #4a6971;border-radius:10px;padding:6px 10px;font:600 12.5px system-ui;box-shadow:0 4px 14px #0004;pointer-events:none}#fuel55 .g55{display:inline-block;width:70px;height:8px;border-radius:4px;background:#ffffff26;vertical-align:middle;overflow:hidden}#fuel55 .g55 i{display:block;height:100%}#fuel55 .w55{color:#ffcf6b}#settings51 .r55 input[type=range]{order:2;flex:none;width:150px!important;min-width:0!important;accent-color:#6fe1bb}#settings51 label>span{flex:1 1 auto;min-width:0}#settings51 .r55 output{order:3;flex:none;width:22px;text-align:right;font-weight:700}#settings51 select.s55{order:2;flex:none;width:190px!important;max-width:45%!important;font:600 13px system-ui;padding:6px 8px;background:#091e28;color:#fff;border:1px solid #436370;border-radius:8px}';document.head.append(style);
  const el=(tag,props={})=>Object.assign(document.createElement(tag),props);
  const mine=[];
  function row(sec,title,hint,input,extra){
    const label=el('label'),body=el('span',{textContent:title});if(hint)body.append(el('small',{textContent:hint}));
    label.append(body,input);if(extra)label.append(extra);sec.append(label);mine.push({label,sec,words:(title+' '+(hint||'')).toLowerCase()});return label;
  }
  const box=(id,on,fn)=>{const b=el('input',{type:'checkbox',id,checked:on});b.onchange=()=>fn(b.checked);return b};
  const section=t=>{const s=el('section');s.dataset.g55=t;s.append(el('h3',{textContent:t}));return s};
  const play=[...list.querySelectorAll('section')].find(s=>s.querySelector('h3')?.textContent==='Play');
  const ndRow=row(play||list,'No destruction','Nothing can be destroyed or damaged: buildings, trees, roads, traffic, bots, military vehicles or you. Weapons still fire, but shots do no harm.',box('nodestroy55',opt.nd,v=>{opt.nd=window.nd55=v;keep('cedar.nodestroy',v?'on':'off');say(v?'No destruction is on. Nothing can be destroyed.':'No destruction is off.')}));
  if(play){const perm=$('perm53')?.closest('label');if(perm)perm.before(ndRow)}
  const fuelSec=section('Fuel and breakdowns');
  row(fuelSec,'Fuel','Road vehicles use fuel as they drive. Stop at a gas station to refuel. If you run dry, roadside help brings some after 30 seconds.',box('fuel55on',opt.fuel,v=>{opt.fuel=v;keep('cedar.fuel',v?'on':'off');say(v?'Fuel is on.':'Fuel is off. Tanks never run dry.')}));
  const pick=el('select',{className:'s55',id:'stations55'});pick.append(new Option('Placed automatically','auto'),new Option('I place them','manual'));pick.value=opt.stations;
  pick.onchange=()=>{opt.stations=pick.value;keep('cedar.stations',pick.value);
    if(pick.value==='manual'){const before=state.facilities.length;state.facilities=state.facilities.filter(f=>!(f.name==='Gas station'&&f.auto55));say('Automatic gas stations removed ('+(before-state.facilities.length)+'). Build your own with Add building → Gas station, or the Build menu.',6000)}
    else say('Gas stations will be spread randomly beside the roads.');repaint()};
  row(fuelSec,'Gas stations','Automatic spreads them randomly near towns. Choose I place them to build your own with Add building or the Build menu.',pick);
  row(fuelSec,'Vehicle breakdowns','Flat tires, overheating, dead batteries and engine failures. Damaged vehicles break down more often. Traffic breaks down too.',box('breaks55',opt.breaks,v=>{opt.breaks=v;keep('cedar.breakdowns',v?'on':'off');if(!v){brk=null;for(const c of traffic)c.broken55=0}}));
  const rate=el('input',{type:'range',min:1,max:10,step:1,value:opt.breakRate}),rateOut=el('output',{textContent:opt.breakRate});
  rate.oninput=()=>{opt.breakRate=Number(rate.value);rateOut.textContent=rate.value;keep('cedar.breakrate',rate.value)};
  row(fuelSec,'How often vehicles break down','1 rarely · 10 very often.',rate,rateOut).classList.add('r55');
  const wxSec=section('Weather events');
  const mode=el('select',{className:'s55',id:'wxmode55'});mode.append(new Option('Automatic','auto'),new Option('Custom','custom'));mode.value=opt.wx;
  const sliders=[];
  mode.onchange=()=>{opt.wx=mode.value;keep('cedar.wxmode',mode.value);for(const s of sliders)s.hidden=!custom();
    if(custom()){const h=$('hazards53');if(h&&!h.checked){h.checked=true;h.dispatchEvent(new Event('change',{bubbles:true}))}if(!autoWeather){$('weather').value='Auto';$('weather').onchange?.()}for(const k in next)next[k]=0}
    else{V3.cellAt=performance.now()+60000}
    resample();say(custom()?'Custom weather is on. Use the sliders to choose how often each event happens.':'Weather is automatic again.')};
  row(wxSec,'Weather','Automatic follows the land, season and time of day. Custom lets you set how often each kind of weather and event happens.',mode);
  for(const [k,title] of WX){
    const r=el('input',{type:'range',min:0,max:10,step:1,value:opt.wxv[k]}),o=el('output',{textContent:opt.wxv[k]});
    r.oninput=()=>{opt.wxv[k]=Number(r.value);o.textContent=r.value;keep('cedar.wxv',JSON.stringify(opt.wxv));next[k]=0};
    r.onchange=()=>{if(['clear','cloudy','rain','snow'].includes(k))resample()};
    const lab=row(wxSec,title,k==='clear'?'How much of the map has each sky. 0 never · 10 most.':['fog','flood'].includes(k)?'How often it happens. 0 never · 10 very often.':'',r,o);lab.classList.add('r55');lab.hidden=!custom();sliders.push(lab);
  }
  const anchor=play?.nextSibling||list.querySelector('p');list.insertBefore(fuelSec,anchor);list.insertBefore(wxSec,anchor);
  const nav=dialog.querySelector('nav'),search=dialog.querySelector('input[type=search]'),empty=list.querySelector(':scope>p');
  const show=g=>{for(const s of [fuelSec,wxSec])s.hidden=!(g==='All'||s.dataset.g55===g)};
  for(const t of ['Fuel and breakdowns','Weather events']){
    const b=el('button',{textContent:t});b.type='button';
    b.onclick=()=>{search.value='';for(const s of list.querySelectorAll('section'))s.hidden=!s.dataset.g55||s.dataset.g55!==t;for(const m of mine)m.label.hidden=sliders.includes(m.label)&&!custom();if(empty)empty.hidden=true;for(const n of nav.children){n.classList.toggle('active',n===b);n.setAttribute('aria-pressed',String(n===b))}dialog.scrollTop=0};
    nav.append(b);
  }
  nav.addEventListener('click',e=>{const b=e.target.closest('button');if(b&&!['Fuel and breakdowns','Weather events'].includes(b.textContent)){show(b.textContent);for(const m of mine)if(m.sec===play)m.label.hidden=false}});
  search.addEventListener('input',()=>{
    const q=search.value.trim().toLowerCase();let any=false;
    for(const m of mine){const hit=!q||m.words.includes(q);m.label.hidden=!hit||(sliders.includes(m.label)&&!custom());if(hit&&!m.label.hidden){any=true;m.sec.hidden=false}}
    for(const s of [fuelSec,wxSec])if(![...s.querySelectorAll('label')].some(l=>!l.hidden))s.hidden=true;
    if(any&&empty)empty.hidden=true;
  });
}
if(custom())setTimeout(resample,500);
window.cedar155={opt,tank:()=>tank,brk:()=>brk,breakDown,placeStation,spawnAnomaly,spawnZone};
})();
