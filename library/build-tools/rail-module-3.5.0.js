
/* ================= 3.4: Service lots, railways, trains and level crossings ================= */
const lotU=()=>Math.max(.26,laneWidth()/18);

/* ---------- Service routing: stay on the roads, use access roads around blockages, or fly in ---------- */
const ACCESS='Service access';
const serviceRoads=()=>state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.lanes>0&&l.points.length>=2&&roadDistances(l).at(-1)>1);
function alongAt(line,s){return roadPose({points:line.points,distances:roadDistances(line),direction:1},clamp(s,0,roadDistances(line).at(-1))).point;}
function linePts(line,s0,s1){
  const d=roadDistances(line),pts=line.points,out=[alongAt(line,s0)];
  if(s1>s0){for(let i=0;i<pts.length;i++)if(d[i]>s0&&d[i]<s1)out.push(pts[i]);}
  else{for(let i=pts.length-1;i>=0;i--)if(d[i]<s0&&d[i]>s1)out.push(pts[i]);}
  out.push(alongAt(line,s1));
  return out.map(p=>({x:p.x,y:p.y}));
}
function anchorOn(line,p){
  const pts=line.points,d=roadDistances(line);let best=null;
  for(let i=0;i<pts.length-1;i++){const pr=project(p,pts[i],pts[i+1]);if(!best||pr.distance<best.dist)best={line,dist:pr.distance,point:pr.point,along:d[i]+distance(pts[i],pr.point)};}
  return best;
}
function roadAnchor(p,roads){
  let best=null;
  for(const line of roads){if(!inBox(p,lineBox(line.points,1600)))continue;const a=anchorOn(line,p);if(a&&(!best||a.dist<best.dist))best=a;}
  return best;
}
// Graph whose nodes include every point where one road ends on another road, not only road ends.
let svcCache=null;
function serviceGraph(){
  const roads=serviceRoads(),sig=state.lines.length+':'+state.history.length+':'+roads.length+':'+(roads[0]?.points[0].x??0);
  if(svcCache&&svcCache.lines===state.lines&&svcCache.sig===sig)return svcCache;
  const ends=[];for(const l of roads)ends.push(l.points[0],l.points.at(-1));
  const nodes=new Map(),adj=new Map(),splits=new Map();
  const add=p=>{const k=nodeKey(p);if(!nodes.has(k)){nodes.set(k,{x:p.x,y:p.y});adj.set(k,[]);}return k;};
  for(const line of roads){
    const len=roadDistances(line).at(-1),box=lineBox(line.points,10),cuts=[{s:0,k:add(line.points[0])},{s:len,k:add(line.points.at(-1))}];
    for(const e of ends){
      if(!inBox(e,box))continue;
      const a=anchorOn(line,e);
      if(a.dist<8&&a.along>4&&a.along<len-4&&!cuts.some(c=>Math.abs(c.s-a.along)<4))cuts.push({s:a.along,k:add(e)});
    }
    cuts.sort((a,b)=>a.s-b.s);splits.set(line,cuts);
    for(let i=0;i<cuts.length-1;i++){
      const a=cuts[i],b=cuts[i+1],w=b.s-a.s;
      if(a.k===b.k)continue;
      adj.get(a.k).push({to:b.k,w,line,s0:a.s,s1:b.s});adj.get(b.k).push({to:a.k,w,line,s0:b.s,s1:a.s});
    }
  }
  svcCache={lines:state.lines,sig,roads,nodes,adj,splits};
  return svcCache;
}
function blockedLines(skip){
  const out=new Map(),roads=serviceRoads();
  for(const site of roadDamage)if(site.severity>=3||site.roadblock){const l=roadForSite(site);if(l)out.set(l,30);}
  for(const w of state.wrecks){if(w===skip)continue;const a=roadAnchor(w,roads);if(a&&a.dist<160)out.set(a.line,Math.max(out.get(a.line)||1,8));}
  return out;
}
function planRoute(from,to,skip){
  const g=serviceGraph();
  if(!g.roads.length)return null;
  const A=roadAnchor(from,g.roads),B=roadAnchor(to,g.roads);
  if(!A||!B||A.dist>1500||B.dist>1500)return null;
  const block=blockedLines(skip),cost=l=>(block.get(l)||1)*(l.kind.category===ACCESS?1.5:1);
  const span=(anchor)=>{const cuts=g.splits.get(anchor.line);let i=0;while(i<cuts.length-2&&cuts[i+1].s<anchor.along)i++;return [cuts[i],cuts[i+1]];};
  const [a0,a1]=span(A),[b0,b1]=span(B);
  const dist=new Map(),prev=new Map(),done=new Set();
  const relax=(k,d,p)=>{if(d<(dist.get(k)??Infinity)){dist.set(k,d);prev.set(k,p);}};
  relax(a0.k,(A.along-a0.s)*cost(A.line),{start:a0.s});
  relax(a1.k,(a1.s-A.along)*cost(A.line),{start:a1.s});
  for(;;){
    let k=null,bd=Infinity;
    for(const [n,d] of dist)if(!done.has(n)&&d<bd){bd=d;k=n;}
    if(k===null)break;
    done.add(k);
    for(const e of g.adj.get(k)||[])if(!done.has(e.to))relax(e.to,bd+e.w*cost(e.line),{from:k,edge:e});
  }
  let best=null;
  for(const [cut,extra] of [[b0,(B.along-b0.s)*cost(B.line)],[b1,(b1.s-B.along)*cost(B.line)]]){const d=(dist.get(cut.k)??Infinity)+extra;if(!best||d<best.d)best={d,cut};}
  const direct=A.line===B.line?Math.abs(A.along-B.along)*cost(A.line):Infinity;
  let pts=[];
  if(A.dist>20)pts.push({x:A.point.x,y:A.point.y});
  if(direct<=(best?.d??Infinity))pts.push(...linePts(A.line,A.along,B.along));
  else if(best&&Number.isFinite(best.d)){
    const chain=[];let k=best.cut.k,start=null;
    while(prev.has(k)){const p=prev.get(k);if(p.edge){chain.unshift(p.edge);k=p.from;}else{start=p.start;break;}}
    pts.push(...linePts(A.line,A.along,start));
    for(const e of chain)pts.push(...linePts(e.line,e.s0,e.s1).slice(1));
    pts.push(...linePts(B.line,best.cut.s,B.along).slice(1));
  }else return null;
  if(B.dist>20)pts.push({x:to.x,y:to.y});
  return pts;
}
// r has x,y and gets path/air/ang. Returns true once r is within `near` of the goal.
V3.driveToward=function(r,goal,dt,speed,near=70){
  if(Math.hypot(r.x-goal.x,r.y-goal.y)<near)return true;
  const now=performance.now(),moved=r.goalAt&&Math.hypot(r.goalAt.x-goal.x,r.goalAt.y-goal.y)>60;
  if(!r.path||(!r.path.length&&!r.air)||moved||now>=(r.replanAt||0)){
    const pts=planRoute(r,goal,r.wreck);
    r.goalAt={x:goal.x,y:goal.y};r.replanAt=now+6000;
    if(pts&&pts.length>1){r.path=pts;r.air=false;}
    else{r.air=true;r.path=[{x:goal.x,y:goal.y}];}
  }
  if(!r.path.length)r.path=[{x:goal.x,y:goal.y}];
  let move=(r.air?Math.max(speed*2.4,520):speed)*dt;
  while(move>0&&r.path.length){
    const t=r.path[0],dx=t.x-r.x,dy=t.y-r.y,len=Math.hypot(dx,dy);
    if(len>.5)r.ang=Math.atan2(dy,dx);
    if(len<=move){r.x=t.x;r.y=t.y;move-=len;r.path.shift();}
    else{r.x+=dx/len*move;r.y+=dy/len*move;move=0;}
  }
  return Math.hypot(r.x-goal.x,r.y-goal.y)<near;
};
// Where a road vehicle is drawn: in the right-hand lane, not on the centre line.
V3.lanePoint=function(r){
  if(r.air||!Number.isFinite(r.ang))return {x:r.x,y:r.y};
  const off=laneWidth()*.5/scale();
  return {x:r.x-Math.sin(r.ang)*off,y:r.y+Math.cos(r.ang)*off};
};
V3.drawHeli=function(p,ang,color){
  const u=lotU(),r=Math.max(5,11*u),now=performance.now();
  circle({x:p.x+r*.8,y:p.y+r*1.1},r*.7,'rgba(10,20,15,.25)');
  ctx.save();ctx.translate(p.x,p.y);ctx.rotate(ang);
  ctx.fillStyle=color;ctx.beginPath();ctx.ellipse(0,0,r*.75,r*.42,0,0,7);ctx.fill();
  ctx.strokeStyle='#1d2224';ctx.lineWidth=Math.max(.8,u);ctx.stroke();
  ctx.fillStyle=color;ctx.fillRect(-r*1.7,-r*.1,r*1.1,r*.2);ctx.fillRect(-r*1.75,-r*.3,r*.15,r*.6);
  ctx.fillStyle='#2b3b48';ctx.beginPath();ctx.ellipse(r*.35,0,r*.28,r*.3,0,0,7);ctx.fill();
  ctx.rotate(now/60);ctx.strokeStyle='#1d2224aa';ctx.lineWidth=Math.max(1,1.4*u);
  ctx.beginPath();ctx.moveTo(-r*1.3,0);ctx.lineTo(r*1.3,0);ctx.moveTo(0,-r*1.3);ctx.lineTo(0,r*1.3);ctx.stroke();
  ctx.restore();
};
V3.drawAccess=function(pts,width){
  for(const side of [-1,1]){
    const edge=pts.map((p,i)=>{const a=pts[Math.max(0,i-1)],b=pts[Math.min(pts.length-1,i+1)],l=distance(a,b)||1,o=side*(width/2-1.6);return {x:p.x-(b.y-a.y)/l*o,y:p.y+(b.x-a.x)/l*o};});
    stroke(edge,'#f08a24',Math.max(1,laneWidth()*.07),[6,5]);
  }
};
/* ---------- Service lots: EMS stations, tow lots, wreck yards and crew depots ---------- */
const LOT_TYPES={
  ems:{name:'EMS station',fill:'#f4f2ec',edge:'#b8202a',fleet:2,per:3,max:4},
  tow:{name:'Tow lot',fill:'#cdc5a9',edge:'#8a6b1f',fleet:2,per:3,max:4},
  yard:{name:'Wreck yard',fill:'#9d8866',edge:'#5b4a35',fleet:0,per:5,max:2},
  crew:{name:'Crew depot',fill:'#eadba8',edge:'#b4690e',fleet:3,per:4,max:3}
};
const LOT_SAME_GAP=6000,LOT_ANY_GAP=900;
const wet=p=>!!state.map&&[0,9].includes(terrainAt(state.map,p));
const lotRoads=()=>state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.category!=='Bridges'&&l.kind.name!=='Tunnel'&&l.kind.lanes>0&&l.points.length>=2);
function lotTarget(type){
  const t=LOT_TYPES[type],n=state.cities.length;
  return Math.max(0,(n?clamp(Math.ceil(n/t.per),1,t.max):1)-(state.lotOptOut?.[type]||0));
}
function lotBox(){const u=lotU();return {w:58*u,h:36*u};}
// Where the lot is drawn: beside the road edge, on the side chosen when it was placed.
function lotPos(lot){
  const off=(lot.half*laneWidth()+lotBox().h/2+5*lotU())/scale();
  return {x:lot.x+lot.nx*off,y:lot.y+lot.ny*off};
}
function lineBox(pts,pad=0){let a=Infinity,b=Infinity,c=-Infinity,d=-Infinity;for(const p of pts){if(p.x<a)a=p.x;if(p.y<b)b=p.y;if(p.x>c)c=p.x;if(p.y>d)d=p.y;}return {x0:a-pad,y0:b-pad,x1:c+pad,y1:d+pad};}
const inBox=(p,b)=>p.x>=b.x0&&p.x<=b.x1&&p.y>=b.y0&&p.y<=b.y1;
function clearOfRoads(c,gap){
  for(const line of state.lines){
    if(line.kind.category==='Boundaries')continue;
    if(!inBox(c,lineBox(line.points,gap)))continue;
    const pts=line.points;
    for(let i=0;i<pts.length-1;i++)if(project(c,pts[i],pts[i+1]).distance<gap)return false;
  }
  for(const rail of state.rails){
    const pts=rail.points;
    for(let i=0;i<pts.length-1;i++)if(project(c,pts[i],pts[i+1]).distance<gap)return false;
  }
  return true;
}
function placeOneLot(){
  const roads=lotRoads();
  if(!roads.length)return false;
  const need=Object.keys(LOT_TYPES).filter(type=>state.lots.filter(l=>l.type===type).length<lotTarget(type)&&!lotFailed.has(type+'|'+lotSig()));
  for(const type of need){if(placeLotOfType(type,roads))return true;lotFailed.add(type+'|'+lotSig());}
  return false;
}
const lotFailed=new Set();
const lotSig=()=>state.lines.length+':'+state.cities.length+':'+state.lots.length+':'+state.rails.length;
function placeLotOfType(type,roads){
  const centers=state.cities.length?state.cities.slice().sort((a,b)=>b.radius-a.radius).map(c=>({x:c.x,y:c.y,r:c.radius*10})):
    roads.map(l=>{const d=roadDistances(l);return {...roadPose({points:l.points,distances:d,direction:1},d.at(-1)/2).point,r:0};});
  // Serve the biggest place that has no lot of this kind nearby.
  const uncovered=centers.filter(c=>!state.lots.some(l=>l.type===type&&distance(l,c)<LOT_SAME_GAP*.8));
  for(const center of uncovered){
    const cands=[];
    for(const line of roads){
      if(!inBox(center,lineBox(line.points,3300)))continue;
      const d=roadDistances(line),pts=line.points,len=d.at(-1);
      for(let s=150;s<len-150;s+=260){
        const pose=roadPose({points:pts,distances:d,direction:1},s),gap=distance(pose.point,center);
        if(gap<center.r+250||gap>3200)continue;
        for(const side of [1,-1])cands.push({line,pose,side,gap});
      }
    }
    cands.sort((a,b)=>a.gap-b.gap);
    for(const {line,pose,side} of cands.slice(0,160)){
      const nx=-Math.sin(pose.angle)*side,ny=Math.cos(pose.angle)*side;
      const half=line.kind.lanes*laneScale(line.kind)/2;
      const probe={x:pose.point.x+nx*360,y:pose.point.y+ny*360};
      if(probe.x<200||probe.y<200||probe.x>W-200||probe.y>H-200)continue;
      if(state.map&&[0,9].includes(terrainAt(state.map,probe)))continue;
      if(state.lots.some(l=>distance(l,pose.point)<(l.type===type?LOT_SAME_GAP:LOT_ANY_GAP)))continue;
      if(state.facilities.some(f=>distance(f,probe)<500)||state.cities.some(c=>distance(c,probe)<c.radius*10+150))continue;
      if(!clearOfRoads(probe,240))continue;
      const lot={type,x:pose.point.x,y:pose.point.y,nx,ny,half,count:0};
      state.lots.push(lot);
      if(type!=='yard')addAccessRoad(lot,line,probe);
      return true;
    }
  }
  return false;
}
// A gravel service road from the lot to a second road, so crews have a way round when the main road is blocked.
function addAccessRoad(lot,own,probe){
  let best=null;
  for(const line of serviceRoads()){
    if(line===own||!inBox(probe,lineBox(line.points,2600)))continue;
    const a=anchorOn(line,probe),len=distance(a.point,lot);
    if(len<400||len>2600||(best&&len>=best.len))continue;
    let wetPath=false;
    for(let t=.05;t<.96;t+=.05)if(wet({x:lot.x+(a.point.x-lot.x)*t,y:lot.y+(a.point.y-lot.y)*t})){wetPath=true;break;}
    if(!wetPath)best={point:a.point,len};
  }
  if(!best)return;
  const a={x:lot.x,y:lot.y},b={x:best.point.x,y:best.point.y};
  state.lines.push({kind:{category:ACCESS,name:'Gravel access track',lanes:1,rate:9,color:'#9a7b4f',laneScale:1,label:'Gravel access track · 1 lane'},controls:[a,b],points:[a,b]});
  lot.access=true;
}
V3.lotFor=function(type,point){
  let best=null,bd=Infinity;
  for(const lot of state.lots){
    if(lot.type!==type)continue;
    if(LOT_TYPES[type].fleet&&(lot.busy||0)>=LOT_TYPES[type].fleet)continue;
    const d=distance(lot,point);if(d<bd){bd=d;best=lot;}
  }
  return best;
};
V3.yardNear=function(point){
  return state.lots.find(l=>l.type==='yard'&&(distance(l,point)<=260||distance(lotPos(l),point)<=Math.max(260,40*lotU()/scale())))||null;
};
V3.drawLots=function(){
  const u=lotU(),{w,h}=lotBox(),now=performance.now();
  for(const lot of state.lots){
    const spec=LOT_TYPES[lot.type];if(!spec)continue;
    const road=screen(lot),c=screen(lotPos(lot));
    if(c.x<-80||c.y<-80||c.x>view.w+80||c.y>view.h+80)continue;
    const ang=Math.atan2(lot.ny,lot.nx)-Math.PI/2;
    // driveway to the road
    stroke([road,c],'#6d6f6b',Math.max(2,9*u));
    ctx.save();ctx.translate(c.x,c.y);ctx.rotate(ang);
    ctx.fillStyle=spec.fill;ctx.fillRect(-w/2,-h/2,w,h);
    ctx.strokeStyle=spec.edge;ctx.lineWidth=Math.max(1,1.6*u);ctx.setLineDash(lot.type==='yard'||lot.type==='tow'?[3*u,2*u]:[]);
    ctx.strokeRect(-w/2,-h/2,w,h);ctx.setLineDash([]);
    if(u>.45){
      if(lot.type==='ems'){
        ctx.fillStyle='#ffffff';ctx.fillRect(-w/2+3*u,-h/2+3*u,w*.42,h-6*u);
        ctx.fillStyle='#d62c2c';ctx.fillRect(-w/2+3*u+w*.21-2*u,-h*.28,4*u,h*.56);ctx.fillRect(-w/2+3*u+w*.21-h*.28,-2*u,h*.56,4*u);
        const free=LOT_TYPES.ems.fleet-(lot.busy||0);
        for(let i=0;i<free;i++){ctx.fillStyle='#f7f7f2';ctx.fillRect(w*.06+i*12*u,-h*.32,9*u,h*.64);ctx.fillStyle='#d62c2c';ctx.fillRect(w*.06+i*12*u,-h*.05,9*u,2*u);}
      }else if(lot.type==='tow'){
        const free=LOT_TYPES.tow.fleet-(lot.busy||0);
        ctx.fillStyle='#7a6a4a';ctx.fillRect(-w/2+3*u,-h/2+3*u,w*.3,h-6*u);
        for(let i=0;i<free;i++){ctx.fillStyle='#f0b429';ctx.fillRect(-w*.1+i*14*u,-h*.32,10*u,h*.64);ctx.fillStyle='#333';ctx.fillRect(-w*.1+i*14*u,-h*.32,10*u,3*u);}
      }else if(lot.type==='yard'){
        const piles=Math.min(18,lot.count||0),cols=['#7d4b3a','#4f5b66','#8a8f7a','#5e3c58','#9a6b2e','#3f4d3a'];
        for(let i=0;i<piles;i++){
          const x=-w/2+4*u+(i%6)*(w-8*u)/6,y=-h/2+4*u+Math.floor(i/6)*(h-8*u)/3;
          ctx.save();ctx.translate(x+4*u,y+4*u);ctx.rotate((i*1.7)%1-.5);
          ctx.fillStyle=cols[i%cols.length];ctx.fillRect(-4*u,-2.6*u,8*u,5.2*u);ctx.fillStyle='#00000055';ctx.fillRect(-1*u,-2.6*u,2*u,5.2*u);ctx.restore();
        }
        if(!piles){ctx.fillStyle='#5b4a3588';ctx.fillRect(-w*.3,-h*.15,w*.6,h*.3);}
      }else if(lot.type==='crew'){
        ctx.fillStyle='#8c6a2c';ctx.fillRect(-w/2+3*u,-h/2+3*u,w*.28,h*.45);
        ctx.fillStyle='#f2a516';ctx.fillRect(-w*.05,-h*.3,14*u,9*u);ctx.fillStyle='#3b3b3b';ctx.fillRect(-w*.05+10*u,-h*.3+3*u,10*u,2*u);
        ctx.fillStyle='#e8b923';ctx.fillRect(w*.12,h*.02,12*u,8*u);
        for(let i=0;i<4;i++){ctx.fillStyle='#ff7a1a';ctx.beginPath();ctx.arc(-w*.4+i*6*u,h*.3,1.6*u,0,7);ctx.fill();}
      }
    }
    ctx.restore();
    const busy=lot.busy?` · ${lot.busy} out`:'';
    if(u>.38||lot.type==='yard')mapLabel(spec.name+(lot.type==='yard'&&lot.count?` · ${lot.count}`:busy),{x:c.x,y:c.y+h/2+9},spec.edge);
  }
};
let lotCheckAt=0;
function maintainLots(now){
  if(now<lotCheckAt)return;
  lotCheckAt=now+1500;
  const box=$('service-lots');
  if(box&&!box.checked)return;
  let placed=0;
  while(placed<8&&placeOneLot())placed++;
  if(placed)repaint();
}

