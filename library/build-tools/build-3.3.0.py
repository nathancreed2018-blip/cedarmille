import sys
from pathlib import Path

src = Path(sys.argv[1]).read_text(encoding="utf-8")
out = sys.argv[2]


def sub(old, new, count=1):
    global src
    n = src.count(old)
    if n != count:
        raise SystemExit(f"Expected {count} match(es), found {n}:\n{old[:200]}")
    src = src.replace(old, new)


# ---------- Version ----------
sub('root.title("Cedarmille 3.2.0")', 'root.title("Cedarmille 3.3.0")')
sub('<title>cedarmille.com · 3.2.0</title>', '<title>cedarmille.com · 3.3.0</title>')
sub('v3.2.0</small>', 'v3.3.0</small>')

# ---------- Variable lane width ----------
sub('''        <div><label for="variant">Type</label><select id="variant"></select></div>
      </div>''',
'''        <div><label for="variant">Type</label><select id="variant"></select></div>
      </div>
      <div class="field-row">
        <div><label for="lane-width">Lane width</label><select id="lane-width" title="Width of each lane on new roads"><option value="0.75">Narrow</option><option value="1" selected>Standard</option><option value="1.25">Wide</option><option value="1.5">Extra wide</option></select></div>
        <div><label for="lane-width-tool">Existing road</label><button id="lane-width-tool" aria-pressed="false" title="Click roads to give them the chosen lane width">Apply width</button></div>
      </div>''')

sub("const laneWidth=()=>18*clamp(view.zoom/8,.26,1);",
    "const laneScale=kind=>clamp(Number(kind?.laneScale)||1,.6,1.6);\n"
    "const laneWidth=kind=>18*clamp(view.zoom/8,.26,1)*laneScale(kind);")

sub("return {category,name,lanes,rate,color,radius,label:lanes?",
    "return {category,name,lanes,rate,color,radius,laneScale:lanes?Number($('lane-width').value)||1:1,label:lanes?")

# Wider lanes cost more to build.
sub("const part=span/n*line.kind.rate*zoneAt(orderedCities,p);",
    "const part=span/n*line.kind.rate*(Number(line.kind.laneScale)||1)*zoneAt(orderedCities,p);")

sub("const width=kind.category==='Boundaries'?2.5:2+kind.lanes*laneWidth();",
    "const width=kind.category==='Boundaries'?2.5:2+kind.lanes*laneWidth(kind);")
sub("const offset=(lane-kind.lanes/2)*laneWidth();", "const offset=(lane-kind.lanes/2)*laneWidth(kind);")
sub("  const lane=laneWidth();\n  if(lane<8)return;", "  const lane=laneWidth(line.kind);\n  if(lane<8)return;")

sub("function laneTarget(lanes,slot){\n  return lanes<=1?0:(lanes/2-.5-clamp(slot,0,lanes-1))*laneWidth();",
    "function laneTarget(lanes,slot,kind){\n  return lanes<=1?0:(lanes/2-.5-clamp(slot,0,lanes-1))*laneWidth(kind);")
sub("laneTarget(drive.line.kind.lanes,0))", "laneTarget(drive.line.kind.lanes,0,drive.line.kind))")
sub("const lanes=drive.line.kind.lanes,target=laneTarget(lanes,laneSlot);",
    "const lanes=drive.line.kind.lanes,target=laneTarget(lanes,laneSlot,drive.line.kind);")
sub("Math.min(laneOffset,laneTarget(lanes,0)));", "Math.min(laneOffset,laneTarget(lanes,0,drive.line.kind)));")
sub("drive.free=lanePose(roadPose(drive,drive.position),lanes,laneTarget(lanes,0));",
    "drive.free=lanePose(roadPose(drive,drive.position),lanes,laneTarget(lanes,0,drive.line.kind));")
