import sys
from pathlib import Path

src = Path(sys.argv[1]).read_text(encoding="utf-8")
module = Path(sys.argv[2]).read_text(encoding="utf-8")
out = sys.argv[3]


def sub(old, new, count=1):
    global src
    n = src.count(old)
    if n != count:
        raise SystemExit(f"Expected {count} match(es), found {n}:\n{old[:240]}")
    src = src.replace(old, new)


# ---------- Version ----------
sub('root.title("Cedarmille 3.3.0")', 'root.title("Cedarmille 3.5.0")')
sub('<title>cedarmille.com · 3.3.0</title>', '<title>cedarmille.com · 3.5.0</title>')
sub('v3.3.0</small>', 'v3.5.0</small>')

# ---------- HTML: railway menu, service-lot toggle, help ----------
sub('''      <div id="budget-status" role="status">Leave an amount blank to turn it off.</div></div></details>''',
'''      <div id="budget-status" role="status">Leave an amount blank to turn it off.</div></div></details>
    <details class="tool-menu"><summary>Railways</summary><div class="tool-popup rail-popup">
      <label for="rail-gauge">Gauge</label><select id="rail-gauge"></select>
      <label for="rail-tracks">Track</label><select id="rail-tracks"><option value="1">Single</option><option value="2" selected>Double</option><option value="3">Triple</option><option value="4">Quadruple</option></select>
      <div class="map-actions"><button id="rail-build" aria-pressed="false">Build railway</button><button id="rail-finish" disabled>Finish railway</button></div>
      <label for="rail-traffic">Trains</label><select id="rail-traffic"><option>Off</option><option>Light</option><option selected>Normal</option><option>Busy</option></select>
      <div class="rail-style" role="group" aria-label="Train style"><button id="rail-eu" aria-pressed="true">European</button><button id="rail-eu-help" class="rail-q" aria-label="About European trains" title="About European trains">?</button><button id="rail-us" aria-pressed="false">American</button><button id="rail-us-help" class="rail-q" aria-label="About American trains" title="About American trains">?</button></div>
      <p id="rail-help" class="rail-help" hidden></p></div></details>''')
sub('<input type="checkbox" id="auto-crews" checked> Auto send crews</label>',
    '<input type="checkbox" id="auto-crews" checked> Auto send crews</label><label class="auto-crews" title="Place a few EMS stations, tow lots, wreck yards and crew depots beside roads near cities"><input type="checkbox" id="service-lots" checked> Service lots</label>')
sub('.map-modes{max-width:none;justify-content:flex-end;align-items:center}',
    '.map-modes{max-width:none;justify-content:flex-end;align-items:center}\n'
    '.rail-style{display:flex;gap:4px;align-items:center;flex-wrap:wrap}.rail-style .rail-q{min-width:28px;padding:0 7px;border-radius:999px}'
    '.rail-help{max-width:280px;font-size:13px;line-height:1.45;margin:6px 0 0;white-space:normal}')
sub('<p>A car sinks after five seconds in water. Bridges and tunnels keep it dry while it follows them.</p>',
    '<p>A car sinks after five seconds in water. Bridges and tunnels keep it dry while it follows them.</p>'
    '<p>Service lots: with Service lots ticked, a few EMS stations, tow lots, wreck yards and crew depots appear beside roads near cities, spread far apart. Ambulances and tow trucks leave from their lots, tow trucks haul wrecks to the wreck yard, and construction crews drive out from depots. You can still drop a towed wreck on the shoulder with Shift+W, or press R at a wreck yard or Repair shop to deliver it. Delete mode removes a lot.</p>'
    '<p>Railways: open Railways, choose a gauge and Single, Double, Triple or Quadruple track, press Build railway and click points on the map. Click the last point again or press Enter to finish. Start a new railway on the end of another one to join them. Where a railway crosses a road you get a level crossing with lights and barriers, and traffic waits for trains. Trains can\u2019t stop quickly: if one hits your vehicle, it is wrecked. Choose European or American trains, and press ? for what each one means.</p>')

# ---------- State ----------
sub("wrecks:[],history:[],waypoints:[]", "wrecks:[],rails:[],lots:[],lotOptOut:{},history:[],waypoints:[]")
sub("state.cities=[];state.lines=[];state.facilities=[];state.zones=[];state.signs=[];state.wrecks=[];vehicleLocked=false;",
    "state.cities=[];state.lines=[];state.facilities=[];state.zones=[];state.signs=[];state.wrecks=[];state.rails=[];state.lots=[];state.lotOptOut={};if(window.V3?.resetRail)V3.resetRail();vehicleLocked=false;")