/* ---------- Wreck response: EMS and tow trucks leave their lots, tow hauls wrecks to the yard ---------- */
V3.responders=[];V3.responded=new WeakSet();V3.responseSpeed=230;
// Responders and crews are not bulletproof: a blast wrecks them where they stand.
V3.blastServices=function(point,radius){
  const now=performance.now();let hits=0;
  for(const r of V3.responders){
    if(r.phase==='done')continue;
    const p=V3.lanePoint(r);
    if(distance(p,point)>radius*1.1)continue;
    state.wrecks.push({x:p.x,y:p.y,angle:r.ang||0});
    if(r.load)state.wrecks.push({x:p.x-Math.cos(r.ang||0)*60,y:p.y-Math.sin(r.ang||0)*60,angle:r.ang||0});
    if(r.home&&!r.released){r.released=true;r.home.busy=Math.max(0,(r.home.busy||1)-1);}
    if(state.wrecks.includes(r.wreck))V3.responded.delete(r.wreck);
    r.load=null;r.phase='done';r.doneAt=now-3000;r.home=null;hits++;
  }
  const crews=[...roadDamage,...state.facilities].filter(o=>o.crew&&o.crew.point);
  for(const o of crews)if(distance(o.crew.point,point)<=radius*1.1){state.wrecks.push({...o.crew.point,angle:o.crew.route?.ang||0});o.crew=null;hits++;}
  if(hits)status(`${hits} service vehicle${hits===1?' was':'s were'} destroyed in the blast.`);
};
const RESPONDERS={ems:{name:'EMS',fill:'#f4f4f0',mark:'#d62c2c',work:9},tow:{name:'Tow',fill:'#f0b429',mark:'#333333',work:14}};
function removeWreck(wreck){
  const i=state.wrecks.indexOf(wreck);
  if(i<0)return false;
  const drive=state.drive;
  if(drive?.tow===i||claimedLoad(wreck))return false;
  state.wrecks.splice(i,1);
  if(drive&&drive.tow!=null&&drive.tow>i)drive.tow--;
  return true;
}
function playerHasWreck(wreck){const i=state.wrecks.indexOf(wreck);return state.drive?.tow===i&&i>=0||claimedLoad(wreck);}
function respondTo(wreck){
  if(V3.responded.has(wreck))return;
  V3.responded.add(wreck);
  const dist=distancesTo(wreck);
  if(!dist&&!state.lots.length){status('No roads or service lots reach that wreck, so no response was sent.');return;}
  const g=roadGraph();
  const near=dist?[...dist.entries()].filter(([k,d])=>Number.isFinite(d)&&d>1500&&d<9000).map(([k])=>k):[];
  const pool=near.length||!dist?near:[...dist.entries()].filter(([k,d])=>d>0&&Number.isFinite(d)).map(([k])=>k);
  let fromLots=0;
  for(const [kind,type] of [['ems','ems'],['tow','tow']]){
    const lot=V3.lotFor(type,wreck);
    if(lot){
      lot.busy=(lot.busy||0)+1;fromLots++;
      V3.responders.push({kind,wreck,home:lot,x:lot.x,y:lot.y,node:null,path:[],phase:'drive',work:0,ang:0,spec:RESPONDERS[kind]});
    }else if(pool.length){
      const n=g.nodes.get(pool[Math.floor(Math.random()*pool.length)]);
      V3.responders.push({kind,wreck,home:null,x:n.x,y:n.y,node:null,path:[],phase:'drive',work:0,ang:0,spec:RESPONDERS[kind]});
    }
  }
  status(fromLots?'EMS and a tow truck are leaving their lots for the wreck.':'EMS and a tow truck are on the way to the wreck.');
}
function sendHome(r,now){
  r.path=[];r.node=null;
  if(r.home&&state.lots.includes(r.home))r.phase='return';
  else{r.phase='done';r.doneAt=now;}
}
function stepResponders(dt){
  const now=performance.now(),speed=V3.responseSpeed;
  for(const r of V3.responders){
    const gone=!state.wrecks.includes(r.wreck)||playerHasWreck(r.wreck);
    if(r.phase==='drive'){
      if(gone){sendHome(r,now);continue;}
      if(V3.driveToward(r,r.wreck,dt,speed)){r.phase=r.kind==='tow'?'wait':'work';r.work=r.spec.work;}
    }else if(r.phase==='wait'){
      if(gone){sendHome(r,now);continue;}
      // the tow truck hooks up once EMS has finished with the scene
      if(!V3.responders.some(o=>o.kind==='ems'&&o.wreck===r.wreck&&['drive','work'].includes(o.phase)))r.phase='work';
    }else if(r.phase==='work'){
      if(gone){sendHome(r,now);continue;}
      r.work-=dt;
      if(r.work>0)continue;
      if(r.kind==='ems'){sendHome(r,now);continue;}
      if(!removeWreck(r.wreck)){sendHome(r,now);continue;}
      r.load={angle:r.wreck.angle,deck:r.wreck.deck};
      const yard=V3.lotFor('yard',r);
      r.path=[];r.node=null;
      if(yard){r.yard=yard;r.phase='haul';status('Wreck hooked up · the tow truck is hauling it to the wreck yard.');}
      else{r.load=null;status('Wreck cleared. Traffic can move again.');sendHome(r,now);}
    }else if(r.phase==='haul'){
      if(!state.lots.includes(r.yard)){r.load=null;sendHome(r,now);continue;}
      if(V3.driveToward(r,r.yard,dt,speed*.85)){r.yard.count=(r.yard.count||0)+1;r.load=null;sendHome(r,now);}
    }else if(r.phase==='return'){
      if(!state.lots.includes(r.home)){r.phase='done';r.doneAt=now;continue;}
      if(V3.driveToward(r,r.home,dt,speed*.8,40)){r.phase='done';r.doneAt=now-3000;}
    }
    if(r.phase==='done'&&r.home&&!r.released){r.released=true;r.home.busy=Math.max(0,(r.home.busy||1)-1);}
  }
  V3.responders=V3.responders.filter(r=>r.phase!=='done'||now-r.doneAt<3000);
}
V3.drawResponders=function(){
  const u=lotU();
  for(const r of V3.responders){
    if(r.phase==='done'&&r.home)continue;
    const p=screen(V3.lanePoint(r)),sz=Math.max(4,10*u);
    if(p.x<-60||p.y<-60||p.x>view.w+60||p.y>view.h+60)continue;
    if(r.air&&!['work','wait'].includes(r.phase)){
      V3.drawHeli(p,r.ang||0,r.kind==='ems'?'#f4f4f0':'#f0b429');
      if(r.load){ctx.strokeStyle='#333';ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(p.x,p.y+14*u);ctx.stroke();ctx.fillStyle='#6e4a3a';ctx.fillRect(p.x-6*u,p.y+14*u,12*u,6*u);}
      if(u>.4)mapLabel(r.kind==='ems'?'Air ambulance':'Heavy-lift helicopter',{x:p.x,y:p.y-sz*2.2},'#203431');
      continue;
    }
    circle({x:p.x+sz*.3,y:p.y+sz*.4},sz*1.1,'rgba(10,20,15,.28)');
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(r.ang||0);
    if(r.load){ctx.fillStyle='#6e4a3a';ctx.fillRect(-sz*2.6,-sz*.45,sz*1.5,sz*.9);ctx.fillStyle='#00000055';ctx.fillRect(-sz*2.2,-sz*.45,sz*.4,sz*.9);}
    ctx.fillStyle=r.spec.fill;ctx.fillRect(-sz,-sz*.5,sz*2,sz);
    ctx.fillStyle=r.spec.mark;ctx.fillRect(-sz,-sz*.5,sz*2,sz*.18);
    if(r.kind==='ems'){ctx.fillStyle='#d62c2c';ctx.fillRect(-sz*.15,-sz*.4,sz*.3,sz*.8);ctx.fillRect(-sz*.4,-sz*.15,sz*.8,sz*.3);}
    if(r.phase!=='return'&&Math.floor(performance.now()/300)%2)circle({x:0,y:-sz*.7},sz*.3,r.kind==='ems'?'#ff2b2b':'#ffb300');
    ctx.restore();
    const word={drive:'en route',wait:'waiting for EMS',work:'working',haul:'to wreck yard',return:'returning'}[r.phase]||'';
    if(u>.4||r.phase==='work')mapLabel(r.spec.name+(word?' · '+word:''),{x:p.x,y:p.y-sz*2},'#203431');
  }
};
setInterval(()=>{
  if(V3.paused)return;
  if(state.wrecks.some(w=>!V3.responded.has(w)))lotCheckAt=0;
  maintainLots(performance.now());
  for(const w of state.wrecks)respondTo(w);
  stepResponders(.033);
},33);

