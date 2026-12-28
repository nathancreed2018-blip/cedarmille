import sys
MOD=open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'module-3.15.7.js'),encoding='utf-8').read()
MANUAL_LINES="""WEATHER ZONES (3.15.7)
Draw a shape on the map and choose the weather inside it: clear, cloudy, rain
or snow. Inside a zone that weather always wins over the districts, the
forecast and manual weather. Grip, snow on roads, floods, wind and the 3D sky
all follow it. Where zones overlap, the one drawn last wins.
To draw one, open Settings > Weather events or the Forecast, pick a weather
and choose Draw a weather zone. Click points around the area, then click the
first point, double-click or press Enter. Backspace removes the last point
and Escape cancels. Rename, change, switch off, show or delete zones in
Settings > Weather events. Zones are saved with the map.
.zone.here(rain,800)            A square zone around you, 800 m across. The
                                size can be 50 to 5000 m (default 500).
.zone.draw(snow)                Start drawing a snow zone on the map.
.zone(2).snow()                 Change zone 2. Also clear, cloudy and rain.
.zone(2).off()  .zone(2).on()   Switch a zone off or on.
.zone(2).remove()               Delete a zone.
.zones.list()  .zones.clear()  .zones.off()  .zones.on()
Conditions: inzone (you are in any zone), zone2 (you are in zone 2).
English mode: make a rain zone, draw a snow zone, remove all zones.

"""
MANUAL=MANUAL_LINES.replace('"','\\"').replace('\n','\\n')
PATCH=[
("function climate45(p=position45()){return autoWeather?","function climate45(p=position45()){const z57=window.wxz57?.at(p);if(z57)return z57.kind;return autoWeather?"),
("const temp53=p=>district45(p).temp+(window.V3?.warm53?.(p)||0);","const temp53=p=>{const z=window.wxz57?.at(p),t=district45(p).temp+(window.V3?.warm53?.(p)||0);return z?z.kind==='Snow'?Math.min(t,-4):z.kind==='Rain'?Math.max(t,4):t:t};"),
("zones:state.zones,frontline,","zones:state.zones,weatherZones57:window.wxz57?wxz57.save():[],frontline,"),
("Object.assign(state,{map,texture,lines:data.lines,cities:data.cities,facilities:data.facilities,zones,signs,wrecks,history:[]});","Object.assign(state,{map,texture,lines:data.lines,cities:data.cities,facilities:data.facilities,zones,signs,wrecks,history:[]});window.wxz57?.load(data.weatherZones57);"),
("  window.draw55?.();\n","  window.draw55?.();window.draw57?.();\n"),
("const blocked=limit===0&&gap<=32||limit===-2&&gap<=24&&lightRed(sign.point,now)","const blocked=limit===0&&gap<=32||limit===-2&&gap<=24&&approaching&&lightRed(sign.point,now)"),
("violation=red&&gap<=12&&mph>3;","violation=red&&gap<=12&&mph>3&&(()=>{const a=state.drive?.free?.angle??0,s=speed<0?-1:1;return distance({x:point.x+Math.cos(a)*8*s,y:point.y+Math.sin(a)*8*s},sign.point)<gap})();"),
]
VER=[('<title>Official Cedarmille · 3.15.6</title>','<title>Official Cedarmille · 3.15.7</title>'),
('<title>Cedarmille · 3.15.6 · CedarAI</title>','<title>Cedarmille · 3.15.7 · CedarAI</title>'),
('<small id="version53">v3.15.6</small>','<small id="version53">v3.15.7</small>'),
('CEDARMILLE / 3.15.6</small>','CEDARMILLE / 3.15.7</small>'),
('Command manual for Cedarmille 3.15.6 and CedarAI','Command manual for Cedarmille 3.15.7 and CedarAI'),
('title=%5B3.15.6%5D','title=%5B3.15.7%5D'),('title=%5B3.15.6%20Guest','title=%5B3.15.7%20Guest'),
('root.title("Cedarmille 3.15.6 · Master")','root.title("Cedarmille 3.15.7 · Master")'),
("const news=[\n","const news=[\n['3.15.7','Weather zones','Draw a shape on the map by clicking points around an area, and choose the weather inside it. Zones beat the districts and the forecast, are saved with the map and can be made with Cedar too. Traffic lights now only stop cars that are coming toward them, so traffic no longer piles up just past a junction, and you are no longer ticketed for a light you have already passed.'],\n"),
('TRAFFIC LIGHTS, VARIABLES, TRAINS AND VEHICLES (3.15.6)\\n',MANUAL+'TRAFFIC LIGHTS, VARIABLES, TRAINS AND VEHICLES (3.15.6)\\n')]
def patch(page):
    for a,b in PATCH:
        n=page.count(a);assert n==1,(n,a[:80]);page=page.replace(a,b)
    for a,b in VER:page=page.replace(a,b)
    assert 'v3.15.7' in page and "['3.15.7'," in page and 'WEATHER ZONES (3.15.7)' in page
    k=page.rfind('</body>');return page[:k]+'<script>\n'+MOD+'</script>\n'+page[k:]
if __name__=='__main__':
    h=open(sys.argv[1],encoding='utf-8').read()
    if sys.argv[1].endswith('.py'):
        i=h.find("GAME_HTML = r'''")+16;j=h.find("'''",i);pre,post=h[:i],h[j:]
        for a,b in VER:pre=pre.replace(a,b);post=post.replace(a,b)
        h=pre+patch(h[i:j])+post
    else:h=patch(h)
    open(sys.argv[2],'w',encoding='utf-8').write(h)