sub("(state.lines.length||state.cities.length||state.facilities.length||",
    "(state.lines.length||state.rails.length||state.cities.length||state.facilities.length||")

# Starter map gets a double-track railway with a level crossing.
sub("  state.zones=[{a:{x:11150,y:14700},b:{x:11550,y:15200},density:'Medium'}];\n  $('map-name').textContent='Cedar Crossing';",
    "  state.zones=[{a:{x:11150,y:14700},b:{x:11550,y:15200},density:'Medium'}];\n"
    "  {const controls=[{x:9250,y:12400},{x:9250,y:17600}];state.rails=[{controls,points:controls.slice(),gauge:'Standard (1435 mm)',tracks:2}];}\n"
    "  $('map-name').textContent='Cedar Crossing';")

# ---------- Drawing order ----------
sub("""  state.lines.forEach((line,index)=>{
    const current=index===edit?.index&&edit.next?edit.next:line;""",
"""  if(window.V3?.drawRailTracks)V3.drawRailTracks();
  state.lines.forEach((line,index)=>{
    const current=index===edit?.index&&edit.next?edit.next:line;""")
sub("  for(const facility of state.facilities)drawFacilityCondition(facility);\n  for(const city of state.cities){",
    "  if(window.V3?.drawRailCrossings)V3.drawRailCrossings();\n  if(window.V3?.drawLots)V3.drawLots();\n"
    "  for(const facility of state.facilities)drawFacilityCondition(facility);\n  for(const city of state.cities){")
sub("  drawSandboxObjects();\n  if(state.drive)drawCar(state.drive);",
    "  drawSandboxObjects();\n  if(window.V3?.drawTrains)V3.drawTrains();\n  if(state.drive)drawCar(state.drive);")

# ---------- Costs and counts ----------
sub("  return state.lines.reduce((total,line)=>total+(line.cost??=price(line,state.map,state.cities)).total,0);\n}",
    "  return state.lines.reduce((total,line)=>total+(line.cost??=price(line,state.map,state.cities)).total,0)+(window.V3?.railCost?V3.railCost():0);\n}")
sub("  return state.lines.reduce((total,line)=>total+price(line,state.map,cities).total,0);\n}",
    "  return state.lines.reduce((total,line)=>total+price(line,state.map,cities).total,0)+(window.V3?.railCost?V3.railCost():0);\n}")
sub("  $('base').textContent=dollars(base);",
    "  base+=window.V3?.railCost?V3.railCost():0;\n  $('base').textContent=dollars(base);")
sub("count(state.facilities.length,'facility','facilities')].join(' · ');",
    "count(state.facilities.length,'facility','facilities')].concat(state.rails.length?[count(state.rails.length,'railway')]:[]).join(' · ');")

# ---------- Modes, clicks, delete ----------
sub("function removeAt(p){\n", "function removeAt(p){\n  if(window.V3?.removeRailOrLotAt?.(p))return;\n")
sub("  if(state.mode==='lane-width'){setLaneWidthAt(p);return;}",
    "  if(state.mode==='lane-width'){setLaneWidthAt(p);return;}\n  if(state.mode==='rail'){V3.railClick(p);return;}")
sub("'repair-road':'crosshair','lane-width':'crosshair'}[state.mode];",
    "'repair-road':'crosshair','lane-width':'crosshair',rail:'crosshair'}[state.mode];")
sub("  $('lane-width-tool').setAttribute('aria-pressed',state.mode==='lane-width');",
    "  $('lane-width-tool').setAttribute('aria-pressed',state.mode==='lane-width');\n  $('rail-build')?.setAttribute('aria-pressed',state.mode==='rail');")
sub("'lane-width':'Click a road to give it the chosen lane width. Esc finishes.',",
    "'lane-width':'Click a road to give it the chosen lane width. Esc finishes.',rail:'Click points to lay a railway. Click the last point again or press Enter to finish. Esc cancels.',")
sub("['drive','name','design','roundabout','join','resize','bomb','repair-road','protect','lane-width']",
    "['drive','name','design','roundabout','join','resize','bomb','repair-road','protect','lane-width','rail']", count=2)