sub("laneOffset:laneTarget(line.kind.lanes,0),", "laneOffset:laneTarget(line.kind.lanes,0,line.kind),")
sub("car.flagOffset=lanes>=4?laneTarget(lanes,1):-direction*laneWidth()*.5;",
    "car.flagOffset=lanes>=4?laneTarget(lanes,1,car.line.kind):-direction*laneWidth(car.line.kind)*.5;")
sub("const offset=car.laneOffset??laneTarget(car.line.kind.lanes,car.laneSlot??0);",
    "const offset=car.laneOffset??laneTarget(car.line.kind.lanes,car.laneSlot??0,car.line.kind);")
sub("const target=car.flagOffset??laneTarget(lanes,car.laneSlot??0);\n      const previous=Math.min(laneTarget(lanes,0),car.laneOffset??target);",
    "const target=car.flagOffset??laneTarget(lanes,car.laneSlot??0,car.line.kind);\n      const previous=Math.min(laneTarget(lanes,0,car.line.kind),car.laneOffset??target);")
sub("const slot=laneTarget(lanes,1);", "const slot=laneTarget(lanes,1,car.line.kind);")
sub("car.flagOffset=-car.direction*laneWidth()*.5;", "car.flagOffset=-car.direction*laneWidth(car.line.kind)*.5;")
sub("Math.abs(lateral)*scale()>lanes*laneWidth()/2+12)continue;", "Math.abs(lateral)*scale()>lanes*laneWidth(car.line.kind)/2+12)continue;")

for owner in ["line", "candidate", "state.lines[near.index]", "state.lines[hit.index]", "state.lines[surface.index]", "road"]:
    old = f"{owner}.kind.lanes*laneWidth()"
    if old in src:
        src = src.replace(old, f"{owner}.kind.lanes*laneWidth({owner}.kind)")
sub("(road.kind.lanes/2-1)*laneWidth();", "(road.kind.lanes/2-1)*laneWidth(road.kind);")
sub("drive.laneShift=(drive.laneShift||0)+signalSide*laneWidth();", "drive.laneShift=(drive.laneShift||0)+signalSide*laneWidth(road?.kind);")
sub("  const lanes=roadForSite(site)?.kind.lanes??2;\n  const now=performance.now();",
    "  const siteRoad=roadForSite(site),lanes=siteRoad?.kind.lanes??2;\n  const now=performance.now();")
sub("ctx.translate(side*(r+15),-side*(lanes*laneWidth()/2+7));", "ctx.translate(side*(r+15),-side*(lanes*laneWidth(siteRoad?.kind)/2+7));")
# Search radii must reach the edge of the widest roads.
sub("nearestLine(screen(point),laneWidth()*4,-1,true);", "nearestLine(screen(point),laneWidth()*6,-1,true);")
sub("nearestLine(screen(previous),Math.max(22,4*laneWidth()+2),-1,true);", "nearestLine(screen(previous),Math.max(22,6*laneWidth()+2),-1,true);")
sub("nearestLine(screen(point),Math.max(28,4*laneWidth()+2),-1,true);", "nearestLine(screen(point),Math.max(28,6*laneWidth()+2),-1,true);")
sub("nearestLine(shoulder,4*laneWidth()+12,-1,true);", "nearestLine(shoulder,6*laneWidth()+12,-1,true);")
sub("nearestLine(screen(previous),Math.max(4,laneWidth()),-1,true);", "nearestLine(screen(previous),Math.max(4,6*laneWidth()),-1,true);")

# Lane width tool mode
sub("'repair-road':'Click a road or facility to dispatch construction.',",
    "'repair-road':'Click a road or facility to dispatch construction.','lane-width':'Click a road to give it the chosen lane width. Esc finishes.',")
sub("bomb:'crosshair','repair-road':'crosshair'}[state.mode];",
    "bomb:'crosshair','repair-road':'crosshair','lane-width':'crosshair'}[state.mode];")
sub("  $('paint-map').setAttribute('aria-pressed',state.mode==='paint');",
    "  $('paint-map').setAttribute('aria-pressed',state.mode==='paint');\n  $('lane-width-tool').setAttribute('aria-pressed',state.mode==='lane-width');")