/* ---------- Railways ---------- */
const GAUGES={
  'Standard (1435 mm)':{ratio:1,speed:1,rate:1},
  'Broad (1668 mm)':{ratio:1.16,speed:1,rate:1.12},
  'Russian broad (1520 mm)':{ratio:1.06,speed:1,rate:1.05},
  'Cape (1067 mm)':{ratio:.74,speed:.8,rate:.85},
  'Metre (1000 mm)':{ratio:.7,speed:.75,rate:.8},
  'Narrow (762 mm)':{ratio:.53,speed:.55,rate:.65}
};
const TRACK_NAMES=['Single','Double','Triple','Quadruple'];
const TRACK_DIRS={1:[0],2:[1,-1],3:[1,0,-1],4:[1,1,-1,-1]};
const RAIL_RATE=6,RAIL_GAP=10,ACCEL=26,BRAKE=40,EMERGENCY=75;
const railInfo=new WeakMap();
function railData(rail){
  let c=railInfo.get(rail);
  if(c&&c.n===rail.points.length&&c.map===state.map)return c;
  const d=[0];
  for(let i=1;i<rail.points.length;i++)d.push(d[i-1]+distance(rail.points[i-1],rail.points[i]));
  const water=rail.points.map(p=>!!state.map&&[0,9].includes(terrainAt(state.map,p)));
  c={n:rail.points.length,map:state.map,d,len:d.at(-1),water,box:lineBox(rail.points)};
  railInfo.set(rail,c);return c;
}
function railAt(rail,along){
  const {d,len}=railData(rail),pts=rail.points;
  along=clamp(along,0,len);
  let lo=0,hi=d.length-1;
  while(hi-lo>1){const m=(lo+hi)>>1;if(d[m]<=along)lo=m;else hi=m;}
  const a=pts[lo],b=pts[hi]||a,span=(d[hi]-d[lo])||1,t=clamp((along-d[lo])/span,0,1),ang=Math.atan2(b.y-a.y,b.x-a.x);
  return {x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t,nx:-Math.sin(ang),ny:Math.cos(ang),angle:ang};
}
const trackSpacingPx=()=>laneWidth()*1.05;
const gaugePx=rail=>laneWidth()*.42*(GAUGES[rail.gauge]?.ratio??1);
const railHalfPx=rail=>(rail.tracks*trackSpacingPx()+trackSpacingPx()*.4)/2;
const trackK=(rail,i)=>i-(rail.tracks-1)/2;
const trainHalfPx=()=>Math.max(1.6,laneWidth()*.36);
function railCost(rail){
  const g=GAUGES[rail.gauge]||GAUGES['Standard (1435 mm)'],info=railData(rail);
  const wet=info.water.filter(Boolean).length/Math.max(1,info.water.length);
  return info.len*RAIL_RATE*rail.tracks*g.rate*(1+wet*1.5);
}
V3.railCost=()=>state.rails.reduce((s,r)=>s+railCost(r),0);
let trainStyle='European';
const railBuild={controls:[]};
function railChoice(){return {gauge:$('rail-gauge').value,tracks:Number($('rail-tracks').value)};}
function snapRail(p){
  for(const r of state.rails)for(const e of [r.points[0],r.points.at(-1)])if(distance(screen(e),p)<=14)return {x:e.x,y:e.y};
  return world(p);
}
function railPreview(){
  const c=railBuild.controls.slice();
  if(state.hover&&inside(state.hover))c.push(snapRail(state.hover));
  return c.length>=2?{controls:c,points:curve(c),...railChoice()}:null;
}
V3.railClick=function(p){
  if(!inside(p))return;
  const c=railBuild.controls;
  if(c.length>=2&&distance(screen(c.at(-1)),p)<=10){finishRail();return;}
  const pt=snapRail(p);
  if(c.length&&distance(pt,c.at(-1))<1)return;
  c.push(pt);
  $('rail-finish').disabled=c.length<2;
  if(c.length===1)status('Railway started. Click to add points, then click the last point again or press Enter to finish.');
  else{const draft={controls:c.slice(),points:curve(c),...railChoice()};status(`Railway · ${number(railData(draft).len)} px · ${dollars(railCost(draft))}. Click the last point again or press Enter to finish.`);}
  repaint();
};
function finishRail(){
  const c=railBuild.controls;
  if(c.length<2){status('Click at least two points to lay a railway.');return;}
  const choice=railChoice(),rail={controls:c.slice(),points:curve(c),gauge:choice.gauge,tracks:choice.tracks};
  const cost=railCost(rail);
  if(!budgetAllows(spending()+cost))return;
  state.rails.push(rail);railBuild.controls=[];$('rail-finish').disabled=true;
  record('rails',state.rails.length-1);
  status(`Built ${TRACK_NAMES[choice.tracks-1].toLowerCase()}-track railway · ${choice.gauge} · ${number(railData(rail).len)} px · ${dollars(cost)}. Trains start running shortly.`);
}
V3.removeRailOrLotAt=function(p){
  const {h}=lotBox();
  const li=state.lots.findIndex(l=>distance(screen(lotPos(l)),p)<=Math.max(12,h*.7));
  if(li>=0){
    const [lot]=state.lots.splice(li,1);
    state.lotOptOut[lot.type]=(state.lotOptOut[lot.type]||0)+1;
    for(const r of V3.responders)if(r.home===lot)r.home=null;
    record('lots',li,lot);state.history.at(-1).removed=true;
    status(`${LOT_TYPES[lot.type].name} removed. No replacement will be placed for it.`);
    return true;
  }
  for(let i=state.rails.length-1;i>=0;i--){
    const pts=state.rails[i].points.map(screen),reach=Math.max(8,railHalfPx(state.rails[i]));
    for(let j=0;j<pts.length-1;j++)if(project(p,pts[j],pts[j+1]).distance<=reach){
      const [rail]=state.rails.splice(i,1);
      railTrains=railTrains.filter(t=>!t.trail.some(s=>s.rail===rail));
      record('rails',i,rail);state.history.at(-1).removed=true;
      status('Railway removed.');
      return true;
    }
  }
  return false;
};
function offsetScreen(pts,off){
  if(!off)return pts;
  const out=[];
  for(let i=0;i<pts.length;i++){
    const a=pts[Math.max(0,i-1)],b=pts[Math.min(pts.length-1,i+1)],dx=b.x-a.x,dy=b.y-a.y,l=Math.hypot(dx,dy)||1;
    out.push({x:pts[i].x-dy/l*off,y:pts[i].y+dx/l*off});
  }
  return out;
}
function railOnScreen(rail){
  const b=railData(rail).box,a=screen({x:b.x0,y:b.y0}),c=screen({x:b.x1,y:b.y1}),m=60;
  return !(c.x<-m||c.y<-m||a.x>view.w+m||a.y>view.h+m);
}
function drawRail(rail,preview=false){
  if(!preview&&!railOnScreen(rail))return;
  const pts=rail.points.map(screen),lw=laneWidth(),sp=trackSpacingPx(),gp=gaugePx(rail),n=rail.tracks,bw=n*sp+sp*.4;
  const info=preview?null:railData(rail);
  if(info&&info.water.some(Boolean)){
    // rail bridge deck over water
    let run=[];
    for(let i=0;i<pts.length;i++){
      if(info.water[i])run.push(pts[i]);
      else if(run.length){run.unshift(pts[Math.max(0,i-run.length-1)]);run.push(pts[i]);stroke(run,'#5e646b',bw+6);run=[];}
    }
    if(run.length)stroke(run,'#5e646b',bw+6);
  }
  if(preview)ctx.globalAlpha=.6;
  if(lw<7){
    stroke(pts,'#262626',Math.max(3,n*1.4+2));
    stroke(pts,'#f3efe4',Math.max(1.2,n*1.4),[7,7]);
    ctx.globalAlpha=1;return;
  }
  stroke(pts,'#857d69',bw);
  stroke(pts,'#a39b86',bw-2);
  for(let i=0;i<n;i++){
    const c=offsetScreen(pts,trackK(rail,i)*sp);
    stroke(c,'#5a4632',gp*2,[Math.max(1.5,lw*.12),Math.max(2.5,lw*.2)]);
    for(const s of [-1,1])stroke(offsetScreen(c,s*gp/2),'#4d5257',Math.max(1,lw*.07));
  }
  if(trainStyle==='European'&&!preview){
    // overhead line: masts with a wire over each track
    for(let i=0;i<n;i++)stroke(offsetScreen(pts,trackK(rail,i)*sp),'#2a2a2a66',Math.max(.6,lw*.03));
    let acc=0;
    for(let i=1;i<pts.length;i++){
      const a=pts[i-1],b=pts[i],seg=Math.hypot(b.x-a.x,b.y-a.y);
      acc+=seg;
      if(acc<lw*4)continue;acc=0;
      const nx=-(b.y-a.y)/(seg||1),ny=(b.x-a.x)/(seg||1);
      stroke([{x:b.x-nx*bw/2,y:b.y-ny*bw/2},{x:b.x+nx*bw/2,y:b.y+ny*bw/2}],'#55585c',Math.max(.8,lw*.05));
      circle({x:b.x+nx*(bw/2+1.5),y:b.y+ny*(bw/2+1.5)},Math.max(1,lw*.08),'#55585c');
    }
  }
  ctx.globalAlpha=1;
}
V3.drawRailTracks=function(){
  for(const rail of state.rails)drawRail(rail);
  if(state.mode==='rail'){
    const draft=railPreview();
    if(draft)drawRail(draft,true);
    for(const c of railBuild.controls)circle(screen(c),4,'#ffffff','#262626');
  }
};