# ---------- Road graph edges remember their road, so vehicles follow its curves ----------
sub("adj.get(a).push({to:b,w});adj.get(b).push({to:a,w});",
    "adj.get(a).push({to:b,w,line:l,fwd:true});adj.get(b).push({to:a,w,line:l,fwd:false});")

# ---------- Traffic waits at level crossings ----------
sub("let step=trafficWorks(car,Math.min(speed*.05,(headways.get(car)??Infinity)*.2,playerGap*.2),now)",
    "let step=trafficWorks(car,Math.min(speed*.05,(headways.get(car)??Infinity)*.2,playerGap*.2,(window.V3?.railGap?V3.railGap(car,now):Infinity)*.2),now)")

# ---------- Construction crews drive out from depots ----------
sub("""function makeCrew(point,angle,total){
  const offset=distanceAlong(angle,-200);""",
"""function makeCrew(point,angle,total){
  const depot=window.V3?.lotFor?V3.lotFor('crew',point):null;
  if(depot)return {point:{x:depot.x,y:depot.y},phase:'travel',remaining:0,total,route:{x:depot.x,y:depot.y,node:null,path:[]}};
  const offset=distanceAlong(angle,-200);""")
sub("""  if(crew.phase==='travel'){
    const gap=distance(crew.point,target);""",
"""  if(crew.phase==='travel'&&crew.route&&window.V3?.driveToward){
    if(V3.driveToward(crew.route,target,dt,210,14)){crew.phase='work';crew.remaining=crew.total;}
    crew.point={x:crew.route.x,y:crew.route.y};
  }else if(crew.phase==='travel'){
    const gap=distance(crew.point,target);""")

# ---------- Player tow truck can deliver to a wreck yard ----------
sub("drive.towNotice=index==null?'Stop near a wreck and press R':'Wreck attached · R at a Repair shop · Shift+W drops on shoulder';",
    "drive.towNotice=index==null?'Stop near a wreck and press R':'Wreck attached · R at a wreck yard or Repair shop · Shift+W drops on shoulder';")
sub("""    }else if(state.facilities.some(item=>item.name==='Repair shop'&&facilityDamage(item)<100&&distance(item,point)<=130)){
      state.wrecks.splice(index,1);drive.tow=index=null;drive.towNotice='Delivered to repair shop';
    }else drive.towNotice='Drive to a Repair shop, then press R';""",
"""    }else if(window.V3?.yardNear?.(point)){
      const yard=V3.yardNear(point);yard.count=(yard.count||0)+1;
      state.wrecks.splice(index,1);drive.tow=index=null;drive.towNotice='Delivered to the wreck yard';
    }else if(state.facilities.some(item=>item.name==='Repair shop'&&facilityDamage(item)<100&&distance(item,point)<=130)){
      state.wrecks.splice(index,1);drive.tow=index=null;drive.towNotice='Delivered to repair shop';
    }else drive.towNotice='Drive to a wreck yard or Repair shop, then press R';""")

# ---------- Generate map and Sound buttons ----------
sub('<button id="generate-cities">Generate cities</button>',
    '<button id="generate-world" class="primary" title="New terrain with towns, roads, bridges and railways">Generate map</button>\n      <button id="generate-cities">Generate cities</button>')
sub('<button id="admin-open">Host controls</button>','<button id="sound-toggle" aria-pressed="true" title="Turn game sound on or off">Sound on</button><button id="admin-open">Host controls</button>')
sub("function honk(){\n  try{","function honk(){\n  if(V3.soundOn===false)return;\n  try{")
sub("<p>Scroll or use + and − to zoom.","<p>Map → Generate map builds a fresh terrain with towns, highways, bridges, local streets and a railway; press it again for a new one. The Sound button turns engine, siren, crossing bell, train, horn and crash sounds on or off.</p><p>Scroll or use + and − to zoom.")

# ================= 3.5.0 additions =================
sub('<button id="generate-world" class="primary" title="New terrain with towns, roads, bridges and railways">Generate map</button>',
    '<button id="generate-world" class="primary" title="New terrain with towns, roads, bridges and railways">Generate map</button>\n      <label for="gen-detail">Map detail <output id="gen-detail-out">5 · Medium</output></label><input type="range" id="gen-detail" min="1" max="10" step="1" value="5" aria-describedby="gen-detail-out" title="1 is basic and easy; 10 fills the whole map with towns, country roads, highways, tunnels, bridges and railways">')
