(()=>{
const keep=(k,v)=>{try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,String(v))}catch{return null}};
const say=(t,ms=4500)=>window.war53?.say?war53.say(t,ms):status(t);
const rand=(a,b)=>a+Math.random()*(b-a),pick=a=>a[Math.floor(Math.random()*a.length)];
const el=(tag,props={})=>Object.assign(document.createElement(tag),props);
const NEED=t=>{throw Error(t)};
/* ======================= MODES ======================= */
const MODES={basic:'Basic',intermediate:'Intermediate',hard:'Hard'};
let mode=keep('cedar.mode')||(keep('cedar.fuel')||keep('cedar.destruction')||keep('cedar.wxmode')?'hard':'basic');
const byText=(sel,re)=>[...document.querySelectorAll(sel)].filter(e=>re.test(e.textContent.trim()));
function tag(){
  const set=(els,level)=>{for(const e of els)if(e&&!e.dataset.m58)e.dataset.m58=level};
  const details=[...document.querySelectorAll('details')].filter(d=>d.closest('[aria-label="Build tools"]')||d.classList.contains('tool-menu'));
  const sum=d=>d.querySelector('summary')?.textContent.trim()||'';
  set(details.filter(d=>/^(Connect|Budgets|Controls|Traffic vehicles)/.test(sum(d))),'hard');
  set(details.filter(d=>/^(Edit|Signs|Harbor|Railways|Terrain paint)/.test(sum(d))),'int');
  set([$('logo-editor')],'int');
  set([$('admin-open'),document.querySelector('[title^="Pause by itself"]'),$('expand39')],'hard');
  set(byText('.map-modes button, header button, button',/^(Bot war|Log ·|Report issue|GitHub|Friends)/),'int');
  set([document.querySelector('select[aria-label="3D lighting"]'),document.querySelector('select[aria-label="Add building"]')||[...document.querySelectorAll('select')].find(s=>s.options[0]?.text==='Add building')],'int');
  const cedar=document.querySelector('#caText')?.closest('details,section,div[id]');if(cedar)set([cedar.closest('details')||cedar],'int');
  set([...document.querySelectorAll('summary')].filter(s=>/^CedarAI/.test(s.textContent.trim())).map(s=>s.closest('details')),'int');
}
const FUNCS={basic:{fuel55on:false,breaks55:false,convoy53:false,perm53:false,partial53:false},intermediate:{},hard:{}};
let saved=null;try{saved=JSON.parse(keep('cedar.modesaved')||'null')}catch{}
function applyFunctions(m){
  const ids=Object.keys(FUNCS.basic);
  if(m==='basic'){
    if(!saved){saved={};for(const id of ids){const b=$(id);if(b)saved[id]=b.checked}keep('cedar.modesaved',JSON.stringify(saved))}
    for(const [id,v] of Object.entries(FUNCS.basic)){const b=$(id);if(b&&b.checked!==v)b.click()}
  }else if(saved){
    for(const [id,v] of Object.entries(saved)){const b=$(id);if(b&&b.checked!==v)b.click()}
    saved=null;keep('cedar.modesaved','null');
  }
}
function setMode58(m,quiet){
  if(!MODES[m])return;mode=m;keep('cedar.mode',m);
  document.body.classList.remove('m58-basic','m58-intermediate','m58-hard');document.body.classList.add('m58-'+m);
  applyFunctions(m);
  for(const s of document.querySelectorAll('select.mode58'))s.value=m;
  if(!quiet)say(m==='basic'?'Basic mode: the main tools only. Fuel, breakdowns, convoy chases and permanent destruction are off.':m==='intermediate'?'Intermediate mode: building, railways, harbors, signs, bot wars and Cedar are shown.':'Hard mode: every tool and system is shown.',5000);
  repaint?.();
}
window.mode58={set:setMode58,get:()=>mode};
const modeStyle=el('style');modeStyle.textContent='body.m58-basic [data-m58="int"],body.m58-basic [data-m58="hard"],body.m58-intermediate [data-m58="hard"]{display:none!important}select.mode58{font:600 13px system-ui;padding:5px 8px;border-radius:8px}';document.head.append(modeStyle);
function modeSelect(){const s=el('select',{className:'mode58'});s.setAttribute('aria-label','Mode');for(const [k,v] of Object.entries(MODES))s.add(new Option('Mode · '+v,k));s.value=mode;s.onchange=()=>setMode58(s.value);return s}
const bar=$('toggle-toolbar')?.parentElement;if(bar){const s=modeSelect();s.title='Basic shows the main tools. Intermediate adds building, railways, signs, bot wars and Cedar. Hard shows everything.';$('toggle-toolbar').before(s)}
tag();setTimeout(()=>{tag();setMode58(mode,true)},400);
/* ======================= DEPOT COUNTS ======================= */
const DEPOT_TYPES={ems:'EMS stations',tow:'Tow lots',yard:'Wreck yards',crew:'Crew depots',fire:'Fire stations',police:'Police stations',fuel:'Fuel depots',bus:'Bus depots',army:'Military bases'};
let depots={};try{depots=JSON.parse(keep('cedar.depots')||'{}')}catch{}
window.depotCount58=depots;
setInterval(()=>{
  if(V3.paused)return;
  for(const [type,n] of Object.entries(depots)){
    if(n==null)continue;const mine=state.lots.filter(l=>l.type===type);
    if(mine.length>n){const extra=mine.slice(n);state.lots=state.lots.filter(l=>!extra.includes(l));repaint()}
  }
},2000);
/* ======================= REPAIR SPEED ======================= */
const REPAIR={slow:{label:'Slow',speed:150,work:1.5},normal:{label:'Normal',speed:260,work:1},fast:{label:'Fast',speed:420,work:.5},instant:{label:'Instant',speed:9999,work:0}};
window.repair58=REPAIR[keep('cedar.repair')||'normal']||REPAIR.normal;
/* ======================= RARE EVENTS ======================= */
const now=()=>performance.now();
const hour=()=>new Date().getHours(),night=()=>{const h=hour();return h>=19||h<6};
const EVENTS=[
  {id:'deer',name:'Deer crossing',rarity:'Common',odds:8,text:'A herd of deer is crossing the road ahead. Traffic stops to let them pass.'},
  {id:'rainbow',name:'Rainbow',rarity:'Uncommon',odds:12,when:()=>lastWet&&now()-lastWet<180000&&climate45()!=='Rain',text:'The rain has stopped and a rainbow is out.'},
  {id:'balloons',name:'Hot-air balloons',rarity:'Uncommon',odds:20,when:()=>!night()&&climate45()!=='Rain'&&climate45()!=='Snow',text:'Hot-air balloons are drifting over the map.'},
  {id:'parade',name:'Town parade',rarity:'Uncommon',odds:25,when:()=>state.cities.length>0,text:'A parade is rolling slowly through town.'},
  {id:'celebrity',name:'Celebrity convoy',rarity:'Rare',odds:40,when:()=>state.cities.length>1,text:'A celebrity convoy of black limousines with a police escort is driving between towns.'},
  {id:'meteor',name:'Meteor shower',rarity:'Rare',odds:60,when:night,text:'A meteor shower is lighting up the sky. One meteorite landed nearby. Drive to it to collect it.'},
  {id:'aurora',name:'Northern lights',rarity:'Very rare',odds:120,when:()=>night()&&temp53(position45())<=3,text:'The northern lights are glowing over the map.'},
  {id:'ufo',name:'UFO',rarity:'Very rare',odds:200,text:'A UFO is crossing the sky. Keep your vehicle away from its beam.'},
  {id:'golden',name:'Golden car',rarity:'Legendary',odds:500,when:()=>traffic.some(c=>c.point&&!c.crash),text:'A golden car is driving somewhere near you. Touch it to collect it.'},
  {id:'double',name:'Double rainbow',rarity:'Legendary',odds:1000,when:()=>climate45()!=='Rain',text:'A double rainbow! This is one of the rarest sights in Cedarmille.'}
];
const SEASONS={
  off:{name:'Off'},
  christmas:{name:'Christmas',from:[12,18],to:[12,27],events:[{id:'sleigh',name:"Santa's sleigh",rarity:'Seasonal',odds:12,text:"Santa's sleigh is flying over the map. Ho ho ho!"},{id:'gifts',name:'Gift trucks',rarity:'Seasonal',odds:6,when:()=>state.cities.length>1,text:'Gift delivery trucks are on their way between towns.'}],snow:true,lights:true},
  newyear:{name:'New Year',from:[12,28],to:[1,2],events:[{id:'fireworks',name:'Fireworks',rarity:'Seasonal',odds:3,when:night,text:'Fireworks are going off over the towns. Happy New Year!'}]},
  valentine:{name:"Valentine's Day",from:[2,12],to:[2,14],events:[{id:'hearts',name:'Heart balloons',rarity:'Seasonal',odds:6,text:'Heart balloons are floating over the towns.'}]},
  spring:{name:'Spring',from:[3,20],to:[4,30],events:[{id:'petals',name:'Blossom petals',rarity:'Seasonal',odds:5,when:()=>!night(),text:'Blossom petals are blowing across the map.'}]},
  july:{name:'Fourth of July',from:[7,2],to:[7,5],events:[{id:'fireworks',name:'Fireworks',rarity:'Seasonal',odds:3,when:night,text:'Fireworks light up the sky over the towns.'},{id:'parade',name:'Town parade',rarity:'Seasonal',odds:6,when:()=>state.cities.length>0,text:'A Fourth of July parade is rolling through town.'}]},
  summer:{name:'Summer',from:[6,21],to:[8,31],events:[{id:'heat',name:'Heat wave',rarity:'Seasonal',odds:10,text:'A heat wave is building nearby.'}]},
  halloween:{name:'Halloween',from:[10,24],to:[10,31],events:[{id:'bats',name:'Bats',rarity:'Seasonal',odds:4,when:night,text:'Bats are swooping over the map. Happy Halloween!'}],pumpkins:true,fog:true},
  winter:{name:'Winter storm',events:[{id:'blizzard',name:'Blizzard',rarity:'Seasonal',odds:6,text:'A blizzard is sweeping in. Roads will be slippery.'}],snow:true}
};
let seasonPick=keep('cedar.season')||'auto',rareOn=keep('cedar.rare')!=='off',rareRate=Number(keep('cedar.rarerate')||1),lastWet=0,seen={};
try{seen=JSON.parse(keep('cedar.rareseen')||'{}')}catch{}
function todaySeason(){
  const d=new Date(),m=d.getMonth()+1,day=d.getDate(),v=m*100+day;
  for(const [k,s] of Object.entries(SEASONS)){if(!s.from)continue;const a=s.from[0]*100+s.from[1],b=s.to[0]*100+s.to[1];if(a<=b?v>=a&&v<=b:v>=a||v<=b)return k}
  return 'off';
}
const season=()=>seasonPick==='auto'?todaySeason():seasonPick;
const live=[];let movers=[],golden=null,meteorite=null;
function roadsList(){return state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.category!=='Service access'&&l.kind.lanes>0&&l.points.length>=2&&l.kind.name!=='Tunnel')}
function roadPoint(near,reach){const rs=roadsList().filter(l=>!near||l.points.some(q=>distance(q,near)<reach));if(!rs.length)return null;const l=pick(rs),d=roadDistances(l),len=d.at(-1);if(len<40)return null;return roadPose({points:l.points,distances:d,direction:1},rand(20,len-20)).point}
function addMovers(kind,count,start,goal,style){
  if(!start||!goal)return;
  for(let i=0;i<count;i++)movers.push({kind,style:style[i%style.length],x:start.x,y:start.y,ang:0,goals:[goal],delay:i*1.3,step:0,born:now(),speed:style.speed||120});
}
function startEvent(ev,forced){
  const me=position45(),t=now();
  if(ev.id==='deer'){const p=roadPoint(me,1800)||roadPoint();if(!p)return false;live.push({id:'deer',p,until:t+25000,herd:Array.from({length:5+Math.floor(Math.random()*6)},()=>({dx:rand(-40,40),dy:rand(-30,30)})),a:Math.random()*7});}
  else if(ev.id==='rainbow'||ev.id==='double')live.push({id:ev.id,until:t+90000,start:t});
  else if(ev.id==='balloons'||ev.id==='hearts')live.push({id:ev.id,until:t+120000,start:t,list:Array.from({length:ev.id==='hearts'?8:5},()=>({x:rand(-.1,1.1),y:rand(.1,.9),c:pick(['#e74c3c','#f1c40f','#3498db','#9b59b6','#2ecc71','#ff7aa8']),s:rand(.6,1.2)})),dir:Math.random()<.5?1:-1});
  else if(ev.id==='parade'){const c=state.cities.slice().sort((a,b)=>distance(a,me)-distance(b,me))[0];const a=roadPoint(c,1500),b=roadPoint(c,1500);if(!a||!b)return false;const st=['#e74c3c','#f1c40f','#2ecc71','#3498db','#9b59b6','#ff8c1a'];st.speed=70;addMovers('Parade float',6,a,b,st)}
  else if(ev.id==='celebrity'||ev.id==='gifts'){const cs=state.cities.slice().sort(()=>Math.random()-.5);const a=roadPoint(cs[0],1200),b=roadPoint(cs[1],1200);if(!a||!b)return false;const st=ev.id==='gifts'?['#c0392b','#1e8449','#c0392b','#1e8449']:['#1b4fa0','#111111','#111111','#111111','#1b4fa0'];st.speed=ev.id==='gifts'?220:260;addMovers(ev.id==='gifts'?'Gift truck':'Celebrity car',st.length,a,b,st)}
  else if(ev.id==='meteor'){live.push({id:'meteor',until:t+40000,start:t,streaks:Array.from({length:14},()=>({x:Math.random(),y:Math.random()*.5,d:rand(0,38000)}))});for(let k=0;k<20;k++){const a=Math.random()*7,d=rand(500,2500),p=worldPoint(me.x+Math.cos(a)*d,me.y+Math.sin(a)*d);const h=nearestLine(screen(p),Math.max(30,600*scale()),-1,true),q=h?.point;if(q&&!wet49(q)&&state.lines[h.index]?.kind.category!=='Rail'){meteorite={p:q,until:t+300000,landed:t};break}}}
  else if(ev.id==='aurora')live.push({id:'aurora',until:t+150000,start:t});
  else if(ev.id==='ufo'){const near=traffic.filter(c=>c.point&&!c.crash&&distance(c.point,me)<2500);const aim=near.length?near[Math.floor(Math.random()*near.length)].point:null;const y=aim?aim.y:me.y+rand(-1200,1200);live.push({id:'ufo',until:t+45000,start:t,from:{x:(aim?aim.x:me.x)-3500,y},to:{x:(aim?aim.x:me.x)+3500,y},took:false});}
  else if(ev.id==='golden'){const cars=traffic.filter(c=>c.point&&!c.crash).sort((a,b)=>distance(a.point,me)-distance(b.point,me));if(!cars.length)return false;golden={car:cars[Math.min(cars.length-1,Math.floor(Math.random()*3))],until:t+240000};}
  else if(ev.id==='sleigh')live.push({id:'sleigh',until:t+30000,start:t,y:rand(.15,.45),dir:Math.random()<.5?1:-1});
  else if(ev.id==='fireworks')live.push({id:'fireworks',until:t+60000,start:t,bursts:[]});
  else if(ev.id==='petals')live.push({id:'petals',until:t+90000,start:t,list:Array.from({length:60},()=>({x:Math.random(),y:Math.random(),v:rand(.02,.06),w:rand(0,7)}))});
  else if(ev.id==='bats')live.push({id:'bats',until:t+60000,start:t,list:Array.from({length:12},()=>({x:Math.random(),y:rand(.05,.6),v:rand(.03,.08),w:rand(0,7)}))});
  else if(ev.id==='heat')cedar155?.spawnAnomaly?.('heat');
  else if(ev.id==='blizzard'){cedar155?.spawnAnomaly?.('cold');if(window.wxz57){const r=3500;wxz57.add([{x:me.x-r,y:me.y-r},{x:me.x+r,y:me.y-r},{x:me.x+r,y:me.y+r},{x:me.x-r,y:me.y+r}],'Snow','Blizzard');const z=wxz57.list().at(-1);setTimeout(()=>{const L=wxz57.list(),i=L.indexOf(z);if(i>=0){L.splice(i,1);repaint()}},180000)}}
  seen[ev.id]=(seen[ev.id]||0)+1;keep('cedar.rareseen',JSON.stringify(seen));
  const odds=ev.rarity==='Seasonal'?SEASONS[season()].name:ev.rarity+' · 1 in '+ev.odds;
  say('✨ '+ev.name+' ('+odds+'). '+ev.text,7000);renderOdds();repaint();return true;
}
function allEvents(){const s=SEASONS[season()];return [...EVENTS,...(s?.events||[])]}
setInterval(()=>{if(climate45()==='Rain')lastWet=now()},5000);
let rollAt=now()+60000;
setInterval(()=>{
  if(V3.paused||!state.map&&!state.lines.length)return;const t=now();
  if(rareOn&&t>=rollAt){
    rollAt=t+60000;
    for(const ev of allEvents()){if(live.some(l=>l.id===ev.id)||(ev.id==='golden'&&golden))continue;if(ev.when&&!ev.when())continue;if(Math.random()<rareRate/ev.odds){startEvent(ev);break}}
  }
  for(let i=live.length-1;i>=0;i--)if(t>live[i].until)live.splice(i,1);
  if(golden&&(t>golden.until||!traffic.includes(golden.car)||golden.car.crash))golden=null;
  if(meteorite&&t>meteorite.until)meteorite=null;
  const d=state.drive?.free?.point;
  if(d&&golden&&distance(d,golden.car.point)<45){golden=null;seen.goldenCaught=(seen.goldenCaught||0)+1;keep('cedar.rareseen',JSON.stringify(seen));say('🏆 You caught the golden car! Golden cars caught: '+seen.goldenCaught+'.',7000);renderOdds()}
  if(d&&meteorite&&distance(d,meteorite.p)<60){meteorite=null;seen.meteorites=(seen.meteorites||0)+1;keep('cedar.rareseen',JSON.stringify(seen));say('☄️ You collected a meteorite! Meteorites collected: '+seen.meteorites+'.',6000);renderOdds()}
  const deer=live.find(l=>l.id==='deer');
  if(deer)for(const c of traffic)if(c.point&&distance(c.point,deer.p)<140)c.hold58=t+1500;
  const ufo=live.find(l=>l.id==='ufo');
  if(ufo){const k=clamp((t-ufo.start)/(ufo.until-ufo.start),0,1),p={x:ufo.from.x+(ufo.to.x-ufo.from.x)*k,y:ufo.from.y+(ufo.to.y-ufo.from.y)*k};ufo.p=p;
    if(!ufo.took&&k>.3){const i=traffic.findIndex(c=>c.point&&!c.crash&&distance(c.point,p)<260);if(i>=0){ufo.took=true;ufo.beam=t+2500;ufo.beamAt={...traffic[i].point};traffic.splice(i,1);say('🛸 The UFO beamed up a car!',5000)}}}
},250);
const at0=advanceTraffic;advanceTraffic=function(car,step,t,steer){if(car.hold58&&t<car.hold58)return;return at0(car,step,t,steer)};
let moveLast=now();
setInterval(()=>{
  const t=now(),dt=Math.min(.2,(t-moveLast)/1000);moveLast=t;if(V3.paused)return;
  for(const m of movers){if(m.delay>0){m.delay-=dt;continue}if(V3.driveToward(m,m.goals[0],dt,m.speed,80)||t-m.born>300000)m.done=true}
  movers=movers.filter(m=>!m.done);
},100);
/* seasonal weather */
const cs58=climateSample51;
climateSample51=function(i,date){const o=cs58(i,date),s=SEASONS[season()];if(s?.snow&&o.kind!=='Clear'&&(o.temp<=6||season()==='winter'))return {...o,kind:'Snow',temp:Math.min(o.temp,-2)};return o};
/* ======================= DRAWING ======================= */
window.draw58=()=>{
  const t=now(),W2=view.w,H2=view.h,s=scale();
  const sea=SEASONS[season()];
  if(sea?.lights&&night())for(const f of state.facilities){const p=screen(f);if(p.x<-20||p.y<-20||p.x>W2+20||p.y>H2+20)continue;for(let k=0;k<5;k++){const on=(Math.floor(t/400)+k)%2;circle({x:p.x-10+k*5,y:p.y-14},2,on?['#ff3b3b','#3bff6e','#ffd23b','#3bb5ff','#ff3bd8'][k]:'#444')}}
  if(sea?.pumpkins&&night())for(const f of state.facilities){const p=screen(f);if(p.x<-20||p.y<-20||p.x>W2+20||p.y>H2+20)continue;circle({x:p.x+12,y:p.y+10},4,'#ff8c1a');circle({x:p.x+12,y:p.y+9},1.2,'#ffe066')}
  for(const l of live){
    const k=clamp((t-(l.start??t))/Math.max(1,(l.until-(l.start??t))),0,1),fade=Math.min(1,k*8,(1-k)*8);
    ctx.save();
    if(l.id==='deer'){const p=screen(l.p);for(const [i,h] of l.herd.entries()){const q={x:p.x+(h.dx+Math.sin(t/300+i)*4)*Math.max(.4,s*4),y:p.y+h.dy*Math.max(.4,s*4)};ctx.fillStyle='#8a5a2b';ctx.beginPath();ctx.ellipse(q.x,q.y,4,2.5,l.a,0,7);ctx.fill();circle({x:q.x+Math.cos(l.a)*4,y:q.y+Math.sin(l.a)*4},1.6,'#6b4220')}mapLabel('Deer crossing',{x:p.x,y:p.y-22},'#5a3a1a')}
    if(l.id==='rainbow'||l.id==='double'){ctx.globalAlpha=.35*fade;const cx=W2/2,cy=H2*1.05,R=Math.min(W2,H2)*.75;const cols=['#ff0000','#ff8000','#ffff00','#00c000','#0080ff','#4b0082','#8f00ff'];cols.forEach((c,i)=>{ctx.strokeStyle=c;ctx.lineWidth=10;ctx.beginPath();ctx.arc(cx,cy,R-i*10,Math.PI*1.08,Math.PI*1.92);ctx.stroke()});if(l.id==='double'){ctx.globalAlpha=.2*fade;cols.slice().reverse().forEach((c,i)=>{ctx.strokeStyle=c;ctx.lineWidth=7;ctx.beginPath();ctx.arc(cx,cy,R+60-i*7,Math.PI*1.1,Math.PI*1.9);ctx.stroke()})}}
    if(l.id==='balloons'||l.id==='hearts'){for(const b of l.list){const x=((b.x+l.dir*k*.6)%1.3+1.3)%1.3*W2-.15*W2,y=b.y*H2+Math.sin(t/1500+b.x*9)*8,r=14*b.s;ctx.globalAlpha=fade;if(l.id==='hearts'){ctx.fillStyle='#ff4d7a';ctx.beginPath();ctx.moveTo(x,y+r*.9);ctx.bezierCurveTo(x-r*1.4,y-r*.2,x-r*.6,y-r*1.2,x,y-r*.4);ctx.bezierCurveTo(x+r*.6,y-r*1.2,x+r*1.4,y-r*.2,x,y+r*.9);ctx.fill()}else{ctx.fillStyle=b.c;ctx.beginPath();ctx.ellipse(x,y,r,r*1.2,0,0,7);ctx.fill();ctx.fillStyle='#ffffff44';ctx.fillRect(x-r*.15,y-r*1.2,r*.3,r*2.4)}ctx.strokeStyle='#5a4a3a';ctx.lineWidth=1;ctx.beginPath();ctx.moveTo(x,y+r*1.2);ctx.lineTo(x,y+r*1.9);ctx.stroke();ctx.fillStyle='#7a5230';ctx.fillRect(x-4,y+r*1.9,8,6)}}
    if(l.id==='meteor'){ctx.globalAlpha=1;for(const m of l.streaks){const age=((t-l.start+m.d)%3000)/3000;if(age>.35)continue;const x=m.x*W2+age*260,y=m.y*H2+age*180;const g=ctx.createLinearGradient(x-80,y-55,x,y);g.addColorStop(0,'#ffffff00');g.addColorStop(1,'#fff6d0');ctx.strokeStyle=g;ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(x-80,y-55);ctx.lineTo(x,y);ctx.stroke()}}
    if(l.id==='aurora'){for(let b=0;b<3;b++){ctx.globalAlpha=.18*fade;const g=ctx.createLinearGradient(0,0,0,H2*.5);g.addColorStop(0,b%2?'#a050ff':'#40ff9a');g.addColorStop(1,'#40ff9a00');ctx.fillStyle=g;ctx.beginPath();ctx.moveTo(0,0);for(let x=0;x<=W2;x+=20)ctx.lineTo(x,H2*(.18+.06*b)+Math.sin(x/140+t/1800+b)*30);ctx.lineTo(W2,0);ctx.fill()}}
    if(l.id==='ufo'&&l.p){const p=screen(l.p),u=Math.max(1,s*6);if(l.beam&&t<l.beam){const q=screen(l.beamAt);ctx.globalAlpha=.35;ctx.fillStyle='#b8ffef';ctx.beginPath();ctx.moveTo(p.x-6*u,p.y);ctx.lineTo(p.x+6*u,p.y);ctx.lineTo(q.x+14,q.y);ctx.lineTo(q.x-14,q.y);ctx.fill()}ctx.globalAlpha=1;ctx.fillStyle='#9aa7b4';ctx.beginPath();ctx.ellipse(p.x,p.y,16*u,5*u,0,0,7);ctx.fill();ctx.fillStyle='#bdf6ff';ctx.beginPath();ctx.ellipse(p.x,p.y-3*u,7*u,5*u,0,Math.PI,0);ctx.fill();for(let i=0;i<5;i++)circle({x:p.x-12*u+i*6*u,y:p.y+1*u},1.3*u,(Math.floor(t/150)+i)%2?'#ffef5a':'#58ffb0');mapLabel('UFO',{x:p.x,y:p.y-14*u},'#203a4a')}
    if(l.id==='sleigh'){const x=(l.dir>0?k:1-k)*(W2+300)-150,y=l.y*H2+Math.sin(t/400)*10;ctx.globalAlpha=1;ctx.save();ctx.translate(x,y);if(l.dir<0)ctx.scale(-1,1);for(let r=0;r<4;r++){ctx.fillStyle='#8a5a2b';ctx.fillRect(18+r*16,-4+Math.sin(t/120+r)*2,12,6);if(r===3)circle({x:30+r*16,y:-3},2.2,'#ff2a2a')}ctx.fillStyle='#c0392b';ctx.fillRect(-14,-6,26,10);ctx.fillStyle='#f4d03f';ctx.fillRect(-16,4,30,2);circle({x:-2,y:-10},4,'#e8e8e8');ctx.restore();mapLabel('Ho ho ho!',{x,y:y-20},'#7a1f1f')}
    if(l.id==='fireworks'){if(Math.random()<.25){const cs=state.cities.map(screen).filter(p=>p.x>-50&&p.y>-50&&p.x<W2+50&&p.y<H2+50);const c=cs.length?pick(cs):{x:rand(.2,.8)*W2,y:rand(.3,.7)*H2};l.bursts.push({x:c.x+rand(-80,80),y:c.y-rand(40,160),at:t,c:pick(['#ff4d4d','#ffd24d','#4dff88','#4dc3ff','#d94dff','#ffffff'])})}l.bursts=l.bursts.filter(b=>t-b.at<1400);for(const b of l.bursts){const a=(t-b.at)/1400;ctx.globalAlpha=1-a;for(let i=0;i<16;i++){const ang=i/16*7,r=a*55;circle({x:b.x+Math.cos(ang)*r,y:b.y+Math.sin(ang)*r+a*a*20},2,b.c)}}}
    if(l.id==='petals'){ctx.globalAlpha=.8*fade;for(const p of l.list){const x=((p.x+k*p.v*20)%1)*W2+Math.sin(t/700+p.w)*15,y=((p.y+k*p.v*12)%1)*H2;ctx.fillStyle='#ffb7d5';ctx.beginPath();ctx.ellipse(x,y,3,1.8,t/500+p.w,0,7);ctx.fill()}}
    if(l.id==='bats'){ctx.globalAlpha=fade;ctx.strokeStyle='#1a1a22';ctx.lineWidth=2;for(const b of l.list){const x=((b.x+k*b.v*15)%1)*W2,y=b.y*H2+Math.sin(t/300+b.w)*12,f=Math.sin(t/80+b.w)*4;ctx.beginPath();ctx.moveTo(x-8,y-f);ctx.lineTo(x,y);ctx.lineTo(x+8,y-f);ctx.stroke()}}
    ctx.restore();
  }
  for(const m of movers){if(m.delay>0)continue;const q=V3.lanePoint(m),p=screen(q);if(p.x<-40||p.y<-40||p.x>W2+40||p.y>H2+40)continue;const L=Math.max(5,70*s),B=Math.max(3,L*.45);ctx.save();ctx.translate(p.x,p.y);ctx.rotate(m.ang||0);ctx.fillStyle=m.style;ctx.strokeStyle='#14201c';ctx.lineWidth=1;ctx.fillRect(-L/2,-B/2,L,B);ctx.strokeRect(-L/2,-B/2,L,B);if(m.kind==='Parade float'){ctx.fillStyle='#ffffffaa';for(let i=0;i<3;i++)circle({x:-L/3+i*L/3,y:0},Math.max(1,B*.2),['#fff27a','#ff9ad5','#9affd9'][i])}if(m.style==='#1b4fa0'&&Math.floor(t/300)%2){ctx.fillStyle='#ff3030';ctx.fillRect(0,-B/2,L*.2,B)}ctx.restore();if(s>.06)mapLabel(m.kind,{x:p.x,y:p.y-B-8},'#203431')}
  if(golden?.car?.point){const p=screen(golden.car.point),r=10+Math.sin(t/200)*3;ctx.save();ctx.globalAlpha=.85;const g=ctx.createRadialGradient(p.x,p.y,1,p.x,p.y,r*2.2);g.addColorStop(0,'#fff3a0');g.addColorStop(1,'#ffcc0000');ctx.fillStyle=g;ctx.beginPath();ctx.arc(p.x,p.y,r*2.2,0,7);ctx.fill();ctx.restore();circle(p,5,'#ffcc00','#8a6d00');mapLabel('Golden car',{x:p.x,y:p.y-18},'#7a5c00')}
  if(meteorite){const p=screen(meteorite.p);circle(p,6,'#4a3b35','#ff9a3c');if(Math.floor(t/400)%2)circle(p,10,'#ff9a3c33');mapLabel('Meteorite',{x:p.x,y:p.y-16},'#6a3a1a')}
};
/* ======================= FIRE AND POLICE ======================= */
setInterval(()=>{
  if(V3.paused)return;const t=now();
  for(const v of V3.base55||[]){
    if(v.kind==='fire'&&v.phase==='work'&&!v.helped58){const g=v.goals[v.step];if(g&&state.facilities.includes(g)){v.helped58=true;const d=facilityDamage(g);if(d<100)g.damage=Math.max(0,d-35);else if(!stays53('building')){g.damage=70}say('🚒 Firefighters made '+(g.name||'a building')+' safe. Rebuilding is faster now.',4000)}}
  }
  if(typeof pursuit!=='undefined'&&pursuit&&state.drive?.free){
    const p=state.drive.free.point,stations=state.lots.filter(l=>l.type==='police'&&distance(l,p)<3000);
    if(stations.length&&pursuit.officers.length<6&&t>(window.__police58||0)){window.__police58=t+20000;try{dispatchPolice(p,t);say('🚓 A patrol car from the police station joins the chase.',4000)}catch{}}
    if(stations.length&&(pursuit.level||1)>=2&&mode!=='basic'&&t>(window.__block58||0)){
      window.__block58=t+45000;const a=state.drive.free.angle;let hit=null;
      for(const dd of [700,550,900,420,1100]){const ahead={x:p.x+Math.cos(a)*dd,y:p.y+Math.sin(a)*dd};hit=nearestLine(screen(ahead),Math.max(14,160*scale()),-1,true);if(hit&&distance(hit.point,p)>300)break;hit=null}
      if(hit){const line=state.lines[hit.index];if(line.kind.category!=='Boundaries'&&!line.protected){const A=line.points[hit.segment],B=line.points[hit.segment+1];const site={point:hit.point,angle:Math.atan2(B.y-A.y,B.x-A.x),radius:60,damage:180,severity:3,maintenance:false,roadblock:true,crew:null,police58:true};roadDamage.push(site);say('🚧 Police set up a roadblock ahead. Find another way.',4500);setTimeout(()=>{roadDamage=roadDamage.filter(s=>s!==site);repaint()},50000);repaint()}}
    }
  }
},500);
/* ======================= SETTINGS ======================= */
const dialog=document.getElementById('settingsTitle51')?.closest('dialog'),list=dialog?.querySelector('.list51');
let oddsBox=null;
function renderOdds(){
  if(!oddsBox)return;
  const s=SEASONS[season()];
  oddsBox.replaceChildren(...allEvents().map(ev=>{const r=el('div',{className:'odd58'});r.append(el('b',{textContent:ev.name}),el('span',{textContent:ev.rarity==='Seasonal'?' · '+s.name+' · about 1 in '+ev.odds+' each minute':' · '+ev.rarity+' · about 1 in '+Math.max(1,Math.round(ev.odds/rareRate))+' each minute'}),el('small',{textContent:seen[ev.id]?' · seen '+seen[ev.id]+'×':''}));return r}),el('p',{className:'none57',textContent:'Golden cars caught: '+(seen.goldenCaught||0)+' · Meteorites collected: '+(seen.meteorites||0)}));
}
if(list){
  const st=el('style');st.textContent='.odd58{font-size:12.5px;margin:2px 0}.odd58 span{opacity:.85}.odd58 small{opacity:.7}#settings51 select.s58{order:2;flex:none;width:190px!important;max-width:45%!important;font:600 13px system-ui;padding:6px 8px;background:#091e28;color:#fff;border:1px solid #436370;border-radius:8px}#settings51 .r58 input[type=range]{order:2;flex:none;width:150px!important;min-width:0!important;accent-color:#6fe1bb}#settings51 .r58 output{order:3;flex:none;width:34px;text-align:right;font-weight:700}';document.head.append(st);
  const mine=[];
  const section=t=>{const s=el('section');s.dataset.g55=t;s.append(el('h3',{textContent:t}));return s};
  const row=(sec,title,hint,input,extra)=>{const label=el('label'),body=el('span',{textContent:title});if(hint)body.append(el('small',{textContent:hint}));label.append(body,input);if(extra)label.append(extra);sec.append(label);mine.push({label,sec,words:(title+' '+(hint||'')).toLowerCase()});return label};
  const sel=(opts,value,fn)=>{const s=el('select',{className:'s58'});for(const [v,t] of opts)s.add(new Option(t,v));s.value=value;s.onchange=()=>fn(s.value);return s};
  const modeSec=section('Mode');
  row(modeSec,'Mode','Basic shows the main tools and turns off fuel, breakdowns, convoy chases and permanent destruction. Intermediate adds building, railways, harbors, signs, bot wars and Cedar. Hard shows everything.',sel(Object.entries(MODES),mode,v=>setMode58(v))).querySelector('select').classList.add('mode58');
  const evSec=section('Rare events');
  const on=el('input',{type:'checkbox',checked:rareOn,id:'rare58'});on.onchange=()=>{rareOn=on.checked;keep('cedar.rare',on.checked?'on':'off')};
  row(evSec,'Rare events','Surprises that happen now and then, each with its own chance: deer, rainbows, balloons, parades, celebrity convoys, meteor showers, northern lights, UFOs and a legendary golden car.',on);
  const rr=el('input',{type:'range',min:.25,max:4,step:.25,value:rareRate}),ro=el('output',{textContent:rareRate+'×'});rr.oninput=()=>{rareRate=+rr.value;ro.textContent=rr.value+'×';keep('cedar.rarerate',rr.value);renderOdds()};
  row(evSec,'How often','0.25× rarer · 1× normal · 4× four times as often.',rr,ro).classList.add('r58');
  row(evSec,'Season and scenario','Automatic follows today\'s date: Christmas, New Year, Valentine\'s Day, spring, summer, Fourth of July and Halloween each bring their own events. Or pick one any day.',sel([['auto','Automatic (by date)'],...Object.entries(SEASONS).map(([k,s])=>[k,s.name])],seasonPick,v=>{seasonPick=v;keep('cedar.season',v);renderOdds();try{for(const c of fronts45)c.until=0;progressWeather45(performance.now())}catch{}say('Season: '+SEASONS[season()].name+'.')}));
  const oddsWrap=el('div');oddsWrap.style.cssText='padding:6px 0 10px';oddsWrap.append(el('b',{textContent:'Chances right now'}));oddsBox=el('div');oddsWrap.append(oddsBox);evSec.append(oddsWrap);
  const depSec=section('Service bases');
  row(depSec,'Repair speed','How fast road crews arrive and fix damage. Instant repairs damage straight away.',sel(Object.entries(REPAIR).map(([k,v])=>[k,v.label]),keep('cedar.repair')||'normal',v=>{window.repair58=REPAIR[v];keep('cedar.repair',v)}));
  for(const [type,name] of Object.entries(DEPOT_TYPES)){
    row(depSec,name,type==='crew'?'Crew depots send road repair crews. More depots mean shorter waits.':'',sel([['auto','Automatic'],...[0,1,2,3,4,5,6,8,10].map(n=>[String(n),String(n)])],depots[type]==null?'auto':String(depots[type]),v=>{if(v==='auto')delete depots[type];else depots[type]=+v;keep('cedar.depots',JSON.stringify(depots));say(name+': '+(v==='auto'?'automatic':v)+'.')}));
  }
  const play=[...list.querySelectorAll('section')].find(s=>s.querySelector('h3')?.textContent==='Play');
  list.insertBefore(modeSec,list.querySelector('section'));
  const anchor=play?.nextSibling||list.querySelector(':scope>p');for(const s of [evSec,depSec])list.insertBefore(s,anchor);
  const nav=dialog.querySelector('nav'),search=dialog.querySelector('input[type=search]'),empty=list.querySelector(':scope>p');
  const groups=['Mode','Rare events','Service bases'];
  for(const t of groups){const b=el('button',{textContent:t,type:'button'});b.onclick=()=>{search.value='';for(const s of list.querySelectorAll('section'))s.hidden=s.dataset.g55!==t;for(const m of mine)m.label.hidden=false;if(empty)empty.hidden=true;for(const n of nav.children){n.classList.toggle('active',n===b);n.setAttribute('aria-pressed',String(n===b))}dialog.scrollTop=0};nav.append(b)}
  nav.addEventListener('click',e=>{const b=e.target.closest('button');if(b&&!groups.includes(b.textContent)){const all=b.textContent==='All';for(const s of [modeSec,evSec,depSec])s.hidden=!all&&s.dataset.g55!==b.textContent}});
  search.addEventListener('input',()=>{const q=search.value.trim().toLowerCase();let any=false;for(const m of mine){const hit=!q||m.words.includes(q);m.label.hidden=!hit;if(hit){any=true;m.sec.hidden=false}}for(const s of [modeSec,evSec,depSec])if(![...s.querySelectorAll('label')].some(l=>!l.hidden))s.hidden=true;if(any&&empty)empty.hidden=true});
  renderOdds();
}
/* ======================= TOUR ======================= */
const TIPS=[
  ['Pick a mode','Basic keeps the screen simple. Intermediate adds building, railways and Cedar. Hard shows every tool. Change it any time from the Mode menu.'],
  ['Take a drive','Choose Drive and click a road. W, A, S and D steer. Press C for cruise control, Q and E to change lanes, and U to turn around.'],
  ['Try any vehicle','The Vehicle button has 109 vehicles, from scooters to tanks, planes and the swimming Manta. Type a name to find one.'],
  ['Make a world','Open Map and choose Generate map. Detail 10 fills the map with towns, roads, railways and bridges.'],
  ['Watch the sky','Check the Forecast, draw weather zones, and keep an eye out for rare events like rainbows, UFOs and the golden car.'],
  ['Program a bot','Open CedarAI, load an example and press Run. Try "Traffic light show" or "Build a steam train".']
];
const tour=el('dialog');tour.id='tour58';tour.style.cssText='max-width:min(560px,94vw);border:1px solid #66928e;border-radius:16px;background:#0d2d35;color:#f3f2de;padding:20px;font:14px system-ui';
let ti=0;
function showTip(){tour.replaceChildren();const [h,p]=TIPS[ti];tour.append(el('p',{textContent:'Tip '+(ti+1)+' of '+TIPS.length,style:'margin:0;opacity:.75;font-size:12px'}),el('h2',{textContent:h,style:'margin:6px 0 8px;color:#fbcb70'}),el('p',{textContent:p,style:'line-height:1.5'}));
  if(ti===0){const r=el('div',{style:'display:flex;gap:8px;flex-wrap:wrap;margin:10px 0'});for(const [k,v] of Object.entries(MODES)){const b=el('button',{type:'button',textContent:v,style:'padding:8px 14px;border-radius:10px;border:1px solid #9cc;background:'+(mode===k?'#2a8f74':'#123')+';color:#fff;font:600 14px system-ui;cursor:pointer'});b.onclick=()=>{setMode58(k);showTip()};r.append(b)}tour.append(r)}
  const nav=el('div',{style:'display:flex;justify-content:space-between;gap:8px;margin-top:14px'});
  const back=el('button',{type:'button',textContent:'Back',disabled:ti===0}),skip=el('button',{type:'button',textContent:'Close'}),next=el('button',{type:'button',textContent:ti===TIPS.length-1?'Start playing':'Next'});
  for(const b of [back,skip,next])b.style.cssText='padding:7px 14px;border-radius:9px;border:0;font:600 13px system-ui;cursor:pointer;background:'+(b===next?'#2a8f74':'#25444c')+';color:#fff';
  back.onclick=()=>{ti--;showTip()};skip.onclick=()=>{tour.close();keep('cedar.tour58','done')};next.onclick=()=>{if(ti===TIPS.length-1){tour.close();keep('cedar.tour58','done')}else{ti++;showTip()}};
  nav.append(back,el('span'),skip,next);tour.append(nav)}