sub("  if(state.mode==='repair-road'){dispatchCrewAt(p);return;}",
    "  if(state.mode==='repair-road'){dispatchCrewAt(p);return;}\n  if(state.mode==='lane-width'){setLaneWidthAt(p);return;}")
sub("['drive','name','design','roundabout','join','resize','bomb','repair-road','protect']",
    "['drive','name','design','roundabout','join','resize','bomb','repair-road','protect','lane-width']", count=2)
sub("$('repair-road').onclick=()=>setMode('repair-road');",
    """$('repair-road').onclick=()=>setMode('repair-road');
$('lane-width-tool').onclick=()=>setMode('lane-width');
function setLaneWidthAt(p){
  const hit=nearestLine(p,20,-1,true);
  const index=hit?hit.index:-1,previous=state.lines[index];
  if(!previous||previous.kind.category==='Boundaries'||!previous.kind.lanes){status('Click a road or bridge to change its lane width.');return;}
  if(previous.protected){protectedNotice();return;}
  const value=Number($('lane-width').value)||1,choice=$('lane-width').selectedOptions[0].textContent;
  if(laneScale(previous.kind)===value){status(`That road already has ${choice.toLowerCase()} lanes.`);return;}
  const next={...previous,kind:{...previous.kind,laneScale:value}};
  delete next.cost;
  const cost=price(next,state.map,state.cities),oldCost=(previous.cost??=price(previous,state.map,state.cities)).total;
  if(!budgetAllows(spending()+cost.total-oldCost))return;
  next.cost=cost;state.lines[index]=next;record('lines',index,previous);
  status(`${choice} lanes · ${info(cost)}`);
}""")

# ---------- Slower acceleration ----------
sub("const acceleration=(throttle===2?775:throttle>0?620:280)/(1+(Math.abs(speed)/1400)**2);",
    "const acceleration=(throttle===2?170:throttle>0?125:80)/(1+(Math.abs(speed)/1400)**2);")

# ---------- Whole turret turns ----------
sub("""    if(/launcher|missile/i.test(name)){ctx.fillRect(-length+1,-width+2,length,2*width-4);ctx.fillStyle='#263727';for(let i=-2;i<=2;i++)ctx.fillRect(-length+3,i*2,10,1);}
    else{circle({x:-1,y:0},/tank|artillery/i.test(name)?6:4,'#91a17b','#394938');ctx.fillStyle='#28382b';ctx.fillRect(-1,-1.6,/tank|artillery/i.test(name)?length+6:length+1,3.2);}""",
"""    // The whole turret (or launcher rack) swivels on its ring; only the tracks stay with the hull.
    const rack=/launcher|missile/i.test(name),pivot=rack?-length/2+1:-1;
    const swivel=drive===state.drive&&window.V3?V3.updateTurret(drive,now)-pose.angle:0;
    ctx.save();ctx.translate(pivot,0);ctx.rotate(swivel);ctx.translate(-pivot,0);
    if(rack){ctx.fillStyle='#333f31';ctx.fillRect(-length+1,-width+2,length,2*width-4);ctx.fillStyle='#263727';for(let i=-2;i<=2;i++)ctx.fillRect(-length+3,i*2,10,1);}
    else{const big=/tank|artillery/i.test(name);circle({x:-1,y:0},big?6:4,'#91a17b','#394938');ctx.fillStyle='#28382b';ctx.fillRect(-1,-1.6,big?length+6:length+1,3.2);ctx.fillStyle='#394938';ctx.fillRect(-4,-1,2,2);}
    ctx.restore();""")
sub("""  vehicleTrim(length,width,drive.braking);
  const now=performance.now();""",
"""  vehicleTrim(length,width,drive.braking);""")
sub("""  const name=drive.model??$('vehicle').value;
  let length=10,width=6;""",
"""  const name=drive.model??$('vehicle').value,now=performance.now();
  let length=10,width=6;""")