sub('<button id="sound-toggle" aria-pressed="true" title="Turn game sound on or off">Sound on</button>',
    '<button id="pause-toggle" aria-pressed="false" title="Stop everything (P)">⏸ Pause</button><label class="auto-crews" title="Pause by itself when nobody touches the keyboard or mouse"><select id="idle-pause" aria-label="Idle pause"><option value="0">Never</option><option value="2">2 min</option><option value="5" selected>5 min</option><option value="10">10 min</option><option value="20">20 min</option></select> Idle pause</label><button id="sound-toggle" aria-pressed="true" title="Turn game sound on or off">Sound on</button>')
# more vehicles
sub('<option>Electric coupe</option></optgroup>','<option>Electric coupe</option><option>Convertible</option><option>Hypercar</option><option>Track racer</option></optgroup>')
sub('<option>SUV</option></optgroup>','<option>SUV</option><option>Hybrid sedan</option><option>Taxi</option><option>Limousine</option><option>Camper van</option></optgroup>')
sub('<option>Tractor unit</option></optgroup>','<option>Tractor unit</option><option>Ambulance</option><option>Fire engine</option><option>Garbage truck</option><option>Cement mixer</option><option>School bus</option><option>Police interceptor</option></optgroup>')
sub('<option>Motorcycle</option><option>Scooter</option></optgroup>','<option>Motorcycle</option><option>Scooter</option><option>Sport bike</option><option>Quad bike</option></optgroup>')
sub('<option>Heavy bomber</option></optgroup>','<option>Heavy bomber</option><option>Stealth fighter</option></optgroup><optgroup label="More aircraft"><option>Aerobatic plane</option><option>Crop duster</option><option>Single turboprop</option><option>Firefighting air tanker</option><option>Double-deck superjumbo</option><option>Supersonic airliner</option></optgroup>')
sub('  "Scooter":[0.73,1.25,31,57,"#76aec6"]\n};',
    '  "Scooter":[0.73,1.25,31,57,"#76aec6"],\n'
    '  "Convertible":[1.16,1.08,58,96,"#2e6fb5"],"Hypercar":[1.6,1.14,50,88,"#7cc832"],"Track racer":[1.75,1.4,46,82,"#d92b2b"],\n'
    '  "Hybrid sedan":[0.95,0.95,64,102,"#c9d1d6"],"Taxi":[0.94,0.93,66,104,"#f2c230"],"Limousine":[0.7,0.68,70,110,"#1b1b1b"],"Camper van":[0.55,0.6,78,118,"#e8e2cf"],\n'
    '  "Ambulance":[0.72,0.74,70,110,"#f4f4f0"],"Fire engine":[0.42,0.48,88,130,"#c8282e"],"Garbage truck":[0.4,0.46,90,132,"#3f7a4a"],"Cement mixer":[0.38,0.45,92,134,"#e0e0d8"],\n'
    '  "School bus":[0.42,0.48,86,129,"#f2b81f"],"Police interceptor":[1.25,1.08,60,98,"#1f2b3a"],"Sport bike":[1.5,1.35,36,62,"#2c55c9"],"Quad bike":[0.9,1.1,45,70,"#c77d2a"]\n};')
sub("  if(['Motorcycle','Scooter'].includes(name)){length=7;width=2.8;}\n  else if(['City bus','Delivery van','Box truck','Flatbed truck'].includes(name)){length=name==='City bus'?17:13;width=7;}\n  else if(['Sports car','Supercar','Electric coupe'].includes(name)){length=11;width=6.5;}",
    "  if(['Motorcycle','Scooter','Sport bike'].includes(name)){length=7;width=2.8;}\n  else if(name==='Quad bike'){length=6.5;width=4;}\n  else if(['City bus','School bus','Fire engine','Garbage truck','Cement mixer','Delivery van','Box truck','Flatbed truck'].includes(name)){length=['City bus','School bus','Fire engine'].includes(name)?17:13;width=7;}\n  else if(['Limousine'].includes(name)){length=15;width=6.2;}\n  else if(['Ambulance','Camper van'].includes(name)){length=13;width=6.8;}\n  else if(['Sports car','Supercar','Electric coupe','Convertible','Hypercar','Track racer'].includes(name)){length=11;width=6.5;}")