document.body.append(tour);
window.tour58=()=>{ti=0;showTip();document.querySelectorAll('dialog[open]').forEach(d=>{if(d!==tour)d.close()});tour.showModal()};
const startBox=[...document.querySelectorAll('#use-notice button')].find(b=>/Start guided drive/.test(b.textContent))?.parentElement;
if(startBox){const b=el('button',{type:'button',textContent:'Quick tour'});b.onclick=()=>window.tour58();startBox.append(b)}
/* ======================= CEDAR ======================= */
const read0=cedar53.read;
cedar53.read=function(line,cars,count){
  const s=line.trim().replace(/\s+/g,'');let m;
  if(m=s.match(/^\.rare\.([a-z]+)\(\)$/i)){const id=m[1].toLowerCase(),ev=[...EVENTS,...Object.values(SEASONS).flatMap(x=>x.events||[])].find(e=>e.id===id);if(!ev)NEED('Use deer, rainbow, balloons, parade, celebrity, meteor, aurora, ufo, golden, double, sleigh, gifts, fireworks, hearts, petals, heat, bats or blizzard.');return {action:'do53',key:'rare '+id,run:()=>{if(!startEvent(ev,true))say('That event cannot start here right now.')}}}
  if(m=s.match(/^\.mode\.(basic|intermediate|hard)\(\)$/i)){const w=m[1].toLowerCase();return {action:'do53',key:'mode '+w,run:()=>setMode58(w)}}
  if(m=s.match(/^\.season\.([a-z]+)\(\)$/i)){const w=m[1].toLowerCase();if(w!=='auto'&&!SEASONS[w])NEED('Use auto, off, christmas, newyear, valentine, spring, july, summer, halloween or winter.');return {action:'do53',key:'season '+w,run:()=>{seasonPick=w;keep('cedar.season',w);renderOdds()}}}
  return read0(line,cars,count);
};
window.rare58={events:allEvents,start:id=>{const ev=[...EVENTS,...Object.values(SEASONS).flatMap(x=>x.events||[])].find(e=>e.id===id);return ev?startEvent(ev,true):false},live:()=>live,movers:()=>movers,golden:()=>golden,meteorite:()=>meteorite,season,seen:()=>seen};
})();
