import sys
MOD=open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'module-3.15.5.js'),encoding='utf-8').read()
ND=[
("function explodeNow53(point,radius,fromPlayer,power,source,z){\n  blast50(",
 "function explodeNow53(point,radius,fromPlayer,power,source,z){\n  if(window.nd55){blasts.push({point:{...point},radius,expires:performance.now()+720});repaint();return false}\n  blast50("),
("function damageVehicle(car,power,policeOfficer=false){\n  if(car.crash)return;","function damageVehicle(car,power,policeOfficer=false){\n  if(car.crash||window.nd55)return;"),
("function crashTraffic(car){\n  if(car.crash)return;","function crashTraffic(car){\n  if(car.crash||window.nd55)return;"),
("function wreckOfficer(officer){\n  if(officer.crash)return;","function wreckOfficer(officer){\n  if(officer.crash||window.nd55)return;"),
("function damageFacility(facility,power){\n  if(facilityDamage(facility)>=100)return;","function damageFacility(facility,power){\n  if(facilityDamage(facility)>=100||window.nd55)return;"),
("function damageRoad(point,radius=75,power=90){\n","function damageRoad(point,radius=75,power=90){\n  if(window.nd55)return false;\n"),
("function hit50(u,p,power,now){\n if(peaceful()","function hit50(u,p,power,now){\n if(window.nd55||peaceful()"),
("function damage40(r,amount,msg,now,impactPoint=null){\n if(r.split||now<r.grace)return;","function damage40(r,amount,msg,now,impactPoint=null){\n if(r.split||now<r.grace||window.nd55)return;"),
("function crewHit50(r,x,y,z,energy){\n if(!r||","function crewHit50(r,x,y,z,energy){\n if(window.nd55||!r||"),
("function applyImpact(point,angle,speed,now){","function applyImpact(point,angle,speed,now){if(window.nd55){impactUntil=now+650;return speed*.22}"),
("function leaveWreck(point,angle,message){\n","function leaveWreck(point,angle,message){\n  if(window.nd55){status('No destruction is on, so your vehicle is unharmed.');return}\n"),
("if(d.water>=WATER_LIMIT-.00001)exitRoad49(d)","if(d.water>=WATER_LIMIT-.00001&&!window.nd55)exitRoad49(d)"),
("const after=mph<4?0:wound(b,mph*(heavy?.75:.3));\n    return {point:from,speed:-speed*.12,crash:mph>30,",
 "const after=mph<4||window.nd55?0:wound(b,mph*(heavy?.75:.3));\n    return {point:from,speed:-speed*.12,crash:mph>30&&!window.nd55,"),
("if(mph<(heavy?9:22))return {point:from,speed:-speed*.15,","if(window.nd55||mph<(heavy?9:22))return {point:from,speed:-speed*.15,"),
("function blast(point,radius,power){\n  refresh();","function blast(point,radius,power){\n  if(window.nd55)return;\n  refresh();"),
("function hurt(c,power,who){\n  if(c.dead)return;","function hurt(c,power,who){\n  if(c.dead||window.nd55)return;"),
]
BASES=[
("  crew:{name:'Crew depot',fill:'#eadba8',edge:'#b4690e',fleet:3,per:4,max:3}\n};",
 "  crew:{name:'Crew depot',fill:'#eadba8',edge:'#b4690e',fleet:3,per:4,max:3},\n  fire:{name:'Fire station',fill:'#f6e2dd',edge:'#c2301f',fleet:2,per:4,max:3,car:'#c8281e'},\n  police:{name:'Police station',fill:'#e1e8f4',edge:'#1f4fa0',fleet:2,per:4,max:3,car:'#f4f6fa'},\n  fuel:{name:'Fuel depot',fill:'#efe6cf',edge:'#b07a12',fleet:2,per:6,max:2,car:'#d9dde0'},\n  bus:{name:'Bus depot',fill:'#e2f0df',edge:'#2f7d3a',fleet:2,per:5,max:2,car:'#2f8a3c'},\n  army:{name:'Military base',fill:'#cfd5ba',edge:'#4e5a34',fleet:2,per:8,max:1,car:'#5b6a3a'}\n};\nV3.LOT_TYPES55=LOT_TYPES;"),
("for(let i=0;i<4;i++){ctx.fillStyle='#ff7a1a';ctx.beginPath();ctx.arc(-w*.4+i*6*u,h*.3,1.6*u,0,7);ctx.fill();}\n      }\n    }\n    ctx.restore();",
 "for(let i=0;i<4;i++){ctx.fillStyle='#ff7a1a';ctx.beginPath();ctx.arc(-w*.4+i*6*u,h*.3,1.6*u,0,7);ctx.fill();}\n      }else if(spec.car){\n        const free=Math.max(0,spec.fleet-(lot.busy||0));ctx.fillStyle=spec.edge;ctx.fillRect(-w/2+3*u,-h/2+3*u,w*.3,h-6*u);\n        for(let i=0;i<free;i++){ctx.fillStyle=spec.car;ctx.fillRect(w*.02+i*14*u,-h*.25,11*u,h*.5);ctx.strokeStyle='#1b2420';ctx.lineWidth=Math.max(.6,.8*u);ctx.strokeRect(w*.02+i*14*u,-h*.25,11*u,h*.5);}\n      }\n    }\n    ctx.restore();"),
("for(const facility of state.facilities)drawFacilityCondition(facility);\n","for(const facility of state.facilities)drawFacilityCondition(facility);\n  window.draw55?.();\n"),
("'Fuel & transport':['Freight depot',","'Fuel & transport':['Gas station','Freight depot',"),
("const LOTS={'EMS station':'ems','Tow lot':'tow'}","const LOTS={'EMS station':'ems','Tow lot':'tow','Fire station':'fire','Police station':'police','Fuel depot':'fuel','Bus depot':'bus','Military base':'army'},LOTSAY={'EMS station':'Ambulances leave from here for wrecks nearby.','Tow lot':'Tow trucks leave from here for wrecks nearby.','Fire station':'Fire engines leave from here to put out fires at wrecks and ruins.','Police station':'Patrol cars leave from here to patrol and guard wrecks.','Fuel depot':'Fuel tankers leave from here to refill gas stations.','Bus depot':'Buses leave from here and stop in nearby towns.','Military base':'Army patrols leave from here.'}"),
("if(V3.placeLot53(LOTS[name],at)){say(name+' built. '+(name==='Tow lot'?'Tow trucks':'Ambulances')+' leave from here for wrecks nearby.');repaint()}\n  else say('No room for '+(name==='Tow lot'?'a tow lot':'an EMS station')+' beside a road here. Try farther along.');",
 "if(V3.placeLot53(LOTS[name],at)){say(name+' built. '+LOTSAY[name]);repaint()}\n  else say('No room for '+(/^[AEIOU]/.test(name)?'an ':'a ')+name.toLowerCase()+' beside a road here. Try farther along.');"),
("state.facilities.push({x:p.x,y:p.y,name,color:SHOPS[name].color});record('facilities',state.facilities.length-1);say(name==='Crew depot'?",
 "state.facilities.push({x:p.x,y:p.y,name,color:SHOPS[name]?.color||'#c9731d'});record('facilities',state.facilities.length-1);say(name==='Gas station'?'Gas station built. Stop beside it to refuel.':name==='Crew depot'?"),
("for(const name of ['Add building',...['Mechanic shop','Crew depot','EMS station','Tow lot']])",
 "for(const name of ['Add building',...['Gas station','Mechanic shop','Crew depot','EMS station','Tow lot','Fire station','Police station','Fuel depot','Bus depot','Military base']])"),
]
MANUAL="FUEL, BREAKDOWNS, WEATHER AND BASES (3.15.5)\\nRoad vehicles use fuel. Stop beside a gas station to refuel. If you run dry,\\nroadside help brings 20% after 30 seconds. Gas stations are placed\\nautomatically, or choose I place them in Settings and build your own.\\nVehicles can break down: flat tire, overheating, dead battery or engine\\nfailure. A mechanic shop fixes a breakdown at once.\\nSettings > Weather events > Custom sets how often each sky and event happens.\\nNew bases: fire station, police station, fuel depot, bus depot and military\\nbase. Their vehicles drive out along the roads.\\nNo destruction, in Settings > Play, stops all damage, even from weapons.\\n\\n"
VER=[('<title>Official Cedarmille · 3.15.1</title>','<title>Official Cedarmille · 3.15.5</title>'),
('<title>Cedarmille · 3.15.1 · CedarAI</title>','<title>Cedarmille · 3.15.5 · CedarAI</title>'),
('<small id="version53">v3.15.1</small>','<small id="version53">v3.15.5</small>'),
('CEDARMILLE / 3.15.1</small>','CEDARMILLE / 3.15.5</small>'),
('Command manual for Cedarmille 3.15.1 and CedarAI','Command manual for Cedarmille 3.15.5 and CedarAI'),
('title=%5B3.15.1%5D','title=%5B3.15.5%5D'),('title=%5B3.15.1%20Guest','title=%5B3.15.5%20Guest'),
('root.title("Cedarmille 3.15.1 · Master")','root.title("Cedarmille 3.15.5 · Master")'),
("const news=[\n","const news=[\n['3.15.5','Fuel, breakdowns and custom weather','Road vehicles use fuel, so stop at gas stations, which can be placed for you or built by hand. Vehicles break down now and then. Settings has sliders for each kind of weather, and No destruction stops all damage. New fire stations, police stations, fuel depots, bus depots and military bases send their own vehicles out on the roads.'],\n"),
('CONVOYS AND BOT WARS (3.15)\\n',MANUAL+'CONVOYS AND BOT WARS (3.15)\\n')]
def patch(page):
    for a,b in ND+BASES:
        n=page.count(a);assert n==1,(n,a[:70]);page=page.replace(a,b)
    for a,b in VER:
        page=page.replace(a,b)
    assert 'v3.15.5' in page and "['3.15.5'," in page and 'BASES (3.15.5)' in page
    k=page.rfind('</body>');return page[:k]+'<script>\n'+MOD+'</script>\n'+page[k:]
if __name__=='__main__':
    h=open(sys.argv[1],encoding='utf-8').read()
    if sys.argv[1].endswith('.py'):
        i=h.find("GAME_HTML = r'''")+16;j=h.find("'''",i)
        pre,post=h[:i],h[j:]
        for a,b in VER:pre=pre.replace(a,b);post=post.replace(a,b)
        h=pre+patch(h[i:j])+post
    else:h=patch(h)
    open(sys.argv[2],'w',encoding='utf-8').write(h)