sub("'Box truck':'#e5e0cf','City bus':'#acc6cd','18-wheeler':'#535e65','Tractor unit':'#535e65'};",
    "'Box truck':'#e5e0cf','City bus':'#acc6cd','18-wheeler':'#535e65','Tractor unit':'#535e65',\n    'School bus':'#e0a915','Fire engine':'#9da3a6','Garbage truck':'#2f5f3a','Cement mixer':'#b9b9b0','Ambulance':'#ffffff','Camper van':'#d8cfb6','Convertible':'#3d2b22'};\n  if(name==='Taxi'){ctx.fillStyle='#222';ctx.fillRect(-3,-1.5,4,3);}\n  if(name==='Ambulance'||name==='Police interceptor'){ctx.fillStyle=Math.floor(now/250)%2?'#ff2b2b':'#2b6bff';ctx.fillRect(-1,-width*.6,3,width*1.2);}")
sub("for(const [name,s] of Object.entries(AIRCRAFT)){\n  s.name=name;",
    "Object.assign(AIRCRAFT,{\n"
    " 'Aerobatic plane':{...AIRCRAFT['Light prop plane'],lenU:66,body:'#f4f4f4',acc:'#e63b2e',vc:150,vne:220,turn:30,bank:85,climb:2600},\n"
    " 'Crop duster':{...AIRCRAFT['Bush plane'],lenU:80,body:'#f1c40f',acc:'#1e8449',vc:110,rough:90},\n"
    " 'Single turboprop':{...AIRCRAFT['Light prop plane'],lenU:96,body:'#ffffff',acc:'#2c3e50',vs0:55,vs1:63,vr:75,vc:210,vne:270,climb:1800,ceil:25000,fuel:250},\n"
    " 'Firefighting air tanker':{...AIRCRAFT['Military transport'],grp:'Civil',mil:false,body:'#d63a2f',acc:'#f4f4f4'},\n"
    " 'Double-deck superjumbo':{...AIRCRAFT['Wide-body jumbo jet'],lenU:330,body:'#f8f8f8',acc:'#6c3483',turn:5,climb:2000},\n"
    " 'Supersonic airliner':{...AIRCRAFT['Strike fighter'],grp:'Civil',mil:false,gun:0,rockets:0,bombs:0,lenU:260,body:'#f6f6f6',acc:'#1f3b73',vc:590,vne:760,turn:6,bank:30,climb:5000,ceil:60000,fuel:500},\n"
    " 'Stealth fighter':{...AIRCRAFT['Strike fighter'],body:'#3b4048',acc:'#22262b',turn:24}\n"
    "});\n"
    "for(const [name,s] of Object.entries(AIRCRAFT)){\n  s.name=name;")
# service access roads
sub("const infrastructure=document.createElement('optgroup');",
    "TYPES['Service access']=[['Gravel access track',1,9,'#9a7b4f'],['Paved access road',2,15,'#8f6d3f']];\nconst infrastructure=document.createElement('optgroup');")
sub("    const roads=state.lines.filter(line=>line.kind.category!=='Boundaries'&&roadDistances(line).at(-1)>0);",
    "    const roads=state.lines.filter(line=>line.kind.category!=='Boundaries'&&line.kind.category!=='Service access'&&roadDistances(line).at(-1)>0);")
sub("  const lines=state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.points.length>=2);",
    "  const lines=state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.category!=='Service access'&&l.points.length>=2);")
sub("  stroke(pts,line.kind.category==='Bridges'?'#646c75':'#484f53',width-1);",
    "  stroke(pts,line.kind.category==='Bridges'?'#646c75':line.kind.category==='Service access'?'#7d6b52':'#484f53',width-1);")
sub("  if(kind.category==='Bridges'&&!preview){",
    "  if(kind.category==='Service access'&&!preview&&window.V3?.drawAccess)V3.drawAccess(pts,width);\n  if(kind.category==='Bridges'&&!preview){")
# service vehicles break in blasts
sub("  blasts.push({point:{...point},radius,expires:performance.now()+720});",
    "  if(window.V3?.blastServices)V3.blastServices(point,radius);\n  blasts.push({point:{...point},radius,expires:performance.now()+720});")