/* ---------- Level crossings ---------- */
let railCross=[],crossByLine=new Map(),crossSig='',crossAt=0;
function crossingSignature(){
  let s=state.rails.length+'|';
  for(const r of state.rails)s+=r.points.length+','+Math.round(r.points[0].x)+','+Math.round(r.points.at(-1).y)+';';
  s+='|'+state.lines.length+'|';
  for(const l of state.lines)s+=l.points.length+','+Math.round(l.points[0].x)+','+Math.round(l.points.at(-1).y)+l.kind.category[0]+l.kind.name[0]+';';
  return s;
}
function refreshCrossings(now){
  if(now-crossAt<400)return;
  crossAt=now;
  const sig=crossingSignature();
  if(sig===crossSig)return;
  crossSig=sig;
  const old=railCross,list=[];
  const roads=state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.category!=='Bridges'&&l.kind.name!=='Tunnel'&&l.kind.lanes>0);
  for(const rail of state.rails){
    const rb=railData(rail).box,rd=railData(rail).d,rp=rail.points;
    for(const line of roads){
      const lb=lineBox(line.points);
      if(lb.x0>rb.x1||lb.x1<rb.x0||lb.y0>rb.y1||lb.y1<rb.y0)continue;
      const ld=roadDistances(line),lp=line.points;
      for(let i=0;i<rp.length-1;i++){
        const a=rp[i],b=rp[i+1];
        if(Math.max(a.x,b.x)<lb.x0||Math.min(a.x,b.x)>lb.x1||Math.max(a.y,b.y)<lb.y0||Math.min(a.y,b.y)>lb.y1)continue;
        const dx=b.x-a.x,dy=b.y-a.y;
        for(let j=0;j<lp.length-1;j++){
          const c=lp[j],e=lp[j+1],vx=e.x-c.x,vy=e.y-c.y,cross=dx*vy-dy*vx;
          if(Math.abs(cross)<1e-9)continue;
          const t=((c.x-a.x)*vy-(c.y-a.y)*vx)/cross,u=((c.x-a.x)*dy-(c.y-a.y)*dx)/cross;
          if(t<0||t>1||u<0||u>1)continue;
          const point={x:a.x+dx*t,y:a.y+dy*t};
          if(list.some(k=>k.rail===rail&&k.line===line&&distance(k.point,point)<40))continue;
          const prev=old.find(k=>k.rail===rail&&k.line===line&&distance(k.point,point)<40);
          list.push({rail,line,point,railAlong:rd[i]+t*Math.hypot(dx,dy),roadAlong:ld[j]+u*Math.hypot(vx,vy),
            railAngle:Math.atan2(dy,dx),roadAngle:Math.atan2(vy,vx),active:prev?.active||false,since:prev?.since||0,gate:prev?.gate||0});
        }
      }
    }
  }
  railCross=list;crossByLine=new Map();
  for(const c of list){if(!crossByLine.has(c.line))crossByLine.set(c.line,[]);crossByLine.get(c.line).push(c);}
}
V3.railGap=function(car,now){
  const list=crossByLine.get(car.line);
  if(!list)return Infinity;
  let best=Infinity;
  for(const c of list){
    if(!c.active&&c.gate<.05)continue;
    const ahead=(c.roadAlong-car.position)*car.direction,stop=(railHalfPx(c.rail)+laneWidth()*.9)/scale();
    if(ahead<stop-4||ahead>stop+900)continue;
    // a few reckless drivers try to beat the train when the lights first start
    if(car.reckless&&now-c.since<1400&&ahead<stop+140)continue;
    best=Math.min(best,Math.max(0,ahead-stop));
  }
  return best;
};
V3.drawRailCrossings=function(){
  const now=performance.now(),lw=laneWidth(),u=lw/18,flash=Math.floor(now/450)%2;
  for(const c of railCross){
    const p=screen(c.point);
    if(p.x<-80||p.y<-80||p.x>view.w+80||p.y>view.h+80)continue;
    const roadHalf=c.line.kind.lanes*laneWidth(c.line.kind)/2,railHalf=railHalfPx(c.rail);
    const sinA=Math.abs(Math.sin(c.roadAngle-c.railAngle))||.2;
    const alongRail=roadHalf/sinA+2;
    if(lw<7){circle(p,Math.max(2.5,lw*.6),c.active&&flash?'#ff2b2b':'#f3efe4','#262626');continue;}
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(c.railAngle);
    // the crossing is paved like the road, with only the rails showing through
    ctx.fillStyle='#484f53';ctx.fillRect(-alongRail,-railHalf,alongRail*2,railHalf*2);
    ctx.fillStyle=c.line.kind.color+'33';ctx.fillRect(-alongRail,-railHalf,alongRail*2,railHalf*2);
    ctx.fillStyle='#ffffff14';ctx.fillRect(-alongRail,-railHalf,alongRail*2,Math.max(1,lw*.06));ctx.fillRect(-alongRail,railHalf-Math.max(1,lw*.06),alongRail*2,Math.max(1,lw*.06));
    const sp=trackSpacingPx(),gp=gaugePx(c.rail);
    for(let i=0;i<c.rail.tracks;i++)for(const s of [-1,1]){
      const y=trackK(c.rail,i)*sp+s*gp/2;
      ctx.fillStyle='#22272a';ctx.fillRect(-alongRail,y-Math.max(.8,lw*.06),alongRail*2,Math.max(1.6,lw*.12));
      ctx.fillStyle='#8d9296';ctx.fillRect(-alongRail,y-Math.max(.4,lw*.03),alongRail*2,Math.max(.8,lw*.06));
    }
    ctx.restore();
    // signals on the right-hand side of each approach
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(c.roadAngle);
    const railAlongRoad=railHalf/sinA;
    for(const side of [-1,1]){
      const x=-side*(railAlongRoad+7*u),y=side*(roadHalf+6*u);
      if(trainStyle==='American'){
        // gate arm across the approach lanes
        if(c.gate>.02){
          const len=roadHalf*c.gate;
          ctx.strokeStyle='#ffffff';ctx.lineWidth=Math.max(1.5,2.4*u);ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x,y-side*len);ctx.stroke();
          ctx.strokeStyle='#d62c2c';ctx.setLineDash([3*u,3*u]);ctx.stroke();ctx.setLineDash([]);
        }
        ctx.strokeStyle='#f6f6f2';ctx.lineWidth=Math.max(1.4,2*u);
        ctx.beginPath();ctx.moveTo(x-5*u,y-5*u);ctx.lineTo(x+5*u,y+5*u);ctx.moveTo(x-5*u,y+5*u);ctx.lineTo(x+5*u,y-5*u);ctx.stroke();
        ctx.strokeStyle='#1c1c1c';ctx.lineWidth=Math.max(.6,.8*u);ctx.stroke();
      }else{
        // European half barrier and St Andrew's cross
        if(c.gate>.02){
          const len=roadHalf*.95*c.gate;
          ctx.strokeStyle='#ffffff';ctx.lineWidth=Math.max(1.5,2.4*u);ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x,y-side*len);ctx.stroke();
          ctx.strokeStyle='#d62c2c';ctx.setLineDash([2.4*u,2.4*u]);ctx.stroke();ctx.setLineDash([]);
        }
        for(const [col,wid] of [['#d62c2c',2.2],['#ffffff',.9]]){
          ctx.strokeStyle=col;ctx.lineWidth=Math.max(.8,wid*u);
          ctx.beginPath();ctx.moveTo(x-5*u,y-5*u);ctx.lineTo(x+5*u,y+5*u);ctx.moveTo(x-5*u,y+5*u);ctx.lineTo(x+5*u,y-5*u);ctx.stroke();
        }
      }
      const lit=c.active;
      circle({x:x-side*0,y:y+side*6*u},Math.max(1.2,1.9*u),lit&&flash?'#ff2b2b':'#3a1414','#111');
      circle({x:x,y:y+side*10*u},Math.max(1.2,1.9*u),lit&&!flash?'#ff2b2b':'#3a1414','#111');
      if(lit&&u>.5)circle({x,y:y+side*(flash?6:10)*u},5*u,'#ff2b2b33');
    }
    ctx.restore();
  }
};

