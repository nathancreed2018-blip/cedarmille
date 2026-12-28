import sys
sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import importlib.util as _u,os as _o
_s=_u.spec_from_file_location('clone156',_o.path.join(_o.path.dirname(_o.path.abspath(__file__)),'vehicle-cloner-3.15.6.py'));_m=_u.module_from_spec(_s);_s.loader.exec_module(_m);clone,options,NEW=_m.clone,_m.options,_m.NEW
MOD=open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'module-3.15.6.js'),encoding='utf-8').read()
MANUAL_LINES="""TRAFFIC LIGHTS, VARIABLES, TRAINS AND VEHICLES (3.15.6)
Traffic lights: place them from Signs > Traffic light, from Add building >
Traffic light (it goes just ahead of you on the road), or with Cedar. Each
light shows its number on the map, such as ●3. Lights you have not
programmed keep the old 5 seconds red, 5 seconds green cycle.
Programmed lights go green, then yellow, then red. Traffic stops for red and
yellow. You get a ticket only for running a red light. A flashing yellow
light lets everyone through with care.

TRAFFIC LIGHT COMMANDS
.lights.add()                   Put a traffic light just ahead of you.
.lights.junctions()             Put lights on every road into every junction.
                                Cross traffic takes turns: 12 s green, 3 s
                                yellow, 15 s red.
.lights.pattern(20,3,25)        Green, yellow and red seconds for all lights.
.light(2).pattern(20,3,25)      The same for light 2. Ranges work too, such as
                                .light(1-4).pattern(20,3,25).
.light(2).offset(10)            Start light 2 ten seconds later in its cycle.
.lights.wave(4)                 Green wave: each light starts 4 s after the
                                one before it.
.lights.red()  .light(3).green()  Hold lights on one color. Also yellow and
                                flash.
.lights.auto()  .light(3).auto()  Back to the pattern, or the old cycle.
.lights.list()                  Show every light and its color now.
.lights.remove()  .light(3).remove()  Remove lights.
Conditions: if light2 red, while light1 green, if lights > 4.

VARIABLES
var score = 0                   Make a variable. Names use letters, numbers
                                and _, at least 2 letters. Text works too:
                                var name = "Nathan".
set score = score + 1           Change it with + - * / % and ( ). You can use
                                other variables and these game numbers: fuel,
                                mph, health, ammo, damage, convoy and lights.
change score by 5               Add to it. Use a negative number to subtract.
.say(Score {score}, fuel {fuel}%)  Put a variable or game number in braces
                                to show its value.
.show(score)                    Show one variable.
.wait({delay})                  Wait for the number of seconds in a variable.
if score >= 10   while laps < 3   if fuel < mph / 4
let still makes a fixed number for $name. var can change while it runs.

MORE CEDAR COMMANDS
.fuel.on()  .fuel.off()  .fuel.fill()      Fuel, or fill your tank.
.breakdowns.on()  .breakdowns.off()        Vehicle breakdowns.
.nodestroy.on()  .nodestroy.off()          No destruction.
.build.gas()                    Also fire, police, fueldepot, bus, army and
                                light, as well as mechanic, depot, ems, tow.
.weather.rain()                 Also clear, cloudy, snow, auto and custom.
.event.tornado()                Start an event near you now. Also fog,
                                thunder, heat, cold, dust, flood and storm.
.time.night()                   3D lighting. Also day, sunset and auto.
Conditions: broken, and numbers fuel and lights, such as if fuel < 20.
English mode understands: add lights at junctions, add a traffic light,
make all lights red, flash the lights, fill the tank, make it rain, start a
tornado, night, build a gas station.

BUILD YOUR OWN TRAIN
Open Railways, then Build your own train under Line and conductor. Pick a
locomotive and how many, then add cars in any order. Drive my train puts
your train on the chosen line. Tick Use my train for Drive train to always
get it. The line must be long enough for the train.
Locomotives: American diesel, passenger diesel, switcher, European electric,
high-speed power car (a second one goes at the back), regional multiple unit
and steam locomotive.
Cars: boxcar, tank car, hopper, coal hopper, container car, autorack,
flatcar with load, passenger coach, bilevel coach, high-speed coach, cab car
and caboose. Trains with freight cars top out at about 54 mph.
.train.loco(steam,2)            Choose the locomotive and how many (1 to 4).
.train.add(boxcar,10)           Add cars. .train.clear() removes them.
.train.drive()                  Drive your train on the chosen line.
.train.use()  .train.random()   Use your train, or random trains, for Drive
                                train.

NEW VEHICLES
Cars: luxury sedan, family SUV, electric hatchback, coupe, retro roadster
and grand tourer. Trucks: utility truck, refrigerated truck, dump truck,
fuel tanker truck, car carrier, logging truck and heavy hauler. Military:
scout car, MRAP, wheeled APC, medium tank, assault tank, mobile howitzer,
multiple rocket launcher, anti-tank missile jeep and self-propelled AA gun.
They are at the end of the Vehicle list. New cars and trucks also appear in
traffic, and new military vehicles join convoys.
"""+''.join('.vehicle(%d)  %s\n'%(63+i,n[0]) for i,n in enumerate(NEW))+"\n"
MANUAL=MANUAL_LINES.replace('"','\\"').replace('\n','\\n')
PATCH=[
("const lightRed=(point,now)=>(now/1000+(point.x+point.y)/100)%10<5;","const lightRed=(point,now)=>window.lights56?lights56.stops(point,now):(now/1000+(point.x+point.y)/100)%10<5;"),
("const red=lightRed(sign.point,now);label+=' · '+(red?'Red light':'Green light');",
 "const st56=window.lights56?lights56.state(sign.point,now):(lightRed(sign.point,now)?'red':'green'),red=st56==='red';label+=' · '+({red:'Red light',yellow:'Yellow light',green:'Green light',flash:'Flashing yellow'})[st56];"),
("const color=sign.limit===-3?'#ffb962':sign.limit===-1||sign.limit===-2&&lightRed(sign.point,performance.now())?'#d74c4c':sign.limit===-2?'#67ab70':'#fffaf0';",
 "const color=sign.limit===-2&&window.lights56?lights56.color(sign.point,performance.now()):sign.limit===-3?'#ffb962':sign.limit===-1||sign.limit===-2&&lightRed(sign.point,performance.now())?'#d74c4c':sign.limit===-2?'#67ab70':'#fffaf0';"),
("mapLabel(labels[sign.limit]||String(sign.limit),p,'#501b1b');","mapLabel(sign.limit===-2&&window.lights56?lights56.label(sign):labels[sign.limit]||String(sign.limit),p,'#501b1b');"),
(" let train=railTrains.find(t=>t.rail===rail&&!t.lost40&&!assigned41(t));\n if(!train&&railTrains.filter(t=>t.rail===rail).length<rail.tracks&&spawnTrain(rail))train=railTrains.at(-1);",
 " let train=window.myTrain56?.use?null:railTrains.find(t=>t.rail===rail&&!t.lost40&&!assigned41(t));\n if(window.myTrain56?.use){myTrain56.pending=true;try{for(let k=0;k<6&&!train;k++){if(railTrains.filter(t=>t.rail===rail).length>=rail.tracks){const i=railTrains.findIndex(t=>t.rail===rail&&!assigned41(t));if(i>=0)railTrains.splice(i,1)}if(spawnTrain(rail))train=railTrains.at(-1)}}finally{myTrain56.pending=false}if(!train){$('cost40').textContent='Your train does not fit on this line. Use fewer cars or choose a longer line.';return}}\n else if(!train&&railTrains.filter(t=>t.rail===rail).length<rail.tracks&&spawnTrain(rail))train=railTrains.at(-1);"),
("  const c=consist(trainStyle,len*.6);","  const c=window.myTrain56?.pending?myTrain56.consist():consist(trainStyle,len*.6);"),
("    if(car.type==='diesel'){\n      ctx.fillStyle='#00000030';ctx.fillRect(x0+L*.08,-h*.55,L*.55,h*1.1);",
 "    if(car.type==='steam'){ctx.fillStyle='#2a2a2a';ctx.beginPath();ctx.ellipse(x0+L*.4,0,L*.36,h*.62,0,0,7);ctx.fill();ctx.fillStyle='#5a4a3a';ctx.fillRect(x0+L*.8,-h*.9,L*.18,h*1.8);circle({x:x0+L*.1,y:0},Math.max(1,h*.3),'#111');if(moving&&Math.floor(now/140)%2)circle({x:x0+L*.1,y:0},Math.max(1.5,h*.6),'#dcdcdc88')}\n    if(car.type==='caboose'){ctx.fillStyle='#2b3b48';ctx.fillRect(x0+L*.32,-h*.6,L*.36,h*1.2);ctx.fillStyle='#f2d33a';ctx.fillRect(x0+L*.42,-h*.3,L*.16,h*.6)}\n    if(car.type==='diesel'){\n      ctx.fillStyle='#00000030';ctx.fillRect(x0+L*.08,-h*.55,L*.55,h*1.1);"),
("function place(name){\n  const d=state.drive;","function place(name){\n  if(name==='Traffic light'){window.lights56?.addHere();return}\n  const d=state.drive;"),
("for(const name of ['Add building',...['Gas station',","for(const name of ['Add building',...['Gas station','Traffic light',"),
("const first=['Military','Military · Special vehicles'];","const first=['Military','Military · Special vehicles','Military · More vehicles'];"),
('"vehicle": [1, 62, "pick"','"vehicle": [1, 84, "pick"'),
]
VER=[('<title>Official Cedarmille · 3.15.5</title>','<title>Official Cedarmille · 3.15.6</title>'),
('<title>Cedarmille · 3.15.5 · CedarAI</title>','<title>Cedarmille · 3.15.6 · CedarAI</title>'),
('<small id="version53">v3.15.5</small>','<small id="version53">v3.15.6</small>'),
('CEDARMILLE / 3.15.5</small>','CEDARMILLE / 3.15.6</small>'),
('Command manual for Cedarmille 3.15.5 and CedarAI','Command manual for Cedarmille 3.15.6 and CedarAI'),
('title=%5B3.15.5%5D','title=%5B3.15.6%5D'),('title=%5B3.15.5%20Guest','title=%5B3.15.6%20Guest'),
('root.title("Cedarmille 3.15.5 · Master")','root.title("Cedarmille 3.15.6 · Master")'),
('bots.bot1.vehicle(N)   select   1 to 62','bots.bot1.vehicle(N)   select   1 to 84'),
("const news=[\n","const news=[\n['3.15.6','Traffic lights, variables and your own trains','Program traffic lights in Cedar, or put them on every junction at once. Cedar now has variables you can change while a program runs. Build your own train from a locomotive and the cars you pick. There are 22 new vehicles: cars, trucks and military vehicles.'],\n"),
('FUEL, BREAKDOWNS, WEATHER AND BASES (3.15.5)\\n',MANUAL+'FUEL, BREAKDOWNS, WEATHER AND BASES (3.15.5)\\n')]
def patch(page):
    for a,b in PATCH:
        n=page.count(a);assert n==1,(n,a[:80]);page=page.replace(a,b)
    for a,b in VER:page=page.replace(a,b)
    assert 'v3.15.6' in page and "['3.15.6'," in page and 'VEHICLES (3.15.6)' in page
    page=clone(page);page=options(page)
    k=page.rfind('</body>');return page[:k]+'<script>\n'+MOD+'</script>\n'+page[k:]
if __name__=='__main__':
    h=open(sys.argv[1],encoding='utf-8').read()
    if sys.argv[1].endswith('.py'):
        i=h.find("GAME_HTML = r'''")+16;j=h.find("'''",i);pre,post=h[:i],h[j:]
        for a,b in VER:pre=pre.replace(a,b);post=post.replace(a,b)
        h=pre+patch(h[i:j])+post
    else:h=patch(h)
    open(sys.argv[2],'w',encoding='utf-8').write(h)
