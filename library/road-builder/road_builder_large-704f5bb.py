"""Road Builder, a standalone Tkinter sandbox. Run: python road_builder.py""";import argparse;from dataclasses import dataclass;from math import cos,hypot,pi,sin,tau;import random;import tkinter as tk;from tkinter import ttk;WIDTH,HEIGHT=(8400,5600);CITY_COUNT=440;LAND='#e6ecdc';INK='#1d332b';Point=tuple[float,float]
@dataclass(frozen=True)
class RoadType:
 category:str;name:str;lanes:int;rate:int;color:str
 @property
 def label(self):
  unit='lane'if self.lanes==1 else 'lanes';return f'{self.name} · {self.lanes} {unit}'
P,S,T=('Primary','Secondary','Tertiary');BRIDGES='Bridges';ROAD_TYPES=(RoadType(P,'Tunnel',2,115,'#8b4059'),RoadType(P,'Tunnel',4,190,'#8b4059'),RoadType(P,'Highway',4,55,'#a64726'),RoadType(P,'Highway',6,80,'#a64726'),RoadType(P,'Highway',8,105,'#a64726'),RoadType(S,'Tunnel',2,95,'#63538d'),RoadType(S,'Highway',2,30,'#435c91'),RoadType(S,'Highway',4,48,'#435c91'),RoadType(S,'Road',2,18,'#435c91'),RoadType(T,'Tunnel',2,75,'#275f55'),RoadType(T,'Gravel road',1,4,'#876342'),RoadType(T,'Gravel road',2,7,'#876342'),RoadType(T,'Paved road',1,8,'#376857'),RoadType(T,'Paved road',2,13,'#376857'));BRIDGE_TYPES=tuple((RoadType(BRIDGES,name,lanes,rate,color)for name,color,rates in(('Beam','#495765',(65,110,155)),('Arch','#934b32',(95,150,205)),('Truss','#2f6557',(85,140,195)),('Suspension','#604681',(135,215,295)),('Cable-stayed','#305f89',(125,200,275)),('Cantilever','#825d29',(105,165,225)))for lanes,rate in zip((2,4,6),rates)))
@dataclass(frozen=True)
class City:
 center:Point;radius:int
@dataclass(frozen=True)
class River:
 points:tuple[Point,...];width:int
@dataclass(frozen=True)
class Road:
 start:Point;end:Point;kind:RoadType
 @property
 def length(self):
  return hypot(self.end[0]-self.start[0],self.end[1]-self.start[1])
 @property
 def cost(self):
  return self.length*self.kind.rate
def make_rivers(rng):
 rivers=[]
 for head,end,depth in ((0.21,-0.04,0.29),(0.43,0.34,0.11),(0.81,0.67,0.47)):
  start_x=WIDTH*(head+rng.uniform(-0.055,0.055));end_x=WIDTH*(end+rng.uniform(-0.04,0.04));start_y=round(HEIGHT*(depth+rng.uniform(-0.07,0.07)));points=[];offset=0
  end_y=round(HEIGHT*rng.uniform(0.70,0.88)) if end<0 else HEIGHT+70
  phase=rng.uniform(0,tau);amplitude=rng.uniform(85,230);period=rng.uniform(180,430)
  for y in range(start_y,end_y+70,70):
   t=(y-start_y)/(end_y-start_y);offset=offset*0.8+rng.uniform(-24,24)
   x=start_x+(end_x-start_x)*t+amplitude*(sin(y/period+phase)-sin(end_y/period+phase))*(1-min(t,1)**5)+offset*(1-min(t,1))
   points.append((x,y))
  rivers.append(River(tuple(points),rng.randint(17,34)))
 return rivers