# The old thin barrel line is replaced by the rotating turret above.
sub("  if(window.V3&&state.drive)V3.drawTurret(state.drive);\n", "")

# ---------- Smarter traffic that sees player vehicles and spreads out ----------
sub("""  const gaps=new Map(),buffer=weather==='Clear'?20:28;
  for(const group of lanes.values())for(const lane of group.values()){
    lane.sort((a,b)=>a.position-b.position);
    for(let i=0;i<lane.length-1;i++){
      const {position,car}=lane[i];
      if(car)gaps.set(car,Math.max(0,lane[i+1].position-position-buffer));""",
"""  const gaps=new Map(),buffer=weather==='Clear'?24:34;
  for(const group of lanes.values())for(const lane of group.values()){
    lane.sort((a,b)=>a.position-b.position);
    for(let i=0;i<lane.length-1;i++){
      const {position,car}=lane[i];
      // Faster cars keep a longer following distance, which spreads traffic out.
      if(car)gaps.set(car,Math.max(0,lane[i+1].position-position-buffer-(car.speed||0)*.3));""")

sub("function advanceTraffic(car,step,now,steer=0){",
"""// Player, partner and guest vehicles are solid: traffic brakes for them instead of passing through.
function playerBlockers(){
  const list=[];
  if(state.drive&&!(window.V3&&V3.f)){const pose=carPose(state.drive);if(pose?.point)list.push(pose.point);}
  if(partner?.free&&!partner.respawn)list.push(partner.free.point);
  for(const car of guests.values())if(car.free)list.push(car.free.point);
  return list;
}
function blockerGap(car,pose,blockers){
  if(!blockers.length)return Infinity;
  const kind=car.line.kind,k=scale(),c=Math.cos(pose.angle),s=Math.sin(pose.angle);
  const mine=kind.lanes>1?(car.laneOffset??laneTarget(kind.lanes,car.laneSlot??0,kind))/k:0;
  const half=laneWidth(kind)*.8/k,reach=Math.max(90,(car.speed||0)*3);
  const clearance=(car.model[1]+12)*laneWidth()/18/k+3;
  let best=Infinity;
  for(const point of blockers){
    const vx=point.x-pose.point.x,vy=point.y-pose.point.y,along=vx*c+vy*s;
    if(along< -clearance*.5||along>reach)continue;
    if(Math.abs(-vx*s+vy*c-mine)>half)continue;
    best=Math.min(best,Math.max(0,along-clearance));
  }
  return best;
}
function advanceTraffic(car,step,now,steer=0){""")

sub("""          const position=(slot+.5)*length/count,direction=slot%2===0?1:-1;
          const model=models[Math.floor(Math.random()*models.length)];
          const car={line,points:line.points,distances,direction,position,model,police:model[0]==='Police car',
            speed:model[3]*(.85+Math.random()*.3),reckless:Math.random()<.20};
          const lanes=line.kind.lanes;
          car.point=lanePose(roadPose(car,position),lanes,laneTarget(lanes,0)).point;
          if(state.wrecks.some(w=>w.deck&&trailerGap(w,car.point)<10))continue;
          if(state.drive&&distance(car.point,state.drive.free.point)<30)continue;""",
"""          // Random placement inside each slot and across every lane in the car's direction.
          const position=clamp((slot+.5+(Math.random()-.5)*.6)*length/count,0,length),direction=slot%2===0?1:-1;
          if(traffic.some(other=>!other.crash&&other.line===line&&other.direction===direction&&Math.abs(other.position-position)<60))continue;
          const model=models[Math.floor(Math.random()*models.length)];
          const car={line,points:line.points,distances,direction,position,model,police:model[0]==='Police car',
            speed:model[3]*(.85+Math.random()*.3),reckless:Math.random()<.20};
          const lanes=line.kind.lanes;
          car.laneSlot=lanes>=4?Math.floor(Math.random()*Math.floor(lanes/2)):0;
          car.point=lanePose(roadPose(car,position),lanes,laneTarget(lanes,car.laneSlot,line.kind)).point;
          if(state.wrecks.some(w=>w.deck&&trailerGap(w,car.point)<10))continue;
          if(state.drive&&distance(car.point,carPose(state.drive).point)<120)continue;""")

