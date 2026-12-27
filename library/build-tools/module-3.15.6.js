(()=>{
const say=(t,ms=3500)=>window.war53?.say?war53.say(t,ms):status(t);
const NEED=t=>{throw Error(t)};
/* ---------- traffic lights ---------- */
const lights=()=>state.signs.filter(s=>s.limit===-2);
let cacheFor=null,cacheLen=-1,byPoint=new Map();
function signOf(point){
  if(cacheFor!==state.signs||cacheLen!==state.signs.length){cacheFor=state.signs;cacheLen=state.signs.length;byPoint=new Map(state.signs.filter(s=>s.limit===-2).map(s=>[s.point,s]))}
  return byPoint.get(point)||state.signs.find(s=>s.limit===-2&&s.point.x===point.x&&s.point.y===point.y);
}
function stateOf(sign,now){
  if(!sign)return 'green';
  if(sign.h56)return sign.h56;
  const p=sign.p56;
  if(p){const cycle=p.g+p.y+p.r;if(cycle<=0)return 'green';const t=((now/1000+(p.o||0))%cycle+cycle)%cycle;return t<p.g?'green':t<p.g+p.y?'yellow':'red'}
  return (now/1000+(sign.point.x+sign.point.y)/100)%10<5?'red':'green';
}
const COLORS={red:'#d74c4c',yellow:'#f2c230',green:'#67ab70',flash:'#f2c230'};
window.lights56={
  state:(point,now)=>stateOf(signOf(point),now),
  stops:(point,now)=>{const s=stateOf(signOf(point),now);return s==='red'||s==='yellow'},
  color:(point,now)=>{const s=stateOf(signOf(point),now);return s==='flash'?(Math.floor(now/500)%2?COLORS.flash:'#7a6a2a'):COLORS[s]},
  label:sign=>'●'+(lights().indexOf(sign)+1),
  addHere,junctions,list:lights
};
function addAt(p,quiet){
  const hit=nearestLine(screen(p),Math.max(16,30*scale()),-1,true);if(!hit)return null;
  if(lights().some(s=>distance(s.point,hit.point)<40)){if(!quiet)say('There is already a traffic light here.');return null}
  const sign={point:hit.point,limit:-2};state.signs.push(sign);record('signs',state.signs.length-1);repaint();return sign;
}
function addHere(){
  const d=state.drive;
  if(d?.free){const a=d.free.angle+(d.speed<0?Math.PI:0),p=d.free.point,s=addAt({x:p.x+Math.cos(a)*90,y:p.y+Math.sin(a)*90});if(s)say('Traffic light '+lights().length+' placed just ahead of you.');else if(!lights().length)say('Drive onto a road to place a traffic light.');return s}
  if(state.mode!=='sign')setMode('sign');$('sign-kind').value='-2';$('sign-kind').dispatchEvent(new Event('change',{bubbles:true}));
  say('Click a road to place a traffic light.');return null;
}
function junctions(){
  const roads=state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.category!=='Service access'&&l.kind.lanes>0&&l.points.length>=2);
  const ends=[];for(const l of roads){ends.push({p:l.points[0],l,i:0,dir:1});ends.push({p:l.points.at(-1),l,i:l.points.length-1,dir:-1})}
  const spots=[];
  for(const e of ends){
    if(spots.some(s=>distance(s.c,e.p)<90))continue;
    const legs=[];
    for(const f of ends)if(distance(f.p,e.p)<6){const q=f.l.points[f.i+f.dir];legs.push(Math.atan2(q.y-f.p.y,q.x-f.p.x))}
    for(const l of roads){if(l===e.l)continue;const pts=l.points;for(let i=1;i<pts.length;i++){const pr=project(e.p,pts[i-1],pts[i]);if(pr.distance<6&&distance(pts[i-1],e.p)>6&&distance(pts[i],e.p)>6){const a=Math.atan2(pts[i].y-pts[i-1].y,pts[i].x-pts[i-1].x);legs.push(a,a+Math.PI);break}}}
    if(legs.length>=3)spots.push({c:{x:e.p.x,y:e.p.y},legs});
    if(spots.length>=60)break;
  }
  let added=0;
  for(const s of spots){
    const a0=s.legs[0];
    for(const a of s.legs){
      const p={x:s.c.x+Math.cos(a)*62,y:s.c.y+Math.sin(a)*62},sign=addAt(p,true);if(!sign)continue;
      const cross=Math.abs(Math.cos(a-a0))<.7;sign.p56={g:12,y:3,r:15,o:cross?15:0};added++;
    }
  }
  repaint();return {junctions:spots.length,added};
}
function pick(lo,hi){const all=lights();if(!all.length)NEED('There are no traffic lights yet. Use .lights.add() or .lights.junctions().');if(lo<1||(hi??lo)>all.length)NEED('Choose lights 1 to '+all.length+'.');return all.slice(lo-1,(hi??lo))}
/* ---------- trains ---------- */
const LOCOS={
  'american diesel':{label:'American diesel',car:['diesel',220,'#e06c1f',{trim:'#1d1d1d'}],max:220},
  'passenger diesel':{label:'Passenger diesel',car:['diesel',210,'#c9ced3',{trim:'#1c4f9c',nose:true}],max:340},
  'switcher':{label:'Switcher',car:['diesel',150,'#e8c33a',{trim:'#4b4f54'}],max:120},
  'electric':{label:'European electric',car:['electric',190,'#1d4f91',{trim:'#f4f4f4',pantograph:true}],max:400},
  'high speed':{label:'High-speed power car',car:['power',200,'#f4f4f4',{trim:'#d4252c',nose:true,pantograph:true}],max:540},
  'multiple unit':{label:'Regional multiple unit',car:['emu',240,'#2f7d3a',{trim:'#f2d33a',windows:true,nose:true,pantograph:true}],max:300},
  'steam':{label:'Steam locomotive',car:['steam',230,'#1e1e1e',{trim:'#b5242a'}],max:160}
};
const pickc=a=>a[Math.floor(Math.random()*a.length)];
const CARS={
  'boxcar':{label:'Boxcar',make:()=>['boxcar',170,pickc(['#7a3b25','#5d3a2a','#8f4a2b','#3f5a6b','#6b6f2e']),{}],freight:1},
  'tank car':{label:'Tank car',make:()=>['tank',150,pickc(['#1f2124','#2a2c2f','#d8d8d4']),{}],freight:1},
  'hopper':{label:'Hopper',make:()=>['hopper',140,pickc(['#8a8d8f','#6f7a85','#b4a27a']),{}],freight:1},
  'coal hopper':{label:'Coal hopper',make:()=>['hopper',140,'#2b2b2b',{load:'#141414'}],freight:1},
  'container':{label:'Container car',make:()=>['stack',190,'#3a3d40',{boxes:[pickc(['#c0392b','#1f6fb2','#2e8b57','#d68910']),pickc(['#7d3c98','#5d6d7e','#c0392b','#1f6fb2'])]}],freight:1},
  'autorack':{label:'Autorack',make:()=>['autorack',260,'#c9cbcf',{}],freight:1},
  'flatcar':{label:'Flatcar with load',make:()=>['flat',170,'#5b5148',{load:'#c79a5b'}],freight:1},
  'coach':{label:'Passenger coach',make:()=>['coach',260,'#c5cacf',{trim:'#1c4f9c',windows:true}]},
  'bilevel':{label:'Bilevel coach',make:()=>['coach',260,'#b9bfc4',{trim:'#3d4a5a',windows:true,bilevel:true}]},
  'high speed coach':{label:'High-speed coach',make:()=>['coach',250,'#f1f1f1',{trim:'#d4252c',windows:true}]},
  'cab car':{label:'Cab car',make:()=>['coach',260,'#b9bfc4',{trim:'#e2b42b',windows:true,bilevel:true,cab:true}]},
  'caboose':{label:'Caboose',make:()=>['caboose',110,'#b5242a',{trim:'#f2d33a'}],freight:1}
};
const train={loco:'american diesel',locos:1,cars:[],use:false,pending:false};
const findKey=(table,word)=>{const w=word.toLowerCase().replace(/[^a-z ]/g,'').trim();const k=Object.keys(table).find(k=>k===w)||Object.keys(table).find(k=>k.replace(/ /g,'')===w.replace(/ /g,''))||Object.keys(table).find(k=>k.startsWith(w)||table[k].label.toLowerCase().startsWith(w));return k||null};
window.myTrain56={
  get use(){return train.use},get pending(){return train.pending},set pending(v){train.pending=v},
  consist(){
    const cars=[],L=LOCOS[train.loco];
    for(let i=0;i<train.locos;i++){const [type,len,color,extra]=L.car;cars.push({type,len,color,...extra,loco:true})}
    for(const c of train.cars){const [type,len,color,extra]=CARS[c].make();cars.push({type,len,color,...extra})}
    if(train.loco==='high speed'){const [type,len,color,extra]=L.car;cars.push({type,len,color,...extra,loco:true})}
    const freight=train.cars.some(c=>CARS[c].freight);
    return {name:'Your train · '+L.label,cars,max:freight?Math.min(L.max,240):L.max,length:cars.reduce((s,c)=>s+c.len,0)+16*(cars.length-1)};
  },
  set:t=>Object.assign(train,t),state:()=>train
};
/* drive-train UI */
const board=$('board40');
let ui=null;
if(board){
  ui=document.createElement('details');ui.id='mytrain56';
  ui.innerHTML='<summary>Build your own train</summary><label>Locomotive <select id="loco56"></select></label><label>How many <select id="locos56"><option>1</option><option>2</option><option>3</option><option>4</option></select></label><div class="row56"><select id="car56" aria-label="Car type"></select><input id="carn56" type="number" min="1" max="60" value="4" aria-label="How many cars"><button type="button" id="add56">Add cars</button></div><ol id="cars56"></ol><p id="len56"></p><div class="row56"><button type="button" id="clear56">Clear cars</button><button type="button" id="drive56">Drive my train</button></div><label class="chk56"><input type="checkbox" id="use56"> Use my train for Drive train</label>';
  const sm=board.nextElementSibling&&board.nextElementSibling.tagName==='SMALL'?board.nextElementSibling:board;sm.after(ui);
  const st=document.createElement('style');st.textContent='#mytrain56{margin:8px 0;padding:6px 8px;border:1px solid #9bb3ad;border-radius:8px}#mytrain56 summary{cursor:pointer;font-weight:600}#mytrain56 label{display:flex;gap:6px;align-items:center;margin:5px 0}#mytrain56 .row56{display:flex;gap:5px;flex-wrap:wrap;margin:5px 0}#mytrain56 #carn56{width:56px}#mytrain56 ol{margin:4px 0;padding-left:22px;max-height:150px;overflow:auto}#mytrain56 li button{margin-left:6px;padding:0 6px}#mytrain56 p{margin:3px 0;font-size:12px}#mytrain56 .chk56{justify-content:flex-start}#mytrain56 .chk56 input{width:auto!important;flex:none;margin:0}';document.head.append(st);
  const loco=$('loco56'),car=$('car56');
  for(const [k,v] of Object.entries(LOCOS))loco.add(new Option(v.label,k));
  for(const [k,v] of Object.entries(CARS))car.add(new Option(v.label,k));
  loco.onchange=()=>{train.loco=loco.value;show()};$('locos56').onchange=()=>{train.locos=+$('locos56').value;show()};
  $('add56').onclick=()=>{const n=Math.max(1,Math.min(60,Math.round(+$('carn56').value||1)));for(let i=0;i<n;i++)train.cars.push(car.value);train.cars=train.cars.slice(0,80);show()};
  $('clear56').onclick=()=>{train.cars=[];show()};
  $('use56').onchange=()=>{train.use=$('use56').checked};
  $('drive56').onclick=()=>{const was=train.use;train.use=true;try{board.click()}finally{train.use=was||$('use56').checked}};
}
function show(){
  if(!ui)return;
  $('loco56').value=train.loco;$('locos56').value=String(train.locos);$('use56').checked=train.use;
  const groups=[];for(const c of train.cars){const g=groups.at(-1);if(g&&g.k===c)g.n++;else groups.push({k:c,n:1})}
  let at=0;$('cars56').replaceChildren(...groups.map(g=>{const li=document.createElement('li'),start=at;at+=g.n;li.textContent=g.n+' × '+CARS[g.k].label;const x=document.createElement('button');x.type='button';x.textContent='✕';x.setAttribute('aria-label','Remove '+CARS[g.k].label);x.onclick=()=>{train.cars.splice(start,g.n);show()};li.append(x);return li}));
  const c=myTrain56.consist();$('len56').textContent=c.cars.length+' vehicles · about '+Math.round(c.length*METERS_PER_MAP_PIXEL)+' m long · top '+Math.round(c.max*METERS_PER_MAP_PIXEL*2.237)+' mph. The line must be at least '+Math.ceil(c.length/.8*METERS_PER_MAP_PIXEL)+' m long.';
}
show();
/* ---------- Cedar ---------- */
const step=(label,run)=>({action:'do53',key:label,run});
const flip=(id,on)=>()=>{const b=$(id);if(b&&b.checked!==on)b.click()};
const BUILD={gas:'Gas station',fire:'Fire station',police:'Police station',fueldepot:'Fuel depot',bus:'Bus depot',army:'Military base',light:'Traffic light'};
/* ---------- runtime variables ---------- */
const V={},declared=new Set(['score']);delete V.score;declared.clear();
const RESERVED=new Set(['time','bots','speed','hull','flood','power','convoy','health','ammo','damage','fuel','lights','mph','var','set','change','if','while','until','repeat','for','end','else','and','or','not','let','true','false']);
const BUILTIN={fuel:()=>{const t=cedar155.tank();return t?Math.round(t.fuel*100):100},lights:()=>lights().length,mph:()=>state.drive?Math.round(Math.abs(state.drive.speed||0)*METERS_PER_MAP_PIXEL*2.237):0,
  health:()=>state.drive?Math.round(state.drive.hull50??100):0,ammo:()=>parseInt($('stock39')?.textContent)||0,damage:()=>state.drive&&typeof damage==='number'?damage:0,convoy:()=>window.war53?.chase?.()?.level||0};
function tokens(src){const out=[],re=/\s*(\d+(?:\.\d+)?|[a-z][a-z0-9_]*|[-+*\/%()])/giy;let m,i=0;src=src.trim();while(i<src.length){re.lastIndex=i;m=re.exec(src);if(!m)NEED('I do not understand "'+src+'". Use numbers, variable names and + - * / ( ).');out.push(m[1]);i=re.lastIndex;while(src[i]===' ')i++}return out}
function expr(src){
  const tk=tokens(src);let k=0;
  const names=[];
  function atom(){const t=tk[k++];if(t==null)NEED('Something is missing in "'+src+'".');
    if(t==='('){const e=sum();if(tk[k++]!==')')NEED('A ) is missing in "'+src+'".');return e}
    if(t==='-'){const e=atom();return ()=>-e()}
    if(/^\d/.test(t)){const n=+t;return ()=>n}
    const name=t.toLowerCase();
    if(BUILTIN[name])return BUILTIN[name];
    if(!declared.has(name))NEED('Create '+name+' first, for example var '+name+' = 0.');
    names.push(name);return ()=>{const v=V[name];return typeof v==='number'?v:Number(v)||0}}
  function prod(){let a=atom();while(['*','/','%'].includes(tk[k])){const op=tk[k++],b=atom(),x=a;a=op==='*'?()=>x()*b():op==='/'?()=>{const d=b();return d?x()/d:0}:()=>{const d=b();return d?x()%d:0}}return a}
  function sum(){let a=prod();while(['+','-'].includes(tk[k])){const op=tk[k++],b=prod(),x=a;a=op==='+'?()=>x()+b():()=>x()-b()}return a}
  const f=sum();if(k<tk.length)NEED('Check "'+src+'". Something extra is at the end.');
  return ()=>{const v=f();return Number.isFinite(v)?Math.round(v*1000)/1000:0};
}
const fmt=text=>text.replace(/\{([a-z][a-z0-9_]*)\}/gi,(_,n)=>{n=n.toLowerCase();if(BUILTIN[n])return String(BUILTIN[n]());return Object.hasOwn(V,n)?String(V[n]):'{'+n+'}'});
function varLine(line){
  let m=line.match(/^(var|set)\s+([a-z][a-z0-9_]{0,23})\s*=\s*(.+)$/i);
  if(m){const kind=m[1].toLowerCase(),name=m[2].toLowerCase(),rhs=m[3].trim();
    if(RESERVED.has(name)||name.length===1)NEED(name+' is a reserved word or a loop letter. Choose a longer name, for example score.');
    if(kind==='set'&&!declared.has(name))NEED('Create '+name+' first, for example var '+name+' = 0.');
    if(kind==='var')declared.add(name);
    const text=rhs.match(/^"([^"]{0,80})"$|^'([^']{0,80})'$/);
    if(text){const s=text[1]??text[2];return step(kind+' '+name,()=>{V[name]=s})}
    const f=expr(rhs);return step(kind+' '+name,()=>{V[name]=f()})}
  m=line.match(/^change\s+([a-z][a-z0-9_]{0,23})\s+by\s+(.+)$/i);
  if(m){const name=m[1].toLowerCase();if(!declared.has(name))NEED('Create '+name+' first, for example var '+name+' = 0.');const f=expr(m[2]);return step('change '+name,()=>{V[name]=(Number(V[name])||0)+f()})}
  m=line.match(/^\.say\((.{1,160})\)$/i);
  if(m&&/\{[a-z]/i.test(m[1])){const raw=m[1].replace(/^["']|["']$/g,'');return step('say',()=>{const s=fmt(raw);say(s[0]?s[0].toUpperCase()+s.slice(1):s)})}
  m=line.match(/^\.show\(([a-z][a-z0-9_]*)\)$/i);
  if(m){const n=m[1].toLowerCase();if(!declared.has(n)&&!BUILTIN[n])NEED('Create '+n+' first, for example var '+n+' = 0.');return step('show '+n,()=>say(n+' = '+(BUILTIN[n]?BUILTIN[n]():V[n]),4000))}
  m=line.match(/^\.wait\(\{([a-z][a-z0-9_]*)\}\)$/i);
  if(m){const n=m[1].toLowerCase(),get=expr(n);const st={action:'await',key:'wait '+n,test:()=>{const now=performance.now();if(st.at==null)st.at=now;if(now-st.at>=Math.max(0,get())*1000){st.at=null;return true}return false}};return st}
  return null;
}
window.cedarVars56=V;
const read0=cedar53.read,english0=cedar53.english,check0=cedar53.check;
function read(line,cars,count){
  const vl=varLine(line.trim());if(vl)return vl;
  const s=line.trim().replace(/\s+/g,'');let m;
  if(m=s.match(/^\.lights\.(add|junctions|auto|red|green|yellow|flash|remove|list)\(\)$/i)){
    const w=m[1].toLowerCase();
    if(w==='add')return step('add traffic light',()=>addHere());
    if(w==='junctions')return step('junction lights',()=>{const r=junctions();say(r.added?'Added '+r.added+' traffic lights at '+r.junctions+' junctions. Cross traffic takes turns.':'No junctions without lights were found.',5000)});
    if(w==='list')return step('list lights',()=>{const all=lights(),now=performance.now();say(all.length?all.map((s,i)=>(i+1)+' '+stateOf(s,now)).join(', '):'There are no traffic lights.',6000)});
    if(w==='remove')return step('remove lights',()=>{state.signs=state.signs.filter(s=>s.limit!==-2);repaint();say('All traffic lights removed.')});
    return step('lights '+w,()=>{for(const s of lights()){if(w==='auto'){delete s.h56;delete s.p56}else s.h56=w}repaint()});
  }
  if(m=s.match(/^\.lights\.pattern\((\d+),(\d+),(\d+)\)$/i)){const [g,y,r]=[+m[1],+m[2],+m[3]];if(g+y+r<2||g+y+r>600)NEED('Use green, yellow and red times from 0 to 600 seconds, for example .lights.pattern(20,3,25).');return step('lights pattern',()=>{for(const s of lights()){delete s.h56;s.p56={g,y,r,o:s.p56?.o||0}}})}
  if(m=s.match(/^\.lights\.wave\((\d+)\)$/i)){const gap=+m[1];return step('green wave',()=>{lights().forEach((s,i)=>{delete s.h56;s.p56={...(s.p56||{g:15,y:3,r:15}),o:-i*gap}})})}
  if(m=s.match(/^\.light\((\d+)(?:-(\d+))?\)\.(red|green|yellow|flash|auto|remove)\(\)$/i)){const lo=+m[1],hi=m[2]?+m[2]:lo,w=m[3].toLowerCase();return step('light '+lo+' '+w,()=>{const list=pick(lo,hi);if(w==='remove'){state.signs=state.signs.filter(s=>!list.includes(s));repaint();return}for(const s of list){if(w==='auto'){delete s.h56;delete s.p56}else s.h56=w}repaint()})}
  if(m=s.match(/^\.light\((\d+)(?:-(\d+))?\)\.pattern\((\d+),(\d+),(\d+)\)$/i)){const lo=+m[1],hi=m[2]?+m[2]:lo,[g,y,r]=[+m[3],+m[4],+m[5]];if(g+y+r<2||g+y+r>600)NEED('Use green, yellow and red times from 0 to 600 seconds.');return step('light '+lo+' pattern',()=>{for(const s of pick(lo,hi)){delete s.h56;s.p56={g,y,r,o:s.p56?.o||0}}})}
  if(m=s.match(/^\.light\((\d+)(?:-(\d+))?\)\.offset\((-?\d+)\)$/i)){const lo=+m[1],hi=m[2]?+m[2]:lo,o=+m[3];return step('light '+lo+' offset',()=>{for(const s of pick(lo,hi))s.p56={...(s.p56||{g:5,y:0,r:5}),o}})}
  if(m=s.match(/^\.fuel\.(on|off|fill)\(\)$/i)){const w=m[1].toLowerCase();if(w==='fill')return step('fill tank',()=>{const t=cedar155.tank();if(t){t.fuel=1;say('Tank full.')}else say('Start driving first.')});return step('fuel '+w,flip('fuel55on',w==='on'))}
  if(m=s.match(/^\.breakdowns\.(on|off)\(\)$/i))return step('breakdowns '+m[1],flip('breaks55',m[1].toLowerCase()==='on'));
  if(m=s.match(/^\.nodestroy\.(on|off)\(\)$/i))return step('no destruction '+m[1],flip('nodestroy55',m[1].toLowerCase()==='on'));
  if(m=s.match(/^\.build\.([a-z]+)\(\)$/i)){const w=m[1].toLowerCase();if(BUILD[w])return step('build '+BUILD[w],()=>shops53.place(BUILD[w]));if(!['mechanic','depot','ems','tow'].includes(w))NEED('Use mechanic, depot, ems, tow, gas, fire, police, fueldepot, bus, army or light.')}
  if(m=s.match(/^\.weather\.(clear|cloudy|rain|snow|auto|custom)\(\)$/i)){const w=m[1].toLowerCase();return step('weather '+w,()=>{if(w==='custom'){const x=$('wxmode55');x.value='custom';x.onchange();return}const x=$('wxmode55');if(x&&x.value!=='auto'){x.value='auto';x.onchange()}const sel=$('weather');sel.value=w==='auto'?'Auto':w[0].toUpperCase()+w.slice(1);sel.onchange()})}
  if(m=s.match(/^\.event\.(fog|thunder|heat|cold|dust|tornado|flood|storm)\(\)$/i)){const w=m[1].toLowerCase();return step('event '+w,()=>{if(w==='flood'||w==='storm')cedar155.spawnZone(w);else cedar155.spawnAnomaly(w)})}
  if(m=s.match(/^\.time\.(day|sunset|night|auto)\(\)$/i)){const w=m[1].toLowerCase();return step('light '+w,()=>{const sel=document.querySelector('select[aria-label="3D lighting"]');sel.value=w[0].toUpperCase()+w.slice(1);sel.dispatchEvent(new Event('change',{bubbles:true}))})}
  if(m=s.match(/^\.train\.loco\(([a-z]+)(?:,(\d))?\)$/i)){const k=findKey(LOCOS,m[1]);if(!k)NEED('Use steam, americandiesel, passengerdiesel, switcher, electric, highspeed or multipleunit.');const n=m[2]?Math.max(1,Math.min(4,+m[2])):train.locos;return step('locomotive '+k,()=>{train.loco=k;train.locos=n;show()})}
  if(m=s.match(/^\.train\.add\(([a-z]+)(?:,(\d+))?\)$/i)){const k=findKey(CARS,m[1]);if(!k)NEED('Use boxcar, tankcar, hopper, coalhopper, container, autorack, flatcar, coach, bilevel, highspeedcoach, cabcar or caboose.');const n=m[2]?Math.max(1,Math.min(60,+m[2])):1;return step('add '+n+' '+k,()=>{for(let i=0;i<n;i++)train.cars.push(k);train.cars=train.cars.slice(0,80);show()})}
  if(m=s.match(/^\.train\.(clear|drive|use|random)\(\)$/i)){const w=m[1].toLowerCase();return step('train '+w,()=>{if(w==='clear')train.cars=[];if(w==='use')train.use=true;if(w==='random')train.use=false;if(w==='drive'){const was=train.use;train.use=true;try{board?.click()}finally{train.use=was}}show()})}
  return read0(line,cars,count);
}
const WORDS=[
  [/^(?:add|put|place) (?:traffic )?lights? (?:at|on) (?:all |every |the )?(?:junctions|intersections|crossroads)$/,'.lights.junctions()'],
  [/^(?:add|place|put) (?:a )?traffic light(?: here)?$/,'.lights.add()'],
  [/^(?:make |turn )?all (?:the )?lights (red|green|yellow)$/,'.lights.$1()'],[/^flash (?:all )?(?:the )?lights$/,'.lights.flash()'],[/^(?:reset|restore) (?:the )?lights$/,'.lights.auto()'],
  [/^(?:fill (?:up )?(?:the )?tank|refuel)$/,'.fuel.fill()'],[/^(?:turn )?fuel (on|off)$/,'.fuel.$1()'],[/^(?:turn )?breakdowns (on|off)$/,'.breakdowns.$1()'],[/^(?:turn )?no destruction (on|off)$/,'.nodestroy.$1()'],
  [/^(?:make it )?(rain|snow)$/,'.weather.$1()'],[/^(?:clear skies|make it clear)$/,'.weather.clear()'],
  [/^(?:start|make|send|spawn) (?:a )?(tornado|fog|dust storm|heat wave|cold snap|thunderstorm|flood)$/,'EVENT'],
  [/^(?:make it )?(night|day|sunset)(?: time)?$/,'.time.$1()'],
  [/^build (?:a )?(gas station|fire station|police station|fuel depot|bus depot|military base)$/,'BUILD']
];
function english(line){
  const t=line.trim().toLowerCase().replace(/[.!?]+$/,'').replace(/^please /,'');
  for(const [re,code] of WORDS){const m=t.match(re);if(!m)continue;
    if(code==='EVENT')return '.event.'+({tornado:'tornado',fog:'fog','dust storm':'dust','heat wave':'heat','cold snap':'cold',thunderstorm:'thunder',flood:'flood'})[m[1]]+'()';
    if(code==='BUILD')return '.build.'+({'gas station':'gas','fire station':'fire','police station':'police','fuel depot':'fueldepot','bus depot':'bus','military base':'army'})[m[1]]+'()';
    return code.replace('$1',m[1]||'')}
  return english0(line);
}
const mph=()=>state.drive?Math.round(Math.abs(state.drive.speed||0)*METERS_PER_MAP_PIXEL*2.237):0;
const NUMS={fuel:BUILTIN.fuel,lights:BUILTIN.lights};
const TRUTH={broken:()=>!!cedar155.brk()};
function check(text){
  const e=text.trim().toLowerCase();let m;
  if(Object.hasOwn(TRUTH,e))return TRUTH[e];
  if(m=e.match(/^light\s*\(?(\d+)\)?\s*(?:is\s*)?(red|green|yellow|flash)$/)){const n=+m[1],w=m[2];return ()=>{const s=lights()[n-1];return !!s&&stateOf(s,performance.now())===w}}
  if(m=e.match(/^(.+?)\s*(<=|>=|==|!=|<|>)\s*(.+)$/)){const ids=(m[1]+' '+m[3]).match(/[a-z][a-z0-9_]*/g)||[];if(ids.some(n=>declared.has(n)||n==='mph')){const a=expr(m[1]),b=expr(m[3]),op=m[2];return ()=>{const x=a(),y=b();return {'<':x<y,'>':x>y,'==':x===y,'!=':x!==y,'>=':x>=y,'<=':x<=y}[op]}}}
  if(m=e.match(/^(fuel|lights)\s*(<=|>=|==|!=|<|>)\s*(\d+)$/)){const [,k,op,b]=m;return ()=>{const a=NUMS[k](),n=+b;return {'<':a<n,'>':a>n,'==':a===n,'!=':a!==n,'>=':a>=n,'<=':a<=n}[op]}}
  return check0(text);
}
Object.assign(cedar53,{read,english,check});
/* examples */
const EX={
  'Count with variables':'var laps = 0\nvar best = 0\nwhile laps < 5\n  change laps by 1\n  set best = best + mph\n  .say(Lap {laps}. Fuel {fuel}%. Speed total {best})\n  .wait(10)\nend\n.say(Done after {laps} laps)',
  'Traffic light show':'# Lights at every junction, then a pattern\n.lights.junctions()\n.lights.pattern(15,3,18)\n.wait(30)\n.lights.flash()\n.wait(10)\n.lights.auto()',
  'Green wave':'# Lights turn green one after another\n.lights.pattern(20,3,20)\n.lights.wave(4)\n.say(Drive at a steady speed to catch every green)',
  'Program one light':'.light(1).pattern(30,4,20)\n.light(1).offset(10)\nwhile time < 120\n  if light1 red\n    .say(Light 1 is red)\n  end\n  .wait(5)\nend',
  'Build a steam train':'.train.loco(steam)\n.train.add(coach,4)\n.train.add(caboose)\n.train.drive()',
  'Road trip with fuel':'.fuel.on()\n.breakdowns.on()\nwhile time < 300\n  if fuel < 20\n    .say(Find a gas station soon)\n  end\n  if broken\n    .say(Broken down. Help is coming)\n  end\n  .wait(10)\nend'
};
const list=$('caRecipes');
if(list){const orig=list.onchange;for(const k of Object.keys(EX))list.add(new Option(k));
  list.onchange=e=>{const k=e.target.value;if(EX[k]){$('caMode').value='code';$('caText').value=EX[k];e.target.selectedIndex=0;$('caText').focus();$('caLog').textContent='Example loaded. Run it or change the numbers.';return}orig?.call(list,e)}}
})();