/* ---------- Trains ---------- */
let railTrains=[],railSpawnAt=0,railTick=0;
const pick=a=>a[Math.floor(Math.random()*a.length)];
function consist(style,maxLen){
  const cars=[],add=(type,len,color,extra={})=>cars.push({type,len,color,...extra});
  let kind,name,max;
  if(style==='American'){
    kind=pick(['freight','freight','freight','coal','passenger','commuter']);
    if(kind==='freight'||kind==='coal'){
      const livery=pick([['#e06c1f','#1d1d1d','Freight'],['#e8c33a','#4b4f54','Freight'],['#1f4e8c','#f0f0f0','Freight'],['#2d6a3f','#f2c230','Freight'],['#b5242a','#f1f1f1','Freight']]);
      const locos=kind==='coal'?3:2+Math.floor(Math.random()*3);
      for(let i=0;i<locos;i++)add('diesel',220,livery[0],{trim:livery[1],loco:true});
      const n=kind==='coal'?Math.floor(rnd(40,70)):Math.floor(rnd(18,50));
      for(let i=0;i<n;i++){
        if(kind==='coal'){add('hopper',140,'#2b2b2b',{load:'#141414'});continue;}
        const r=Math.random();
        if(r<.25)add('boxcar',170,pick(['#7a3b25','#5d3a2a','#8f4a2b','#3f5a6b','#6b6f2e']));
        else if(r<.42)add('tank',150,pick(['#1f2124','#2a2c2f','#d8d8d4']));
        else if(r<.58)add('hopper',140,pick(['#8a8d8f','#6f7a85','#b4a27a']));
        else if(r<.8)add('stack',190,'#3a3d40',{boxes:[pick(['#c0392b','#1f6fb2','#2e8b57','#d68910','#7d3c98','#5d6d7e']),pick(['#c0392b','#1f6fb2','#2e8b57','#d68910','#7d3c98','#5d6d7e'])]});
        else if(r<.9)add('autorack',260,'#c9cbcf');
        else add('flat',170,'#5b5148',{load:'#c79a5b'});
      }
      name=kind==='coal'?'Coal unit train':'Freight train';max=kind==='coal'?170:rnd(190,235);
    }else if(kind==='passenger'){
      add('diesel',210,'#c9ced3',{trim:'#1c4f9c',loco:true,nose:true});
      for(let i=0,n=Math.floor(rnd(4,10));i<n;i++)add('coach',260,'#c5cacf',{trim:'#1c4f9c',windows:true});
      name='Long-distance passenger';max=340;
    }else{
      add('diesel',200,'#3d4a5a',{trim:'#e2b42b',loco:true});
      for(let i=0,n=Math.floor(rnd(3,7));i<n;i++)add('coach',260,'#b9bfc4',{trim:'#3d4a5a',windows:true,bilevel:true});
      add('coach',260,'#b9bfc4',{trim:'#e2b42b',windows:true,bilevel:true,cab:true});
      name='Commuter train';max=290;
    }
  }else{
    kind=pick(['highspeed','regional','regional','intercity','freight','freight']);
    if(kind==='highspeed'){
      add('power',200,'#f4f4f4',{trim:'#d4252c',loco:true,nose:true,pantograph:true});
      for(let i=0,n=Math.floor(rnd(6,13));i<n;i++)add('coach',250,'#f1f1f1',{trim:'#d4252c',windows:true});
      add('power',200,'#f4f4f4',{trim:'#d4252c',loco:true,nose:true,pantograph:true});
      name='High-speed train';max=rnd(480,560);
    }else if(kind==='regional'){
      const [body,trim]=pick([['#d22b2b','#f4f4f4'],['#2f7d3a','#f2d33a'],['#1d5fa8','#f4f4f4'],['#f2c600','#2b2b2b']]);
      const n=Math.floor(rnd(3,7));
      for(let i=0;i<n;i++)add('emu',240,body,{trim,windows:true,nose:i===0||i===n-1,cab:i===n-1,pantograph:i===1});
      name='Regional train';max=rnd(270,320);
    }else if(kind==='intercity'){
      add('electric',190,'#1d4f91',{trim:'#f4f4f4',loco:true,pantograph:true});
      for(let i=0,n=Math.floor(rnd(6,11));i<n;i++)add('coach',260,'#f2f2f2',{trim:'#1d4f91',windows:true});
      name='Intercity train';max=rnd(350,400);
    }else{
      add('electric',190,pick(['#c8282e','#1f5fa6','#3b7d3f','#e2a11b']),{trim:'#f4f4f4',loco:true,pantograph:true});
      for(let i=0,n=Math.floor(rnd(10,25));i<n;i++){
        const r=Math.random();
        if(r<.3)add('boxcar',150,pick(['#6b3a2a','#4e5b3a','#7a2f2f']));
        else if(r<.5)add('tank',140,pick(['#2a2c2f','#d8d8d4','#9aa3a8']));
        else if(r<.75)add('stack',180,'#3a3d40',{boxes:[pick(['#c0392b','#1f6fb2','#2e8b57','#d68910']),pick(['#5d6d7e','#7d3c98','#c0392b','#1f6fb2'])],single:true});
        else add('hopper',130,pick(['#7c7f82','#5b4a3c']),{load:'#3d3326'});
      }
      name='Freight train';max=rnd(200,240);
    }
  }
  const total=()=>cars.reduce((s,c)=>s+c.len,0)+RAIL_GAP*(cars.length-1);
  while(total()>maxLen&&cars.length>2){
    const last=cars.length-1,idx=cars[last].loco||cars[last].cab?last-1:last;
    if(cars[idx].loco&&cars.filter(c=>c.loco).length<=1)break;
    cars.splice(idx,1);
  }
  return {name,cars,max,length:total()};
}
function trackFor(rail,dir,near=0){
  const dirs=TRACK_DIRS[rail.tracks]||[0];
  const ok=dirs.map((d,i)=>i).filter(i=>dirs[i]===dir||dirs[i]===0);
  const list=ok.length?ok:dirs.map((d,i)=>i);
  return list.sort((a,b)=>Math.abs(a-near)-Math.abs(b-near))[0];
}
function connections(rail,end){
  const p=end?rail.points.at(-1):rail.points[0],out=[];
  for(const o of state.rails){
    if(o===rail)continue;
    if(distance(o.points[0],p)<25)out.push({rail:o,end:0});
    else if(distance(o.points.at(-1),p)<25)out.push({rail:o,end:1});
  }
  return out;
}
function pushTrail(t){
  const p=railAt(t.rail,t.along),last=t.trail.at(-1);
  t.dist+=last?Math.hypot(p.x-last.x,p.y-last.y):0;
  t.trail.push({x:p.x,y:p.y,nx:p.nx,ny:p.ny,k:t.k,rail:t.rail,along:t.along,dir:t.dir,d:t.dist});
}
// A point on the train's path `s` world units behind the head, shifted onto its track.
function trainPoint(t,s){
  const tr=t.trail,target=t.dist-s;
  let lo=0,hi=tr.length-1;
  if(target<=tr[0].d)hi=0;
  else{while(hi-lo>1){const m=(lo+hi)>>1;if(tr[m].d<=target)lo=m;else hi=m;}}
  const a=tr[lo],b=tr[hi],span=(b.d-a.d)||1,f=clamp((target-a.d)/span,0,1);
  const k=a.k+(b.k-a.k)*f,nx=a.nx+(b.nx-a.nx)*f,ny=a.ny+(b.ny-a.ny)*f,off=k*trackSpacingPx()/scale();
  return {x:a.x+(b.x-a.x)*f+nx*off,y:a.y+(b.y-a.y)*f+ny*off};
}
function trainSegments(t){
  const segs=[];let s=0;
  for(const car of t.cars){segs.push([trainPoint(t,s),trainPoint(t,s+car.len),car]);s+=car.len+RAIL_GAP;}
  return segs;
}
function railTarget(rail){
  const dens=$('rail-traffic')?.value||'Normal',len=railData(rail).len;
  if(dens==='Off'||len<1200)return 0;
  if(rail.tracks===1||dens==='Light')return 1;
  return dens==='Busy'?rail.tracks*clamp(Math.round(len/6000),1,2):rail.tracks;
}
function spawnTrain(rail){
  const info=railData(rail),len=info.len,dirs=TRACK_DIRS[rail.tracks]||[0];
  const counts=dirs.map((d,i)=>railTrains.filter(t=>t.rail===rail&&t.track===i).length);
  const track=counts.indexOf(Math.min(...counts));
  if(rail.tracks===1&&counts[0]>0)return false;
  const dir=dirs[track]||(Math.random()<.5?1:-1);
  const c=consist(trainStyle,len*.6);
  if(c.length>len*.8)return false;
  const head=dir>0?rnd(c.length+20,len-20):rnd(20,len-c.length-20);
  if(!(head>0&&head<len))return false;
  const t={rail,along:head,dir,track,k:trackK(rail,track),v:c.max*.5,...c,style:trainStyle,trail:[],dist:0,state:'run',hornAt:0,id:Math.random()};
  for(let s=c.length+80;s>0;s-=20){t.along=clamp(head-dir*s,0,len);pushTrail(t);}
  t.along=head;pushTrail(t);
  for(const o of railTrains){
    if(o.track!==track||!o.trail.some(p=>p.rail===rail))continue;
    const a=trainPoint(o,0),b=trainPoint(o,o.length);
    if(t.trail.some(p=>Math.min(distance(p,a),distance(p,b))<900||project(p,a,b).distance<60))return false;
  }
  railTrains.push(t);
  return true;
}
function reverseTrain(t,now){
  const target=t.dist-t.length;
  let idx=0;while(idx<t.trail.length-1&&t.trail[idx+1].d<=target)idx++;
  const kept=t.trail.slice(idx).reverse(),tail=kept[0];
  t.rail=tail.rail;t.along=tail.along;t.dir=-tail.dir;
  t.track=trackFor(t.rail,t.dir,t.track);
  t.trail=[];t.dist=0;
  for(const p of kept){const last=t.trail.at(-1);t.dist+=last?Math.hypot(p.x-last.x,p.y-last.y):0;t.trail.push({...p,dir:-p.dir,d:t.dist});}
  t.cars.reverse();t.state='run';t.v=0;t.blockedSince=null;t.dwellUntil=0;
}
function trainHeading(t){
  const a=trainPoint(t,0),b=trainPoint(t,Math.min(60,t.length));
  const dx=a.x-b.x,dy=a.y-b.y,l=Math.hypot(dx,dy)||1;
  return {head:a,hx:dx/l,hy:dy/l};
}
function obstacleAhead(t){
  const {head,hx,hy}=trainHeading(t),k=scale();
  const look=Math.max(900,t.v*t.v/(2*BRAKE)+500),half=trainHalfPx()/k;
  let best=null;
  const consider=(p,kind,reach)=>{
    const vx=p.x-head.x,vy=p.y-head.y;
    if(Math.abs(vx)>look+200||Math.abs(vy)>look+200)return;
    const along=vx*hx+vy*hy;
    if(along<=0||along>look)return;
    if(Math.abs(-vx*hy+vy*hx)>reach)return;
    if(!best||along<best.dist)best={dist:along,kind,other:null};
  };
  for(const o of railTrains){
    if(o===t)continue;
    const before=best;
    for(const [a,b] of o.segs||trainSegments(o)){consider(a,'train',half*2.2);consider(b,'train',half*2.2);}
    if(best!==before&&best.kind==='train')best.other=o;
  }
  const veh=(7*lotU())/k;
  if(state.drive&&!V3.f)consider(carPose(state.drive).point,'car',half+veh);
  for(const car of traffic)if(car.point&&!car.crash)consider(car.point,'car',half+veh*.8);
  for(const w of state.wrecks)if(!w.deck)consider(w,'car',half+veh);
  return best;
}
function trainHorn(t,now,pattern){
  const gap=pattern==='urgent'?2200:7000;
  if(!V3.soundOn||now-(t.hornAt||0)<gap)return;
  const p=screen(trainPoint(t,0));
  if(p.x<-40||p.y<-40||p.x>view.w+40||p.y>view.h+40)return;
  t.hornAt=now;
  try{
    const c=V3.ac||(V3.ac=new (window.AudioContext||window.webkitAudioContext)());
    if(c.state==='suspended')c.resume();
    const tones=t.style==='American'?[311,370,415,466,554]:[370,466];
    const beats=pattern==='crossing'&&t.style==='American'?[[0,.9],[1.05,.9],[2.1,.35],[2.6,1.2]]:t.style==='American'?[[0,1.1]]:[[0,.45],[.5,.5]];
    beats.forEach(([start,len],i)=>{
      const at=c.currentTime+start,g=c.createGain();
      g.gain.setValueAtTime(0,at);g.gain.linearRampToValueAtTime(.06,at+.05);g.gain.setValueAtTime(.06,at+len-.08);g.gain.linearRampToValueAtTime(0,at+len);
      g.connect(snd.master||c.destination);
      const set=t.style==='American'?tones:[tones[i%2]];
      for(const hz of set){const o=c.createOscillator();o.type='sawtooth';o.frequency.value=hz;o.connect(g);o.start(at);o.stop(at+len);}
    });
  }catch(e){/* audio unavailable */}
}
function stepTrain(t,dt,now){
  if(t.state==='dwell'){if(now>=t.dwellUntil)reverseTrain(t,now);else return;}
  let info=railData(t.rail);
  let target=t.max*(GAUGES[t.rail.gauge]?.speed??1);
  const remain=t.dir>0?info.len-t.along:t.along;
  if(!connections(t.rail,t.dir>0?1:0).length)target=Math.min(target,Math.sqrt(2*BRAKE*Math.max(0,remain-30))+4);
  // obstacle scans are the costly part, so each train looks ahead every third tick
  if(railTick%3===0||!('obs' in t))t.obs=obstacleAhead(t);
  const obs=t.obs;
  let brake=BRAKE;
  if(obs){
    if(obs.kind==='train'){
      target=Math.min(target,Math.sqrt(2*BRAKE*Math.max(0,obs.dist-300)));
      if(t.v<2){
        t.blockedSince??=now;
        // two trains nose to nose on one track: the one that waited longest backs off
        if(now-t.blockedSince>8000&&obs.other){const o=trainHeading(obs.other),me=trainHeading(t);if(o.hx*me.hx+o.hy*me.hy<0){t.state='dwell';t.dwellUntil=now+1500;t.blockedSince=null;}}
      }
    }else{
      target=Math.min(target,Math.sqrt(2*EMERGENCY*Math.max(0,obs.dist-40)));
      brake=EMERGENCY;trainHorn(t,now,'urgent');
    }
  }else t.blockedSince=null;
  if(t.style==='American'){
    for(const c of railCross)if(c.rail===t.rail){
      const ahead=(c.railAlong-t.along)*t.dir;
      if(ahead>0&&ahead<Math.max(500,t.v*5)&&t.hornCross!==c){t.hornCross=c;t.hornAt=0;trainHorn(t,now,'crossing');}
    }
  }
  t.v=t.v<target?Math.min(target,t.v+ACCEL*dt):Math.max(target,t.v-brake*dt);
  const move=t.v*dt;
  t.along+=t.dir*move;
  let guard=0;
  while((t.along>info.len||t.along<0)&&guard++<4){
    const atEnd=t.along>info.len,over=atEnd?t.along-info.len:-t.along,conn=connections(t.rail,atEnd?1:0);
    if(conn.length){
      const next=pick(conn),len2=railData(next.rail).len;
      t.rail=next.rail;t.dir=next.end===0?1:-1;t.along=next.end===0?over:len2-over;
      t.track=trackFor(t.rail,t.dir,t.track);info=railData(t.rail);
    }else{
      t.along=clamp(t.along,0,info.len);t.v=0;t.state='dwell';t.dwellUntil=now+5000;break;
    }
  }
  const kT=trackK(t.rail,t.track);
  t.k+=clamp(kT-t.k,-dt*.6,dt*.6);
  if(move>0)pushTrail(t);
  while(t.trail.length>2&&t.trail[1].d<t.dist-t.length-300)t.trail.shift();
}
function trainHits(t,now){
  if(t.v<6)return;
  const k=scale(),half=trainHalfPx()/k,veh=(7*lotU())/k;
  const segs=t.segs||trainSegments(t);
  const box=lineBox(segs.flatMap(s=>[s[0],s[1]]),half+veh*2);
  const hit=p=>inBox(p,box)&&segs.some(([a,b])=>project(p,a,b).distance<half+veh);
  if(state.drive&&!V3.f&&!vehicleLocked){
    const pose=carPose(state.drive);
    if(pose?.point&&hit(pose.point)){
      leaveWreck(pose.point,pose.angle,`Hit by a ${t.name.toLowerCase()} at ${speedLabel(t.v)}. Your vehicle is wrecked. Choose another vehicle to drive again.`);
      trainHorn(t,now,'urgent');t.v=Math.max(0,t.v*.85);
    }
  }
  for(const car of traffic)if(car.point&&!car.crash&&hit(car.point)){crashTraffic(car);trainHorn(t,now,'urgent');}
}
V3.drawTrains=function(){
  if(!railTrains.length)return;
  const lw=laneWidth(),u=lw/18,wpx=Math.max(2.6,lw*.72),now=performance.now();
  for(const t of railTrains){
    const segs=trainSegments(t);
    segs.forEach(([a,b,car],i)=>{
      const pa=screen(a),pb=screen(b);
      if(Math.max(pa.x,pb.x)<-40||Math.max(pa.y,pb.y)<-40||Math.min(pa.x,pb.x)>view.w+40||Math.min(pa.y,pb.y)>view.h+40)return;
      const L=Math.hypot(pa.x-pb.x,pa.y-pb.y);
      ctx.save();ctx.translate((pa.x+pb.x)/2,(pa.y+pb.y)/2);ctx.rotate(Math.atan2(pa.y-pb.y,pa.x-pb.x));
      drawRailcar(car,L,wpx,u,i===0,i===segs.length-1,t.v>1,now);
      ctx.restore();
    });
  }
  if(state.hover){
    for(const t of railTrains){
      const head=screen(trainPoint(t,0));
      if(distance(head,state.hover)<40){mapLabel(`${t.name} · ${t.cars.length} cars · ${speedLabel(t.v)}`,{x:head.x,y:head.y-18},'#203431');break;}
    }
  }
};
function drawRailcar(car,L,w,u,lead,last,moving,now){
  const h=w/2,x0=-L/2;
  ctx.fillStyle='rgba(10,20,15,.25)';ctx.fillRect(x0+1,-h+1.5,L,w);
  if(car.type==='tank'){
    ctx.fillStyle=car.color;ctx.beginPath();ctx.roundRect?ctx.roundRect(x0,-h*.85,L,h*1.7,h*.85):ctx.rect(x0,-h*.85,L,h*1.7);ctx.fill();
    ctx.fillStyle='#ffffff22';ctx.fillRect(x0+2,-h*.5,L-4,h*.3);
  }else if(car.type==='stack'){
    ctx.fillStyle=car.color;ctx.fillRect(x0,-h*.8,L,h*1.6);
    const boxes=car.single?[car.boxes[0]]:car.boxes,bl=(L-3)/boxes.length;
    boxes.forEach((col,i)=>{ctx.fillStyle=col;ctx.fillRect(x0+1.5+i*bl,-h*.95,bl-1,h*1.9);ctx.fillStyle='#00000022';ctx.fillRect(x0+1.5+i*bl,-h*.95,bl-1,h*.25);});
  }else if(car.type==='flat'){
    ctx.fillStyle=car.color;ctx.fillRect(x0,-h*.7,L,h*1.4);
    ctx.fillStyle=car.load;ctx.fillRect(x0+L*.1,-h*.6,L*.8,h*1.2);ctx.fillStyle='#8b6a3e';for(let i=1;i<4;i++)ctx.fillRect(x0+L*.1+i*L*.2,-h*.6,1,h*1.2);
  }else{
    ctx.fillStyle=car.color;ctx.fillRect(x0,-h,L,w);
    ctx.strokeStyle='#1d2224';ctx.lineWidth=Math.max(.5,.7*u);ctx.strokeRect(x0,-h,L,w);
    if(car.type==='hopper'){
      ctx.fillStyle=car.load||'#00000044';
      for(let i=0;i<3;i++)ctx.fillRect(x0+L*(.08+i*.31),-h*.7,L*.25,h*1.4);
    }else if(car.type==='boxcar'||car.type==='autorack'){
      ctx.fillStyle='#00000026';
      const ribs=car.type==='autorack'?10:6;for(let i=1;i<ribs;i++)ctx.fillRect(x0+i*L/ribs,-h,Math.max(.6,.5*u),w);
    }
    if(car.trim){ctx.fillStyle=car.trim;ctx.fillRect(x0,-h*.18,L,h*.36);}
    if(car.windows&&L>16){
      ctx.fillStyle='#2b3b48';const n=Math.max(2,Math.floor(L/(6*Math.max(.5,u))));
      for(let i=0;i<n;i++){const x=x0+L*(i+.3)/n;ctx.fillRect(x,-h*.92,L/n*.5,h*.22);ctx.fillRect(x,h*.7,L/n*.5,h*.22);}
      if(car.bilevel){ctx.fillStyle='#ffffff30';ctx.fillRect(x0+2,-h*.45,L-4,h*.18);}
    }
    if(car.type==='diesel'){
      ctx.fillStyle='#00000030';ctx.fillRect(x0+L*.08,-h*.55,L*.55,h*1.1);
      ctx.fillStyle='#2b2f33';for(let i=0;i<3;i++)circle({x:x0+L*(.2+i*.17),y:0},Math.max(.8,h*.22),'#2b2f33');
      ctx.fillStyle='#22333d';ctx.fillRect(x0+L*.72,-h*.75,L*.14,h*1.5);
    }
    if(car.pantograph&&L>10){
      ctx.strokeStyle='#2a2a2a';ctx.lineWidth=Math.max(.6,.7*u);
      ctx.beginPath();ctx.moveTo(x0+L*.35,-h*.5);ctx.lineTo(x0+L*.45,h*.5);ctx.lineTo(x0+L*.55,-h*.5);ctx.lineTo(x0+L*.65,h*.5);ctx.stroke();
    }
    if(car.nose&&(lead||last)){
      // tapered cab end
      const front=lead?L/2:-L/2,dir=lead?1:-1;
      ctx.fillStyle=car.color;ctx.beginPath();ctx.moveTo(front,-h);ctx.lineTo(front+dir*h*.9,-h*.45);ctx.lineTo(front+dir*h*.9,h*.45);ctx.lineTo(front,h);ctx.closePath();ctx.fill();
      ctx.fillStyle='#1f2a33';ctx.fillRect(front-(lead?h*.5:-h*.1),-h*.6,h*.4,h*1.2);
    }
  }
  if(lead){
    const fx=L/2+(car.nose?h*.9:0);
    circle({x:fx,y:-h*.45},Math.max(.8,1.1*u),moving?'#fff6bb':'#c8c2a0');circle({x:fx,y:h*.45},Math.max(.8,1.1*u),moving?'#fff6bb':'#c8c2a0');
    if(moving&&u>.5){ctx.fillStyle='#fff6bb22';ctx.beginPath();ctx.moveTo(fx,-h*.6);ctx.lineTo(fx+28*u,-h*2.2);ctx.lineTo(fx+28*u,h*2.2);ctx.lineTo(fx,h*.6);ctx.fill();}
  }
  if(last){const bx=-L/2-(car.nose?h*.9:0);circle({x:bx,y:0},Math.max(.8,1*u),'#ff3b2f');}
}
setInterval(()=>{
  if(V3.paused)return;
  const now=performance.now(),dt=.033;
  refreshCrossings(now);
  railTrains=railTrains.filter(t=>t.trail.every(p=>state.rails.includes(p.rail)));
  if(($('rail-traffic')?.value||'Normal')==='Off')railTrains=[];
  if(now>=railSpawnAt&&railTrains.length<30){
    railSpawnAt=now+1200;
    for(const rail of state.rails){
      if(railTrains.filter(t=>t.rail===rail).length<railTarget(rail)&&spawnTrain(rail))break;
    }
  }
  railTick++;
  for(const t of railTrains)t.segs=trainSegments(t);
  for(const t of railTrains)stepTrain(t,dt,now);
  for(const t of railTrains)t.segs=trainSegments(t);
  for(const t of railTrains)trainHits(t,now);
  for(const c of railCross){
    let near=false;
    for(const t of railTrains){
      if(t.rail===c.rail){const ahead=(c.railAlong-t.along)*t.dir;if(ahead>=-60&&ahead<Math.max(700,t.v*7)){near=true;break;}}
      const roadHalf=c.line.kind.lanes*laneWidth(c.line.kind)/2/scale()+160;
      const segs=t.segs||trainSegments(t);
      if(segs.some(([a,b])=>project(c.point,a,b).distance<roadHalf)){near=true;break;}
      // a train about to come off a connected line onto this one
      const remain=t.dir>0?railData(t.rail).len-t.along:t.along;
      if(connections(t.rail,t.dir>0?1:0).some(n=>n.rail===c.rail&&(n.end===0?c.railAlong:railData(c.rail).len-c.railAlong)+remain<Math.max(700,t.v*7))){near=true;break;}
    }
    if(near&&!c.active){c.active=true;c.since=now;}
    else if(!near&&c.active)c.active=false;
    const lower=trainStyle==='American'?2500:1500,want=c.active&&now-c.since>lower?1:0;
    c.gate=clamp(c.gate+(want?dt/2.5:-dt/2),0,1);
  }
},33);