sub("""    const now=performance.now(),headways=trafficHeadways(),hasDeck=state.wrecks.some(w=>w.deck);
    for(const car of traffic)if(!car.crash){
      car.point=roadPose(car,car.position).point;""",
"""    const now=performance.now(),headways=trafficHeadways(),hasDeck=state.wrecks.some(w=>w.deck),blockers=playerBlockers();
    for(const car of traffic)if(!car.crash){
      const was=car.lastStep;car.lastStep=0;
      car.point=roadPose(car,car.position).point;""")

sub("""      const step=trafficWorks(car,Math.min(speed*.05,(headways.get(car)??Infinity)*.2),now)*(window.V3?V3.trafficSlow(car):1);""",
"""      const playerGap=blockerGap(car,roadPose(car,car.position),blockers);
      car.playerBlocked=playerGap<40;
      if(playerGap<25)car.blockedSince??=now;else car.blockedSince=null;
      // On a two-way road, pass a stopped player through the oncoming lane once it is clear.
      if(car.line.kind.lanes===2&&car.blockedSince&&now-car.blockedSince>2500&&!(car.passUntil>now)&&
        !traffic.some(o=>o!==car&&!o.crash&&o.line===car.line&&o.direction!==car.direction&&o.point&&distance(o.point,car.point)<220))car.passUntil=now+3500;
      let step=trafficWorks(car,Math.min(speed*.05,(headways.get(car)??Infinity)*.2,playerGap*.2),now)*(window.V3?V3.trafficSlow(car):1);
      if(playerGap<6)car.flagStop=true;
      if(car.passUntil>now&&car.flagOffset==null)car.flagOffset=-laneWidth(car.line.kind)*.5;
      // Brake at once, but pull away gradually instead of jumping to full speed.
      if(Number.isFinite(was))step=Math.min(step,was+speed*.05*.06);
      car.lastStep=step;""")

sub("""      if(ahead){car.laneSlot=1-slot;car.signalSide=car.laneSlot?-1:1;car.signalUntil=now+1600;car.laneAt=now+2000;}""",
"""      const blockedByPlayer=lanes>=4&&car.playerBlocked&&now>=(car.laneAt??0);
      if(ahead||blockedByPlayer){
        const own=Math.floor(lanes/2),free=index=>index>=0&&index<own&&![block-1,block,block+1].some(b=>
          positions.get(b)?.some(other=>other!==car&&other.direction===car.direction&&(other.laneSlot??0)===index&&Math.abs(other.position-car.position)<50));
        const choice=[slot+1,slot-1].find(free);
        if(choice!==undefined){car.signalSide=choice>slot?-1:1;car.laneSlot=choice;car.signalUntil=now+1600;car.laneAt=now+2000;}
        else car.laneAt=now+600;
      }""")

# ---------- Automatic construction crews ----------
sub('<label class="auto-crews"><input type="checkbox" id="auto-crews"> Auto send crews</label>',
    '<label class="auto-crews" title="Construction crews go to worn roads, damaged roads and damaged facilities on their own"><input type="checkbox" id="auto-crews" checked> Auto send crews</label>')

sub("function roadForSite(site){const hit=",
    "const siteLines=new WeakMap();\nfunction roadForSite(site){const known=siteLines.get(site);if(known&&state.lines.includes(known))return known;const hit=")