def near_river(river,x,y,padding=0):
 reach=river.width/2+padding;start_y=river.points[0][1];last=len(river.points)-1
 first=max(0,int((y-reach-start_y)//70));stop=min(last,int((y+reach-start_y)//70)+1)
 for i in range(first,stop):
  a,b=river.points[i:i+2];dx=b[0]-a[0];dy=b[1]-a[1]
  if x<min(a[0],b[0])-reach or x>max(a[0],b[0])+reach:
   continue
  t=max(0,min(1,((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy)))
  if hypot(x-a[0]-t*dx,y-a[1]-t*dy)<reach:
   return True
 return False
def make_map(seed):
 rng=random.Random(seed);rivers=make_rivers(rng)
 cities=[];sizes=(4,6,9,13,18)
 while len(cities)<CITY_COUNT:
  x=rng.randint(50,WIDTH-50);y=rng.randint(50,HEIGHT-50);radius=sizes[len(cities)]if len(cities)<len(sizes)else rng.choices(sizes,(29,30,24,12,5))[0]
  if any(near_river(river,x,y,radius+18) for river in rivers) or any((hypot(x-cx,y-cy)<57 for cx,cy in(city.center for city in cities))):
   continue
  cities.append(City((x,y),radius))
 return(rivers,cities)
def mountain_contours(seed):
 rng=random.Random(f'{seed}:mountains')
 for row in range(HEIGHT//700):
  for column in range(WIDTH//700):
   if(row,column)!=(0,0)and rng.random()<0.42:
    continue
   cx=column*700+rng.uniform(265,435);cy=row*700+rng.uniform(265,435);rx,ry=(rng.uniform(185,245),rng.uniform(130,205));angle=rng.uniform(0,tau);phase=rng.uniform(0,tau);summit=rng.randint(650,1150);outline=[]
   for step in range(96):
    theta=tau*step/96;shape=1+0.17*sin(3*theta+phase)+0.09*cos(5*theta);x=rx*shape*cos(theta);y=ry*shape*sin(theta);outline.append((x*cos(angle)-y*sin(angle),x*sin(angle)+y*cos(angle)))
   for elevation in range(100,summit,100):
    radius=(1-elevation/summit)**0.6;points=tuple(((cx+x*radius,cy+y*radius)for x,y in outline));yield(elevation,points+points[:1])
def bridge_structure(name,panels):
 """Return profile lines in span fractions and normalized heights."""
 if name=='Beam':
  yield((0,0),(1,0))
  for index in range(1,panels):
   x=index/panels;yield((x,0),(x,-0.45))
 elif name=='Arch':
  yield tuple(((i/24,-sin(pi*i/24))for i in range(25)))
  for index in range(1,panels):
   x=index/panels;yield((x,0),(x,-sin(pi*x)))
 elif name=='Truss':
  yield tuple(((i/(2*panels),0.75*(i%2))for i in range(2*panels+1)));yield((0.5/panels,0.75),(1-0.5/panels,0.75))
 elif name=='Suspension':
  def cable(x):
   if 0.25<=x<=0.75:
    return 0.2+0.8*((x-0.5)/0.25)**2
   return min(x,1-x)*4
  yield tuple(((i/32,cable(i/32))for i in range(33)))
  for x in(0.25,0.75):
   yield((x,-0.28),(x,1))
  for index in range(1,12):
   x=index/12;yield((x,0),(x,cable(x)))
 elif name=='Cable-stayed':
  for tower,anchors in((0.25,(0.02,0.1,0.4,0.48)),(0.75,(0.52,0.6,0.9,0.98))):
   yield((tower,-0.28),(tower,1))
   for x in anchors:
    yield((tower,1),(x,0))
 elif name=='Cantilever':
  yield((0,0),(0.24,0.84),(0.42,0),(0.58,0),(0.76,0.84),(1,0))
  for x in(0.24,0.76):
   yield((x,-0.38),(x,0.84))
   for offset in(-0.1,0.1):
    yield((x+offset,0),(x,0.6))
class Game:
 def __init__(self,root,seed):
  self.root=root;root.title('Road Builder');root.configure(background=LAND);screen_w,screen_h=(root.winfo_screenwidth(),root.winfo_screenheight());root.geometry(f'{min(1450,int(screen_w*0.93))}x{min(950,int(screen_h*0.86))}');root.minsize(min(620,int(screen_w*0.85)),min(380,int(screen_h*0.75)));root.columnconfigure(0,weight=1);root.rowconfigure(2,weight=1);self.category=tk.StringVar(value=P);self.choice=tk.StringVar();self.rate=tk.StringVar();self.totals=tk.StringVar();self.status=tk.StringVar();self.map_info=tk.StringVar();self.start=None;self.roads=[];self.cities=[];self.seed=seed;self.dragging=False;header=tk.Frame(root,bg=INK,padx=13,pady=8);header.grid(row=0,column=0,sticky='ew');tk.Label(header,text='Road Builder',bg=INK,fg='white',font=('TkDefaultFont',16,'bold')).pack(side='left');tk.Label(header,textvariable=self.totals,bg=INK,fg='white',font=('TkDefaultFont',11)).pack(side='right');controls=ttk.Frame(root,padding=(8,6));controls.grid(row=1,column=0,sticky='ew');ttk.Label(controls,text='Class').grid(row=0,column=0,padx=(0,4));classes=ttk.Combobox(controls,textvariable=self.category,values=(P,S,T,BRIDGES),width=10,state='readonly');classes.grid(row=0,column=1,padx=(0,8));classes.bind('<<ComboboxSelected>>',self.change_category);self.options=ttk.Combobox(controls,textvariable=self.choice,width=24,state='readonly');self.options.grid(row=0,column=2,padx=(0,8));self.options.bind('<<ComboboxSelected>>',self.change_type);ttk.Label(controls,textvariable=self.rate).grid(row=0,column=3,sticky='w');self.undo_button=ttk.Button(controls,text='Undo',command=self.undo);self.undo_button.grid(row=1,column=0,columnspan=2,sticky='w',pady=(5,0));ttk.Button(controls,text='New map',command=self.new_map).grid(row=1,column=2,sticky='w',pady=(5,0));ttk.Label(controls,textvariable=self.map_info).grid(row=1,column=3,sticky='w');view=ttk.Frame(root);view.grid(row=2,column=0,sticky='nsew');view.rowconfigure(0,weight=1);view.columnconfigure(0,weight=1);self.canvas=tk.Canvas(view,background=LAND,highlightthickness=1,highlightbackground='#a9b4a7',cursor='crosshair',scrollregion=(0,0,WIDTH,HEIGHT));self.canvas.grid(row=0,column=0,sticky='nsew');horizontal=ttk.Scrollbar(view,orient='horizontal',command=self.canvas.xview);vertical=ttk.Scrollbar(view,orient='vertical',command=self.canvas.yview);horizontal.grid(row=1,column=0,sticky='ew');vertical.grid(row=0,column=1,sticky='ns');self.canvas.configure(xscrollcommand=horizontal.set,yscrollcommand=vertical.set);footer=ttk.Frame(root,padding=(9,4));footer.grid(row=3,column=0,sticky='ew');ttk.Label(footer,textvariable=self.status).pack(anchor='w');ttk.Label(footer,text='Pan with scrollbars, arrow keys, or right-drag. Shift + wheel scrolls sideways. Esc cancels.').pack(anchor='w');self.canvas.bind('<Button-1>',self.click);self.canvas.bind('<Motion>',self.preview);self.canvas.bind('<Leave>',lambda event:self.canvas.delete('preview'));self.canvas.bind('<ButtonPress-3>',self.pan_start);self.canvas.bind('<B3-Motion>',self.pan_move);self.canvas.bind('<ButtonRelease-3>',self.pan_end);self.canvas.bind('<MouseWheel>',self.wheel);self.canvas.bind('<Button-4>',self.wheel);self.canvas.bind('<Button-5>',self.wheel)
  for key,axis,step in(('Left','x',-1),('Right','x',1),('Up','y',-1),('Down','y',1)):
   self.canvas.bind(f'<{key}>',lambda event,a=axis,s=step:self.scroll(a,s))
  root.bind('<Escape>',lambda event:self.cancel());root.bind('<Control-z>',lambda event:self.undo());root.bind('<F11>',self.toggle_fullscreen);self.change_category();self.draw_map();self.canvas.focus_set()
 @property
 def kind(self):
  return self.available[self.options.current()]
 def change_category(self,event=None):
  self.available=[kind for kind in ROAD_TYPES+BRIDGE_TYPES if kind.category==self.category.get()];self.options.configure(values=[kind.label for kind in self.available]);self.options.current(0);self.change_type()
 def change_type(self,event=None):
  self.rate.set(f'${self.kind.rate:,} / pixel');self.canvas.delete('preview');self.canvas.focus_set()
 def draw_map(self):
  self.canvas.delete('all');self.roads.clear();rivers,self.cities=make_map(self.seed)
  for x in range(200,WIDTH,200):
   self.canvas.create_line(x,0,x,HEIGHT,fill='#dae3d2')
  for y in range(200,HEIGHT,200):
   self.canvas.create_line(0,y,WIDTH,y,fill='#dae3d2')
  for elevation,contour in mountain_contours(self.seed):
   index_line=elevation%500==0;self.canvas.create_line(*contour,fill='#8e825f'if index_line else '#ada180',width=2 if index_line else 1,tags='contour')
  for river in rivers:
   points=[coordinate for point in river.points for coordinate in point];self.canvas.create_line(*points,fill='#abd2d9',width=river.width+7,smooth=True,capstyle=tk.ROUND);self.canvas.create_line(*points,fill='#74b2c7',width=river.width,smooth=True,capstyle=tk.ROUND)
  for city in self.cities:
   x,y=city.center;r=city.radius;self.canvas.create_oval(x-r,y-r,x+r,y+r,fill=INK,outline='white',width=2,tags='city')
  self.canvas.xview_moveto(0);self.canvas.yview_moveto(0);self.map_info.set(f'{len(self.cities)} cities · Map {self.seed}');self.cancel();self.update_totals()
 def new_map(self):
  from tkinter import messagebox
  if self.roads and(not messagebox.askyesno('Start a new map?','Starting a new map clears the roads and bridges you built.',parent=self.root)):
   return
  self.seed=random.randrange(1000000000);self.draw_map();self.canvas.focus_set()
 def point_at(self,event):
  x=min(WIDTH,max(0,self.canvas.canvasx(event.x)));y=min(HEIGHT,max(0,self.canvas.canvasy(event.y)))
  for city in self.cities:
   cx,cy=city.center
   if hypot(cx-x,cy-y)<=city.radius+7:
    return city.center
  return(x,y)
 def click(self,event):
  self.canvas.focus_set();point=self.point_at(event)
  if self.start is None:
   self.start=point;x,y=point;self.canvas.create_oval(x-7,y-7,x+7,y+7,outline='#c3481e',width=3,tags='anchor');self.status.set('Click a second location to build.');return
  road=Road(self.start,point,self.kind)
  if road.length==0:
   self.status.set('Choose a different end point.');return
  tag=f'road-{len(self.roads)}';self.draw_segment(road,tag);self.canvas.tag_lower(tag,'city');self.roads.append(road);self.cancel();self.update_totals();self.status.set(f'Built {road.kind.label} · {self.estimate(road)}')
 def draw_segment(self,road,tag):
  coords=(*road.start,*road.end);width=2+road.kind.lanes;dash=(7,5)if road.kind.name=='Tunnel'else();self.canvas.create_line(*coords,fill='#fffaf0',width=width+3,capstyle=tk.ROUND,tags=tag);self.canvas.create_line(*coords,fill=road.kind.color,width=width,dash=dash,capstyle=tk.ROUND,tags=tag)
  if road.kind.category==BRIDGES:
   self.draw_bridge_structure(road,tag,width)
 def draw_bridge_structure(self,road,tag,width):
  (x,y),(end_x,end_y)=sorted((road.start,road.end));dx,dy=(end_x-x,end_y-y);length=road.length;nx,ny=(dy/length,-dx/length);height=min(28,length*0.23);panels=max(3,min(12,round(length/30)))
  for side in(-1,1):
   offset=side*(width/2+1);self.canvas.create_line(x+nx*offset,y+ny*offset,end_x+nx*offset,end_y+ny*offset,fill=road.kind.color,width=2,tags=tag)
  for profile in bridge_structure(road.kind.name,panels):
   points=[(x+dx*along+nx*(width/2+up*height),y+dy*along+ny*(width/2+up*height))for along,up in profile];self.canvas.create_line(*points,fill=road.kind.color,width=2,tags=tag)
 @staticmethod
 def estimate(road):
  return f'{road.length:,.1f} px · ${road.cost:,.2f}'
 def preview(self,event):
  if self.start is None or self.dragging:
   return
  self.canvas.delete('preview');road=Road(self.start,self.point_at(event),self.kind);self.canvas.create_line(*road.start,*road.end,fill=road.kind.color,dash=(3,4),width=2,tags='preview');self.canvas.tag_raise('anchor');self.status.set(f'Click to build · {self.estimate(road)}')
 def cancel(self):
  self.start=None;self.canvas.delete('anchor','preview');self.status.set('Click a city or a map location to start building.')
 def update_totals(self):
  total=sum((road.cost for road in self.roads));bridges=sum((road.kind.category==BRIDGES for road in self.roads));self.totals.set(f'Roads {len(self.roads)-bridges:,}    ·    Bridges {bridges:,}    ·    Total ${total:,.2f}');self.undo_button.configure(state='normal'if self.roads else 'disabled')
 def undo(self):
  if self.roads:
   self.roads.pop();self.canvas.delete(f'road-{len(self.roads)}');self.update_totals();self.cancel();self.status.set('Last segment removed. Click a location to start another.')
  self.canvas.focus_set()
 def pan_start(self,event):
  self.canvas.focus_set();self.dragging=True;self.canvas.delete('preview');self.canvas.scan_mark(event.x,event.y);self.canvas.configure(cursor='fleur')
 def pan_move(self,event):
  self.canvas.scan_dragto(event.x,event.y,gain=1)
 def pan_end(self,event):
  self.dragging=False;self.canvas.configure(cursor='crosshair');self.preview(event)
 def scroll(self,axis,amount):
  self.canvas.delete('preview');view=self.canvas.xview_scroll if axis=='x'else self.canvas.yview_scroll;view(amount,'units');return 'break'
 def wheel(self,event):
  if event.num in(4,5):
   amount=-1 if event.num==4 else 1
  elif event.delta:
   steps=max(1,abs(event.delta)//120);amount=-steps if event.delta>0 else steps
  else:
   return 'break'
  return self.scroll('x'if event.state&1 else 'y',amount)
 def toggle_fullscreen(self,event):
  self.root.attributes('-fullscreen',not self.root.attributes('-fullscreen'))
from math import exp,ceil;CELL=40;PALETTE={'Sea':('#28647b',8),'Wetland':('#668d76',2.5),'Grassland':('#91a86a',1),'Farmland':('#b7ae76',1.2),'Forest':('#456b43',1.5),'Desert':('#c9b58a',1.3),'Hills':('#827e59',1.8),'Mountains':('#77736b',4),'High mountains':('#c4c3bb',6),'River':('#397e98',5)}
class Terrain:
 def __init__(self,seed):
  rng=random.Random(seed);self.phase=rng.uniform(0,tau);self.ridges=[]
  for _ in range(16):
   x,y=(rng.uniform(500,WIDTH-700),rng.uniform(400,HEIGHT-400));a=rng.uniform(0,tau)
   for j in range(-3,4):
    self.ridges.append((x+j*180*cos(a),y+j*180*sin(a),rng.uniform(650,1250)))
  self.rivers=make_rivers(random.Random(seed));self.cells={}
  for j in range(ceil(HEIGHT/CELL)):
   for i in range(ceil(WIDTH/CELL)):
    x,y=((i+0.5)*CELL,(j+0.5)*CELL);h=self.elevation(x,y);coast=420+220*sin(y/310+self.phase)+110*sin(y/125);bay=max(exp(-((x-850)/600)**2-((y-HEIGHT*f)/340)**2)for f in(0.22,0.48,0.72));moisture=sin(x/420+self.phase)+cos(y/350)+0.45*sin((x+y)/130)
    if x<coast+850*bay or y>HEIGHT-130-90*sin(x/240):
     k='Sea'
    elif h>950:
     k='High mountains'
    elif h>580:
     k='Mountains'
    elif h>300:
     k='Hills'
    elif x<coast+850*bay+90:
     k='Wetland'
    elif moisture>0.65:
     k='Forest'
    elif moisture<-1.25:
     k='Desert'
    elif moisture<0.05:
     k='Farmland'
    else:
     k='Grassland'
    self.cells[i,j]=(k,h)
  self.cities=[]
  for _ in range(40000):
   if len(self.cities)>=CITY_COUNT:
    break
   x,y=(rng.uniform(60,WIDTH-60),rng.uniform(60,HEIGHT-60))
   if self.at((x,y))[0]in('Sea','River','Mountains','High mountains','Wetland'):
    continue
   if any((hypot(x-c.center[0],y-c.center[1])<65 for c in self.cities)):
    continue
   self.cities.append(City((x,y),rng.choices((4,6,9,13,18),(25,30,24,14,7))[0]))
 def elevation(self,x,y):
  return max((h*exp(-((x-a)**2+(y-b)**2)/105000)for a,b,h in self.ridges))
 def at(self,p):
  x,y=p;k,h=self.cells[min(ceil(WIDTH/CELL)-1,max(0,int(x/CELL))),min(ceil(HEIGHT/CELL)-1,max(0,int(y/CELL)))]
  if k!='Sea' and any(near_river(r,x,y) for r in self.rivers):
   return('River',h)
  return(k,h)
 def zone(self,p):
  x,y=p
  for c in sorted(self.cities,key=lambda c:c.radius,reverse=True):
   d=hypot(x-c.center[0],y-c.center[1])
   if c.radius>=13 and d<c.radius*4:
    return('Urban',2.4)
   if c.radius>=9 and d<c.radius*10:
    return('Suburban',1.5)
   if d<c.radius*3:
    return('Town',1.2)
  return('Rural',1.0)
def curve(points):
 if len(points)<3:
  return tuple(points)
 out=[points[0]]
 for i in range(len(points)-1):
  a,b,c,d=(points[max(0,i-1)],points[i],points[i+1],points[min(len(points)-1,i+2)]);n=max(8,ceil(hypot(c[0]-b[0],c[1]-b[1])/12))
  for j in range(1,n+1):
   t=j/n;out.append(tuple((max(0,min(limit,0.5*(2*b[k]+(-a[k]+c[k])*t+(2*a[k]-5*b[k]+4*c[k]-d[k])*t*t+(-a[k]+3*b[k]-3*c[k]+d[k])*t**3)))for k,limit in enumerate((WIDTH,HEIGHT)))))
 return tuple(out)
@dataclass
class Route:
 points:tuple;kind:RoadType;terrain:Terrain
 @property
 def start(self):
  return self.points[0]
 @property
 def end(self):
  return self.points[-1]
 @property
 def length(self):
  return sum((hypot(b[0]-a[0],b[1]-a[1])for a,b in zip(self.points,self.points[1:])))
 @property
 def cost(self):
  total=0
  for a,b in zip(self.points,self.points[1:]):
   length=hypot(b[0]-a[0],b[1]-a[1]);n=max(1,ceil(length/10))
   for j in range(n):
    t=(j+0.5)/n;p=tuple((a[k]+(b[k]-a[k])*t for k in(0,1)));terrain,h=self.terrain.at(p);m=PALETTE[terrain][1]
    if self.kind.category==BRIDGES and terrain in('Sea','River'):
     m=1.6
    elif self.kind.name=='Tunnel':
     m=1+(m-1)*0.45
    total+=length/n*self.kind.rate*m*self.terrain.zone(p)[1]
  return total
class AdvancedGame(Game):
 def __init__(self,root,seed):
  self.zoom=1;self.scale=1;self.waypoints=[];self.terrain=None;self.zoom_text=tk.StringVar(master=root,value='100%');super().__init__(root,seed);controls=root.grid_slaves(row=1,column=0)[0]
  zoom_controls=ttk.Frame(controls);zoom_controls.grid(row=2,column=0,columnspan=4,sticky='w',pady=(5,0))
  for label,cmd,width in (('−',lambda:self.zoom_by(1/1.25),3),('+',lambda:self.zoom_by(1.25),3)):
   ttk.Button(zoom_controls,text=label,command=cmd,width=width).pack(side='left',padx=(0,4))
  ttk.Label(zoom_controls,textvariable=self.zoom_text,width=6).pack(side='left')
  for label,cmd in (('Fit map',self.fit),('Build curve',self.finish)):
   ttk.Button(zoom_controls,text=label,command=cmd,width=11).pack(side='left',padx=(0,4))
  self.canvas.bind('<Shift-Button-1>',self.waypoint);root.bind('<Return>',lambda e:self.finish());self.canvas.bind('<Configure>',lambda e:self.resize())
  for key in ('plus','equal','KP_Add'):
   root.bind(f'<{key}>',lambda e:self.zoom_by(1.25))
  for key in ('minus','KP_Subtract'):
   root.bind(f'<{key}>',lambda e:self.zoom_by(1/1.25))
 def fit(self):
  self.set_zoom(0.25)
 def resize(self):
  if self.zoom<1:
   self.set_zoom(self.zoom)
 def set_zoom(self,z,event=None):
  z=max(0.25,min(4,z));w,h=self.canvas.winfo_width(),self.canvas.winfo_height();fit=min(0.25,max(1,w-4)/WIDTH,max(1,h-4)/HEIGHT)
  scale=z if z>=1 else fit+(1-fit)*(z-0.25)/0.75
  self.zoom=z;self.zoom_text.set(f'{z:.0%}')
  if scale==self.scale:
   return
  ex,ey=(event.x,event.y) if event else (w/2,h/2);x=self.canvas.canvasx(ex)/self.scale;y=self.canvas.canvasy(ey)/self.scale
  self.canvas.delete('preview');self.canvas.scale('all',0,0,scale/self.scale,scale/self.scale);self.scale=scale
  for item,width in self.river_items:
   self.canvas.itemconfigure(item,width=max(1,width*scale))
  self.canvas.configure(scrollregion=(0,0,WIDTH*scale,HEIGHT*scale))
  self.canvas.xview_moveto(0 if z==0.25 else (x*scale-ex)/(WIDTH*scale));self.canvas.yview_moveto(0 if z==0.25 else (y*scale-ey)/(HEIGHT*scale))
 def zoom_by(self,f,event=None):
  self.set_zoom(self.zoom*f,event);return 'break'
 def wheel(self,event):
  if event.state&1:
   return super().wheel(event)
  return self.zoom_by(1.2 if event.num==4 or event.delta>0 else 1/1.2,event)
 def draw_map(self):
  self.canvas.delete('all');self.roads.clear();self.scale=1;self.river_items=[];self.terrain=Terrain(self.seed);self.cities=self.terrain.cities;rng=random.Random(self.seed)
  for(i,j),(k,h)in self.terrain.cells.items():
   color=PALETTE[k][0];v=int(color[1:],16);noise=rng.randint(-5,5);color='#'+''.join((f'{max(0,min(255,(v>>shift&255)+noise)):02x}'for shift in(16,8,0)));self.canvas.create_rectangle(i*CELL,j*CELL,(i+1)*CELL,(j+1)*CELL,fill=color,outline='')
  for(i,j),(k,h)in self.terrain.cells.items():
   if k=='Sea':
    continue
   for di,dj in((1,0),(0,1)):
    other=self.terrain.cells.get((i+di,j+dj))
    if other and other[0]!='Sea'and(int(h/150)!=int(other[1]/150)):
     x,y=(i*CELL,j*CELL);coords=(x+CELL,y,x+CELL,y+CELL)if di else(x,y+CELL,x+CELL,y+CELL);self.canvas.create_line(*coords,fill='#665f50',width=1)
  for r in self.terrain.rivers:
   item=self.canvas.create_line(*r.points,fill='#397e98',width=r.width,capstyle=tk.ROUND,joinstyle=tk.ROUND);self.river_items.append((item,r.width))
  for c in self.cities:
   x,y=c.center;r=c.radius
   if r>=9:
    for factor,color in((9,'#aaa18c'),(4,'#817d78')):
     if factor==4 and r<13:
      continue
     radius=r*factor;self.canvas.create_oval(x-radius,y-radius,x+radius,y+radius,outline=color,width=3,dash=(4,3))
   self.canvas.create_oval(x-r,y-r,x+r,y+r,fill=INK,outline='white',width=2,tags='city')
  self.canvas.configure(scrollregion=(0,0,WIDTH,HEIGHT));self.cancel();self.update_totals();self.map_info.set(f'{len(self.cities)} cities · Map {self.seed}');self.set_zoom(self.zoom);self.canvas.xview_moveto(0);self.canvas.yview_moveto(0)
 def point_at(self,event):
  x=max(0,min(WIDTH,self.canvas.canvasx(event.x)/self.scale));y=max(0,min(HEIGHT,self.canvas.canvasy(event.y)/self.scale))
  for c in self.cities:
   if hypot(x-c.center[0],y-c.center[1])<=c.radius+7/self.scale:
    return c.center
  return(x,y)
 def coords(self,points):
  return tuple((v*self.scale for p in points for v in p))
 def waypoint(self,event):
  self.waypoints.append(self.point_at(event));self.start=self.waypoints[0];self.preview(event);return 'break'
 def click(self,event):
  self.canvas.focus_set();self.waypoints.append(self.point_at(event));self.start=self.waypoints[0]
  if len(self.waypoints)>1:
   self.finish()
  else:
   self.status.set('Click end to build; Shift-click adds curve waypoints; Enter finishes.')
 def finish(self):
  if len(self.waypoints)<2:
   return
  pts=tuple(self.waypoints)if self.kind.category==BRIDGES else curve(self.waypoints);road=Route(pts,self.kind,self.terrain)
  if road.length<1:
   return
  self.draw_segment(road,f'road-{len(self.roads)}');self.roads.append(road);self.cancel();self.update_totals();self.status.set('Built · '+self.estimate(road))
 def draw_segment(self,road,tag):
  w=max(2,(2+road.kind.lanes)*self.scale);self.canvas.create_line(*self.coords(road.points),fill='#fffaf0',width=w+2,tags=tag,capstyle=tk.ROUND,joinstyle=tk.ROUND);self.canvas.create_line(*self.coords(road.points),fill=road.kind.color,width=w,tags=tag,dash=(7,5)if road.kind.name=='Tunnel'else(),capstyle=tk.ROUND,joinstyle=tk.ROUND)
  if road.kind.category==BRIDGES:
   for a,b in zip(road.points,road.points[1:]):
    if a==b:
     continue
    temp=Road(a,b,road.kind);marker=tag+'-profile';super().draw_bridge_structure(temp,marker,2+road.kind.lanes);self.canvas.scale(marker,0,0,self.scale,self.scale);self.canvas.addtag_withtag(tag,marker);self.canvas.dtag(marker,marker)
  self.canvas.tag_raise('city')
 def preview(self,event):
  if self.dragging:
   return
  p=self.point_at(event);k,h=self.terrain.at(p);zone,m=self.terrain.zone(p);self.canvas.delete('preview')
  if not self.waypoints:
   self.status.set(f'{k} · {h:.0f} m · {zone} · Click to start');return
  pts=self.waypoints+[p];pts=tuple(pts)if self.kind.category==BRIDGES else curve(pts);r=Route(pts,self.kind,self.terrain);self.canvas.create_line(*self.coords(pts),fill='#fff4bc',width=3,dash=(4,3),tags='preview');self.status.set(f'{k} · {zone} · {self.estimate(r)} · Shift-click waypoint / click finish')
 def cancel(self):
  self.waypoints.clear();super().cancel()
Game=AdvancedGame
def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--seed',type=int,help='recreate a particular map');args=parser.parse_args();root=tk.Tk();seed=args.seed if args.seed is not None else random.randrange(1000000000);Game(root,seed);root.mainloop()
if __name__=='__main__':
 main()
