import sys
MOD=open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'module-3.15.8.js'),encoding='utf-8').read()
MANUAL_LINES="""MODES, RARE EVENTS, NEW ROUNDS AND SERVICE BASES (3.15.8)
Mode: Basic, Intermediate or Hard, from the Mode menu beside Hide tools or in
Settings > Mode. Basic shows the main tools and turns off fuel, breakdowns,
convoy chases and permanent destruction. Intermediate adds building,
railways, harbors, signs, bot wars and Cedar. Hard shows everything. Your
own settings come back when you leave Basic.

Rare events happen now and then, each with its own chance every minute:
  Deer crossing        Common       about 1 in 8      traffic stops for them
  Rainbow              Uncommon     about 1 in 12     after rain
  Hot-air balloons     Uncommon     about 1 in 20     daytime, dry weather
  Town parade          Uncommon     about 1 in 25
  Celebrity convoy     Rare         about 1 in 40     limousines with escort
  Meteor shower        Rare         about 1 in 60     at night; collect the
                                                      meteorite that lands
  Northern lights      Very rare    about 1 in 120    cold nights
  UFO                  Very rare    about 1 in 200    it may beam up a car
  Golden car           Legendary    about 1 in 500    touch it to collect it
  Double rainbow       Legendary    about 1 in 1000
Settings > Rare events turns them on or off and sets how often (0.25x to 4x).
Season and scenario: Automatic follows today's date. Christmas (Santa's
sleigh, gift trucks, more snow, lights on buildings), New Year and Fourth of
July (fireworks), Valentine's Day (heart balloons), spring (blossom petals),
summer (heat waves), Halloween (bats and pumpkins) and Winter storm
(blizzards). Pick any of them on any day.
.rare.ufo()          Start a rare event now. Also deer, rainbow, balloons,
                     parade, celebrity, meteor, aurora, golden, double,
                     sleigh, gifts, fireworks, hearts, petals, heat, bats and
                     blizzard.
.season.christmas()  Choose a season. Also auto, off, newyear, valentine,
                     spring, july, summer, halloween and winter.
.mode.basic()        Also intermediate and hard.

New rounds for every caliber: AP (a hard, fast hit in a small area), HE (a
medium blast) and Triple Strike (three Strike rounds in one volley, using
three rounds). They come at the end of the ammunition list, so older
.ammo(N) numbers have not changed. Bloom now reaches its full range, does
more damage and no longer bursts early over roads.

Settings > Service bases: choose how many EMS stations, tow lots, wreck
yards, crew depots, fire stations, police stations, fuel depots, bus depots
and military bases each map has, or leave them on Automatic. Repair speed
can be Slow, Normal, Fast or Instant, and crews now drive faster.
Fire engines make damaged buildings safe, which speeds up rebuilding. Police
stations send patrol cars to join a chase, and during a big chase they may
set up a roadblock ahead of you.
Quick tour on the start screen gives six tips for new players.

"""
MANUAL=MANUAL_LINES.replace('"','\\"').replace('\n','\\n')
PATCH=[
("['Bloom','#fd8168',.82,1.52,.8,.83,1.05,'Wide impact at shorter range.'],\n ['Beacon','#ba9aff',.63,.89,1.15,1.34,.94,'Long reach with a violet tracer.']\n];",
 "['Bloom','#fd8168',1,1.52,.92,1,1.05,'Wide impact for groups of targets.'],\n ['Beacon','#ba9aff',.63,.89,1.15,1.34,.94,'Long reach with a violet tracer.'],\n ['AP','#cfe3f2',1.28,.55,1.32,1.12,1.06,'Armour-piercing. A hard hit in a very small area. Fast and flat.'],\n ['HE','#ff9b3d',1.1,1.22,.95,1,1,'High explosive. Solid damage with a medium blast.'],\n ['Triple Strike','#ffd54a',1.38,.74,1.02,1.04,1.24,'Three Strike rounds in one volley. Uses three rounds.',true]\n];"),
(" return loads45[kind]=bores.flatMap(([mm,lb],i)=>ammoClass45.map(([name,tint,power,radius,velocity,range,reloadMul,help],j)=>{\n const mass=(i+1)/bores.length;\n return {name,id:'r'+i+'x'+j,caliber:unit45(mm,lb),mm,lb,tint,power:power*(.74+.5*mass),radius:radius*(.72+.48*mass),range:range*(.9+.18*mass),velocity:velocity*(1.2-.32*mass),reloadMul:reloadMul*(.69+.62*mass),help}\n }))",
 " const make=(cls,off)=>bores.flatMap(([mm,lb],i)=>cls.map(([name,tint,power,radius,velocity,range,reloadMul,help,triple],j0)=>{\n const j=j0+off,mass=(i+1)/bores.length;\n return {name,id:'r'+i+'x'+j,caliber:unit45(mm,lb),mm,lb,tint,power:power*(.74+.5*mass),radius:radius*(.72+.48*mass),range:range*(.9+.18*mass),velocity:velocity*(1.2-.32*mass),reloadMul:reloadMul*(.69+.62*mass),help,triple:!!triple,new58:off>0}\n }));\n return loads45[kind]=[...make(ammoClass45.slice(0,4),0),...make(ammoClass45.slice(4),4)]"),
("radius:w.radius*ammo.radius,power:w.power*ammo.power,","radius:w.radius*ammo.radius,base45:w.radius,power:w.power*ammo.power,"),
("const onRoad=shot.remaining<shot.radius*3&&","const onRoad=shot.remaining<Math.min(shot.radius,shot.base45??shot.radius)*3&&"),
(" return [...rounds45(k),...V3.types39(k)"," return [...rounds45(k).filter(a=>!a.new58),...V3.types39(k)"),
("extra('split','Triple shot','#ff835a',.86,.72,.93,.8,1.4)]","extra('split','Triple shot','#ff835a',.86,.72,.93,.8,1.4),...rounds45(k).filter(a=>a.new58)]"),
(" const many=['split','tri'].includes(roundInfo.id);"," const many=['split','tri'].includes(roundInfo.id)||!!roundInfo.triple;"),
("  const t=LOT_TYPES[type],n=state.cities.length;\n","  const t=LOT_TYPES[type],n=state.cities.length,fixed=window.depotCount58?.[type];\n  if(fixed!=null)return Math.max(0,fixed-(state.lotOptOut?.[type]||0));\n"),
("return Math.ceil((site.maintenance?","return Math.ceil((window.repair58?.work??1)*(site.maintenance?"),
("return Math.ceil(7+amount*.22+(amount>=100?18:0));}","return Math.ceil((window.repair58?.work??1)*(7+amount*.22+(amount>=100?18:0)));}"),
("if(V3.driveToward(crew.route,target,dt,210,14))","if(V3.driveToward(crew.route,target,dt,window.repair58?.speed??210,14))"),
("crew.point=interpolate(crew.point,target,gap?Math.min(1,70*dt/gap):1);","crew.point=interpolate(crew.point,target,gap?Math.min(1,(window.repair58?.speed??210)/3*dt/gap):1);"),
("  window.draw55?.();window.draw57?.();\n","  window.draw55?.();window.draw57?.();window.draw58?.();\n"),
]
VER=[('<title>Official Cedarmille · 3.15.7</title>','<title>Official Cedarmille · 3.15.8</title>'),
('<title>Cedarmille · 3.15.7 · CedarAI</title>','<title>Cedarmille · 3.15.8 · CedarAI</title>'),
('<small id="version53">v3.15.7</small>','<small id="version53">v3.15.8</small>'),
('CEDARMILLE / 3.15.7</small>','CEDARMILLE / 3.15.8</small>'),
('Command manual for Cedarmille 3.15.7 and CedarAI','Command manual for Cedarmille 3.15.8 and CedarAI'),
('title=%5B3.15.7%5D','title=%5B3.15.8%5D'),('title=%5B3.15.7%20Guest','title=%5B3.15.8%20Guest'),
('root.title("Cedarmille 3.15.7 · Master")','root.title("Cedarmille 3.15.8 · Master")'),
("const news=[\n","const news=[\n['3.15.8','Rare events and modes','Watch for rare events, each with its own chance: deer, rainbows, balloons, parades, celebrity convoys, meteor showers, northern lights, UFOs and a legendary golden car. Seasons bring their own events, like Santa\\'s sleigh at Christmas. Choose Basic, Intermediate or Hard mode, use new AP, HE and Triple Strike rounds at every caliber, and choose how many service bases each map has. Bloom is fixed, repairs can be faster, and there is a quick tour for new players.'],\n"),
('WEATHER ZONES (3.15.7)\\n',MANUAL+'WEATHER ZONES (3.15.7)\\n')]
def patch(page):
    for a,b in PATCH:
        n=page.count(a);assert n==1,(n,a[:90]);page=page.replace(a,b)
    for a,b in VER:page=page.replace(a,b)
    assert 'v3.15.8' in page and "['3.15.8'," in page and 'SERVICE BASES (3.15.8)' in page
    k=page.rfind('</body>');return page[:k]+'<script>\n'+MOD+'</script>\n'+page[k:]
if __name__=='__main__':
    h=open(sys.argv[1],encoding='utf-8').read()
    if sys.argv[1].endswith('.py'):
        i=h.find("GAME_HTML = r'''")+16;j=h.find("'''",i);pre,post=h[:i],h[j:]
        for a,b in VER:pre=pre.replace(a,b);post=post.replace(a,b)
        h=pre+patch(h[i:j])+post
    else:h=patch(h)
    open(sys.argv[2],'w',encoding='utf-8').write(h)