start = src.index("/* ---------- Auto-send construction crews ---------- */")
end = src.index("/* ---------- Wreck response:")
src = src[:start] + r"""/* ---------- Auto-send construction crews ---------- */
// With the box ticked, crews find problems themselves: closed roads first, then facilities, then worn or damaged roads.
V3.autoCrews=true;
const AUTO_CREW_LIMIT=8,AUTO_WEAR=40;
function autoDispatchCrews(){
  const box=$('auto-crews');
  if(!box||!box.checked)return;
  const served=new Set();
  for(const site of roadDamage)if(site.maintenance){
    const line=roadForSite(site);
    if(line){siteLines.set(site,line);served.add(line);}
  }
  for(const line of state.lines){
    if(served.has(line)||line.protected||line.kind.category==='Boundaries'||roadWear(line)<AUTO_WEAR)continue;
    const distances=roadDistances(line);
    if(distances.at(-1)<1)continue;
    const pose=roadPose({points:line.points,distances,direction:1},distances.at(-1)/2),amount=Math.max(8,roadWear(line));
    const site={point:pose.point,angle:pose.angle,radius:65,damage:amount,severity:damageSeverity(amount),maintenance:true,crew:null};
    siteLines.set(site,line);roadDamage.push(site);served.add(line);
  }
  let active=roadDamage.filter(s=>s.crew).length+state.facilities.filter(f=>f.crew).length,roads=0,facs=0;
  const waiting=roadDamage.filter(s=>!s.crew&&!s.roadblock).sort((a,b)=>b.severity-a.severity||siteDamage(b)-siteDamage(a));
  const closed=waiting.filter(s=>s.severity===3),rest=waiting.filter(s=>s.severity!==3);
  const broken=state.facilities.filter(f=>!f.crew&&facilityDamage(f)>0).sort((a,b)=>facilityDamage(b)-facilityDamage(a));
  for(const item of [...closed,...broken,...rest]){
    if(active>=AUTO_CREW_LIMIT)break;
    if(roadDamage.includes(item)){item.crew=makeCrew(item.point,item.angle,siteWorkTime(item,roadForSite(item)));roads++;}
    else{item.crew=makeCrew(item,0,facilityWorkTime(item));facs++;}
    active++;
  }
  if(roads||facs){
    status(`Auto crews · ${roads} road crew${roads===1?'':'s'} and ${facs} facility crew${facs===1?'':'s'} on the way.`);
    repaint();
  }
}
setInterval(()=>{if(!V3.paused)autoDispatchCrews();},1500);
function wireAutoCrews(){
  const box=document.getElementById('auto-crews');
  if(!box||box.dataset.wired)return;
  box.dataset.wired='1';
  try{const saved=localStorage.getItem('cedarmille-auto-crews');if(saved!==null)box.checked=saved==='1';}catch{}
  V3.autoCrews=box.checked;
  box.onchange=()=>{
    V3.autoCrews=box.checked;
    try{localStorage.setItem('cedarmille-auto-crews',box.checked?'1':'0');}catch{}
    status(box.checked?'Auto send crews is on: crews fix worn roads, damaged roads and facilities by themselves.':'Auto send crews is off. Use Dispatch construction to send crews by hand.');
    if(box.checked)autoDispatchCrews();
  };
}
window.addEventListener('DOMContentLoaded',wireAutoCrews);
if(document.readyState!=='loading')wireAutoCrews();

""" + src[end:]

# ---------- Help text ----------
sub("Select Construction crew from the vehicle menu and click a worn road to repair it.",
    "Select Construction crew from the vehicle menu and click a worn road to repair it, or tick Auto send crews to have crews fix problems on their own. Traffic brakes for your vehicle, changes lanes around it, and passes a stopped car when the oncoming lane is clear. Military turrets swivel all the way round to follow the mouse.")
sub("<p>Click to start and finish a line. Shift-click to add waypoints. Esc cancels the current line.</p>",
    "<p>Click to start and finish a line. Shift-click to add waypoints. Esc cancels the current line. Choose a Lane width before building, or press Apply width and click existing roads to change them. Wider lanes cost more.</p>")

Path(out).write_text(src, encoding="utf-8")
print("ok")