/* ---------- Railway controls ---------- */
const RAIL_HELP={
  European:'European trains: electric high-speed, intercity and regional passenger trains, plus shorter freight trains with one electric locomotive. Railways get overhead wires on masts. Level crossings get a red-and-white St Andrew\u2019s cross, alternating red lights and half barriers that drop about 1.5 seconds after the lights start.',
  American:'American trains: diesel freight with two to four locomotives pulling long strings of boxcars, tank cars, hoppers, autoracks and double-stack containers, long coal trains, plus long-distance and commuter passenger trains. No overhead wires. Level crossings get white crossbucks, flashing red lights and gates that drop after about 2.5 seconds, and engineers sound the horn (long, long, short, long) before every crossing.'
};
function setTrainStyle(style){
  trainStyle=style;
  $('rail-eu').setAttribute('aria-pressed',style==='European');
  $('rail-us').setAttribute('aria-pressed',style==='American');
  railTrains=[];
  status(`${style} trains selected. New trains are on their way.`);
  repaint();
}
function showRailHelp(style){
  const box=$('rail-help');
  const same=!box.hidden&&box.dataset.style===style;
  box.hidden=same;box.dataset.style=style;box.textContent=RAIL_HELP[style];
}
function wireRailControls(){
  if(!$('rail-build')||$('rail-build').dataset.wired)return;
  $('rail-build').dataset.wired='1';
  $('rail-gauge').replaceChildren(...Object.keys(GAUGES).map(name=>new Option(name,name)));
  $('rail-build').onclick=()=>{railBuild.controls=[];$('rail-finish').disabled=true;setMode('rail');};
  $('rail-finish').onclick=finishRail;
  $('rail-eu').onclick=()=>setTrainStyle('European');
  $('rail-us').onclick=()=>setTrainStyle('American');
  $('rail-eu-help').onclick=()=>showRailHelp('European');
  $('rail-us-help').onclick=()=>showRailHelp('American');
  $('rail-traffic').onchange=()=>{if($('rail-traffic').value==='Off')railTrains=[];status(`Trains: ${$('rail-traffic').value}.`);};
}
window.addEventListener('DOMContentLoaded',wireRailControls);
if(document.readyState!=='loading')wireRailControls();
window.addEventListener('keydown',e=>{
  if(state.mode!=='rail'||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return;
  if(e.key==='Enter'){e.preventDefault();e.stopImmediatePropagation();finishRail();}
  else if(e.key==='Escape'&&railBuild.controls.length){e.preventDefault();e.stopImmediatePropagation();railBuild.controls=[];$('rail-finish').disabled=true;status('Railway cancelled.');repaint();}
},true);
V3.resetRail=function(){railTrains=[];railCross=[];crossByLine=new Map();crossSig='';railBuild.controls=[];V3.responders=[];};

/* ---------- Save and load for railways and lots ---------- */
const baseSave=V3.saveState,baseLoad=V3.loadState;
V3.saveState=function(){
  const data=baseSave();
  data.rails=state.rails.map(r=>({controls:r.controls,gauge:r.gauge,tracks:r.tracks}));
  data.lots=state.lots.map(({type,x,y,nx,ny,half,count})=>({type,x,y,nx,ny,half,count:count||0}));
  data.lotOptOut={...state.lotOptOut};data.trainStyle=trainStyle;data.trainTraffic=$('rail-traffic')?.value;
  return data;
};
V3.loadState=function(data){
  baseLoad(data);
  V3.resetRail();
  const ok=p=>p&&Number.isFinite(p.x)&&Number.isFinite(p.y)&&p.x>=0&&p.x<=W&&p.y>=0&&p.y<=H;
  state.rails=(Array.isArray(data?.rails)?data.rails:[]).filter(r=>Array.isArray(r?.controls)&&r.controls.length>=2&&r.controls.every(ok)&&GAUGES[r.gauge]&&[1,2,3,4].includes(r.tracks))
    .map(r=>({controls:r.controls.map(p=>({x:p.x,y:p.y})),points:curve(r.controls.map(p=>({x:p.x,y:p.y}))),gauge:r.gauge,tracks:r.tracks}));
  state.lots=(Array.isArray(data?.lots)?data.lots:[]).filter(l=>l&&LOT_TYPES[l.type]&&ok(l)&&Number.isFinite(l.nx)&&Number.isFinite(l.ny)&&Number.isFinite(l.half))
    .map(l=>({type:l.type,x:l.x,y:l.y,nx:l.nx,ny:l.ny,half:clamp(l.half,0,8),count:clamp(Math.floor(Number(l.count)||0),0,1e6)}));
  const opt=data?.lotOptOut||{};state.lotOptOut={};
  for(const type of Object.keys(LOT_TYPES))if(Number.isInteger(opt[type])&&opt[type]>0)state.lotOptOut[type]=Math.min(opt[type],10);
  if(['European','American'].includes(data?.trainStyle))setTrainStyle(data.trainStyle);
  if(['Off','Light','Normal','Busy'].includes(data?.trainTraffic)&&$('rail-traffic'))$('rail-traffic').value=data.trainTraffic;
};
V3.railDebug=()=>({trains:railTrains.map(t=>({name:t.name,cars:t.cars.length,v:Math.round(t.v),along:Math.round(t.along),dir:t.dir,state:t.state,rail:state.rails.indexOf(t.rail)})),cross:railCross.map(c=>({active:c.active,gate:+c.gate.toFixed(2),along:Math.round(c.railAlong)}))});
/* ---------- Generate map: terrain, cities, roads, bridges and railways in one go ---------- */
const GEN_NAMES=['Ashford','Briar Glen','Calder','Dunmore','Elmstead','Fairhaven','Glenrock','Harlow','Ironbridge','Juniper','Kingsport','Larkspur','Millbrook','Northgate','Oakridge','Pinecrest','Queensbury','Redwater','Stonehill','Thornbury','Upton','Valewood','Westfield','Yarrow','Alder Bay','Brookside','Copperton','Driftwood'];
const genKind=(category,name,want=2)=>{
  const list=TYPES[category].filter(t=>t[0]===name),[n,lanes,rate,color]=list.find(t=>t[1]===want)||list[0]||TYPES[category].find(t=>t[0]!=='Tunnel');
  return {category,name:n,lanes,rate,color,laneScale:1,label:lanes?`${n} · ${lanes} ${lanes===1?'lane':'lanes'}`:n};
};
function genPath(a,b,bend){
  const mid={x:(a.x+b.x)/2,y:(a.y+b.y)/2},len=distance(a,b),nx=-(b.y-a.y)/(len||1),ny=(b.x-a.x)/(len||1),off=(Math.random()-.5)*len*bend;
  return curve([a,worldPoint(mid.x+nx*off,mid.y+ny*off),b]);
}
// Split a road path into land roads and bridges over water.
// Split a road path into land roads, bridges over water and (on detailed maps) tunnels through mountains.
function genRoad(points,kind,lines,tunnels=false){
  const what=p=>wet(p)?'water':tunnels&&[7,8].includes(terrainAt(state.map,p))?'rock':'land';
  const runs=[];let cur=[points[0]],type=what(points[0]);
  for(let i=1;i<points.length;i++){
    const t=what(points[i]);
    if(t!==type){cur.push(points[i]);runs.push({type,pts:cur});cur=[points[i-1],points[i]];type=t;}
    else cur.push(points[i]);
  }
  runs.push({type,pts:cur});
  for(const run of runs){
    const pts=run.pts;
    if(pts.length<2||polyLength(pts)<2)continue;
    if(run.type==='water'){
      const a=pts[0],b=pts.at(-1);
      if(distance(a,b)>2600)return false;
      lines.push({kind:genKind('Bridges','Beam',kind.lanes>=4?4:2),controls:[a,b],points:[a,b]});
    }else{
      const k=run.type==='rock'&&polyLength(pts)>250?genKind(kind.category,'Tunnel',kind.lanes>=4?4:2):kind;
      lines.push({kind:k,controls:pts.filter((p,i)=>i===0||i===pts.length-1||i%10===0),points:pts.slice()});
    }
  }
  return true;
}
const NAME_A=['Ash','Bel','Cedar','Dun','East','Fair','Glen','High','Iron','King','Lake','Mill','North','Oak','Pine','Red','Stone','West','Wood','Elm','Fox','Gold','Silver','River','Brook','Clay','Deer','Frost','Hazel','Maple','Raven','South','Thorn','Willow'];
const NAME_B=['ford','ton','field','bury','dale','wick','haven','port','ville','mouth','ridge','brook','stead','gate','moor','hill','worth','by','crest','fall'];
function townName(used){
  for(let i=0;i<200;i++){const n=pick(NAME_A)+pick(NAME_B);if(!used.has(n)){used.add(n);return n;}}
  return 'Town '+(used.size+1);
}
// Map detail 1 (basic, easy) to 10 (super super complex).
const DETAIL={
  towns:[2,4,7,10,15,22,32,46,70,110],
  gap:[5400,4600,3900,3300,2800,2400,2100,1850,1650,1450],
  extra:[0,0,.3,.5,.7,1,1.4,2,2.6,3],
  arms:[0,1,1,2,2,3,3,4,4,5],
  grid:[0,0,0,0,0,1,1,2,2,3],
  ring:[0,0,0,0,0,0,1,1,2,2],
  back:[0,0,0,0,.2,.35,.5,.6,.7,.8],
  lanes:[2,2,4,4,4,4,6,6,8,8],
  railLines:[0,0,1,1,2,2,3,4,5,6],
  stops:[0,0,2,3,3,4,5,6,7,8],
  country:[0,0,0,0,0,0,6000,4200,3000,1900]
};
function generateWorld(){
  if(!newMap(true))return;
  const detail=clamp(Math.round(Number($('gen-detail')?.value)||5),1,10),L=k=>DETAIL[k][detail-1];
  const want=L('towns')+Math.floor(Math.random()*2),gap=L('gap'),used=new Set(),cities=[];
  for(let tries=0;tries<30000&&cities.length<want;tries++){
    const p={x:1200+Math.random()*(W-2400),y:1200+Math.random()*(H-2400)};
    if(wet(p)||[7,8].includes(terrainAt(state.map,p)))continue;
    if(cities.some(c=>distance(c,p)<gap))continue;
    const n=cities.length,radius=n<Math.max(1,Math.round(want*.12))?18:n<Math.round(want*.4)?9:6;
    cities.push({x:Math.round(p.x),y:Math.round(p.y),radius,name:townName(used)});
  }
  if(cities.length<2){status('This terrain has too little dry land. Press Generate map again.');return;}
  const lines=[],tunnels=detail>=4,edgeKey=(a,b)=>[cities.indexOf(a),cities.indexOf(b)].sort((x,y)=>x-y).join('-'),edges=new Map();
  // spanning tree so every town is reachable
  const linked=[cities[0]];
  while(linked.length<cities.length){
    let best=null;
    for(const a of linked)for(const b of cities)if(!linked.includes(b)){const d=distance(a,b);if(!best||d<best.d)best={a,b,d};}
    linked.push(best.b);edges.set(edgeKey(best.a,best.b),best);
  }
  // extra links: on complex maps every town joins several neighbours
  for(const a of cities){
    const near=cities.filter(b=>b!==a).sort((p,q)=>distance(a,p)-distance(a,q));
    let extra=L('extra');
    for(let i=1;i<near.length&&extra>0;i++,extra--){
      if(extra<1&&Math.random()>extra)break;
      const k=edgeKey(a,near[i]);
      if(!edges.has(k)&&distance(a,near[i])<gap*2.6)edges.set(k,{a,b:near[i],d:distance(a,near[i])});
    }
  }
  for(const e of edges.values()){
    const big=e.a.radius>=9&&e.b.radius>=9,major=e.a.radius>=18||e.b.radius>=18;
    const kind=detail<=2?genKind('Secondary','Road'):major&&big?genKind('Primary','Highway',L('lanes')):big?genKind('Primary','Highway',4):genKind('Secondary','Road');
    genRoad(genPath(e.a,e.b,detail>=7?.3:.22),kind,lines,tunnels);
  }
  for(const c of cities){
    // streets radiating from each town
    const arms=Math.min(8,L('arms')+(c.radius>=18?1:0)),spin=Math.random()*Math.PI;
    for(let i=0;i<arms;i++){
      const ang=spin+i*Math.PI*2/arms,end=worldPoint(c.x+Math.cos(ang)*c.radius*55,c.y+Math.sin(ang)*c.radius*55);
      if(!wet(end))genRoad(genPath(c,end,.15),genKind('Tertiary','Paved road',2),lines,tunnels);
    }
    // street grid
    const g=c.radius>=9?L('grid'):Math.max(0,L('grid')-2);
    if(c.radius<9&&arms>3&&detail>=9&&Math.random()<.5)continue;
    if(g){
      const r=c.radius*48;
      for(let i=1;i<=g;i++)for(const k of [-1,1]){
        const off=k*r*i/(g+1);
        for(const [a,b] of [[{x:c.x-r,y:c.y+off},{x:c.x+r,y:c.y+off}],[{x:c.x+off,y:c.y-r},{x:c.x+off,y:c.y+r}]]){
          const pa=worldPoint(a.x,a.y),pb=worldPoint(b.x,b.y);
          if(!wet(pa)&&!wet(pb))genRoad(curve([pa,pb]),genKind('Tertiary','Paved road',2),lines,tunnels);
        }
      }
    }
    // ring road round the bigger towns
    if(L('ring')&&c.radius>=(L('ring')>1?9:18)){
      const r=c.radius*62,pts=[];
      for(let i=0;i<=24;i++){const a=i/24*Math.PI*2;pts.push(worldPoint(c.x+Math.cos(a)*r,c.y+Math.sin(a)*r));}
      genRoad(pts,genKind('Secondary','Highway',2),lines,tunnels);
    }
  }
  // on the fullest maps, country roads cross the whole map in both directions
  const step=L('country');
  if(step){
    for(const horizontal of [true,false]){
      const span=horizontal?H:W,length=horizontal?W:H;
      for(let at=step*.6;at<span-step*.4;at+=step){
        const controls=[];
        for(let t=300;t<=length-300;t+=2600){
          const along=Math.min(t,length-300),wobble=(Math.random()-.5)*step*.35;
          controls.push(horizontal?worldPoint(along,at+wobble):worldPoint(at+wobble,along));
        }
        if(controls.length>=2)genRoad(curve(controls),genKind('Tertiary','Paved road',2),lines,tunnels);
      }
    }
  }
  // gravel back roads between neighbouring towns
  if(L('back'))for(const a of cities){
    const near=cities.filter(o=>o!==a).sort((p,q)=>distance(a,p)-distance(a,q));
    let n=L('back');
    for(let i=0;i<near.length&&n>0;i++,n--){
      if(n<1&&Math.random()>n)break;
      genRoad(genPath(a,near[i],.5),genKind('Tertiary','Gravel road',1),lines,tunnels);
    }
  }
  // railway lines between the larger towns, each with stations
  const rails=[],facilities=[],gauge=$('rail-gauge')?.value||'Standard (1435 mm)',servedByRail=new Set();
  for(let n=0;n<L('railLines');n++){
    let chain=[];
    for(let attempt=0;attempt<6&&chain.length<2;attempt++){
      const pool=cities.filter(c=>c.radius>=9&&!servedByRail.has(c));
      const start=pool.length?pick(pool):pick(cities),left=cities.filter(c=>c!==start&&(c.radius>=9||detail>=8||attempt>2));
      chain=[start];
      while(left.length&&chain.length<L('stops')){
        const last=chain.at(-1);left.sort((p,q)=>distance(last,p)-distance(last,q));
        const next=left.shift();if(distance(last,next)>gap*5)break;chain.push(next);
      }
    }
    if(chain.length<2)continue;
    const stations=chain.map(c=>{servedByRail.add(c);const ang=Math.random()*Math.PI*2;return worldPoint(c.x+Math.cos(ang)*700,c.y+Math.sin(ang)*700);});
    for(let i=0;i<stations.length-1;i++){
      const a=stations[i],b=stations[i+1],m={x:(a.x+b.x)/2,y:(a.y+b.y)/2},l=distance(a,b)||1,o=(Math.random()-.5)*l*.2;
      const controls=[a,worldPoint(m.x-(b.y-a.y)/l*o,m.y+(b.x-a.x)/l*o),b];
      const tracks=n===0?(detail>=9?4:detail>=7?3:2):Math.random()<.5?2:1;
      rails.push({controls,points:curve(controls),gauge,tracks});
    }
    for(const st of stations)if(!wet(st)&&!facilities.some(f=>distance(f,st)<300))facilities.push({x:st.x,y:st.y,name:'Train station',color:'#875329'});
  }
  for(const c of cities.filter(c=>c.radius>=18))facilities.push({x:c.x+250,y:c.y+250,name:'Repair shop',color:'#57645f'});
  state.cities=cities;state.lines=lines;state.rails=rails;state.facilities=facilities;state.lots=[];state.lotOptOut={};
  $('map-name').textContent=`Generated map · ${citySeed}`;
  lotCheckAt=0;updateTotals();fit();repaint();
  const tun=lines.filter(l=>l.kind.name==='Tunnel').length,br=lines.filter(l=>l.kind.category==='Bridges').length;
  status(`Detail ${detail}/10 · ${cities.length} towns, ${lines.length-tun-br} roads, ${br} bridges, ${tun} tunnels and ${rails.length} railway sections.${detail>=8?' Heads up: a map this big, especially with heavy traffic or busy trains, might slow down or heat up your computer.':''}`);
}
function wireGenerator(){
  const b=$('generate-world');
  if(!b||b.dataset.wired)return;
  b.dataset.wired='1';b.onclick=generateWorld;
  const slider=$('gen-detail'),out=$('gen-detail-out'),names=['','Basic (easy)','Simple','Light','Moderate','Medium','Fair amount','Complex','More complex','Even more complex','Super super complex'];
  const show=()=>{out.textContent=`${slider.value} · ${names[slider.value]}`;};
  try{const saved=localStorage.getItem('cedarmille-detail');if(saved)slider.value=saved;}catch{}
  slider.oninput=()=>{show();try{localStorage.setItem('cedarmille-detail',slider.value);}catch{}};show();
}
window.addEventListener('DOMContentLoaded',wireGenerator);
if(document.readyState!=='loading')wireGenerator();
/* ---------- Sound: engine, sirens, crossing bells, train rumble, horns and crashes ---------- */
V3.soundOn=(()=>{try{return localStorage.getItem('cedarmille-sound')!=='0';}catch{return true;}})();
const snd={ctx:null,master:null};
function audio(){
  if(!V3.soundOn)return null;
  try{
    const c=snd.ctx||(snd.ctx=V3.ac||(V3.ac=new (window.AudioContext||window.webkitAudioContext)()));
    if(c.state==='suspended')c.resume();
    if(!snd.master){
      snd.master=c.createGain();snd.master.gain.value=.9;snd.master.connect(c.destination);
      const noise=c.createBuffer(1,c.sampleRate*2,c.sampleRate),d=noise.getChannelData(0);
      for(let i=0;i<d.length;i++)d[i]=Math.random()*2-1;
      snd.noise=noise;
      const eng=c.createOscillator(),engF=c.createBiquadFilter(),engG=c.createGain();
      eng.type='sawtooth';eng.frequency.value=45;engF.type='lowpass';engF.frequency.value=380;engG.gain.value=0;
      eng.connect(engF);engF.connect(engG);engG.connect(snd.master);eng.start();
      const rum=c.createBufferSource(),rumF=c.createBiquadFilter(),rumG=c.createGain();
      rum.buffer=noise;rum.loop=true;rumF.type='lowpass';rumF.frequency.value=160;rumG.gain.value=0;
      rum.connect(rumF);rumF.connect(rumG);rumG.connect(snd.master);rum.start();
      const sir=c.createOscillator(),lfo=c.createOscillator(),lfoG=c.createGain(),sirG=c.createGain();
      sir.type='triangle';sir.frequency.value=900;lfo.frequency.value=.35;lfoG.gain.value=320;sirG.gain.value=0;
      lfo.connect(lfoG);lfoG.connect(sir.frequency);sir.connect(sirG);sirG.connect(snd.master);sir.start();lfo.start();
      Object.assign(snd,{eng,engG,rumG,rumF,sirG});
    }
    return c;
  }catch(e){return null;}
}
function blip(freq,len,type='sine',vol=.08){
  const c=audio();if(!c)return;
  const t=c.currentTime,o=c.createOscillator(),g=c.createGain();
  o.type=type;o.frequency.value=freq;g.gain.setValueAtTime(vol,t);g.gain.exponentialRampToValueAtTime(.0005,t+len);
  o.connect(g);g.connect(snd.master);o.start(t);o.stop(t+len);
}
function crashSound(){
  const c=audio();if(!c)return;
  const t=c.currentTime,s=c.createBufferSource(),f=c.createBiquadFilter(),g=c.createGain();
  s.buffer=snd.noise;f.type='lowpass';f.frequency.value=900;g.gain.setValueAtTime(.35,t);g.gain.exponentialRampToValueAtTime(.001,t+.7);
  s.connect(f);f.connect(g);g.connect(snd.master);s.start(t);s.stop(t+.8);
}
const onScreen=(p,m=40)=>p.x>-m&&p.y>-m&&p.x<view.w+m&&p.y<view.h+m;
let lastWrecks=0,bellAt=0;
setInterval(()=>{
  if(!snd.master)return;
  const c=snd.ctx,t=c.currentTime,set=(node,v)=>node.gain.setTargetAtTime(V3.soundOn&&!V3.paused?v:0,t,.12);
  const drive=state.drive,speed=Math.abs(drive?.speed||0);
  set(snd.engG,drive&&!V3.f?.05+Math.min(.07,speed/3000):0);
  snd.eng.frequency.setTargetAtTime(38+Math.min(150,speed*.22),t,.15);
  const center={x:view.w/2,y:view.h/2};let rumble=0;
  for(const tr of railTrains){
    const p=screen(trainPoint(tr,tr.length/2)),d=distance(p,center);
    if(d<view.w)rumble=Math.max(rumble,(1-d/view.w)*Math.min(1,tr.v/200));
  }
  set(snd.rumG,rumble*.22);
  const siren=V3.responders.some(r=>['drive','haul'].includes(r.phase)&&onScreen(screen(r)));
  set(snd.sirG,siren?.035:0);
  const now=performance.now();
  if(V3.soundOn&&!V3.paused&&now>=bellAt&&railCross.some(k=>k.active&&onScreen(screen(k.point)))){
    bellAt=now+(trainStyle==='American'?480:700);
    trainStyle==='American'?blip(1480,.25,'sine',.06):blip(880,.4,'triangle',.05);
  }
  if(state.wrecks.length>lastWrecks)crashSound();
  lastWrecks=state.wrecks.length;
},100);
function setSound(on){
  V3.soundOn=on;
  try{localStorage.setItem('cedarmille-sound',on?'1':'0');}catch{}
  const b=$('sound-toggle');
  if(b){b.textContent=on?'🔊 Sound on':'🔇 Sound off';b.setAttribute('aria-pressed',on);}
  if(on){audio();blip(660,.15);}
  else if(snd.ctx)snd.ctx.suspend?.();
  status(on?'Sound on: engine, sirens, crossing bells, trains, horns and crashes.':'Sound off.');
}
function wireSound(){
  const b=$('sound-toggle');
  if(!b||b.dataset.wired)return;
  b.dataset.wired='1';
  b.textContent=V3.soundOn?'🔊 Sound on':'🔇 Sound off';b.setAttribute('aria-pressed',V3.soundOn);
  b.onclick=()=>setSound(!V3.soundOn);
  // browsers only start audio after a click or key press
  const wake=()=>{if(V3.soundOn){audio();if(snd.ctx?.state==='suspended')snd.ctx.resume();}};
  window.addEventListener('pointerdown',wake);window.addEventListener('keydown',wake);
}
window.addEventListener('DOMContentLoaded',wireSound);
if(document.readyState!=='loading')wireSound();

/* ---------- Pause button, idle pause and background pause ---------- */
let lastInput=performance.now();
const veil=document.createElement('div');
veil.id='pause-veil';veil.hidden=true;veil.setAttribute('role','status');
veil.style.cssText='position:fixed;left:50%;top:55%;transform:translate(-50%,-50%);z-index:60;background:#14302cee;color:#fff;padding:18px 26px;border-radius:14px;font:600 18px system-ui,sans-serif;text-align:center;box-shadow:0 10px 30px #0006;max-width:90vw';
document.body.append(veil);
V3.pauseReason=null;
V3.setPause=function(on,reason='button'){
  setPaused(on);
  V3.pauseReason=on?reason:null;
  const b=$('pause-toggle');
  if(b){b.textContent=on?'▶ Resume':'⏸ Pause';b.setAttribute('aria-pressed',on);}
  const why={button:'Paused',idle:'Paused after no activity',hidden:'Paused while the window was in the background'}[reason]||'Paused';
  veil.innerHTML='';
  if(on){
    const title=document.createElement('div');title.textContent=why;
    const hint=document.createElement('div');hint.style.cssText='font-weight:400;font-size:14px;margin:6px 0 12px;opacity:.85';
    hint.textContent=reason==='button'?'Everything is stopped: traffic, trains, crews and your vehicle. Press P or Resume.':'Click anywhere or press any key to carry on.';
    const go=document.createElement('button');go.textContent='▶ Resume';go.onclick=()=>V3.setPause(false);
    veil.append(title,hint,go);
  }
  veil.hidden=!on;
  if(!on)lastInput=performance.now();
  repaint();
};
function wirePause(){
  const b=$('pause-toggle');
  if(!b||b.dataset.wired)return;
  b.dataset.wired='1';
  b.onclick=()=>V3.setPause(!V3.paused,'button');
  const idle=$('idle-pause');
  try{const saved=localStorage.getItem('cedarmille-idle');if(saved!==null)idle.value=saved;}catch{}
  idle.onchange=()=>{try{localStorage.setItem('cedarmille-idle',idle.value);}catch{}status(idle.value==='0'?'Idle pause off.':`The game pauses itself after ${idle.value} minutes without input.`);};
}
window.addEventListener('DOMContentLoaded',wirePause);
if(document.readyState!=='loading')wirePause();
const noteInput=e=>{
  lastInput=performance.now();
  if(V3.paused&&(V3.pauseReason==='idle'||V3.pauseReason==='hidden')&&e.type!=='pointermove')V3.setPause(false);
};
for(const type of ['pointerdown','pointermove','keydown','wheel'])window.addEventListener(type,noteInput,true);
window.addEventListener('keydown',e=>{
  if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)||e.ctrlKey||e.metaKey||e.altKey||e.repeat)return;
  if(e.key==='p'||e.key==='P'||e.key==='Pause'){e.preventDefault();V3.setPause(!V3.paused,'button');}
});
document.addEventListener('visibilitychange',()=>{
  if(document.hidden&&!V3.paused)V3.setPause(true,'hidden');
  else if(!document.hidden&&V3.pauseReason==='hidden')V3.setPause(false);
});
setInterval(()=>{
  const mins=Number($('idle-pause')?.value||0);
  if(!V3.paused&&mins>0&&performance.now()-lastInput>mins*60000)V3.setPause(true,'idle');
},5000);

// Heavy settings are allowed, with a heads-up about the computer.
function heavyWarning(){
  const traffic=$('traffic-density')?.value,trains=$('rail-traffic')?.value,big=state.lines.length>600;
  if(['Very heavy','Extreme'].includes(traffic)||(big&&traffic==='Heavy')||(big&&trains==='Busy'))
    status(`Heads up: ${traffic} traffic${trains==='Busy'?' with busy trains':''}${big?' on a map this big':''} might slow down or heat up your computer. Pause or turn it down if that happens.`);
}
function wireHeavy(){
  for(const id of ['traffic-density','rail-traffic']){const el=$(id);if(el&&!el.dataset.heavy){el.dataset.heavy='1';el.addEventListener('change',()=>setTimeout(heavyWarning,0));}}
}
window.addEventListener('DOMContentLoaded',wireHeavy);
if(document.readyState!=='loading')wireHeavy();