# crews face their direction, stay in lane, or fly
sub("function drawCrew(crew){\n  const c=screen(crew.point);",
    "function drawCrew(crew){\n  const c=screen(crew.point);\n  if(crew.route?.air&&crew.phase==='travel'&&window.V3?.drawHeli){V3.drawHeli(c,crew.route.ang||0,'#f2a516');return;}\n  ctx.save();ctx.translate(c.x,c.y);ctx.rotate(crew.phase==='travel'?crew.route?.ang||0:0);ctx.translate(-c.x,-c.y);")
sub("  circle({x:1,y:0},3,Math.floor(performance.now()/350)%2?'#fff6ab':'#f87518');\n  ctx.restore();\n}",
    "  circle({x:1,y:0},3,Math.floor(performance.now()/350)%2?'#fff6ab':'#f87518');\n  ctx.restore();\n  ctx.restore();\n}")
sub("    crew.point={x:crew.route.x,y:crew.route.y};",
    "    crew.point=V3.lanePoint?V3.lanePoint(crew.route):{x:crew.route.x,y:crew.route.y};")
# pause really stops everything
sub("setInterval(()=>{\n  let changed=updateConstruction(.05);",
    "setInterval(()=>{\n  if(window.V3?.paused)return;\n  let changed=updateConstruction(.05);")
sub("function tickDrive(now){\n  let drive=state.drive;\n  if(!drive)return;",
    "function tickDrive(now){\n  let drive=state.drive;\n  if(!drive)return;\n  if(window.V3?.paused){drive.time=null;state.driveFrame=requestAnimationFrame(tickDrive);return;}")
sub("if(e.key==='Escape'&&state.mode==='drive'&&V3.f){e.preventDefault();e.stopImmediatePropagation();if(!e.repeat)setPaused(!V3.paused);return;}",
    "if(e.key==='Escape'&&state.mode==='drive'&&V3.f){e.preventDefault();e.stopImmediatePropagation();if(!e.repeat)V3.setPause(!V3.paused,'button');return;}")
sub("<p>Map → Generate map builds",
    "<p>Pause (or P) stops everything: traffic, trains, crews, aircraft and your vehicle. Idle pause stops the game by itself after the chosen minutes without input, and the game also pauses while its window is minimized, which keeps the laptop cool. Click or press a key to carry on.</p><p>EMS, tow trucks and construction crews drive in the right-hand lane along the real roads and steer around closed roads, wrecks and roadblocks. Where no road reaches, an air ambulance or heavy-lift helicopter flies in. Service lots get a gravel access track out the back, and you can build more under Class → Service access. Normal traffic never uses access roads. Blasts and gunfire wreck service vehicles.</p><p>Map → Generate map builds")
sub("press it again for a new one.","press it again for a new one. The Map detail slider goes from 1 (Basic) through 6 (Fair amount), 7 (Complex), 8 (More complex) and 9 (Even more complex) to 10 (Super super complex: about 110 towns and a country-road network across the whole map, with highways, ring roads, street grids, tunnels, bridges and many railway lines).")

# keep huge maps playable: cap traffic and skip drawing roads that are off screen
sub("function drawLine(line,preview=false){\n  const {kind}=line,pts=line.points.map(screen);",
    "const lineBounds=new WeakMap();\nfunction drawLine(line,preview=false){\n  if(!preview){let b=lineBounds.get(line.points);if(!b){b={x0:Infinity,y0:Infinity,x1:-Infinity,y1:-Infinity};for(const q of line.points){b.x0=Math.min(b.x0,q.x);b.y0=Math.min(b.y0,q.y);b.x1=Math.max(b.x1,q.x);b.y1=Math.max(b.y1,q.y);}lineBounds.set(line.points,b);}const a=screen({x:b.x0,y:b.y0}),c=screen({x:b.x1,y:b.y1}),m=60;if(c.x<-m||c.y<-m||a.x>view.w+m||a.y>view.h+m)return;}\n  const {kind}=line,pts=line.points.map(screen);")
# ---------- Replace the old responder block with the new module ----------
start = src.index("/* ---------- Wreck response: EMS and tow trucks drive to crashes ---------- */")
end = src.index("/* ---------- Roadblocks:")
src = src[:start] + src[end:]
anchor = src.index("V3.drawTurret=function(drive){")
close = src.index("\n})();\n</script>", anchor)
src = src[:close] + "\n" + module + src[close:]

# No blank lines anywhere: they only add length.
src = "\n".join(line for line in src.split("\n") if line.strip()) + "\n"
Path(out).write_text(src, encoding="utf-8")
print("ok")
