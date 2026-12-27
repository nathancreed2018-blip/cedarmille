"""Road Builder, a standalone Tkinter sandbox. Run: python road_builder.py"""
from pathlib import Path
import argparse
import json
from bisect import bisect_right
from time import perf_counter
from dataclasses import dataclass
from math import acos, atan2, cos, hypot, isfinite, pi, sin, sqrt, tau
import random
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from functools import cached_property
WIDTH, HEIGHT = (20000, 30000)
CITY_COUNT = 440
RIVER_COUNT = (9, 13)
LAND = '#e6ecdc'
INK = '#1d332b'
Point = tuple[float, float]

@dataclass(frozen=True)
class RoadType:
    category: str
    name: str
    lanes: int
    rate: int
    color: str

    @property
    def label(self):
        if self.category in (BOUNDARIES, *POINT_CLASSES):
            return self.name
        unit = 'lane' if self.lanes == 1 else 'lanes'
        return f'{self.name} · {self.lanes} {unit}'
BOUNDARIES = 'Boundaries'
CITIES = 'Cities'
INFRA = 'Infrastructure'
INFRA_FOLDERS = ('Infra: Fuel & transport', 'Infra: Emergency & health', 'Infra: Schools & civic', 'Infra: Utilities & water', 'Infra: Commerce & recreation', 'Infra: Housing')
POINT_CLASSES = (CITIES, *INFRA_FOLDERS)
WATER_LIMIT = 5
METERS_PER_MAP_PIXEL = 0.1
CITY_SIZES = {'Small': 6, 'Medium': 9, 'Large': 18}
P, S, T, Q = ('Primary', 'Secondary', 'Tertiary', 'Quaternary')
BRIDGES = 'Bridges'
ROAD_TYPES = (RoadType(P, 'Tunnel', 2, 115, '#8b4059'), RoadType(P, 'Tunnel', 4, 190, '#8b4059'), RoadType(P, 'Highway', 4, 55, '#a64726'), RoadType(P, 'Highway', 6, 80, '#a64726'), RoadType(P, 'Highway', 8, 105, '#a64726'), RoadType(S, 'Tunnel', 2, 95, '#63538d'), RoadType(S, 'Highway', 2, 30, '#435c91'), RoadType(S, 'Highway', 4, 48, '#435c91'), RoadType(S, 'Road', 2, 18, '#435c91'), RoadType(T, 'Tunnel', 2, 75, '#275f55'), RoadType(T, 'Gravel road', 1, 4, '#876342'), RoadType(T, 'Gravel road', 2, 7, '#876342'), RoadType(T, 'Paved road', 1, 8, '#376857'), RoadType(T, 'Paved road', 2, 13, '#376857'))
BRIDGE_TYPES = tuple((RoadType(BRIDGES, name, lanes, rate, color) for name, color, rates in (('Beam', '#495765', (65, 110, 155)), ('Arch', '#934b32', (95, 150, 205)), ('Truss', '#2f6557', (85, 140, 195)), ('Suspension', '#604681', (135, 215, 295)), ('Cable-stayed', '#305f89', (125, 200, 275)), ('Cantilever', '#825d29', (105, 165, 225))) for lanes, rate in zip((2, 4, 6), rates)))
ROAD_TYPES += (RoadType(P, 'Ring road', 6, 100, '#9c522a'), RoadType(P, 'Collector-distributor', 4, 61, '#b15c38'), RoadType(S, 'Parkway', 4, 38, '#547043'), RoadType(S, 'Bus corridor', 2, 23, '#46639a'), RoadType(Q, 'Pedestrian street', 1, 5, '#647052'), RoadType(Q, 'Shared street', 2, 9, '#7b6753'), RoadType(Q, 'Neighborhood lane', 1, 4, '#717953'), RoadType(Q, 'Alley', 1, 3, '#7a7167'), RoadType(Q, 'Access road', 2, 8, '#526d59'), RoadType(Q, 'Cul-de-sac', 2, 10, '#576d77'), RoadType(Q, 'Farm track', 1, 2, '#8a704d'), RoadType(Q, 'Forest road', 2, 6, '#4a7251'), RoadType(P, 'Expressway', 6, 92, '#944325'), RoadType(S, 'Boulevard', 4, 42, '#565486'), RoadType(T, 'Local street', 2, 11, '#476446'), RoadType(T, 'Service road', 1, 6, '#686650'), RoadType(T, 'Cycleway', 2, 5, '#267069'))
BRIDGE_TYPES += tuple((RoadType(BRIDGES, name, lanes, rate, color) for name, color, rates in (('Viaduct', '#605a78', (105, 165, 225)), ('Covered bridge', '#805941', (85, 135, 185)), ('Bascule bridge', '#496b72', (130, 195, 260))) for lanes, rate in zip((2, 4, 6), rates)))
BOUNDARY_TYPES = (RoadType(BOUNDARIES, 'Purple', 0, 0, '#663399'), RoadType(BOUNDARIES, 'Orange', 0, 0, '#c45100'), RoadType(BOUNDARIES, 'Teal', 0, 0, '#00786d'))
CITY_TYPES = tuple((RoadType(CITIES, size, 0, 0, '#ff1493') for size in CITY_SIZES))
INFRA_TYPES = (RoadType('Infra: Fuel & transport', 'Freight depot', 0, 0, '#57645f'), RoadType('Infra: Fuel & transport', 'Helipad', 0, 0, '#57645f'), RoadType('Infra: Emergency & health', 'Rescue center', 0, 0, '#57645f'), RoadType('Infra: Emergency & health', 'Urgent care', 0, 0, '#57645f'), RoadType('Infra: Utilities & water', 'Pumping station', 0, 0, '#57645f'), RoadType('Infra: Utilities & water', 'Floodgate', 0, 0, '#57645f'), RoadType('Infra: Utilities & water', 'Reservoir', 0, 0, '#57645f'), RoadType('Infra: Commerce & recreation', 'Campground', 0, 0, '#57645f'), RoadType('Infra: Commerce & recreation', 'Repair shop', 0, 0, '#57645f'), RoadType('Infra: Commerce & recreation', 'Market', 0, 0, '#57645f'), RoadType('Infra: Fuel & transport', 'Gas station', 0, 0, '#875329'), RoadType('Infra: Fuel & transport', 'EV charging', 0, 0, '#875329'), RoadType('Infra: Fuel & transport', 'Bus terminal', 0, 0, '#875329'), RoadType('Infra: Fuel & transport', 'Train station', 0, 0, '#875329'), RoadType('Infra: Fuel & transport', 'Airport', 0, 0, '#875329'), RoadType('Infra: Fuel & transport', 'Ferry terminal', 0, 0, '#875329'), RoadType('Infra: Fuel & transport', 'Truck stop', 0, 0, '#875329'), RoadType('Infra: Fuel & transport', 'Parking garage', 0, 0, '#875329'), RoadType('Infra: Emergency & health', 'Hospital', 0, 0, '#a83248'), RoadType('Infra: Emergency & health', 'Clinic', 0, 0, '#a83248'), RoadType('Infra: Emergency & health', 'Fire station', 0, 0, '#a83248'), RoadType('Infra: Emergency & health', 'Police station', 0, 0, '#a83248'), RoadType('Infra: Emergency & health', 'Ambulance station', 0, 0, '#a83248'), RoadType('Infra: Emergency & health', 'Emergency shelter', 0, 0, '#a83248'), RoadType('Infra: Schools & civic', 'School', 0, 0, '#57458b'), RoadType('Infra: Schools & civic', 'University', 0, 0, '#57458b'), RoadType('Infra: Schools & civic', 'Library', 0, 0, '#57458b'), RoadType('Infra: Schools & civic', 'City hall', 0, 0, '#57458b'), RoadType('Infra: Schools & civic', 'Post office', 0, 0, '#57458b'), RoadType('Infra: Schools & civic', 'Community center', 0, 0, '#57458b'), RoadType('Infra: Schools & civic', 'Courthouse', 0, 0, '#57458b'), RoadType('Infra: Utilities & water', 'Dam', 0, 0, '#1b6180'), RoadType('Infra: Utilities & water', 'Power station', 0, 0, '#1b6180'), RoadType('Infra: Utilities & water', 'Solar farm', 0, 0, '#1b6180'), RoadType('Infra: Utilities & water', 'Wind farm', 0, 0, '#1b6180'), RoadType('Infra: Utilities & water', 'Substation', 0, 0, '#1b6180'), RoadType('Infra: Utilities & water', 'Water treatment', 0, 0, '#1b6180'), RoadType('Infra: Utilities & water', 'Water tower', 0, 0, '#1b6180'), RoadType('Infra: Utilities & water', 'Wastewater plant', 0, 0, '#1b6180'), RoadType('Infra: Utilities & water', 'Recycling center', 0, 0, '#1b6180'), RoadType('Infra: Commerce & recreation', 'Grocery store', 0, 0, '#39734b'), RoadType('Infra: Commerce & recreation', 'Shopping center', 0, 0, '#39734b'), RoadType('Infra: Commerce & recreation', 'Hotel', 0, 0, '#39734b'), RoadType('Infra: Commerce & recreation', 'Warehouse', 0, 0, '#39734b'), RoadType('Infra: Commerce & recreation', 'Factory', 0, 0, '#39734b'), RoadType('Infra: Commerce & recreation', 'Stadium', 0, 0, '#39734b'), RoadType('Infra: Commerce & recreation', 'Park', 0, 0, '#39734b'), RoadType('Infra: Commerce & recreation', 'Marina', 0, 0, '#39734b'))
INFRA_TYPES += tuple(RoadType(folder, name, 0, 0, "#57645f") for folder, name in (('Infra: Fuel & transport', 'Bike share'), ('Infra: Fuel & transport', 'Transit depot'), ('Infra: Fuel & transport', 'Cargo port'), ('Infra: Fuel & transport', 'Service plaza'), ('Infra: Fuel & transport', 'Car wash'), ('Infra: Fuel & transport', 'Vehicle inspection station'), ('Infra: Emergency & health', 'Trauma center'), ('Infra: Emergency & health', 'Animal hospital'), ('Infra: Emergency & health', 'Search and rescue base'), ('Infra: Emergency & health', 'Public health center'), ('Infra: Schools & civic', 'Museum'), ('Infra: Schools & civic', 'Kindergarten'), ('Infra: Schools & civic', 'Technical college'), ('Infra: Schools & civic', 'Town square'), ('Infra: Schools & civic', 'Cultural center'), ('Infra: Utilities & water', 'Stormwater basin'), ('Infra: Utilities & water', 'Desalination plant'), ('Infra: Utilities & water', 'Battery storage'), ('Infra: Utilities & water', 'District heating plant'), ('Infra: Utilities & water', 'Radio tower'), ('Infra: Commerce & recreation', 'Restaurant'), ('Infra: Commerce & recreation', 'Bakery'), ('Infra: Commerce & recreation', 'Farmers market'), ('Infra: Commerce & recreation', 'Cinema'), ('Infra: Commerce & recreation', 'Aquatic center'), ('Infra: Commerce & recreation', 'Playground'), ('Infra: Commerce & recreation', 'Sports complex'), ('Infra: Commerce & recreation', 'Botanical garden')))
INFRA_TYPES += tuple(RoadType('Infra: Housing', name, 0, 0, '#845d45') for name in ('Detached house', 'Townhouse', 'Duplex', 'Apartment building', 'Mobile home', 'Cabin'))

@dataclass(frozen=True)
class City:
    center: Point
    radius: int

@dataclass(frozen=True)
class River:
    points: tuple[Point, ...]
    width: int

@dataclass(frozen=True)
class Road:
    start: Point
    end: Point
    kind: RoadType

    @property
    def length(self):
        return hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])

    @property
    def cost(self):
        return self.length * self.kind.rate

def make_map(seed):
    rng = random.Random(seed)
    rivers = []
    count = rng.randint(*RIVER_COUNT)
    for index in range(count):
        center = (index + 0.5) * WIDTH / count
        phase = rng.uniform(0, 6.28)
        amplitude = rng.uniform(90, 220)
        drift = rng.uniform(-145, 145)
        points = []
        offset = 0
        for y in range(-80, HEIGHT + 160, 70):
            offset = offset * 0.8 + rng.uniform(-19, 19)
            x = center + amplitude * sin(y / 300 + phase)
            x += drift * (y / HEIGHT - 0.5) + offset
            points.append((x, y))
        rivers.append(River(tuple(points), rng.randint(12, 48)))
    cities = []
    sizes = (4, 6, 9, 13, 18)
    while len(cities) < CITY_COUNT:
        x = rng.randint(50, WIDTH - 50)
        y = rng.randint(50, HEIGHT - 50)
        radius = sizes[len(cities)] if len(cities) < len(sizes) else rng.choices(sizes, (29, 30, 24, 12, 5))[0]
        row, fraction = divmod(y + 80, 70)
        near_water = False
        for river in rivers:
            left_x = river.points[row][0]
            right_x = river.points[row + 1][0]
            river_x = left_x + (right_x - left_x) * fraction / 70
            if abs(river_x - x) < river.width / 2 + radius + 18:
                near_water = True
                break
        if near_water or any((hypot(x - cx, y - cy) < 57 for cx, cy in (city.center for city in cities))):
            continue
        cities.append(City((x, y), radius))
    return (rivers, cities)

def mountain_contours(seed):
    rng = random.Random(f'{seed}:mountains')
    for row in range(HEIGHT // 700):
        for column in range(WIDTH // 700):
            if (row, column) != (0, 0) and rng.random() < 0.42:
                continue
            cx = column * 700 + rng.uniform(265, 435)
            cy = row * 700 + rng.uniform(265, 435)
            rx, ry = (rng.uniform(185, 245), rng.uniform(130, 205))
            angle = rng.uniform(0, tau)
            phase = rng.uniform(0, tau)
            summit = rng.randint(650, 1150)
            outline = []
            for step in range(96):
                theta = tau * step / 96
                shape = 1 + 0.17 * sin(3 * theta + phase) + 0.09 * cos(5 * theta)
                x = rx * shape * cos(theta)
                y = ry * shape * sin(theta)
                outline.append((x * cos(angle) - y * sin(angle), x * sin(angle) + y * cos(angle)))
            for elevation in range(100, summit, 100):
                radius = (1 - elevation / summit) ** 0.6
                points = tuple(((cx + x * radius, cy + y * radius) for x, y in outline))
                yield (elevation, points + points[:1])

def bridge_structure(name, panels):
    """Return profile lines in span fractions and normalized heights."""
    if name == 'Beam':
        yield ((0, 0), (1, 0))
        for index in range(1, panels):
            x = index / panels
            yield ((x, 0), (x, -0.45))
    elif name == 'Arch':
        yield tuple(((i / 24, -sin(pi * i / 24)) for i in range(25)))
        for index in range(1, panels):
            x = index / panels
            yield ((x, 0), (x, -sin(pi * x)))
    elif name == 'Truss':
        yield tuple(((i / (2 * panels), 0.75 * (i % 2)) for i in range(2 * panels + 1)))
        yield ((0.5 / panels, 0.75), (1 - 0.5 / panels, 0.75))
    elif name == 'Suspension':

        def cable(x):
            if 0.25 <= x <= 0.75:
                return 0.2 + 0.8 * ((x - 0.5) / 0.25) ** 2
            return min(x, 1 - x) * 4
        yield tuple(((i / 32, cable(i / 32)) for i in range(33)))
        for x in (0.25, 0.75):
            yield ((x, -0.28), (x, 1))
        for index in range(1, 12):
            x = index / 12
            yield ((x, 0), (x, cable(x)))
    elif name == 'Cable-stayed':
        for tower, anchors in ((0.25, (0.02, 0.1, 0.4, 0.48)), (0.75, (0.52, 0.6, 0.9, 0.98))):
            yield ((tower, -0.28), (tower, 1))
            for x in anchors:
                yield ((tower, 1), (x, 0))
    elif name == 'Cantilever':
        yield ((0, 0), (0.24, 0.84), (0.42, 0), (0.58, 0), (0.76, 0.84), (1, 0))
        for x in (0.24, 0.76):
            yield ((x, -0.38), (x, 0.84))
            for offset in (-0.1, 0.1):
                yield ((x + offset, 0), (x, 0.6))

class Game:

    def __init__(self, root, seed):
        self.root = root
        root.title('cedarmille.com 2.0.0')
        root.configure(background=LAND)
        screen_w, screen_h = (root.winfo_screenwidth(), root.winfo_screenheight())
        root.geometry(f'{min(1450, int(screen_w * 0.93))}x{min(950, int(screen_h * 0.86))}')
        root.minsize(min(620, int(screen_w * 0.85)), min(380, int(screen_h * 0.75)))
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)
        self.category = tk.StringVar(value=P)
        self.choice = tk.StringVar()
        self.rate = tk.StringVar()
        self.totals = tk.StringVar()
        self.status = tk.StringVar()
        self.map_info = tk.StringVar()
        self.start = None
        self.roads = []
        self.cities = []
        self.seed = seed
        self.dragging = False
        header = tk.Frame(root, bg=INK, padx=13, pady=8)
        header.grid(row=0, column=0, sticky='ew')
        tk.Label(header, text='cedarmille.com 2.0.0', bg=INK, fg='white', font=('TkDefaultFont', 16, 'bold')).pack(side='left')
        tk.Label(header, textvariable=self.totals, bg=INK, fg='white', justify='right', font=('TkDefaultFont', 11)).pack(side='right')
        controls = ttk.Frame(root, padding=(8, 6))
        controls.grid(row=1, column=0, sticky='ew')
        ttk.Label(controls, text='Class').grid(row=0, column=0, padx=(0, 4))
        classes = ttk.Combobox(controls, textvariable=self.category, values=(P, S, T, Q, BRIDGES, BOUNDARIES, *POINT_CLASSES), width=13, state='readonly')
        classes.grid(row=0, column=1, padx=(0, 8), sticky='ew')
        classes.bind('<<ComboboxSelected>>', self.change_category)
        self.options = ttk.Combobox(controls, textvariable=self.choice, width=24, state='readonly')
        self.options.grid(row=0, column=2, padx=(0, 8), sticky='ew')
        self.options.bind('<<ComboboxSelected>>', self.change_type)
        ttk.Label(controls, textvariable=self.rate).grid(row=0, column=3, sticky='w')
        self.undo_button = ttk.Button(controls, text='Undo', command=self.undo)
        self.undo_button.grid(row=1, column=0, columnspan=2, sticky='w', pady=(5, 0))
        maps = ttk.Frame(controls)
        maps.grid(row=1, column=2, sticky='ew', pady=(5, 0))
        ttk.Button(maps, text='New blank', command=self.new_map).pack(side='left', expand=True)
        ttk.Button(maps, text='New terrain', command=lambda: self.new_map(blank=False)).pack(side='left', expand=True, padx=(4, 0))
        ttk.Label(controls, textvariable=self.map_info).grid(row=1, column=3, sticky='w')
        view = ttk.Frame(root)
        view.grid(row=2, column=0, sticky='nsew')
        view.rowconfigure(0, weight=1)
        view.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(view, background=LAND, highlightthickness=0, borderwidth=0, cursor='crosshair', scrollregion=(0, 0, WIDTH, HEIGHT))
        self.canvas.grid(row=0, column=0, sticky='nsew')
        horizontal = ttk.Scrollbar(view, orient='horizontal', command=self.canvas.xview)
        vertical = ttk.Scrollbar(view, orient='vertical', command=self.canvas.yview)
        horizontal.grid(row=1, column=0, sticky='ew')
        vertical.grid(row=0, column=1, sticky='ns')
        self.canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        footer = ttk.Frame(root, padding=(9, 4))
        footer.grid(row=3, column=0, sticky='ew')
        ttk.Label(footer, textvariable=self.status, justify='left').pack(anchor='w')
        ttk.Label(footer, text='Right-drag to pan · Wheel to zoom · Esc to cancel').pack(anchor='w')
        self.canvas.bind('<Button-1>', self.click)
        self.canvas.bind('<Motion>', self.preview)
        self.canvas.bind('<Leave>', lambda event: self.canvas.delete('preview'))
        self.canvas.bind('<ButtonPress-3>', self.pan_start)
        self.canvas.bind('<B3-Motion>', self.pan_move)
        self.canvas.bind('<ButtonRelease-3>', self.pan_end)
        self.canvas.bind('<MouseWheel>', self.wheel)
        self.canvas.bind('<Button-4>', self.wheel)
        self.canvas.bind('<Button-5>', self.wheel)
        for key, axis, step in (('Left', 'x', -1), ('Right', 'x', 1), ('Up', 'y', -1), ('Down', 'y', 1)):
            self.canvas.bind(f'<{key}>', lambda event, a=axis, s=step: self.scroll(a, s))
        root.bind('<Escape>', lambda event: self.cancel())
        root.bind('<Control-z>', lambda event: self.undo())
        root.bind('<F11>', self.toggle_fullscreen)
        self.change_category()
        self.draw_map()
        self.canvas.focus_set()

    @property
    def kind(self):
        return self.available[self.options.current()]

    def change_category(self, event=None):
        previous = self.kind.category if hasattr(self, 'available') else None
        category = self.category.get()
        if previous is not None and previous != category and {previous, category} & {BOUNDARIES, *POINT_CLASSES}:
            self.cancel()
        self.available = [kind for kind in ROAD_TYPES + BRIDGE_TYPES + BOUNDARY_TYPES + CITY_TYPES + INFRA_TYPES if kind.category == category]
        self.options.configure(values=[kind.label for kind in self.available])
        self.options.current(0)
        self.change_type()
        if any((value in POINT_CLASSES for value in (category, previous))):
            self.cancel()

    def change_type(self, event=None):
        self.rate.set({BOUNDARIES: 'Free to draw', CITIES: 'Click to place', INFRA: 'Free map marker'}.get(self.kind.category, f'${self.kind.rate:,} / pixel'))
        self.canvas.delete('preview')
        self.canvas.focus_set()

    def draw_map(self):
        self.canvas.delete('all')
        self.roads.clear()
        rivers, self.cities = make_map(self.seed)
        for x in range(200, WIDTH, 200):
            self.canvas.create_line(x, 0, x, HEIGHT, fill='#dae3d2')
        for y in range(200, HEIGHT, 200):
            self.canvas.create_line(0, y, WIDTH, y, fill='#dae3d2')
        for elevation, contour in mountain_contours(self.seed):
            index_line = elevation % 500 == 0
            self.canvas.create_line(*contour, fill='#8e825f' if index_line else '#ada180', width=2 if index_line else 1, tags='contour')
        for river in rivers:
            points = [coordinate for point in river.points for coordinate in point]
            self.canvas.create_line(*points, fill='#abd2d9', width=river.width + 7, smooth=True, capstyle=tk.ROUND)
            self.canvas.create_line(*points, fill='#74b2c7', width=river.width, smooth=True, capstyle=tk.ROUND)
        for city in self.cities:
            x, y = city.center
            r = city.radius
            self.canvas.create_oval(x - r, y - r, x + r, y + r, fill=INK, outline='white', width=2, tags='city')
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.map_info.set(f'{len(self.cities)} cities · Map {self.seed}')
        self.cancel()
        self.update_totals()

    def new_map(self, blank=True):
        from tkinter import messagebox
        if (self.roads or self.cities or self.facilities or self.units or self.zones or self.signs or self.wrecks or self.terrain.paint) and (not messagebox.askyesno('Start a new map?', 'Starting a new map clears your cities, roads, bridges, boundaries, and infrastructure.', parent=self.root)):
            return
        self.blank = blank
        self.varied_terrain = True
        self.seed = random.randrange(1000000000)
        self.draw_map()
        self.canvas.focus_set()
        return True

    def point_at(self, event):
        x = min(WIDTH, max(0, self.canvas.canvasx(event.x)))
        y = min(HEIGHT, max(0, self.canvas.canvasy(event.y)))
        for city in self.cities:
            cx, cy = city.center
            if hypot(cx - x, cy - y) <= city.radius + 7:
                return city.center
        return (x, y)

    def click(self, event):
        self.canvas.focus_set()
        point = self.point_at(event)
        if self.start is None:
            self.start = point
            x, y = point
            self.canvas.create_oval(x - 7, y - 7, x + 7, y + 7, outline='#c3481e', width=3, tags='anchor')
            self.status.set('Click a second location to build.')
            return
        road = Road(self.start, point, self.kind)
        if road.length == 0:
            self.status.set('Choose a different end point.')
            return
        tag = f'road-{len(self.roads)}'
        self.draw_segment(road, tag)
        self.canvas.tag_lower(tag, 'city')
        self.roads.append(road)
        self.cancel()
        self.update_totals()
        self.status.set(f'Built {road.kind.label} · {self.estimate(road)}')

    def draw_segment(self, road, tag):
        coords = (*road.start, *road.end)
        width = 2 + road.kind.lanes
        dash = (7, 5) if road.kind.name == 'Tunnel' else ()
        self.canvas.create_line(*coords, fill='#fffaf0', width=width + 3, capstyle=tk.ROUND, tags=tag)
        self.canvas.create_line(*coords, fill=road.kind.color, width=width, dash=dash, capstyle=tk.ROUND, tags=tag)
        if road.kind.category == BRIDGES:
            self.draw_bridge_structure(road, tag, width)

    def draw_bridge_structure(self, road, tag, width):
        (x, y), (end_x, end_y) = sorted((road.start, road.end))
        dx, dy = (end_x - x, end_y - y)
        length = road.length
        nx, ny = (dy / length, -dx / length)
        height = min(28, length * 0.23)
        panels = max(3, min(12, round(length / 30)))
        for side in (-1, 1):
            offset = side * (width / 2 + 1)
            self.canvas.create_line(x + nx * offset, y + ny * offset, end_x + nx * offset, end_y + ny * offset, fill=road.kind.color, width=2, tags=tag)
        for profile in bridge_structure(road.kind.name, panels):
            points = [(x + dx * along + nx * (width / 2 + up * height), y + dy * along + ny * (width / 2 + up * height)) for along, up in profile]
            self.canvas.create_line(*points, fill=road.kind.color, width=2, tags=tag)

    @staticmethod
    def estimate(road):
        return f'{road.length:,.1f} px · ${road.cost:,.2f}'

    def preview(self, event):
        if self.start is None or self.dragging:
            return
        self.canvas.delete('preview')
        road = Road(self.start, self.point_at(event), self.kind)
        self.canvas.create_line(*road.start, *road.end, fill=road.kind.color, dash=(3, 4), width=2, tags='preview')
        self.canvas.tag_raise('anchor')
        self.status.set(f'Click to build · {self.estimate(road)}')

    def cancel(self):
        self.start = None
        self.canvas.delete('anchor', 'preview')
        self.status.set('Click a city or a map location to start building.')

    def update_totals(self):
        total = sum((road.cost for road in self.roads))
        bridges = sum((road.kind.category == BRIDGES for road in self.roads))
        self.totals.set(f'Roads {len(self.roads) - bridges:,}    ·    Bridges {bridges:,}    ·    Total ${total:,.2f}')
        self.undo_button.configure(state='normal' if self.roads else 'disabled')

    def undo(self):
        if self.roads:
            self.roads.pop()
            self.canvas.delete(f'road-{len(self.roads)}')
            self.update_totals()
            self.cancel()
            self.status.set('Last segment removed. Click a location to start another.')
        self.canvas.focus_set()

    def pan_start(self, event):
        self.canvas.focus_set()
        self.dragging = True
        self.canvas.delete('preview')
        self.canvas.scan_mark(event.x, event.y)
        self.canvas.configure(cursor='fleur')

    def pan_move(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def pan_end(self, event):
        self.dragging = False
        self.canvas.configure(cursor='crosshair')
        self.preview(event)

    def scroll(self, axis, amount):
        self.canvas.delete('preview')
        view = self.canvas.xview_scroll if axis == 'x' else self.canvas.yview_scroll
        view(amount, 'units')
        return 'break'

    def wheel(self, event):
        if event.num in (4, 5):
            amount = -1 if event.num == 4 else 1
        elif event.delta:
            steps = max(1, abs(event.delta) // 120)
            amount = -steps if event.delta > 0 else steps
        else:
            return 'break'
        return self.scroll('x' if event.state & 1 else 'y', amount)

    def toggle_fullscreen(self, event):
        self.root.attributes('-fullscreen', not self.root.attributes('-fullscreen'))
from math import exp, ceil
CELL = 100
PALETTE = {'Sea': ('#28647b', 8), 'Wetland': ('#668d76', 2.5), 'Grassland': ('#91a86a', 1), 'Farmland': ('#b7ae76', 1.2), 'Forest': ('#456b43', 1.5), 'Desert': ('#c9b58a', 1.3), 'Hills': ('#827e59', 1.8), 'Mountains': ('#77736b', 4), 'High mountains': ('#c4c3bb', 6), 'River': ('#397e98', 5)}

def make_waterways(seed, west_coast, south_coast):
    rng = random.Random(f'{seed}:waterways')
    rivers = []
    for index in range(rng.randint(*RIVER_COUNT)):
        if index % 3 == 0:
            x = rng.uniform(1200, WIDTH - 450)
            mouth = (x, min(HEIGHT, south_coast(x) + 100))
            head = (rng.uniform(1100, WIDTH - 250), rng.uniform(500, HEIGHT * 0.63))
        else:
            y = rng.uniform(300, HEIGHT - 650)
            mouth = (max(0, west_coast(y) - 100), y)
            head = (rng.uniform(WIDTH * 0.28, WIDTH - 300), rng.uniform(250, HEIGHT - 550))
        dx, dy = (mouth[0] - head[0], mouth[1] - head[1])
        length = hypot(dx, dy)
        nx, ny = (-dy / length, dx / length)
        controls = [head]
        turns = rng.randint(4, 9)
        for step in range(1, turns):
            t = (step + rng.uniform(-0.3, 0.3)) / turns
            offset = rng.uniform(-1, 1) * min(750, length * 0.23) * sin(pi * t)
            controls.append((head[0] + dx * t + nx * offset, head[1] + dy * t + ny * offset))
        controls.append(mouth)
        points = curve(controls)
        rivers.append(River(points, rng.randint(18, 49)))
        if rng.random() < 0.65:
            join = points[rng.randrange(len(points) // 3, 3 * len(points) // 4)]
            side = rng.choice((-1, 1))
            reach = rng.uniform(380, 1100)
            fork = (max(80, min(WIDTH - 80, join[0] + nx * reach * side - dx * 0.14)), max(80, min(HEIGHT - 80, join[1] + ny * reach * side - dy * 0.14)))
            bend = ((fork[0] + join[0]) / 2 - dx * 0.06, (fork[1] + join[1]) / 2 - dy * 0.06)
            rivers.append(River((*curve((fork, bend, join))[:-1], join), rng.randint(10, 23)))
    return rivers

class Terrain:

    def __init__(self, seed, blank=False, varied=False):
        self.cities = []
        self.paint = {}
        if blank:
            self.cells = {}
            self.rivers = []
            self.river_cells = {}
            return
        rng = random.Random(seed)
        self.phase = rng.uniform(0, tau)
        self.ridges = []
        for _ in range(rng.randint(12, 28)):
            x, y = (rng.uniform(500, WIDTH - 700), rng.uniform(400, HEIGHT - 400))
            a = rng.uniform(0, tau)
            for j in range(-3, 4):
                self.ridges.append((x + j * 180 * cos(a), y + j * 180 * sin(a), rng.uniform(650, 1250)))
        coast_rng = random.Random(f'{seed}:coast')
        west_bays = [((i + 0.5) * HEIGHT / 4 + coast_rng.uniform(-280, 280), coast_rng.uniform(220, 560), coast_rng.uniform(520, 1250)) for i in range(4)]
        south_bays = [((i + 0.5) * WIDTH / 4 + coast_rng.uniform(-420, 420), coast_rng.uniform(210, 550), coast_rng.uniform(260, 830)) for i in range(4)]

        def west_coast(y):
            return 370 + 155 * sin(y / 420 + self.phase) + 80 * sin(y / 136) + sum((depth * exp(-((y - center) / spread) ** 2) for center, spread, depth in west_bays))

        def south_coast(x):
            return HEIGHT - 155 - 85 * sin(x / 270 + self.phase) - sum((depth * exp(-((x - center) / spread) ** 2) for center, spread, depth in south_bays))
        self.rivers = make_waterways(seed, west_coast, south_coast)
        self.river_cells = {}
        for river in self.rivers:
            radius = river.width / 2
            for a, b in zip(river.points, river.points[1:]):
                dx, dy = (b[0] - a[0], b[1] - a[1])
                length_squared = dx * dx + dy * dy
                if not length_squared:
                    continue
                span = (a[0], a[1], dx, dy, length_squared, radius * radius)
                for i in range(int((min(a[0], b[0]) - radius) // CELL), int((max(a[0], b[0]) + radius) // CELL) + 1):
                    for j in range(int((min(a[1], b[1]) - radius) // CELL), int((max(a[1], b[1]) + radius) // CELL) + 1):
                        self.river_cells.setdefault((i, j), []).append(span)
        west = [west_coast((j + 0.5) * CELL) for j in range(ceil(HEIGHT / CELL))]
        south = [south_coast((i + 0.5) * CELL) for i in range(ceil(WIDTH / CELL))]
        self.cells = {}
        terrain_scale = rng.uniform(0.65, 1.8)
        terrain_offset = rng.uniform(0, tau)
        biome_rng = random.Random(f'{seed}:biomes')
        waves = [(biome_rng.uniform(-1, 1), biome_rng.uniform(-1, 1),
                  biome_rng.uniform(500, 2400), biome_rng.uniform(0, tau))
                 for _ in range(5)] if varied else ()
        for j in range(ceil(HEIGHT / CELL)):
            for i in range(ceil(WIDTH / CELL)):
                x, y = ((i + 0.5) * CELL, (j + 0.5) * CELL)
                h = self.elevation(x, y)
                moisture = sin(x / (420 * terrain_scale) + self.phase) + cos(y / (350 * terrain_scale) + terrain_offset) + 0.45 * sin((x + y) / 130 + terrain_offset)
                if waves:
                    moisture = sum(sin((x*dx+y*dy)/scale+phase) for dx,dy,scale,phase in waves) * .65
                if x < west[j] or y > south[i]:
                    k = 'Sea'
                elif h > 950:
                    k = 'High mountains'
                elif h > 580:
                    k = 'Mountains'
                elif h > 300:
                    k = 'Hills'
                elif x < west[j] + 90 or y > south[i] - 90:
                    k = 'Wetland'
                elif moisture > 0.65:
                    k = 'Forest'
                elif moisture < -1.25:
                    k = 'Desert'
                elif moisture < 0.05:
                    k = 'Farmland'
                else:
                    k = 'Grassland'
                self.cells[i, j] = (k, h)

    def elevation(self, x, y):
        return max((h * exp(-((x - a) ** 2 + (y - b) ** 2) / 105000) for a, b, h in self.ridges))

    def at(self, p):
        tile = (int(p[0] // CELL), int(p[1] // CELL))
        if tile in self.paint:
            return (self.paint[tile], 0)
        if not self.cells:
            return ('Grassland', 0)
        x, y = p
        cell = (min(ceil(WIDTH / CELL) - 1, max(0, int(x / CELL))), min(ceil(HEIGHT / CELL) - 1, max(0, int(y / CELL))))
        k, h = self.cells[cell]
        if k != 'Sea':
            for ax, ay, dx, dy, length_squared, radius_squared in self.river_cells.get(cell, ()):
                px, py = (x - ax, y - ay)
                t = max(0, min(1, (px * dx + py * dy) / length_squared))
                if (px - t * dx) ** 2 + (py - t * dy) ** 2 < radius_squared:
                    return ('River', h)
        return (k, h)

    def zone(self, p):
        x, y = p
        for c in sorted(self.cities, key=lambda c: c.radius, reverse=True):
            d = hypot(x - c.center[0], y - c.center[1])
            if c.radius >= 13 and d < c.radius * 4:
                return ('Urban', 2.4)
            if c.radius >= 9 and d < c.radius * 10:
                return ('Suburban', 1.5)
            if d < c.radius * 3:
                return ('Town', 1.2)
        return ('Rural', 1.0)

def curve(points):
    if len(points) < 3:
        return tuple(points)
    out = [points[0]]
    for i in range(len(points) - 1):
        a, b, c, d = (points[max(0, i - 1)], points[i], points[i + 1], points[min(len(points) - 1, i + 2)])
        n = max(8, ceil(hypot(c[0] - b[0], c[1] - b[1]) / 12))
        for j in range(1, n + 1):
            t = j / n
            out.append(tuple((max(0, min(limit, 0.5 * (2 * b[k] + (-a[k] + c[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t + (-a[k] + 3 * b[k] - 3 * c[k] + d[k]) * t ** 3))) for k, limit in enumerate((WIDTH, HEIGHT)))))
    return tuple(out)

@dataclass
class Route:
    points: tuple
    kind: RoadType
    terrain: Terrain
    control_points: tuple = ()
    name: str = ''
    roundabout: bool = False
    design: tuple = ((), '', ())

    @cached_property
    def distances(self):
        lengths = [0]
        for a, b in zip(self.points, self.points[1:]):
            lengths.append(lengths[-1] + hypot(b[0] - a[0], b[1] - a[1]))
        return lengths

    @property
    def start(self):
        return self.points[0]

    @property
    def end(self):
        return self.points[-1]

    @property
    def length(self):
        return sum((hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(self.points, self.points[1:])))

    @cached_property
    def cost_breakdown(self):
        base = 0.0
        surcharge = 0.0
        for a, b in zip(self.points, self.points[1:]):
            length = hypot(b[0] - a[0], b[1] - a[1])
            n = max(1, ceil(length / 10))
            for j in range(n):
                t = (j + 0.5) / n
                p = tuple((a[k] + (b[k] - a[k]) * t for k in (0, 1)))
                terrain, h = self.terrain.at(p)
                m = PALETTE[terrain][1]
                if self.kind.category == BRIDGES and terrain in ('Sea', 'River'):
                    m = 1.6
                elif self.kind.name == 'Tunnel':
                    m = 1 + (m - 1) * 0.45
                zone_multiplier = self.terrain.zone(p)[1]
                sample_base = length / n * self.kind.rate * zone_multiplier
                base += sample_base
                surcharge += sample_base * (m - 1)
        return (base, surcharge)

    @property
    def cost(self):
        return sum(self.cost_breakdown)

def speed_label(speed):
    meters_per_second = abs(speed) * METERS_PER_MAP_PIXEL
    return f'{meters_per_second * 3600 / 1609.344:,.0f} mph / {meters_per_second * 3.6:,.0f} km/h'

TRAILERS = {"Dry van":"#b9babb","Refrigerated":"#e1f0ed","Flatbed":"#9b795d","Tanker":"#91aab7","Lowboy":"#c58c59"}

VEHICLES = {
    "18-wheeler": (.48, .54, 86, 129, "#58758c"),
    'Hatchback': (1.0, 1.0, 62, 100, '#ebae54'),
    'Sports car': (1.32, 1.15, 56, 92, '#d85c57'),
    'Pickup': (.79, .80, 72, 112, '#82a8a0'),
    'Delivery van': (.65, .68, 65, 105, '#d2d6da'),
    "Compact sedan": (0.97, 0.94, 65, 103, "#8ba4c1"),
    "Station wagon": (0.91, 0.88, 68, 107, "#a08069"),
    "Minivan": (0.76, 0.77, 69, 108, "#a28db2"),
    "Crossover": (0.88, 0.86, 70, 110, "#97a577"),
    "SUV": (0.83, 0.78, 75, 114, "#566f91"),
    "Muscle car": (1.2, 0.88, 61, 98, "#ab4c36"),
    "Hot hatch": (1.13, 1.13, 60, 97, "#df9250"),
    "Rally car": (1.18, 1.24, 63, 101, "#7e69b1"),
    "Supercar": (1.46, 1.1, 53, 90, "#d8ac38"),
    "Electric coupe": (1.41, 1.04, 60, 98, "#81c1bd"),
    "Off-road 4×4": (0.86, 1.02, 77, 118, "#667b48"),
    "Box truck": (0.48, 0.55, 83, 126, "#bdb8a6"),
    "Tow truck": (0.6, 0.65, 81, 124, "#c18c36"),
    "Flatbed truck": (0.51, 0.58, 82, 125, "#84675c"),
    "City bus": (0.43, 0.49, 86, 129, "#466aa2"),
    "Tractor unit": (0.45, 0.52, 90, 132, "#756e83"),
    "Motorcycle": (1.22, 1.32, 39, 65, "#bb4a4d"),
    "Scooter": (0.73, 1.25, 31, 57, "#76aec6"),
}

TRAFFIC_MODELS = (
    ('Hatchback',8,4.8,88), ('Compact sedan',9,5.1,95), ('SUV',10.5,6.2,84),
    ('Pickup',11,6,82), ('Sports car',9,5.3,112), ('Delivery van',11,6.1,76),
    ('Box truck',13,7,66), ('City bus',17,7.2,62), ('Motorcycle',6,2.2,104),
    ('Police car',9,5.1,95),
)
TRAFFIC_DENSITIES = {'Light':1000,'Medium':600,'Heavy':260,'Very heavy':140,'Extreme':70}

def drive_velocity(speed, throttle, seconds):
    if not throttle:
        change = min(abs(speed), (120 + abs(speed) * 0.22) * seconds)
        return speed - (change if speed > 0 else -change)
    sign = 1 if throttle > 0 else -1
    if speed * sign < 0:
        return speed + sign * min(abs(speed), 1000 * seconds)
    acceleration = (775 if throttle == 2 else 620 if throttle > 0 else 280) / (1 + (abs(speed) / 1400) ** 2)
    return speed + sign * acceleration * seconds

def turn_angle(first, second):
    return acos(max(-1, min(1, cos(second - first))))

class BudgetDialog(simpledialog.Dialog):

    def __init__(self, root, cap, guideline, total):
        self.cap, self.guideline, self.total = (cap, guideline, total)
        super().__init__(root, 'Budgets')

    def body(self, frame):
        ttk.Label(frame, text='Absolute cap blocks spending. The guideline only warns.').grid(row=0, columnspan=2, pady=(0, 10))
        self.fields = []
        for row, (label, value) in enumerate((('Absolute cap ($)', self.cap), ('Guideline ($)', self.guideline)), 1):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', padx=(0, 10), pady=3)
            entry = ttk.Entry(frame)
            entry.grid(row=row, column=1, sticky='ew')
            if value is not None:
                entry.insert(0, f'{value:.2f}')
            self.fields.append(entry)
        ttk.Label(frame, text='Leave a field blank to turn it off.').grid(row=3, columnspan=2, sticky='w')
        ttk.Button(frame, text='Generate amounts', command=self.generate).grid(row=4, columnspan=2, sticky='w', pady=(8, 0))
        return self.fields[0]

    def generate(self):
        guideline = max(25000, ceil(self.total * 1.25 / 1000) * 1000)
        for entry, value in zip(self.fields, (ceil(guideline * 1.25 / 1000) * 1000, guideline)):
            entry.delete(0, 'end')
            entry.insert(0, str(value))

    def validate(self):
        try:
            values = tuple((round(float(field.get().replace(',', '')), 2) if field.get().strip() else None for field in self.fields))
            if any((value is not None and (not isfinite(value) or value < 0) for value in values)):
                raise ValueError
        except ValueError:
            messagebox.showerror('Invalid budget', 'Enter a nonnegative dollar amount or leave the field blank.', parent=self)
            return False
        if values[0] is not None and values[0] < round(self.total, 2):
            messagebox.showerror('Cap below current spending', f'Current spending is ${self.total:,.2f}.', parent=self)
            return False
        self.result = values
        return True
LOGO_SIZE = 260
LOGO_COLORS = ('#203431', '#d63e44', '#f5a12b', '#e7c52f', '#2f8b55', '#2879bd', '#8249a0', '#ffffff')

class LogoDialog(simpledialog.Dialog):

    def __init__(self, root, kind, design):
        self.kind = kind
        self.strokes = [(color, list(points)) for color, points in design[0]]
        self.route_number = design[1]
        self.boxes = [dict(box) for box in design[2]]
        self.map_label = design[3]
        self.selected_box = None
        self.box_drag = None
        self.active_stroke = None
        super().__init__(root, 'Boundary design' if kind.category == BOUNDARIES else 'Road design')

    def body(self, frame):
        ttk.Label(frame, text='Draw in the pad. Pick a color or enter RGB values from 0 to 255.').pack(anchor='w')
        self.pad = tk.Canvas(frame, width=LOGO_SIZE, height=LOGO_SIZE, background='#edf0eb', highlightbackground='#899b91', highlightthickness=1)
        self.resizable(True, True)
        self.minsize(445, 575)
        self.after_idle(lambda: frame.pack_configure(fill='both', expand=True))
        self.pad.pack(pady=7, fill='both', expand=True)
        self.pad.bind('<Configure>', lambda event: self.render())
        self.pad.bind('<ButtonPress-1>', self.begin)
        self.pad.bind('<B1-Motion>', self.move)
        self.pad.bind('<ButtonRelease-1>', self.end)
        palette = ttk.Frame(frame)
        palette.pack()
        for color in LOGO_COLORS:
            tk.Button(palette, background=color, activebackground=color, width=2, command=lambda selected=color: self.choose_color(selected)).pack(side='left', padx=2)
        rgb = ttk.Frame(frame)
        rgb.pack(pady=6)
        self.rgb = []
        for channel in 'RGB':
            ttk.Label(rgb, text=channel).pack(side='left', padx=(5, 2))
            field = ttk.Spinbox(rgb, from_=0, to=255, width=4)
            field.pack(side='left')
            self.rgb.append(field)
        self.choose_color(self.kind.color)
        tools = ttk.Frame(frame)
        tools.pack(fill='x')
        ttk.Button(tools, text='Undo stroke', command=self.undo_stroke).pack(side='left', padx=2)
        ttk.Button(tools, text='Clear drawing', command=self.clear).pack(side='left', padx=2)
        ttk.Label(frame, text='Map label').pack(anchor='w', pady=(8, 2))
        self.label = ttk.Entry(frame)
        self.label.pack(fill='x')
        self.label.insert(0, self.map_label)
        self.label.bind('<KeyRelease>', lambda event: self.render())
        box_tools = ttk.Frame(frame)
        box_tools.pack(fill='x', pady=(5, 0))
        ttk.Button(box_tools, text='Add text box', command=lambda: self.add_box(False)).pack(side='left')
        ttk.Button(box_tools, text='Add road name', command=lambda: self.add_box(True)).pack(side='left', padx=4)
        ttk.Button(box_tools, text='Remove box', command=self.remove_box).pack(side='left')
        self.box_text = ttk.Entry(frame)
        self.box_text.pack(fill='x', pady=(4, 0))
        self.box_text.bind('<KeyRelease>', lambda event: self.update_box_text())
        self.box_text.state(['disabled'])
        ttk.Label(frame, text='Drag a box to move it. Drag its bottom-right handle to stretch it.').pack(anchor='w')
        ttk.Label(frame, text='Map number').pack(anchor='w', pady=(8, 2))
        self.number = ttk.Entry(frame)
        self.number.pack(fill='x')
        self.number.insert(0, self.route_number)
        ttk.Label(frame, text='Optional, up to 12 characters (such as A12 or US 20).').pack(anchor='w')
        self.message = tk.StringVar(master=frame)
        ttk.Label(frame, textvariable=self.message).pack(anchor='w')
        self.render()
        return self.pad

    def choose_color(self, color):
        for field, index in zip(self.rgb, (1, 3, 5)):
            field.set(str(int(color[index:index + 2], 16)))
        if hasattr(self, 'message'):
            self.message.set('')

    def point(self, event):
        return (max(0, min(1, event.x / max(1, self.pad.winfo_width()))), max(0, min(1, event.y / max(1, self.pad.winfo_height()))))

    def select_box(self, index):
        self.selected_box = index
        self.box_text.state(['!disabled'])
        self.box_text.delete(0, 'end')
        if index is not None and (not self.boxes[index]['linked']):
            self.box_text.insert(0, self.boxes[index]['text'])
        else:
            self.box_text.state(['disabled'])

    def add_box(self, linked):
        if linked:
            for index, box in enumerate(self.boxes):
                if box['linked']:
                    self.select_box(index)
                    self.render()
                    return
        offset = 0.08 * (len(self.boxes) % 4)
        self.boxes.append(dict(x=0.18, y=0.23 + offset, w=0.62, h=0.18, linked=linked, text='' if linked else 'Your text'))
        self.select_box(len(self.boxes) - 1)
        self.render()
        if not linked:
            self.box_text.focus_set()
            self.box_text.selection_range(0, 'end')

    def remove_box(self):
        if self.selected_box is not None:
            self.boxes.pop(self.selected_box)
            self.select_box(None)
            self.render()

    def update_box_text(self):
        if self.selected_box is not None and (not self.boxes[self.selected_box]['linked']):
            self.boxes[self.selected_box]['text'] = self.box_text.get()[:60]
            self.render()

    def begin(self, event):
        px, py = self.point(event)
        w, h = (max(1, self.pad.winfo_width()), max(1, self.pad.winfo_height()))
        if self.selected_box is not None:
            box = self.boxes[self.selected_box]
            if abs(px - box['x'] - box['w']) * w <= 10 and abs(py - box['y'] - box['h']) * h <= 10:
                self.box_drag = ('size', px, py, dict(box))
                return
        for index in range(len(self.boxes) - 1, -1, -1):
            box = self.boxes[index]
            if box['x'] <= px <= box['x'] + box['w'] and box['y'] <= py <= box['y'] + box['h']:
                self.select_box(index)
                self.box_drag = ('move', px, py, dict(box))
                self.render()
                return
        self.select_box(None)
        self.render()
        try:
            values = [int(field.get()) for field in self.rgb]
            if any((not 0 <= value <= 255 for value in values)):
                raise ValueError
        except ValueError:
            self.message.set('Enter RGB values from 0 to 255.')
            return
        self.message.set('')
        color = '#' + ''.join((f'{value:02x}' for value in values))
        point = self.point(event)
        self.active_stroke = (color, [point])
        self.strokes.append(self.active_stroke)
        x, y = (point[0] * self.pad.winfo_width(), point[1] * self.pad.winfo_height())
        self.pad.create_oval(x - 2, y - 2, x + 2, y + 2, fill=color, outline='')

    def move(self, event):
        if self.box_drag is not None:
            mode, x, y, original = self.box_drag
            px, py = self.point(event)
            box = self.boxes[self.selected_box]
            dx, dy = (px - x, py - y)
            if mode == 'size':
                box['w'] = max(0.12, min(1 - box['x'], original['w'] + dx))
                box['h'] = max(0.07, min(1 - box['y'], original['h'] + dy))
            else:
                box['x'] = max(0, min(1 - box['w'], original['x'] + dx))
                box['y'] = max(0, min(1 - box['h'], original['y'] + dy))
            self.render()
            return
        if self.active_stroke is None:
            return
        color, points = self.active_stroke
        point = self.point(event)
        if point != points[-1]:
            w, h = (self.pad.winfo_width(), self.pad.winfo_height())
            coords = tuple((value for px, py in (points[-1], point) for value in (px * w, py * h)))
            self.pad.create_line(*coords, fill=color, width=4, capstyle=tk.ROUND)
            points.append(point)

    def end(self, event):
        self.move(event)
        self.active_stroke = None
        self.box_drag = None

    def render(self):
        self.pad.delete('all')
        w, h = (self.pad.winfo_width(), self.pad.winfo_height())
        draw_logo_strokes(self.pad, self.strokes, 0, 0, w, 4, height=h)
        draw_logo_boxes(self.pad, self.boxes, self.label.get(), 0, 0, w, h, selected=self.selected_box, editing=True)

    def undo_stroke(self):
        self.active_stroke = None
        if self.strokes:
            self.strokes.pop()
            self.render()

    def clear(self):
        self.active_stroke = None
        self.strokes.clear()
        self.render()

    def validate(self):
        number = self.number.get().strip()
        if len(number) > 12:
            self.message.set('Use up to 12 characters for the road number.')
            return False
        label = self.label.get().strip()
        if len(label) > 60:
            self.message.set('Use up to 60 characters for the map label.')
            return False
        self.result = (tuple(((color, tuple(points)) for color, points in self.strokes)), number, tuple((dict(box) for box in self.boxes)), label)
        return True

def draw_logo_strokes(canvas, strokes, x, y, size, width, tags=(), height=None):
    height = size if height is None else height
    for color, points in strokes:
        coordinates = tuple((value for px, py in points for value in (x + px * size, y + py * height)))
        if len(coordinates) == 2:
            cx, cy = coordinates
            r = width / 2
            canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline='', tags=tags)
        elif coordinates:
            canvas.create_line(*coordinates, fill=color, width=width, capstyle=tk.ROUND, joinstyle=tk.ROUND, tags=tags)

def draw_logo_boxes(canvas, boxes, name, x, y, width, height, tags=(), selected=None, editing=False):
    for index, box in enumerate(boxes):
        left = x + box['x'] * width
        top = y + box['y'] * height
        w, h = (box['w'] * width, box['h'] * height)
        right, bottom = (left + w, top + h)
        text = name or ('Road name' if editing else '') if box['linked'] else box['text']
        if not text and (not editing):
            continue
        outline = '#2879bd' if index == selected else '#617d71'
        canvas.create_rectangle(left, top, right, bottom, fill='#fffaf0' if editing else '', outline=outline if editing else '', tags=tags)
        size = max(3, min(24, int(h * 0.62), int(w / (max(1, len(text)) * 0.64))))
        capacity = max(1, int((w - 2) / max(1, size * 0.64)))
        if len(text) > capacity:
            text = text[:max(0, capacity - 1)] + '…'
        canvas.create_text(left + w / 2, top + h / 2, text=text, fill=INK, font=('TkDefaultFont', -size, 'bold'), tags=tags)
        if index == selected:
            canvas.create_rectangle(right - 4, bottom - 4, right + 4, bottom + 4, fill='#2879bd', outline='#fffaf0', tags=tags)

class PaintDialog(simpledialog.Dialog):
    def body(self, frame):
        self.terrain = tk.StringVar(value='Forest')
        self.size = tk.StringVar(value='Single tile')
        self.shape = tk.StringVar(value='Round')
        for row, (label, value, options) in enumerate((
            ('Terrain', self.terrain, (*PALETTE, 'Erase')),
            ('Brush size', self.size, ('Single tile', '3 tiles', '5 tiles', '9 tiles')),
            ('Shape', self.shape, ('Round', 'Square', 'Fill')),
        )):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', padx=5, pady=4)
            ttk.Combobox(frame, textvariable=value, values=options, state='readonly').grid(
                row=row, column=1, sticky='ew', padx=5, pady=4)

    def apply(self):
        sizes = {'Single tile': 0, '3 tiles': 1, '5 tiles': 2, '9 tiles': 4}
        terrain = self.terrain.get()
        self.result = (None if terrain == 'Erase' else terrain, sizes[self.size.get()], self.shape.get())


class AdvancedGame(Game):
    BOUNDARY_SNAP_RADIUS = 4
    ZOOM_STEPS = (1.25, 2, 2.5, 4, 5, 8, 12, 16, 20, 25, 32, 40, 50, 64, 80, 100, 125, 160, 200, 250, 320, 400, 500, 640, 800, 1000, 1250, 1600, 2000, 2500, 3200, 4000, 5000, 6400)

    def __init__(self, root, seed, blank=True):
        self.blank = blank
        self.varied_terrain = True
        self.sandbox_mode = ''
        self.units = []
        self.traffic = []
        self.traffic_density = tk.StringVar(master=root,value='None')
        self.paint_items = {}
        self.paint_previous = None
        self.paint_last = None
        self.budget_cap = self.budget_guideline = None
        self.budget_text = tk.StringVar(master=root)
        self.driving = tk.BooleanVar(master=root)
        self.naming = tk.BooleanVar(master=root)
        self.roundabout = tk.BooleanVar(master=root)
        self.joining = tk.BooleanVar(master=root)
        self.join_first = None
        self.designing = False
        self.drive = None
        self.drive_job = None
        self.drive_keys = set()
        self.zoom = 100
        self.sx = self.sy = 1
        self.viewport = (0, 0)
        self.waypoints = []
        self.history = []
        self.terrain = None
        self.edit_drag = None
        self.facility_drag = None
        self.editing = tk.BooleanVar(master=root)
        self.deleting = tk.BooleanVar(master=root)
        self.zoom_label = tk.StringVar(master=root)
        super().__init__(root, seed)
        controls = root.grid_slaves(row=1, column=0)[0]
        controls.columnconfigure(3, weight=1)
        for column in (1, 2):
            controls.columnconfigure(column, weight=1)
        band = ttk.Frame(controls)
        band.grid(row=2, column=0, columnspan=4, sticky='ew', pady=(5, 0))
        bar = ttk.Frame(band)
        bar.pack(side='left', fill='x', expand=True)
        view_group = ttk.Frame(band)
        view_group.pack(side='right', fill='x', expand=True)
        for label, cmd, width in (('−', lambda: self.zoom_by(-1), 3), ('+', lambda: self.zoom_by(1), 3), ('Fit map', lambda: self.set_zoom(20), 8), ('Finish path', self.finish, 11), ('Help', self.help, 5)):
            ttk.Button(bar if label == 'Finish path' else view_group, text=label, command=cmd, width=width).pack(side='left', expand=True, padx=(0, 4))
            if label == '−':
                ttk.Label(view_group, textvariable=self.zoom_label, width=5, anchor='center').pack(side='left', expand=True)
        ttk.Checkbutton(bar, text='Delete mode', variable=self.deleting, command=lambda: self.change_mode(self.editing)).pack(side='left', expand=True, padx=4)
        ttk.Checkbutton(bar, text='Edit', variable=self.editing, command=lambda: self.change_mode(self.deleting)).pack(side='left', expand=True, padx=4)
        budget_bar = ttk.Frame(controls)
        budget_bar.grid(row=3, column=0, columnspan=4, sticky='ew', pady=(4, 0))
        ttk.Button(budget_bar, text='Budgets', command=self.configure_budget).pack(side='right', expand=True)
        ttk.Button(budget_bar,text='Starter map',command=self.open_starter_map).pack(side='left',expand=True,padx=4)
        ttk.Button(budget_bar, text='Generate cities', command=self.generate_cities).pack(side='left', expand=True, padx=(4, 0))
        ttk.Checkbutton(budget_bar, text='Name road or city', variable=self.naming, command=self.start_naming).pack(side='left', expand=True, padx=(4, 0))
        ttk.Checkbutton(budget_bar, text='Roundabout', variable=self.roundabout, command=self.change_roundabout).pack(side='left', expand=True, padx=(4, 0))
        logo_bar = ttk.Frame(controls)
        logo_bar.grid(row=4, column=0, columnspan=4, sticky='ew', pady=(4, 0))
        ttk.Checkbutton(logo_bar, text='Join roads', variable=self.joining, command=self.change_join).pack(side='left', expand=True)
        ttk.Button(logo_bar,text='Resize road',command=self.start_resize_road).pack(side='left',expand=True,padx=4)
        ttk.Button(logo_bar, text='Road badge & name', command=self.configure_logo).pack(side='left', expand=True, padx=(5, 0))
        ttk.Label(logo_bar, textvariable=self.budget_text).pack(side='right', expand=True, padx=7)
        extras = (budget_bar, logo_bar)

        def toggle_tools():
            visible = bool(logo_bar.winfo_manager())
            for row in extras:
                row.grid_remove() if visible else row.grid()
            more.configure(text='More tools' if visible else 'Less tools')
        more = ttk.Button(view_group, text='Less tools', command=toggle_tools)
        more.pack(side='right', expand=True, padx=4)
        ttk.Checkbutton(view_group, text='Drive', variable=self.driving, command=self.change_drive_mode).pack(side='left', expand=True, padx=4)
        for key in ('Up', 'Down', 'Left', 'Right', 'w', 'a', 's', 'd', 'W', 'A', 'S', 'D', 'q', 'e', 'r', 'Q', 'E', 'R', 'Shift_L', 'Shift_R'):
            self.canvas.bind(f'<KeyPress-{key}>', lambda event, k=key: self.press_drive_key(k))
            self.canvas.bind(f'<KeyRelease-{key}>', lambda event, k=key: self.release_drive_key(k))
        self.canvas.bind('<FocusOut>', lambda event: self.drive_keys.clear())
        root.bind('<Escape>', lambda event: self.escape())
        self.canvas.bind('<B1-Motion>', self.drag_line)
        self.canvas.bind('<ButtonRelease-1>', self.release_line)
        self.zoom_label.set('100%')
        self.canvas.bind('<Shift-Button-1>', self.waypoint)
        root.bind('<Return>', lambda e: self.finish())
        self.canvas.bind('<Configure>', self.resize)
        traffic_group=ttk.Frame(bar)
        traffic_group.pack(side='left',expand=True,padx=4)
        ttk.Label(traffic_group,text='Traffic').pack(side='left',padx=(0,4))
        traffic_menu=ttk.Combobox(traffic_group,textvariable=self.traffic_density,
                                  values=('None',*TRAFFIC_DENSITIES),width=10,state='readonly')
        traffic_menu.pack(side='left')
        traffic_menu.bind('<<ComboboxSelected>>',self.change_traffic_density)
        self.traffic_types={model[0]:tk.BooleanVar(master=root,value=True) for model in TRAFFIC_MODELS}
        picker=ttk.Menubutton(traffic_group,text='Traffic vehicles')
        options=tk.Menu(picker,tearoff=False)
        for name,enabled in self.traffic_types.items():
            options.add_checkbutton(label=name,variable=enabled,command=self.change_traffic_density)
        picker.configure(menu=options)
        picker.pack(side='left',padx=3)
        ttk.Button(bar,text='Remove wreckage',command=self.clear_wrecks).pack(side='left',expand=True,padx=4)
        self.police_enabled = tk.BooleanVar(master=root,value=True)
        self.road_lock = tk.BooleanVar(master=root,value=True)
        ttk.Checkbutton(view_group,text='Police',variable=self.police_enabled,
                        command=self.change_police).pack(side='left',padx=2)
        ttk.Checkbutton(view_group,text='Road lock',variable=self.road_lock,
                        command=self.change_road_lock).pack(side='left',padx=2)
        self.trailer_type = tk.StringVar(master=root, value='Dry van')
        self.trailer_count = tk.IntVar(master=root,value=1)
        self.trailer_length = tk.StringVar(master=root, value='53')
        self.vehicle = tk.StringVar(master=root, value='Hatchback')
        self.vehicle.trace_add('write', self.choose_vehicle)
        ttk.Combobox(view_group,textvariable=self.vehicle,values=tuple(VEHICLES),width=12,state='readonly').pack(side='left',expand=True,padx=2)
        ttk.Button(view_group,text='Trailer',command=self.configure_trailer).pack(side='left',padx=2)
        tools = ttk.Frame(controls)
        tools.grid(row=5, column=0, columnspan=4, sticky='ew', pady=(3, 0))
        for label, command in (('Save', self.save_map), ('Load', self.load_map), ('Map summary', self.show_map_summary), ('Paint', self.select_paint), ('Add unit', self.add_unit), ('Unit orders', self.unit_orders), ('Residential zone', self.start_zone), ('Battle', self.battle), ('Surrender', self.surrender), ('Weather', self.choose_weather), ('Road sign', self.choose_sign)):
            ttk.Button(tools, text=label, command=command).pack(side='left', expand=True, padx=2)
        self.resize()
        self.root.after(50, self.sandbox_tick)

    def help(self):
        messagebox.showinfo('Road Builder Help', 'Choose a road or bridge type. Click the start and end to build. Click inside a pink city circle to snap to its center.\n\nShift-click to add waypoints. Click the final point, press Enter, or use Finish path to finish. Bridges use straight spans between waypoints. Esc cancels.\n\nChoose Cities and a size to place a city, or use Generate cities to populate the current map. Use New blank or New terrain to start a fresh map.\n\nChoose an Infra group, then select a facility. Dams go on water. Check Name road or city and click any number of items. Check Roundabout, click its center, then click the edge. Roads snap to the circle.\n\nCheck Join roads, then click two different roads to add a connector. Design road or boundary opens a drawing pad, map label, and number for the item you click.\n\nChoose Boundaries and a color. Click a start and an end, then start a new line. Hold Shift while clicking to add corners. Points snap to nearby cities and lines.\n\nTurn on Drive and click a road or bridge. Use WASD or the arrow keys. Q changes one lane left, E changes one lane right. W/Up goes forward and S/Down reverses. With Road lock on, hold A/Left or D/Right as you reach a junction to turn. Road lock follows bends and connected road ends. Switch it off for manual steering and off-road driving. Steering gets harder at speed, and impacts weaken acceleration. Hold Shift to accelerate faster. Esc exits Drive. Water fills the car in five seconds unless you are on a bridge or in a tunnel.\n\nUse +, −, or the wheel to zoom. Fit map shows the whole map at 20%. Right-drag, use the scrollbars or arrow keys, or Shift-scroll to pan sideways.\n\nTurn on Edit and drag a line to bend it. Drag near a corner or endpoint to move that point. Bridges bend through straight spans.\n\nTurn on Delete mode and click a road, bridge, or boundary to remove it. Undo (Ctrl+Z) reverses the last build, deletion, line edit, or city placement.', parent=self.root)
        self.canvas.focus_set()

    def resize(self, event=None):
        size = (event.width, event.height) if event else (self.canvas.winfo_width(), self.canvas.winfo_height())
        if min(size) > 1 and size != self.viewport:
            self.set_zoom(self.zoom, size=size)

    def set_zoom(self, z, event=None, size=None):
        z = max(self.ZOOM_STEPS[0], min(self.ZOOM_STEPS[-1], z))
        width, height = size or self.viewport
        if not width or not height or (z == self.zoom and (width, height) == self.viewport):
            return
        old_width, old_height = self.viewport
        ex, ey = (event.x, event.y) if event else (width / 2, height / 2)
        cx = self.canvas.canvasx(event.x if event else old_width / 2) / self.sx
        cy = self.canvas.canvasy(event.y if event else old_height / 2) / self.sy
        sx, sy = (width * z / (20 * WIDTH), height * z / (20 * HEIGHT))
        self.canvas.delete('preview')
        self.canvas.scale('all', 0, 0, sx / self.sx, sy / self.sy)
        self.zoom = z
        self.sx, self.sy = (sx, sy)
        self.viewport = (width, height)
        self.zoom_label.set(f'{z}%')
        self.canvas.configure(scrollregion=(0, 0, WIDTH * sx, HEIGHT * sy))
        self.update_map_symbols()
        self.render_sandbox()
        for road in self.roads:
            tag = self.road_tag(road)
            self.canvas.delete(tag)
            self.draw_segment(road,tag)
        self.canvas.tag_raise('facility')
        self.canvas.tag_raise('sandbox-object')
        self.canvas.tag_raise('car')
        self.canvas.xview_moveto((cx * sx - ex) / (WIDTH * sx))
        self.canvas.yview_moveto((cy * sy - ey) / (HEIGHT * sy))
        self.canvas.focus_set()

    def zoom_by(self, direction, event=None):
        steps = self.ZOOM_STEPS if direction > 0 else reversed(self.ZOOM_STEPS)
        z = next((step for step in steps if (step - self.zoom) * direction > 0), self.zoom)
        self.set_zoom(z, event)

    def wheel(self, event):
        if event.state & 1:
            return super().wheel(event)
        if event.num in (4, 5) or event.delta:
            self.zoom_by(1 if event.num == 4 or event.delta > 0 else -1, event)
        return 'break'

    def draw_map(self):
        self.map_title=''
        self.driving.set(False)
        self.naming.set(False)
        self.roundabout.set(False)
        self.joining.set(False)
        self.stop_drive()
        self.canvas.delete('all')
        self.roads.clear()
        self.history.clear()
        self.terrain = Terrain(self.seed, self.blank, self.varied_terrain)
        self.cities = self.terrain.cities
        self.canvas.configure(background='#faf8f1' if self.blank else LAND)
        rng = random.Random(self.seed)
        for (i, j), (k, h) in self.terrain.cells.items():
            color = PALETTE[k][0]
            v = int(color[1:], 16)
            noise = rng.randint(-5, 5)
            color = '#' + ''.join((f'{max(0, min(255, (v >> shift & 255) + noise)):02x}' for shift in (16, 8, 0)))
            self.canvas.create_rectangle(*self.coords(((i * CELL, j * CELL), ((i + 1) * CELL, (j + 1) * CELL))), fill=color, outline='', tags='sea' if k == 'Sea' else ())
        for (i, j), (k, h) in self.terrain.cells.items():
            if k == 'Sea':
                continue
            for di, dj in ((1, 0), (0, 1)):
                other = self.terrain.cells.get((i + di, j + dj))
                if other and other[0] != 'Sea' and (int(h / 150) != int(other[1] / 150)):
                    x, y = (i * CELL, j * CELL)
                    points = ((x + CELL, y), (x + CELL, y + CELL)) if di else ((x, y + CELL), (x + CELL, y + CELL))
                    self.canvas.create_line(*self.coords(points), fill='#665f50', width=1)
        self.river_items = [self.canvas.create_line(*self.coords(r.points), fill='#397e98', capstyle=tk.ROUND) for r in self.terrain.rivers]
        self.canvas.tag_raise('sea')
        self.city_items = []
        self.city_names = {}
        self.facilities = []
        self.zones = []
        self.frontline = None
        self.conflict = None
        self.weather = 'Clear'
        self.auto_weather = True
        self.weather_at = perf_counter()+random.uniform(12,24)
        self.signs = []
        self.police = None
        self.tickets = 0
        self.stopped_sign = None
        self.lane_slot = 0
        self.lane_offset = None
        self.lane_key = None
        self.signal_until = 0
        self.signal_side = 0
        self.impact_until = 0
        self.damage = 0
        self.wrecks = []
        self.vehicle_locked = False
        self.speed_tax = 0
        self.ticket_at = 0
        self.zone_start = None
        self.paint_previous = self.paint_last = None
        self.units = []
        self.traffic = []
        self.paint_items = {}
        self.update_map_symbols()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.cancel()
        self.update_totals()
        self.update_city_count()

    def open_starter_map(self):
        if not self.new_map(True):
            return
        self.editing.set(False)
        self.deleting.set(False)
        self.clear_sandbox_modes()
        self.map_title='Cedar Crossing'
        for row in range(134,167):
            self.paint_cell((99,row),'River')
            self.paint_cell((100,row),'River')
        for col in range(105,116):
            for row in range(138,144):
                self.paint_cell((col,row),'Forest')
        for col in range(85,93):
            for row in range(154,161):
                self.paint_cell((col,row),'Farmland')
        paved=next(kind for kind in ROAD_TYPES if kind.name=='Paved road' and kind.lanes==2)
        bridge=next(kind for kind in BRIDGE_TYPES if kind.name=='Beam' and kind.lanes==2)
        roads=(
            ('Market Road',paved,((8500,14500),(9500,14500),(9800,14500)),'12'),
            ('Cedar Bridge',bridge,((9800,14500),(10200,14500)),''),
            ('Mill Avenue',paved,((10200,14500),(11000,14500),(11500,14500)),''),
            ('Riverside Drive',paved,((9500,14500),(9500,15700),(9800,15700)),''),
            ('Mill Bridge',bridge,((9800,15700),(10200,15700)),''),
            ('Orchard Lane',paved,((10200,15700),(11000,15700),(11000,14500)),''),
        )
        for name,kind,points,number in roads:
            route=Route(points,kind,self.terrain,points,name,False,([],number,[]))
            self.roads.append(route)
            self.draw_segment(route,self.road_tag(route))
        for name,point,size in (('West Market',(8500,14500),'Medium'),('Cedar Mill',(11500,14500),'Large')):
            city=City(point,CITY_SIZES[size])
            self.cities.append(city)
            self.draw_city(city)
            self.apply_name('city',len(self.cities)-1,name)
        self.facilities.append(self.canvas.create_text(*self.coords(((11000,15620),)),text='◆ Repair shop',
                                                       fill='#57645f',tags='facility'))
        self.signs=[((9500,14500),-1),((11000,14500),-2),((10750,15700),30)]
        self.wrecks=[(10900,15700,0)]
        self.add_zone((11150,14700),(11550,15200),'Medium')
        self.traffic_density.set('Light')
        self.refresh_city_costs()
        self.set_zoom(100)
        width,height=self.viewport
        self.canvas.xview_moveto((10000*self.sx-width/2)/(WIDTH*self.sx))
        self.canvas.yview_moveto((15100*self.sy-height/2)/(HEIGHT*self.sy))
        self.render_sandbox()
        self.status.set('Cedar Crossing · Choose Drive and click a road, or tow the wreck on Orchard Lane to the Repair shop.')

    def update_city_count(self):
        name = self.map_title or ('Blank map' if self.blank else f'Map {self.seed}')
        self.map_info.set(f'{len(self.cities)} cities · {len(self.facilities)} facilities · {name}')

    def place_city(self, event):
        x = self.canvas.canvasx(event.x) / self.sx
        y = self.canvas.canvasy(event.y) / self.sy
        if not (0 <= x <= WIDTH and 0 <= y <= HEIGHT):
            return
        size = self.kind.name
        city = City((x, y), CITY_SIZES[size])
        if self.add_cities([city]):
            self.status.set(f'{size} city placed. Click to place another.')

    def generate_cities(self):
        rng = random.Random(f'{self.seed}:settlements')
        batch = []
        for _ in range(800):
            point = (rng.uniform(100, WIDTH - 100), rng.uniform(100, HEIGHT - 100))
            if self.terrain.at(point)[0] in ('Sea', 'River', 'Wetland', 'Mountains', 'High mountains'):
                continue
            if any((hypot(point[0] - city.center[0], point[1] - city.center[1]) < 280 for city in (*self.cities, *batch))):
                continue
            size = ('Large', 'Medium', 'Small', 'Small', 'Medium', 'Small')[len(batch) % 6]
            batch.append(City(point, CITY_SIZES[size]))
            if len(batch) == 18:
                break
        if not batch:
            self.status.set('No room for more generated cities.')
        elif self.add_cities(batch):
            self.status.set(f'Placed {len(batch)} cities. Undo removes the whole batch.')
        self.canvas.focus_set()

    def add_cities(self, batch):
        index = len(self.cities)
        self.cities.extend(batch)
        if self.budget_cap is not None:
            try:
                projected = sum((Route(road.points, road.kind, self.terrain).cost for road in self.roads if road.kind.rate))
            except Exception:
                del self.cities[index:]
                raise
            if not self.budget_allows(projected):
                del self.cities[index:]
                return False
        for city in batch:
            self.draw_city(city)
        self.history.append(('cities', index, len(batch)))
        self.refresh_city_costs()
        return True

    def draw_city(self, city):
        x, y = city.center
        cx, cy = self.coords((city.center,))
        rx, ry = self.city_marker_radii(city)
        item = self.canvas.create_oval(cx - rx, cy - ry, cx + rx, cy + ry, fill='#ff1493', outline='#fff4fa', width=1, tags='city')
        zone_tag = f'city-zone-{item}'
        for factor, color in ((10, '#aaa18c'), (4, '#817d78')):
            if city.radius < (9 if factor == 10 else 13):
                continue
            radius = city.radius * factor
            self.canvas.create_oval(*self.coords(((x - radius, y - radius), (x + radius, y + radius))), outline=color, width=2, dash=(4, 3), tags=zone_tag)
        self.canvas.tag_lower(zone_tag, self.road_tag(self.roads[0]) if self.roads else 'city')
        self.city_items.append(item)

    def refresh_city_costs(self):
        for road in self.roads:
            road.__dict__.pop('cost_breakdown', None)
        self.update_city_count()
        self.update_totals()

    def city_marker_radii(self, city):
        return (city.radius * max(0.65, self.sx), city.radius * max(0.65, self.sy))

    def update_map_symbols(self):
        for item, river in zip(self.river_items, self.terrain.rivers):
            self.canvas.itemconfigure(item, width=max(1, river.width * self.sx))
        for item, city in zip(self.city_items, self.cities):
            x, y = self.coords((city.center,))
            rx, ry = self.city_marker_radii(city)
            self.canvas.coords(item, x - rx, y - ry, x + rx, y + ry)
            self.canvas.coords(f'city-name-{item}', x, y + ry + 3)

    def point_at(self, event, city_snap_limit=None):
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        nearest = None
        best = float('inf')
        for city in self.cities:
            dx = city.center[0] * self.sx - x
            dy = city.center[1] * self.sy - y
            distance = dx * dx + dy * dy
            rx, ry = self.city_marker_radii(city)
            if city_snap_limit is not None:
                rx, ry = (min(rx, city_snap_limit), min(ry, city_snap_limit))
            if distance < best and (dx / rx) ** 2 + (dy / ry) ** 2 <= 1:
                nearest, best = (city.center, distance)
        return nearest if nearest is not None else (max(0, min(WIDTH, x / self.sx)), max(0, min(HEIGHT, y / self.sy)))

    def coords(self, points):
        return tuple((v for x, y in points for v in (x * self.sx, y * self.sy)))

    def waypoint(self, event):
        if self.sandbox_mode=='resize':
            return self.click(event)
        if self.designing or self.naming.get() or self.roundabout.get() or self.joining.get() or self.driving.get() or self.deleting.get() or self.editing.get() or (self.kind.category in POINT_CLASSES):
            return self.click(event)
        self.canvas.focus_set()
        self.waypoints.append(self.drawing_point(event))
        self.start = self.waypoints[0]
        self.preview(event)
        return 'break'

    def click(self, event):
        self.canvas.focus_set()
        if self.sandbox_mode=='resize':
            self.resize_road_at(event)
            return 'break'
        if self.sandbox_mode == 'sign':
            self.place_sign(event)
            return 'break'
        if self.sandbox_mode == 'paint':
            self.paint_previous = {}
            self.paint_last = None
            self.paint_at(event)
            return 'break'
        if self.sandbox_mode == 'zone':
            self.zone_start = self.zone_point(event)
            return 'break'
        if self.sandbox_mode == 'unit':
            self.place_unit(event)
            return 'break'
        if self.designing:
            self.design_at(event)
            return 'break'
        if self.naming.get():
            self.name_at(event)
            return 'break'
        if self.joining.get():
            self.join_at(event)
            return 'break'
        if self.roundabout.get():
            self.waypoints.append(self.roundabout_point(event))
            if len(self.waypoints) == 2:
                self.finish()
            else:
                self.status.set('Click the edge to set the roundabout radius.')
            return 'break'
        if self.driving.get():
            self.select_drive_road(event)
            return 'break'
        if self.deleting.get():
            self.delete_at(event)
            return 'break'
        if self.editing.get():
            self.pick_line(event)
            return 'break'
        if self.kind.category == CITIES:
            self.place_city(event)
            return 'break'
        if self.kind.category in INFRA_FOLDERS:
            self.place_facility(event)
            return 'break'
        self.waypoints.append(self.drawing_point(event))
        self.start = self.waypoints[0]
        if len(self.waypoints) > 1:
            self.finish()
        else:
            self.status.set('Click the end point to finish. Shift-click adds waypoints.')

    def place_facility(self, event):
        x, y = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        if not (0 <= x <= WIDTH * self.sx and 0 <= y <= HEIGHT * self.sy):
            return
        kind = self.kind
        if kind.name == 'Dam' and self.terrain.at((x / self.sx, y / self.sy))[0] not in ('River', 'Sea'):
            self.status.set('Place dams on water.')
            return
        item = self.canvas.create_text(x, y, text='◆ ' + kind.name, fill=kind.color, font=('TkDefaultFont', 10, 'bold'), tags='facility')
        self.facilities.append(item)
        self.history.append(('facility', len(self.facilities) - 1, item))
        self.update_city_count()
        self.update_totals()
        self.status.set(f'Placed {kind.name.lower()}.')

    def clear_other_modes(self):
        self.driving.set(False)
        self.editing.set(False)
        self.deleting.set(False)
        self.stop_drive()
        self.canvas.configure(cursor='crosshair')
        self.canvas.focus_set()

    def start_naming(self):
        if self.naming.get():
            self.joining.set(False)
            self.roundabout.set(False)
            self.clear_other_modes()
        self.cancel()

    def change_roundabout(self):
        if self.roundabout.get():
            self.joining.set(False)
            self.naming.set(False)
            self.clear_other_modes()
        self.cancel()

    def change_join(self):
        if self.joining.get():
            self.naming.set(False)
            self.roundabout.set(False)
            self.clear_other_modes()
        self.cancel()

    def connector_kind(self):
        return self.kind if self.kind.category in (P, S, T, Q) else next((kind for kind in ROAD_TYPES if kind.name == 'Paved road' and kind.lanes == 1))

    def join_hit(self, event):
        return self.nearest_line(self.canvas.canvasx(event.x), self.canvas.canvasy(event.y), tolerance=18, drivable=True)

    def join_at(self, event):
        hit = self.join_hit(event)
        if hit is None:
            self.status.set('Click closer to a road or bridge.')
            return
        if self.join_first is None:
            self.join_first = hit
            self.status.set('Click a different road or bridge to connect.')
            self.preview(event)
            return
        if hit[0] == self.join_first[0]:
            self.status.set('Click a different road or bridge to connect.')
            return
        points = (self.join_first[2], hit[2])
        connector = Route(points, self.connector_kind(), self.terrain, points)
        if connector.length < 1:
            self.cancel()
            self.status.set('Those roads already meet at this point.')
            return
        self.commit_route(connector)

    def configure_logo(self):
        self.naming.set(False)
        self.roundabout.set(False)
        self.joining.set(False)
        self.clear_other_modes()
        self.cancel()
        self.designing = True
        self.status.set('Click the road, bridge, or boundary you want to design.')

    def design_at(self, event):
        hit = self.nearest_line(self.canvas.canvasx(event.x), self.canvas.canvasy(event.y), tolerance=15)
        if hit is None:
            return
        index = hit[0]
        road = self.roads[index]
        dialog = LogoDialog(self.root, road.kind, (*road.design, road.name))
        self.cancel()
        if dialog.result is not None:
            strokes, number, boxes, label = dialog.result
            if (strokes, number, boxes, label) != (*road.design, road.name):
                self.history.append(('design', index, (*road.design, road.name)))
                self.apply_design(road, strokes, number, boxes, label)
                self.update_totals()
                self.status.set('Map item design updated.')
        self.canvas.focus_set()

    def apply_design(self, road, strokes, number, boxes, label):
        road.design = (strokes, number, boxes)
        road.name = label
        tag = self.road_tag(road)
        self.draw_road_name(road, tag)
        self.draw_road_logo(road, tag)

    def draw_road_logo(self, road, tag):
        label = tag + '-logo'
        self.canvas.delete(label)
        strokes, number, boxes = road.design
        if not strokes and (not number) and (not boxes):
            return
        point = road.points[(len(road.points) - 1) // 4]
        if len(road.points) == 2:
            a, b = road.points
            point = (0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1])
        x, y = self.coords((point,))
        tags = (tag, label)
        vertices = [point for _, points in strokes for point in points]
        for box in boxes:
            vertices.extend(((box['x'], box['y']), (box['x'] + box['w'], box['y'] + box['h'])))
        number_left = x
        if vertices:
            xs, ys = zip(*vertices)
            left, top = (min(xs), min(ys))
            width, height = (max(0.035, max(xs) - left), max(0.035, max(ys) - top))
            scale = (42 if boxes else 20) / max(width, height)
            w, h = (width * scale + 6, height * scale + 6)
            ox, oy = (x - w / 2 + 3 - left * scale, y - h / 2 + 3 - top * scale)
            draw_logo_strokes(self.canvas, strokes, ox, oy, scale, 1.25, tags)
            draw_logo_boxes(self.canvas, boxes, road.name, ox, oy, scale, scale, tags)
            number_left = x + w / 2 + 2
        if number:
            half_width = max(11, len(number) * 3.8 + 4)
            cx = number_left + half_width if vertices else x
            self.canvas.create_rectangle(cx - half_width, y - 8, cx + half_width, y + 8, fill='#fffaf0', outline=road.kind.color, tags=tags)
            self.canvas.create_text(cx, y, text=number, fill=INK, font=('TkDefaultFont', 8, 'bold'), tags=tags)

    def roundabout_point(self, event):
        x, y = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        if self.waypoints:
            hit = self.nearest_line(x, y, tolerance=10, drivable=True)
            if hit:
                return hit[2]
        return (max(0, min(WIDTH, x / self.sx)), max(0, min(HEIGHT, y / self.sy)))

    def roundabout_route(self, edge):
        x, y = self.waypoints[0]
        radius = min(hypot(edge[0] - x, edge[1] - y), x, y, WIDTH - x, HEIGHT - y)
        if radius < 8:
            return None
        steps = max(48, min(240, ceil(tau * radius / 10)))
        angle = atan2(edge[1] - y, edge[0] - x)
        points = tuple(((x + radius * cos(angle + tau * i / steps), y + radius * sin(angle + tau * i / steps)) for i in range(steps)))
        points += points[:1]
        kind = self.kind if self.kind.category in (P, S, T, Q) and self.kind.name != 'Tunnel' else next((kind for kind in ROAD_TYPES if kind.name == 'Paved road' and kind.lanes == 1))
        return Route(points, kind, self.terrain, points, roundabout=True)

    def name_at(self, event):
        x, y = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        target = None
        for index, city in enumerate(self.cities):
            cx, cy = self.coords((city.center,))
            rx, ry = self.city_marker_radii(city)
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                target = ('city', index)
                break
        if target is None:
            hit = self.nearest_line(x, y, tolerance=13, drivable=True)
            if hit is None:
                return
            target = ('road', hit[0])
        kind, index = target
        old = self.city_names.get(self.city_items[index], '') if kind == 'city' else self.roads[index].name
        value = simpledialog.askstring('Name ' + kind, 'Enter a name. Leave blank to clear it.', initialvalue=old, parent=self.root)
        self.cancel()
        if value is not None and old != value.strip()[:60]:
            self.apply_name(kind, index, value.strip()[:60])
            self.history.append(('name', index, (kind, old)))
            self.update_totals()
            self.status.set('Name updated. Click another road, bridge, or city to name it.')
        self.canvas.focus_set()

    def apply_name(self, kind, index, name):
        if kind == 'city':
            city, item = (self.cities[index], self.city_items[index])
            tag = f'city-name-{item}'
            self.canvas.delete(tag)
            self.city_names[item] = name
            if name:
                x, y = self.coords((city.center,))
                _, ry = self.city_marker_radii(city)
                self.canvas.create_text(x, y + ry + 3, text=name, anchor='n', fill=INK, font=('TkDefaultFont', 10, 'bold'), tags=('city', tag))
        else:
            road = self.roads[index]
            road.name = name
            tag = self.road_tag(road)
            self.draw_road_name(road, tag)
            self.draw_road_logo(road, tag)

    def draw_road_name(self, road, tag):
        label = tag + '-name'
        self.canvas.delete(label)
        if road.name:
            remaining = road.length / 2
            for a, b in zip(road.points, road.points[1:]):
                span = hypot(b[0] - a[0], b[1] - a[1])
                if span and remaining <= span:
                    fraction = remaining / span
                    point = (a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction)
                    x, y = self.coords((point,))
                    angle = -atan2((b[1] - a[1]) * self.sy, (b[0] - a[0]) * self.sx) * 180 / pi
                    angle = (angle + 90) % 180 - 90
                    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        self.canvas.create_text(x + dx, y + dy, text=road.name, angle=angle, fill=INK, font=('TkDefaultFont', 9, 'bold'), tags=(tag, label))
                    self.canvas.create_text(x, y, text=road.name, angle=angle, fill='#fffaf0', font=('TkDefaultFont', 9, 'bold'), tags=(tag, label))
                    break
                remaining -= span

    def drawing_point(self, event):
        if self.kind.category != BOUNDARIES:
            point = self.point_at(event)
            x, y = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
            return self.road_snap(x,y) or point
        x, y = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        if len(set(self.waypoints)) >= 3:
            start_x, start_y = self.coords((self.start,))
            if hypot(x - start_x, y - start_y) <= self.BOUNDARY_SNAP_RADIUS:
                return self.start
        point = self.snap_to_line(event)
        if self.waypoints and point == self.waypoints[-1]:
            return (max(0, min(WIDTH, x / self.sx)), max(0, min(HEIGHT, y / self.sy)))
        return point

    def start_resize_road(self):
        self.clear_sandbox_modes()
        self.sandbox_mode='resize'
        self.resize_selection=None
        self.status.set('Click a road end to resize it. Esc cancels.')
        self.canvas.focus_set()

    def resize_road_at(self,event):
        x,y=self.canvas.canvasx(event.x),self.canvas.canvasy(event.y)
        if self.resize_selection is None:
            best=14
            for index,road in enumerate(self.roads):
                if road.kind.category==BOUNDARIES or road.roundabout or road.start==road.end:
                    continue
                for first,point in ((True,road.start),(False,road.end)):
                    px,py=self.coords((point,))
                    gap=hypot(x-px,y-py)
                    if gap<best:
                        best=gap
                        self.resize_selection=(index,first)
            if self.resize_selection is None:
                self.status.set('Click closer to the end of an open road or bridge.')
                return
            index,first=self.resize_selection
            original=self.roads[index]
            px,py=self.coords(((original.start if first else original.end),))
            self.canvas.create_oval(px-5,py-5,px+5,py+5,outline='#a7542d',width=2,tags='preview')
            self.status.set('Click farther out to extend, or click back along this road to trim.')
            return
        index,first=self.resize_selection
        old=self.roads[index]
        points,controls=old.points,old.control_points or old.points
        best=7
        trim=None
        for segment,(a,b) in enumerate(zip(points,points[1:])):
            ax,ay,bx,by=self.coords((a,b))
            dx,dy=bx-ax,by-ay
            square=dx*dx+dy*dy
            if not square:
                continue
            t=max(0,min(1,((x-ax)*dx+(y-ay)*dy)/square))
            gap=hypot(x-ax-dx*t,y-ay-dy*t)
            if gap<best:
                best=gap
                trim=(segment,(a[0]+t*(b[0]-a[0]),a[1]+t*(b[1]-a[1])))
        if trim is not None:
            segment,target=trim
            retained=points[segment+1:] if first else points[:segment+1]
            kept=set(retained)
            retained_controls=tuple(point for point in controls if point in kept and point!=target)
            points=((target,)+retained) if first else (retained+(target,))
            controls=((target,)+retained_controls) if first else (retained_controls+(target,))
        else:
            target=self.road_snap(x,y,old) or self.point_at(event)
            points=((target,)+points) if first else (points+(target,))
            controls=((target,)+tuple(controls)) if first else (tuple(controls)+(target,))
        points=tuple(point for i,point in enumerate(points) if not i or point!=points[i-1])
        if points==old.points:
            self.status.set('Choose a different point to extend or trim the road.')
            return
        if len(points)<2:
            self.status.set('Leave at least one segment, or use Delete mode.')
            return
        if len(controls)<2:
            controls=(points[0],points[-1])
        route=Route(points,old.kind,self.terrain,controls,old.name,old.roundabout,old.design)
        if route.length<1 or not self.budget_allows(self.spending()+route.cost-old.cost) or not self.crossing_allowed(route):
            return
        self.replace_line(index,route)
        self.history.append(('edit',index,old))
        self.resize_selection=None
        self.canvas.delete('preview')
        self.update_totals()
        self.status.set('Road '+('trimmed' if trim else 'extended')+' · Click another end to resize.')

    def road_snap(self,x,y,exclude=None):
        hit=self.nearest_line(x,y,exclude=exclude,tolerance=12,drivable=True)
        if hit is None:
            return None
        road=self.roads[hit[0]]
        ends=[(hypot(px-x,py-y),point) for point in (road.start,road.end)
              for px,py in (self.coords((point,)),)]
        gap,endpoint=min(ends)
        return endpoint if gap<=7 else hit[2]

    def snap_to_line(self, event, exclude=None):
        point = self.point_at(event, city_snap_limit=self.BOUNDARY_SNAP_RADIUS)
        x, y = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        raw = (max(0, min(WIDTH, x / self.sx)), max(0, min(HEIGHT, y / self.sy)))
        if point != raw:
            return point
        hit = self.nearest_line(x, y, exclude=exclude, tolerance=self.BOUNDARY_SNAP_RADIUS)
        return hit[2] if hit else raw

    def nearest_line(self, x, y, exclude=None, tolerance=9, drivable=False):
        tags = {tag for item in self.canvas.find_overlapping(x - tolerance, y - tolerance, x + tolerance, y + tolerance) for tag in self.canvas.gettags(item)}
        best = tolerance * tolerance
        result = None
        for index in range(len(self.roads) - 1, -1, -1):
            road = self.roads[index]
            if road is exclude or self.road_tag(road) not in tags or (drivable and road.kind.category == BOUNDARIES):
                continue
            for segment, (a, b) in enumerate(zip(road.points, road.points[1:])):
                ax, ay, bx, by = self.coords((a, b))
                dx, dy = (bx - ax, by - ay)
                length_squared = dx * dx + dy * dy
                if not length_squared:
                    continue
                t = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / length_squared))
                distance = (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2
                if distance < best:
                    best = distance
                    point = tuple((start + t * (end - start) for start, end in zip(a, b)))
                    result = (index, segment, point)
        return result

    def pick_line(self, event):
        x, y = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        self.facility_drag = next((item for item in reversed(self.canvas.find_overlapping(x-5,y-5,x+5,y+5))
                                   if item in self.facilities), None)
        if self.facility_drag is not None:
            self.status.set('Drag the building to its new location.')
            return
        hit = self.nearest_line(x, y)
        if hit is None:
            self.status.set('Click and drag a road, bridge, or boundary.')
            return
        index, segment, point = hit
        road = self.roads[index]
        controls = list(road.control_points or road.points)
        closed = len(controls) > 2 and controls[0] == controls[-1]
        distances = [hypot(px - x, py - y) for px, py in (self.coords((p,)) for p in controls)]
        corner = min(range(len(controls)), key=distances.__getitem__)
        if distances[corner] > 8:
            corner = segment + 1
            if len(road.points) != len(controls):
                sampled = 0
                for corner, (a, b) in enumerate(zip(controls, controls[1:]), 1):
                    sampled += max(8, ceil(hypot(b[0] - a[0], b[1] - a[1]) / 12))
                    if segment < sampled:
                        break
            controls.insert(corner, point)
        self.edit_drag = (index, controls, corner, closed, x, y)
        self.status.set('Drag to reshape the line. Release to apply.')

    def reshaped_line(self, event):
        if self.edit_drag is None:
            return None
        index, controls, corner, closed, x, y = self.edit_drag
        if hypot(self.canvas.canvasx(event.x) - x, self.canvas.canvasy(event.y) - y) < 3:
            return None
        road = self.roads[index]
        controls = controls.copy()
        point = self.snap_to_line(event, exclude=road) if road.kind.category == BOUNDARIES else self.point_at(event)
        if road.kind.category!=BOUNDARIES and not closed and corner in (0,len(controls)-1):
            point=self.road_snap(self.canvas.canvasx(event.x),self.canvas.canvasy(event.y),road) or point
        controls[corner] = point
        if closed and corner in (0, len(controls) - 1):
            controls[0] = controls[-1] = point
        points = tuple(controls) if road.kind.category == BRIDGES else curve(controls)
        return Route(points, road.kind, self.terrain, tuple(controls), road.name, road.roundabout, road.design)

    def drag_line(self, event):
        if self.sandbox_mode == 'paint':
            self.paint_at(event)
            return 'break'
        if self.edit_drag is None:
            return
        road = self.reshaped_line(event)
        self.canvas.delete('preview')
        if road is not None and road.length >= 1:
            self.draw_segment(road, 'preview')
        return 'break'

    def release_line(self, event):
        if self.sandbox_mode == 'zone' and self.zone_start is not None:
            a, b = self.zone_start, self.zone_point(event)
            self.zone_start = None
            if abs(a[0]-b[0]) >= CELL and abs(a[1]-b[1]) >= CELL:
                self.add_zone(a,b,self.zone_density)
                self.history.append(('zone',0,None))
                self.update_totals()
                self.status.set('Residential zone added.')
            return 'break'
        if self.facility_drag is not None:
            item, self.facility_drag = self.facility_drag, None
            x, y = self.canvas.canvasx(event.x)/self.sx, self.canvas.canvasy(event.y)/self.sy
            if not (0 <= x <= WIDTH and 0 <= y <= HEIGHT):
                return 'break'
            if self.canvas.itemcget(item, 'text') == '◆ Dam' and self.terrain.at((x,y))[0] not in ('River','Sea'):
                self.status.set('Place dams on water.')
                return 'break'
            ox, oy = self.canvas.coords(item)
            if hypot(ox-x*self.sx,oy-y*self.sy) >= 3:
                self.history.append(('facility-move', item, (ox/self.sx,oy/self.sy)))
                self.canvas.coords(item,*self.coords(((x,y),)))
                self.update_totals()
                self.status.set('Building moved.')
            return 'break'
        if self.sandbox_mode == 'paint':
            self.paint_at(event)
            self.finish_paint()
            return 'break'
        if self.edit_drag is None:
            return
        road = self.reshaped_line(event)
        index = self.edit_drag[0]
        old = self.roads[index]
        self.cancel()
        if road is not None and road.length >= 1:
            if not self.budget_allows(self.spending() + road.cost - old.cost):
                return 'break'
            if not self.crossing_allowed(road):
                return 'break'
            self.replace_line(index, road)
            self.history.append(('edit', index, old))
            self.update_totals()
            message = 'Boundary updated.' if road.kind.category == BOUNDARIES else f'Line updated.\n{self.estimate(road)}'
            self.status.set(message)
        return 'break'

    def replace_line(self, index, road):
        old_tag = self.road_tag(self.roads[index])
        tag = self.road_tag(road)
        self.draw_segment(road, tag)
        self.canvas.tag_lower(tag, old_tag)
        self.canvas.delete(old_tag, old_tag + '-logo')
        self.roads[index] = road

    def finish(self):
        if self.driving.get() or self.deleting.get() or self.editing.get() or self.naming.get() or (len(self.waypoints) < 2) or (self.kind.category in POINT_CLASSES and (not self.roundabout.get())):
            return
        if self.roundabout.get():
            road = self.roundabout_route(self.waypoints[-1])
        else:
            pts = tuple(self.waypoints) if self.kind.category in (BRIDGES, BOUNDARIES) else curve(self.waypoints)
            road = Route(pts, self.kind, self.terrain, tuple(self.waypoints))
        if road is None or road.length < 1:
            self.waypoints.pop()
            self.status.set('Choose a different end point.')
            return
        if not self.commit_route(road):
            self.waypoints.pop()
            self.canvas.delete('preview')

    def crossing_allowed(self, road):
        if road.kind.category in (BRIDGES, BOUNDARIES) or (self.blank and (not self.terrain.paint)):
            return True
        for a, b in zip(road.points, road.points[1:]):
            dx, dy = (b[0] - a[0], b[1] - a[1])
            count = max(1, ceil(hypot(dx, dy) / 2))
            for i in range(count + 1):
                t = i / count
                if self.terrain.at((a[0] + dx * t, a[1] + dy * t))[0] in ('Sea', 'River'):
                    self.status.set('Water crossing requires a bridge. Place the bridge ends on land.')
                    return False
        return True

    def commit_route(self, road):
        if not self.crossing_allowed(road):
            return False
        if not self.budget_allows(self.spending() + road.cost):
            return False
        index = len(self.roads)
        self.draw_segment(road, self.road_tag(road))
        self.roads.append(road)
        self.history.append(('build', index, road))
        self.cancel()
        self.update_totals()
        if road.roundabout:
            self.status.set(f'Built roundabout · {self.estimate(road)}')
        elif road.kind.category == BOUNDARIES:
            self.status.set(f'Drew {road.kind.label.lower()} boundary.')
        else:
            self.status.set(f'Built {road.kind.label}\n{self.estimate(road)}')
        return True

    @staticmethod
    def road_tag(road):
        return f'route-{id(road)}'

    def draw_segment(self, road, tag):
        if road.kind.category == BOUNDARIES:
            self.draw_boundary(road.points, road.kind.color, tag)
            self.draw_road_name(road, tag)
            self.draw_road_logo(road, tag)
            return
        w = 2 + self.lane_width() * road.kind.lanes
        points = self.coords(road.points)
        self.canvas.create_line(*points, fill='#fffaf0', width=w + 2, tags=tag, capstyle=tk.ROUND, joinstyle=tk.ROUND)
        self.canvas.create_line(*points, fill=road.kind.color, width=w, tags=tag, dash=(7, 5) if road.kind.name == 'Tunnel' else (), capstyle=tk.ROUND, joinstyle=tk.ROUND)
        if road.kind.lanes>1:
            coordinates=list(zip(points[::2],points[1::2]))
            for lane in range(1,road.kind.lanes):
                offset=(lane-road.kind.lanes/2)*self.lane_width()
                line=[]
                for index,(x,y) in enumerate(coordinates):
                    a=coordinates[max(0,index-1)]
                    b=coordinates[min(len(coordinates)-1,index+1)]
                    dx,dy=b[0]-a[0],b[1]-a[1]
                    length=hypot(dx,dy) or 1
                    line.extend((x-dy*offset/length,y+dx*offset/length))
                self.canvas.create_line(*line,fill='#efc66e' if lane*2==road.kind.lanes else '#fffaf0',
                                        width=1,dash=(5,5),tags=tag)
        if road.kind.category == BRIDGES:
            for a, b in zip(road.points, road.points[1:]):
                if a == b:
                    continue
                temp = Road(a, b, road.kind)
                marker = tag + '-profile'
                super().draw_bridge_structure(temp, marker, w)
                self.canvas.scale(marker, 0, 0, self.sx, self.sy)
                self.canvas.addtag_withtag(tag, marker)
                self.canvas.dtag(marker, marker)
        self.draw_road_name(road, tag)
        self.draw_road_logo(road, tag)
        self.canvas.tag_raise('city')

    def draw_boundary(self, points, color, tag):
        coords = self.coords(points)
        self.canvas.create_line(*coords, fill='#fffaf0', width=5, tags=tag, capstyle=tk.ROUND, joinstyle=tk.ROUND)
        self.canvas.create_line(*coords, fill=color, width=3, tags=tag, capstyle=tk.ROUND, joinstyle=tk.ROUND)
        self.canvas.tag_raise('city')

    def change_mode(self, other):
        self.naming.set(False)
        self.roundabout.set(False)
        self.joining.set(False)
        self.driving.set(False)
        self.stop_drive()
        other.set(False)
        self.cancel()
        self.canvas.configure(cursor='X_cursor' if self.deleting.get() else 'crosshair')
        self.canvas.focus_set()

    def delete_at(self, event):
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        for tolerance in (0.5, 2, 4, 6):
            for item in reversed(self.canvas.find_overlapping(x - tolerance, y - tolerance, x + tolerance, y + tolerance)):
                tags = self.canvas.gettags(item)
                if item in self.facilities:
                    index = self.facilities.index(item)
                    self.facilities.pop(index)
                    self.canvas.itemconfigure(item, state='hidden')
                    self.history.append(('facility-delete', index, item))
                    self.update_city_count()
                    self.update_totals()
                    self.status.set('Facility removed.')
                    return
                if not tags or not tags[0].startswith('route-'):
                    continue
                index = next((i for i, road in enumerate(self.roads) if self.road_tag(road) == tags[0]))
                road = self.roads.pop(index)
                self.canvas.delete(tags[0], tags[0] + '-logo')
                self.history.append(('delete', index, road))
                self.update_totals()
                name = f'{road.kind.label.lower()} boundary' if road.kind.category == BOUNDARIES else road.kind.label
                self.status.set(f'Deleted {name}. Click another segment or use Undo.')
                return
        self.status.set('No road, bridge, or boundary here. Click closer to a segment.')

    @staticmethod
    def format_cost(base, surcharge, total):
        return f'Base ${base:,.2f} · Terrain surcharge ${surcharge:,.2f} · Total ${total:,.2f}'

    @staticmethod
    def estimate(road):
        return f'{road.length:,.1f} px · {AdvancedGame.format_cost(*road.cost_breakdown, road.cost)}'

    def spending(self):
        return sum((road.cost for road in self.roads if road.kind.rate))

    def budget_allows(self, projected):
        if self.budget_cap is None or round(projected, 2) <= self.budget_cap:
            return True
        self.status.set(f'Budget cap ${self.budget_cap:,.2f} · this change would total ${projected:,.2f}.')
        return False

    def configure_budget(self):
        dialog = BudgetDialog(self.root, self.budget_cap, self.budget_guideline, self.spending())
        if dialog.result is not None:
            self.budget_cap, self.budget_guideline = dialog.result
            self.update_totals()
        self.canvas.focus_set()

    def update_totals(self):
        billable = [road for road in self.roads if road.kind.category != BOUNDARIES]
        base = sum((road.cost_breakdown[0] for road in billable))
        surcharge = sum((road.cost_breakdown[1] for road in billable))
        total = sum((road.cost for road in billable))
        bridges = sum((road.kind.category == BRIDGES for road in billable))
        counts = f'Roads {len(billable) - bridges:,} · Bridges {bridges:,}'
        self.totals.set(f'{counts}\n{self.format_cost(base, surcharge, total)}')
        cap = 'Off' if self.budget_cap is None else f'${self.budget_cap:,.2f}'
        guideline = 'Off' if self.budget_guideline is None else f'${self.budget_guideline:,.2f}'
        warning = ' · Over guideline' if self.budget_guideline is not None and round(total, 2) > self.budget_guideline else ''
        self.budget_text.set(f'Cap {cap} · Guideline {guideline}{warning}')
        self.undo_button.configure(state='normal' if self.history else 'disabled')

    def undo(self):
        self.stop_drive()
        if self.history:
            action, index, road = self.history[-1]
            if action in ('edit', 'delete'):
                replaced = self.roads[index].cost if action == 'edit' else 0
                if not self.budget_allows(self.spending() + road.cost - replaced):
                    return
            self.history.pop()
            if action == 'sign':
                self.signs.pop()
                self.render_sandbox()
                status = 'Sign placement undone.'
            elif action == 'zone':
                self.canvas.delete(self.zones.pop()[2])
                status = 'Residential zone undone.'
            elif action == 'paint':
                for cell, kind in road.items():
                    self.paint_cell(cell, kind)
                self.refresh_terrain_costs()
                status = 'Paint stroke undone.'
            elif action == 'facility':
                self.facilities.pop(index)
                self.canvas.delete(road)
                self.update_city_count()
                status = 'Facility placement undone.'
            elif action == 'facility-move':
                self.canvas.coords(index, *self.coords((road,)))
                status = 'Building move undone.'
            elif action == 'facility-delete':
                self.facilities.insert(index, road)
                self.canvas.itemconfigure(road, state='normal')
                self.update_city_count()
                status = 'Facility restored.'
            elif action == 'design':
                self.apply_design(self.roads[index], *road)
                status = 'Previous design restored.'
            elif action == 'name':
                self.apply_name(road[0], index, road[1])
                status = 'Previous name restored.'
            elif action == 'cities':
                for item in self.city_items[index:index + road]:
                    self.canvas.delete(item, f'city-zone-{item}', f'city-name-{item}')
                    self.city_names.pop(item, None)
                del self.cities[index:index + road]
                del self.city_items[index:index + road]
                self.refresh_city_costs()
                status = f'Removed {road} cities.' if road > 1 else 'Last city removed.'
            elif action == 'build':
                self.roads.pop(index)
                tag = self.road_tag(road)
                self.canvas.delete(tag, tag + '-logo')
                status = 'Last build removed.'
            elif action == 'edit':
                self.replace_line(index, road)
                status = 'Previous line shape restored.'
            else:
                self.roads.insert(index, road)
                tag = self.road_tag(road)
                self.draw_segment(road, tag)
                if index + 1 < len(self.roads):
                    self.canvas.tag_lower(tag, self.road_tag(self.roads[index + 1]))
                status = 'Deleted segment restored.'
            self.cancel()
            self.update_totals()
            self.status.set(status)
        self.canvas.focus_set()

    def preview(self, event):
        if self.sandbox_mode=='resize':
            return
        if self.joining.get():
            self.canvas.delete('preview')
            if self.join_first:
                a = self.join_first[2]
                x, y = self.coords((a,))
                self.canvas.create_oval(x - 5, y - 5, x + 5, y + 5, outline='#a7542d', width=2, tags='preview')
                hit = self.join_hit(event)
                if hit and hit[0] != self.join_first[0]:
                    road = Route((a, hit[2]), self.connector_kind(), self.terrain)
                    self.canvas.create_line(*self.coords(road.points), fill='#a7542d', width=3, dash=(4, 3), tags='preview')
                    self.status.set(f'Click to connect · {self.estimate(road)}')
            return
        if self.roundabout.get():
            self.canvas.delete('preview')
            if self.waypoints:
                road = self.roundabout_route(self.roundabout_point(event))
                if road:
                    self.canvas.create_line(*self.coords(road.points), fill='#a7542d', width=3, dash=(4, 3), tags='preview')
                    self.status.set(f'Click the edge to build · {self.estimate(road)}')
            return
        if self.designing or self.naming.get() or self.dragging or self.driving.get() or self.deleting.get() or self.editing.get() or (self.kind.category in POINT_CLASSES):
            return
        if self.kind.category == BOUNDARIES:
            self.canvas.delete('preview')
            if self.waypoints:
                self.draw_boundary([*self.waypoints, self.drawing_point(event)], self.kind.color, 'preview')
                self.status.set('Click the end point to finish · Shift-click adds a corner')
            else:
                self.status.set('Click to start a boundary.')
            return
        p = self.point_at(event)
        k, h = self.terrain.at(p)
        zone, m = self.terrain.zone(p)
        self.canvas.delete('preview')
        if not self.waypoints:
            self.status.set(f'{k} · {h:.0f} m · {zone} · Click to start')
            return
        pts = self.waypoints + [p]
        pts = tuple(pts) if self.kind.category == BRIDGES else curve(pts)
        r = Route(pts, self.kind, self.terrain)
        self.canvas.create_line(*self.coords(pts), fill='#fff4bc', width=3, dash=(4, 3), tags='preview')
        self.status.set(f'{k} · {zone} · Shift-click waypoint / click finish\n{self.estimate(r)}')

    def cancel(self):
        self.finish_paint()
        self.sandbox_mode = ''
        self.facility_drag = None
        self.designing = False
        self.join_first = None
        self.edit_drag = None
        self.waypoints.clear()
        super().cancel()
        if self.deleting.get():
            self.status.set('Click a road, bridge, boundary, or facility to delete it.')
        elif self.editing.get():
            self.status.set('Click and drag a road, bridge, or boundary to reshape it.')
        elif self.driving.get():
            self.status.set('Click a road or bridge to start driving.')
        elif self.naming.get():
            self.status.set('Click a road, bridge, or city to name it.')
        elif self.roundabout.get():
            self.status.set('Click the center of the roundabout.')
        elif self.joining.get():
            self.status.set('Click the first road or bridge to join.')
        elif self.kind.category == CITIES:
            self.status.set('Choose a city size and click the map to place it.')
        elif self.kind.category in INFRA_FOLDERS:
            self.status.set('Choose a facility and click the map to place it.')

    def change_drive_mode(self):
        self.stop_drive()
        if self.driving.get():
            self.naming.set(False)
            self.roundabout.set(False)
            self.joining.set(False)
            self.editing.set(False)
            self.deleting.set(False)
        self.cancel()
        self.canvas.configure(cursor='crosshair')
        self.canvas.focus_set()

    def escape(self):
        self.naming.set(False)
        self.roundabout.set(False)
        self.joining.set(False)
        if self.driving.get():
            self.driving.set(False)
            self.change_drive_mode()
        else:
            self.cancel()

    def stop_drive(self):
        if self.drive_job is not None:
            self.root.after_cancel(self.drive_job)
            self.drive_job = None
        self.drive = None
        self.drive_keys.clear()
        self.canvas.delete('car')

    def press_drive_key(self, key):
        if self.driving.get():
            self.drive_keys.add(key.lower() if len(key) == 1 else key)
            return 'break'
        scroll = {'Up': ('y', -1), 'Down': ('y', 1), 'Left': ('x', -1), 'Right': ('x', 1)}
        if key in scroll:
            return self.scroll(*scroll[key])

    def release_drive_key(self, key):
        self.drive_keys.discard(key.lower() if len(key) == 1 else key)

    def configure_trailer(self):
        if self.vehicle.get() != '18-wheeler':
            self.status.set('Choose the 18-wheeler to configure a trailer.')
            return
        names = tuple(TRAILERS)
        choice = simpledialog.askinteger('Trailer type', '\n'.join(f'{i+1}. {name}' for i,name in enumerate(names)),
                                         minvalue=1,maxvalue=len(names),parent=self.root)
        if choice is None:
            return
        lengths = (28,40,48,53)
        size = simpledialog.askinteger('Trailer length','1: 28 ft  ·  2: 40 ft  ·  3: 48 ft  ·  4: 53 ft',
                                       minvalue=1,maxvalue=4,initialvalue=4,parent=self.root)
        if not size:
            return
        count = simpledialog.askinteger('Trailer count','1 single · 2 double · 3 triple',minvalue=1,maxvalue=3,
                                        initialvalue=self.trailer_count.get(),parent=self.root)
        if count:
            self.trailer_count.set(count)
            self.trailer_type.set(names[choice-1])
            self.trailer_length.set(str(lengths[size-1]))
            self.status.set(f'{self.trailer_type.get()} trailer, {self.trailer_length.get()} ft.')
        self.canvas.focus_set()

    def choose_vehicle(self,*_):
        if self.drive is not None:
            self.stop_drive()
        self.vehicle_locked=False
        self.status.set(self.vehicle.get()+' selected. Click a road to start driving.')
        self.canvas.focus_set()

    def select_drive_road(self, event):
        if self.vehicle_locked:
            self.status.set('Choose another vehicle before driving.')
            return
        self.speed_tax=0
        self.police = None
        self.tickets = 0
        self.ticket_at = 0
        self.stopped_sign = None
        self.lane_slot = 0
        self.lane_offset = None
        self.lane_key = None
        self.signal_until = 0
        self.signal_side = 0
        self.impact_until = 0
        self.damage = 0
        x, y = (self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        hit = self.nearest_line(x, y, tolerance=13, drivable=True)
        if hit is None:
            if self.drive is None:
                self.status.set('Click a road or bridge to start driving.')
            return
        self.stop_drive()
        self.attach_drive_road(hit, 0, perf_counter())
        self.set_zoom(max(160, self.zoom))
        lanes=self.drive['road'].kind.lanes
        self.lane_offset=self.lane_target(lanes,0)
        self.drive['free']=self.lane_pose(self.drive_road_pose(self.drive),lanes,self.lane_offset)
        self.drive['lane_shift']=0
        self.drive['tow']=None
        self.drive['tow_key']=False
        self.drive['trailer_count']=self.trailer_count.get() if self.vehicle.get()=='18-wheeler' else 0
        self.tick_drive()

    def attach_drive_road(self, hit, speed, now, heading=None, water=0):
        index, segment, point = hit
        road = self.roads[index]
        distances = road.distances
        a, b = road.points[segment:segment + 2]
        angle = atan2(b[1] - a[1], b[0] - a[0])
        direction = -1 if heading is not None and cos(heading - angle) < 0 else 1
        self.drive = {'road': road, 'distances': distances, 'position': distances[segment] + hypot(point[0] - a[0], point[1] - a[1]), 'speed': speed, 'direction': direction, 'time': now, 'water': water}

    def drive_road_pose(self, drive, position=None):
        distances = drive['distances']
        position = drive['position'] if position is None else position
        index = min(len(distances) - 2, bisect_right(distances, position) - 1)
        a, b = drive['road'].points[index:index + 2]
        span = distances[index + 1] - distances[index]
        fraction = (position - distances[index]) / span if span else 0
        angle = atan2(b[1] - a[1], b[0] - a[0]) + (pi if drive['direction'] < 0 else 0)
        return (a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction, angle)

    def next_drivable_road(self, road, point, heading):
        best = None
        for index, other in enumerate(self.roads):
            if other is road or other.kind.category == BOUNDARIES:
                continue
            for segment, (a, b) in enumerate(zip(other.points, other.points[1:])):
                dx, dy = (b[0] - a[0], b[1] - a[1])
                span = hypot(dx, dy)
                if not span or not (min(a[0], b[0]) - 1.5 <= point[0] <= max(a[0], b[0]) + 1.5 and min(a[1], b[1]) - 1.5 <= point[1] <= max(a[1], b[1]) + 1.5):
                    continue
                t = max(0, min(1, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / (span * span)))
                join = (a[0] + dx * t, a[1] + dy * t)
                gap = hypot(join[0] - point[0], join[1] - point[1])
                if gap > 1.5:
                    continue
                position = other.distances[segment] + t * span
                for sign, available in ((1, other.distances[-1] - position), (-1, position)):
                    if available < 0.1:
                        continue
                    angle = atan2(dy, dx) + (pi if sign < 0 else 0)
                    turn = turn_angle(heading, angle)
                    if turn > pi * 0.72:
                        continue
                    score = turn + gap * 0.12
                    if best is None or score < best[0]:
                        best = (score, other, position, sign, turn)
        return best

    def road_turn(self,car,endpoint,steer):
        road=car['road']
        start=car['position']
        low,high=sorted((start,endpoint))
        if high-low<1e-8:
            return None
        first=max(0,bisect_right(car['distances'],low)-1)
        best=None
        for i in range(first,len(road.points)-1):
            offset,end=car['distances'][i:i+2]
            if offset>high:
                break
            span=end-offset
            if span<=0:
                continue
            ax,ay=road.points[i]
            bx,by=road.points[i+1]
            dx,dy=bx-ax,by-ay
            heading=atan2(dy,dx)+(pi if car['direction']<0 else 0)
            for other in self.roads:
                if other is road or other.kind.category==BOUNDARIES:
                    continue
                for j,((cx,cy),(ex,ey)) in enumerate(zip(other.points,other.points[1:])):
                    vx,vy=ex-cx,ey-cy
                    cross=dx*vy-dy*vx
                    if abs(cross)<1e-8:
                        continue
                    t=((cx-ax)*vy-(cy-ay)*vx)/cross
                    u=((cx-ax)*dy-(cy-ay)*dx)/cross
                    position=offset+t*span
                    if not (-1e-8<=t<=1+1e-8 and -1e-8<=u<=1+1e-8 and low-1e-8<=position<=high+1e-8):
                        continue
                    entry=other.distances[j]+max(0,min(1,u))*hypot(vx,vy)
                    if (road.kind.category==BRIDGES or other.kind.category==BRIDGES) and min(position,road.length-position,entry,other.length-entry)>1.5:
                        continue
                    for direction in (1,-1):
                        if (other.length-entry if direction>0 else entry)<.1:
                            continue
                        angle=atan2(vy,vx)+(pi if direction<0 else 0)
                        signed=atan2(sin(angle-heading),cos(angle-heading))
                        if .15<signed*steer<pi*.85:
                            score=(abs(position-start),abs(abs(signed)-pi/2))
                            if best is None or score<best[0]:
                                best=(score,other,entry,direction,abs(signed))
        return best

    def grip(self):
        return {'Rain':.62,'Snow':.36}.get(self.weather,1)

    def lane_pose(self, pose, lanes, offset):
        x,y,angle=pose
        if lanes<=1:
            return pose
        dx,dy=cos(angle)*self.sx,sin(angle)*self.sy
        span=hypot(dx,dy) or 1
        return x-dy*offset/(span*self.sx),y+dx*offset/(span*self.sy),angle

    def lane_width(self):
        return 18*max(.26,min(1,self.zoom/160))

    def lane_target(self, lanes, slot):
        if lanes<=1:
            return 0
        slot=max(0,min(max(0,lanes//2-1),slot))
        return (lanes/2-.5-slot)*self.lane_width()

    def adaptive_limit(self, road=None, posted=None):
        limits={P:65,S:50,T:35,Q:25,BRIDGES:45}
        dry=posted if posted is not None else limits.get(road.kind.category,25) if road is not None else 25
        return max(5,int(dry*{'Rain':.8,'Snow':.6}.get(self.weather,1)))

    def ground_grip(self, point):
        terrain=self.terrain.at(point)[0]
        return {'Grassland':.68,'Forest':.48,'Farmland':.55,'Hills':.55,'Mountains':.38,
                'High mountains':.32,'Wetland':.36,'Desert':.50}.get(terrain,.65)

    def change_police(self):
        if not self.police_enabled.get():
            self.police=None
            self.police_route=None
            self.render_sandbox()
        self.canvas.focus_set()

    def change_road_lock(self):
        if self.drive is not None:
            self.drive['needs_lock']=True
            self.drive['lane_shift']=0
        self.canvas.focus_set()

    def lock_drive_pose(self, drive, hit, travel, elapsed, steer=0):
        if not self.road_lock.get():
            return None
        if drive.get('needs_lock'):
            if hit is None:
                return None
            index,segment,point=hit
            road=self.roads[index]
            a,b=road.points[segment:segment+2]
            heading=atan2(b[1]-a[1],b[0]-a[0])
            drive.update(road=road,distances=road.distances,
            position=road.distances[segment]+hypot(point[0]-a[0],point[1]-a[1]),
            direction=1 if cos(drive['free'][2]-heading)>=0 else -1,needs_lock=False)
        drive['locked_path']=True
        drive['at_dead_end']=False
        direction=1 if travel>=0 else -1
        drive['direction']*=direction
        if travel:
            self.advance_traffic(drive,abs(travel),drive['time'],steer)
        drive['direction']*=direction
        lanes=drive['road'].kind.lanes
        target=self.lane_target(lanes,self.lane_slot)
        self.lane_offset=target if self.lane_offset is None else self.lane_offset+(target-self.lane_offset)*min(1,elapsed*8)
        return self.lane_pose(self.drive_road_pose(drive),lanes,min(self.lane_offset,self.lane_target(lanes,0)))

    def tick_drive(self):
        self.drive_job = None
        drive = self.drive
        if drive is None:
            return
        now = perf_counter()
        forward = bool(self.drive_keys & {'Up', 'w'})
        reverse = bool(self.drive_keys & {'Down', 's'})
        elapsed = max(0, min(0.1, now - drive['time']))
        shift_held=bool(self.drive_keys & {'Shift_L','Shift_R'})
        drop_held=shift_held and 'w' in self.drive_keys and (drive.get('tow') is not None or drive.get('drop_key'))
        forward=forward and not drop_held
        boosting = forward and (not reverse) and shift_held
        throttle = 2 if boosting else int(forward) - int(reverse)
        steer = int(bool(self.drive_keys & {'Right', 'd'})) - int(bool(self.drive_keys & {'Left', 'a'}))
        drive['time'] = now
        if now<self.impact_until:
            throttle=0
            steer=0
        wx,wy,angle=drive['free']
        old_x,old_y=wx,wy
        x,y=self.coords(((wx,wy),))
        hit=self.nearest_line(x,y,tolerance=max(22,4*self.lane_width()+2),drivable=True)
        road=self.roads[hit[0]] if hit is not None else None
        if road is not None:
            px,py=self.coords((hit[2],))
            if hypot(px-x,py-y)>max(4,road.kind.lanes*self.lane_width()/2+2):
                road=None
        if self.road_lock.get() and not drive.get('needs_lock'):
            road=drive['road']
        drive['surface_road']=road
        lanes=road.kind.lanes if road is not None else 1
        key='q' if 'q' in self.drive_keys else 'e' if 'e' in self.drive_keys else None
        if key and key!=self.lane_key and now>=self.impact_until:
            requested=max(0,min(max(0,lanes//2-1),self.lane_slot+(1 if key=='q' else -1)))
            if requested!=self.lane_slot:
                self.signal_side=-1 if key=='q' else 1
                self.signal_until=now+1.6
                drive['lane_shift']=self.signal_side*self.lane_width()
            self.lane_slot=requested
        self.lane_key=key
        self.lane_slot=min(self.lane_slot,max(0,lanes//2-1))
        acceleration,handling,_,_,_=VEHICLES[self.vehicle.get()]
        if self.vehicle.get() == '18-wheeler':
            load = int(self.trailer_length.get()) / 53 * drive.get('trailer_count',0)
            acceleration /= 1 + .35*load
            handling /= 1 + .45*load
        ground=1 if road is not None else self.ground_grip((wx,wy))
        if road is None:
            ground=min(1,ground*{'Off-road 4×4':1.4,'Rally car':1.25,'Pickup':1.15,'18-wheeler':.76,
                                  'City bus':.7,'Supercar':.72,'Scooter':.68}.get(self.vehicle.get(),1))
        if drive.get('tow') is not None:
            acceleration*=.67
            handling*=.75
        grip=self.grip()*ground
        speed=drive_velocity(drive['speed'],throttle,elapsed*grip*acceleration/(1+self.damage*.32))
        speed*=max(0,1-(1-ground)*elapsed*1.6)
        travel=(drive['speed']+speed)*.5*elapsed
        turn=steer*1.8*grip*handling*elapsed*min(1,abs(speed)/50)/(1+(abs(speed)/260)**1.5)
        if speed<0:
            turn=-turn
        heading=angle+turn*.5
        shift=drive.get('lane_shift',0)*min(1,elapsed*7)
        drive['lane_shift']=drive.get('lane_shift',0)-shift
        nx=wx+cos(heading)*travel-sin(heading)*shift/self.sx
        ny=wy+sin(heading)*travel+cos(heading)*shift/self.sy
        wx,wy=max(0,min(WIDTH,nx)),max(0,min(HEIGHT,ny))
        angle+=turn
        locked=self.lock_drive_pose(drive,hit,travel,elapsed,steer)
        if locked is not None:
            wx,wy,angle=locked
            nx,ny=wx,wy
            road=drive['surface_road']=drive['road']
            if drive['at_dead_end']:
                speed=0
        def travel_gap(x,y):
            dx,dy=wx-old_x,wy-old_y
            square=dx*dx+dy*dy
            t=max(0,min(1,((x-old_x)*dx+(y-old_y)*dy)/square)) if square else 0
            return hypot(x-old_x-t*dx,y-old_y-t*dy)
        impact=None
        if now>=self.impact_until and abs(speed)>30:
            if (nx!=wx or ny!=wy) and abs(speed)>45:
                impact='edge'
            else:
                for car in self.traffic:
                    point=car.get('point')
                    if point and 'crash' not in car and travel_gap(*point)<min(12,3/max(self.sx,self.sy)):
                        self.crash_traffic(car,now)
                        impact='traffic'
                        break
                if impact is None and any(i!=drive.get('tow') and travel_gap(x,y)<min(14,4/max(self.sx,self.sy)) for i,(x,y,_) in enumerate(self.wrecks)):
                    impact='wreck'
        if impact:
            speed=self.apply_impact((wx,wy),angle,speed,now)
            if speed is None:
                return
        speed=self.update_trailers(drive,(wx,wy),angle,speed,elapsed)
        drive.update(speed=speed,free=(wx,wy,angle))
        self.update_tow(drive,(wx,wy),angle,speed)
        law_message = self.enforce_signs((wx,wy),speed,elapsed,now)
        if law_message == 'Arrested':
            self.stop_drive()
            self.status.set('Arrested in the game. Click a road to start a new drive.')
            return
        protected = road is not None and (road.kind.category == BRIDGES or road.kind.name == 'Tunnel')
        if not protected and self.terrain.at((wx, wy))[0] in ('Sea', 'River'):
            drive['water'] += elapsed
        if drive['water'] >= WATER_LIMIT - 1e-08:
            self.leave_wreck((wx,wy),angle,'Vehicle sank. Choose another vehicle.')
            return
        x, y = self.coords(((wx, wy),))
        dx, dy = (cos(angle) * self.sx, sin(angle) * self.sy)
        length = hypot(dx, dy)
        ux, uy = (dx / length, dy / length)

        def car_points(outline):
            return tuple((v for front, side in outline for v in (x + ux * front - uy * side, y + uy * front + ux * side)))
        self.canvas.delete('car')
        for front,heading,length in drive.get('trailers',()):
            points=[]
            for along,side in ((-length,-6),(0,-6),(0,6),(-length,6)):
                points.extend((front[0]+along*cos(heading)-side*sin(heading),
                               front[1]+along*sin(heading)+side*cos(heading)))
            self.canvas.create_polygon(*points,fill=TRAILERS[self.trailer_type.get()],outline='#203431',width=2,tags='car')
        length,width=self.vehicle_body()
        detail=self.lane_width()/18
        length,width=length*detail,width*detail
        self.canvas.create_polygon(*car_points(((-length,-width),(length-4,-width),(length,-width*.7),
                                                (length,width*.7),(length-4,width),(-length,width))),
                                   fill=VEHICLES[self.vehicle.get()][4],outline='#203431',width=2,tags='car')
        name=self.vehicle.get()
        cab=min(4,width*.7)
        self.canvas.create_polygon(*car_points(((2,-cab),(6,-cab),(6,cab),(2,cab))),fill='#294953',tags='car')
        cargo={'Pickup':'#725846','Tow truck':'#333d40','Flatbed truck':'#536065',
               'Box truck':'#e5e0cf','City bus':'#acc6cd','18-wheeler':'#535e65','Tractor unit':'#535e65'}
        if name in cargo:
            deck=width*.74
            self.canvas.create_polygon(*car_points(((-length+2,-deck),(0,-deck),(0,deck),(-length+2,deck))),
                                       fill=cargo[name],tags='car')
        if name=='Tow truck':
            self.canvas.create_line(*car_points(((0,0),(-length+2,0))),fill='#f5cb65',width=2,tags='car')
        if now<self.signal_until and int(now*5)%2==0:
            sx,sy=car_points(((8,self.signal_side*6),))
            self.canvas.create_oval(sx-2,sy-2,sx+2,sy+2,fill='#ff9c24',outline='',tags='car')
        width, height = self.viewport
        self.canvas.xview_moveto((x - width / 2) / (WIDTH * self.sx))
        self.canvas.yview_moveto((y - height / 2) / (HEIGHT * self.sy))
        road_label=(road.name or road.kind.name) if road is not None else "Off-road"
        self.status.set(f"{road_label} · {speed_label(speed)} · Water {int(100 * drive['water'] / WATER_LIMIT)}% · {self.weather} · {law_message} · {drive.get('tow_notice',drive.get('trailer_notice',''))} · Damage {self.damage} · Speed tax {self.speed_tax:.0f} mph · Q/E lanes · R tow/deliver · Shift+W drop · Esc exits")
        self.drive_job = self.root.after(16, self.tick_drive)

    def vehicle_body(self):
        name=self.vehicle.get()
        if name in ('Motorcycle','Scooter'):
            return 7,2.8
        if name in ('City bus','Delivery van','Box truck','Flatbed truck'):
            return (17,7) if name=='City bus' else (13,7)
        if name in ('Sports car','Supercar','Electric coupe'):
            return 11,6.5
        if name in ('18-wheeler','Tractor unit','Tow truck'):
            return 12,7
        return 10,6

    def clear_wrecks(self):
        if not self.wrecks:
            self.status.set('No wrecks to clear.')
            return
        if not messagebox.askyesno('Clear wrecks','Remove all wrecks and detached trailers from this map?',parent=self.root):
            return
        self.wrecks.clear()
        self.traffic=[car for car in self.traffic if 'crash' not in car]
        if self.drive is not None:
            self.drive.update(tow=None,tow_notice='All wrecks cleared')
        self.render_sandbox()
        self.status.set('All wrecks cleared.')
        self.canvas.focus_set()

    def drop_tow(self,drive,point,angle):
        x,y=self.coords((point,))
        nearest=self.nearest_line(x,y,tolerance=max(28,4*self.lane_width()+2),drivable=True)
        shoulder=28
        if nearest:
            x,y=self.coords((nearest[2],))
            shoulder=max(shoulder,self.roads[nearest[0]].kind.lanes*self.lane_width()/2+15)
        dx,dy=cos(angle)*self.sx,sin(angle)*self.sy
        size=hypot(dx,dy) or 1
        for side in (1,-1):
            candidate=((x+(-18*dx-shoulder*side*dy)/size)/self.sx,
                       (y+(-18*dy+shoulder*side*dx)/size)/self.sy)
            if not (0<=candidate[0]<=WIDTH and 0<=candidate[1]<=HEIGHT):
                continue
            if self.terrain.at(candidate)[0] in ('Sea','River'):
                continue
            px,py=self.coords((candidate,))
            hit=self.nearest_line(px,py,tolerance=4*self.lane_width()+12,drivable=True)
            if hit:
                qx,qy=self.coords((hit[2],))
                if hypot(px-qx,py-qy)<self.roads[hit[0]].kind.lanes*self.lane_width()/2+10:
                    continue
            self.wrecks[drive['tow']]=(*candidate,angle)
            drive.update(tow=None,tow_notice='Wreck dropped on the shoulder')
            self.render_sandbox()
            return
        drive['tow_notice']='No clear shoulder here. Try another spot.'

    def update_tow(self,drive,point,angle,speed):
        if self.vehicle.get()!='Tow truck':
            return
        held='r' in self.drive_keys
        index=drive.get('tow')
        x,y=point
        drop_held='w' in self.drive_keys and bool(self.drive_keys & {'Shift_L','Shift_R'})
        if index is not None and drop_held and not drive.get('drop_key'):
            if abs(speed)<45:
                self.drop_tow(drive,point,angle)
                index=drive.get('tow')
            else:
                drive['tow_notice']='Slow down before dropping the wreck'
        drive['drop_key']=drop_held and (index is not None or drive.get('drop_key') or drive.get('tow_notice')=='Wreck dropped on the shoulder')
        if held and not drop_held and not drive.get('tow_key') and abs(speed)<45:
            if index is None:
                nearest=min(range(len(self.wrecks)),key=lambda i:hypot(x-self.wrecks[i][0],y-self.wrecks[i][1]),default=None)
                if nearest is not None and hypot(x-self.wrecks[nearest][0],y-self.wrecks[nearest][1])<=100:
                    drive['tow']=index=nearest
                    drive['tow_notice']='Wreck attached · R at a Repair shop · Shift+W drops on shoulder'
                else:
                    drive['tow_notice']='Stop near a wreck and press R'
            else:
                nearby=any(self.canvas.itemcget(item,'text')=='◆ Repair shop' and
                           hypot(x-self.canvas.coords(item)[0]/self.sx,y-self.canvas.coords(item)[1]/self.sy)<=130
                           for item in self.facilities)
                if nearby:
                    self.wrecks.pop(index)
                    drive['tow']=index=None
                    drive['tow_notice']='Delivered to repair shop'
                    self.render_sandbox()
                else:
                    drive['tow_notice']='Drive to a Repair shop, then press R'
        drive['tow_key']=held
        if index is not None:
            self.wrecks[index]=(max(0,min(WIDTH,x-25*cos(angle)/self.sx)),
                                max(0,min(HEIGHT,y-25*sin(angle)/self.sy)),angle)
            self.render_sandbox()

    def update_trailers(self,drive,point,angle,speed,dt):
        count=drive.get('trailer_count',0)
        if not count:
            return speed
        x,y=self.coords((point,))
        length=int(self.trailer_length.get())*.65
        front=(x-12*cos(angle),y-12*sin(angle))
        angles=drive.setdefault('trailer_angles',[angle]*count)
        drive['trailers']=[]
        parent=angle
        for index in range(count):
            h=angles[index]
            h+=max(-.16,min(.16,speed*dt*min(self.sx,self.sy)/length*sin(parent-h)))
            angles[index]=h
            bend=abs(atan2(sin(parent-h),cos(parent-h)))
            if speed<0 and bend>1.15:
                for joint in range(index,count):
                    h=angles[joint]
                    cx,cy=front[0]-length/2*cos(h),front[1]-length/2*sin(h)
                    self.wrecks.append((max(0,min(WIDTH,cx/self.sx)),max(0,min(HEIGHT,cy/self.sy)),h))
                    front=front[0]-(length+3)*cos(h),front[1]-(length+3)*sin(h)
                drive['trailer_count']=index
                drive['trailer_notice']='Jackknife · trailer detached'
                self.render_sandbox()
                return speed*.45
            drive['trailers'].append((front,h,length))
            front=front[0]-(length+3)*cos(h),front[1]-(length+3)*sin(h)
            parent=h
        return speed

    def crash_traffic(self,car,now):
        car['crash']=now+2.5
        if car.get('point'):
            self.wrecks.append((*car['point'],self.drive_road_pose(car)[2]))

    def leave_wreck(self,point,angle,message):
        self.wrecks.append((*point,angle))
        self.vehicle_locked=True
        self.stop_drive()
        self.render_sandbox()
        self.status.set(message)

    def apply_impact(self,point,angle,speed,now):
        self.damage+=1
        self.impact_until=now+.65
        mph=abs(speed)*METERS_PER_MAP_PIXEL*3600/1609.344
        self.speed_tax+=mph*.78
        _,_,wreck_limit,fatal_limit,_=VEHICLES[self.vehicle.get()]
        if mph>=fatal_limit:
            self.leave_wreck(point,angle,'Fatal crash in this drive. Choose another vehicle to restart.')
            return None
        if mph>=wreck_limit or self.damage>=3:
            self.leave_wreck(point,angle,'Vehicle wrecked. Choose another vehicle.')
            return None
        return speed*.22

    def select_paint(self):
        if not self.blank:
            self.status.set('Choose New blank to paint your own terrain.')
            return
        dialog = PaintDialog(self.root, 'Terrain brush')
        if dialog.result is None:
            return
        self.clear_sandbox_modes()
        self.brush, self.brush_radius, self.brush_shape = dialog.result
        self.sandbox_mode = 'paint'
        self.status.set('Drag to paint or erase. Undo removes a stroke. Esc returns to building.')

    def clear_sandbox_modes(self):
        self.driving.set(False)
        self.editing.set(False)
        self.deleting.set(False)
        self.naming.set(False)
        self.roundabout.set(False)
        self.joining.set(False)
        self.stop_drive()
        self.cancel()

    def paint_at(self, event):
        x = self.canvas.canvasx(event.x) / self.sx
        y = self.canvas.canvasy(event.y) / self.sy
        if not (0 <= x < WIDTH and 0 <= y < HEIGHT):
            return
        if self.paint_previous is None:
            return
        cell = int(x // CELL), int(y // CELL)
        if self.brush_shape == 'Fill':
            if self.paint_last is None:
                self.paint_last = cell
                self.fill_terrain(cell)
            return
        previous = self.paint_last or cell
        self.paint_last = cell
        dx, dy = cell[0]-previous[0], cell[1]-previous[1]
        steps = max(1, abs(dx), abs(dy))
        radius = self.brush_radius
        for step in range(steps+1):
            cx = previous[0]+round(dx*step/steps)
            cy = previous[1]+round(dy*step/steps)
            for ox in range(-radius, radius+1):
                for oy in range(-radius, radius+1):
                    if self.brush_shape == 'Round' and ox*ox+oy*oy > (radius+.25)**2:
                        continue
                    tile = cx+ox, cy+oy
                    if not (0 <= tile[0] < WIDTH//CELL and 0 <= tile[1] < HEIGHT//CELL):
                        continue
                    current = self.terrain.paint.get(tile)
                    if current != self.brush:
                        self.paint_previous.setdefault(tile, current)
                        self.paint_cell(tile, self.brush)

    def fill_terrain(self, start):
        original = self.terrain.paint.get(start)
        if original == self.brush:
            return
        pending = [start]
        seen = {start}
        while pending:
            tile = pending.pop()
            if self.terrain.paint.get(tile) != original:
                continue
            self.paint_previous[tile] = original
            self.paint_cell(tile, self.brush)
            x,y = tile
            for neighbor in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if neighbor not in seen and 0 <= neighbor[0] < WIDTH//CELL and 0 <= neighbor[1] < HEIGHT//CELL:
                    seen.add(neighbor)
                    pending.append(neighbor)

    def start_zone(self):
        choice = simpledialog.askinteger('Residential density', 'Choose 1 for Low, 2 for Medium, or 3 for High.',
                                         minvalue=1,maxvalue=3,initialvalue=2,parent=self.root)
        if choice is None:
            return
        self.zone_density = ('Low','Medium','High')[choice-1]
        self.clear_sandbox_modes()
        self.sandbox_mode = 'zone'
        self.zone_start = None
        self.status.set('Drag across the map to mark a residential area.')
        self.canvas.focus_set()

    def zone_point(self, event):
        return (max(0,min(WIDTH,self.canvas.canvasx(event.x)/self.sx)),
                max(0,min(HEIGHT,self.canvas.canvasy(event.y)/self.sy)))

    def add_zone(self, a, b, density='Medium'):
        tag = 'residential-'+str(len(self.zones))
        left,right = sorted((a[0],b[0]))
        top,bottom = sorted((a[1],b[1]))
        spacing = {'Low':320,'Medium':200,'High':125}[density]
        self.canvas.create_rectangle(*self.coords(((left,top),(right,bottom))),outline='#4e875c',
                                     fill='#b8d5a8',stipple='gray25',width=2,tags=tag)
        cols = max(1,int((right-left)/spacing))
        rows = max(1,int((bottom-top)/spacing))
        stride = max(1,ceil(sqrt(cols*rows/400)))
        for row in range(0,rows,stride):
            for col in range(0,cols,stride):
                x = left+(col+.5)*(right-left)/cols
                y = top+(row+.5)*(bottom-top)/rows
                if self.terrain.at((x,y))[0] in ('Sea','River'):
                    continue
                w = min(40,(right-left)/cols*.32)
                h = min(28,(bottom-top)/rows*.28)
                self.canvas.create_polygon(*self.coords(((x-w,y+h),(x-w,y),(x,y-h),(x+w,y),(x+w,y+h))),
                                           fill='#a16b50',outline='#754c39',tags=tag)
        for road in self.roads:
            self.canvas.tag_lower(tag,self.road_tag(road))
        self.zones.append((a,b,tag,density))

    def mark_battle(self, left, right, loser=None):
        a,b = left['position'],right['position']
        if a is None or b is None:
            return False
        dx,dy = b[0]-a[0],b[1]-a[1]
        span = hypot(dx,dy)
        ux,uy = (dx/span,dy/span) if span else (1,0)
        if loser is not None:
            sign = -1 if loser is left else 1
            x,y = loser['position']
            loser['target'] = (max(0,min(WIDTH,x+sign*ux*250)),max(0,min(HEIGHT,y+sign*uy*250)))
        self.render_sandbox()
        return loser is not None

    def update_frontline(self):
        if not self.conflict or self.conflict.get('ended'):
            return
        a,b = (self.units[index]['position'] for index in self.conflict['sides'])
        if a is None or b is None:
            self.frontline = None
            return
        dx,dy = b[0]-a[0],b[1]-a[1]
        span = hypot(dx,dy)
        ux,uy = (dx/span,dy/span) if span else (1,0)
        x,y = (a[0]+b[0])/2,(a[1]+b[1])/2
        half = max(100,min(500,span/2))
        self.frontline = tuple((max(0,min(WIDTH,x+sign*uy*half)),max(0,min(HEIGHT,y-sign*ux*half))) for sign in (-1,1))

    def surrender(self):
        if not self.conflict or self.conflict.get('ended'):
            self.status.set('Start a conflict before surrendering.')
            return
        a,b = self.conflict['sides']
        choice = simpledialog.askinteger('Surrender', f"1. {self.units[a]['name']}\n2. {self.units[b]['name']}\nSelect the surrendering side.",
                                         minvalue=1,maxvalue=2,parent=self.root)
        if choice is None:
            return
        name = self.units[(a,b)[choice-1]]['name']
        for index in (a,b):
            self.units[index]['target'] = None
        self.conflict['ended'] = name
        self.status.set(f"{name} surrendered. {self.conflict['name']} ended.")
        self.render_sandbox()

    def choose_weather(self):
        options = ('Auto','Clear','Cloudy','Rain','Snow')
        choice = simpledialog.askinteger('Weather','1 Auto · 2 Clear · 3 Cloudy · 4 Rain · 5 Snow',
                                         minvalue=1,maxvalue=5,parent=self.root)
        if choice:
            self.auto_weather = choice==1
            self.weather = random.choice(options[1:]) if self.auto_weather else options[choice-1]
            self.weather_at = perf_counter()+random.uniform(12,24)
            self.render_sandbox()

    def choose_sign(self):
        choice = simpledialog.askinteger('Road sign','1 Speed limit · 2 No entry · 3 Stop · 4 Traffic light · 5 Roadworks · 6 Yield · 7 School zone',
                                         minvalue=1,maxvalue=7,initialvalue=1,parent=self.root)
        if choice is None:
            return
        limit = (simpledialog.askinteger('Speed limit','Speed limit in mph.',minvalue=5,maxvalue=1000,
                                         initialvalue=35,parent=self.root) if choice==1 else (0,-1,-2,-3,-4,-5)[choice-2])
        if limit is None:
            return
        self.clear_sandbox_modes()
        self.sign_limit = limit
        self.sandbox_mode = 'sign'
        self.status.set('Click a road to place the sign.')
        self.canvas.focus_set()

    def place_sign(self,event):
        x,y = self.canvas.canvasx(event.x),self.canvas.canvasy(event.y)
        hit = self.nearest_line(x,y,tolerance=16,drivable=True)
        if hit is None:
            self.status.set('Click closer to a road.')
            return
        self.signs.append((hit[2],self.sign_limit))
        self.history.append(('sign',0,None))
        self.update_totals()
        self.render_sandbox()
        self.status.set('Road sign placed.')

    def near_sign(self,point):
        best=None
        nearest=401
        for center,kind in self.signs:
            span=hypot(point[0]-center[0],point[1]-center[1])
            if span < nearest and span <= (55 if kind in (-1,-2,-4) else 400):
                nearest=span
                best=center,kind
        return best

    def light_red(self,point,now):
        return (now+(point[0]+point[1])/100)%10<5

    def yield_traffic(self, center, point, ignore=None):
        for car in self.traffic:
            other=car.get('point')
            if car is not ignore and other and 'crash' not in car and hypot(other[0]-point[0],other[1]-point[1])>5 and hypot(other[0]-center[0],other[1]-center[1])<32:
                return True
        return False

    def start_road_pursuit(self,point):
        hit=self.nearest_line(*self.coords((point,)),tolerance=95,drivable=True)
        if hit is None:
            return
        index,segment,entry=hit
        road=self.roads[index]
        pos=road.distances[segment]+hypot(entry[0]-road.points[segment][0],entry[1]-road.points[segment][1])
        direction=1 if pos>=road.length/2 else -1
        self.police_route=dict(road=road,distances=road.distances,direction=direction,
                               position=max(0,min(road.length,pos-direction*300)),speed=0)
        self.police=self.drive_road_pose(self.police_route)[:2]

    def advance_police(self,point,dt,now):
        car=self.police_route
        hit=self.nearest_line(*self.coords((point,)),tolerance=26,drivable=True)
        car['pursuit_road']=self.roads[hit[0]] if hit else None
        if hit and car['pursuit_road'] is car['road']:
            _,segment,entry=hit
            a=car['road'].points[segment]
            position=car['distances'][segment]+hypot(entry[0]-a[0],entry[1]-a[1])
            car['direction']=1 if position>=car['position'] else -1
            step=min(abs(position-car['position']),car['speed']*dt)
        else:
            step=car['speed']*dt
        car['speed']=min(290,car['speed']+165*dt)
        if step>0:
            self.advance_traffic(car,step,now)
        self.police=self.drive_road_pose(car)[:2]
        return hypot(self.police[0]-point[0],self.police[1]-point[1])<14

    def enforce_signs(self,point,speed,dt,now):
        sign = self.near_sign(point)
        mph = abs(speed)*METERS_PER_MAP_PIXEL*3600/1609.344
        violation = False
        road=self.drive.get('surface_road') if self.drive else None
        default=self.adaptive_limit(road)
        label = f'{self.tickets} tickets · {default} mph'
        if sign is None and road is not None:
            violation=mph>default+2
        if sign is not None:
            center, limit = sign
            gap = hypot(point[0]-center[0],point[1]-center[1])
            if limit == -1:
                label += ' · Stop'
                if gap<=32 and mph<1:
                    self.stopped_sign = sign
                violation = gap<=12 and mph>3 and self.stopped_sign!=sign
            elif limit == -2:
                red = self.light_red(center,now)
                label += ' · '+('Red light' if red else 'Green light')
                violation = red and gap<=12 and mph>3
            elif limit == -4:
                label += ' · Yield'
                violation=gap<=14 and mph>5 and self.yield_traffic(center,point)
            else:
                cap = self.adaptive_limit(road,{-3:15,-5:20}.get(limit,limit)) if limit else 0
                label += ' · '+('Roadworks 15 mph' if limit==-3 else f'{cap} mph zone' if cap else 'No entry')
                violation = mph>cap+2 if cap else mph>1
        if sign!=self.stopped_sign:
            self.stopped_sign=None
        if violation and now>=self.ticket_at:
            self.tickets+=1
            self.ticket_at=now+5
            label=f'Ticket issued · {self.tickets} total'
            if self.police_enabled.get() and self.police is None:
                self.start_road_pursuit(point)
        if self.police is not None:
            if self.advance_police(point,dt,now):
                self.police=None
                return 'Arrested'
            label='Police pursuit · '+label
            self.render_sandbox()
        return label

    def battle(self):
        if len(self.units) < 2:
            self.status.set('Add two fictional units first.')
            return
        first = simpledialog.askinteger('Fictional battle','First unit number.\n'+self.list_units(),
                                       minvalue=1,maxvalue=len(self.units),parent=self.root)
        if first is None:
            return
        second = simpledialog.askinteger('Fictional battle','Opponent unit number.\n'+self.list_units(),
                                        minvalue=1,maxvalue=len(self.units),parent=self.root)
        if second is None:
            return
        if first == second:
            self.status.set('Choose two different units.')
            return
        name = simpledialog.askstring('Conflict name','Name this fictional conflict.',
                                      initialvalue=self.conflict['name'] if self.conflict else '',parent=self.root)
        if not name or not name.strip():
            return
        self.conflict = {'name':name.strip()[:60],'sides':[first-1,second-1],'ended':None}
        self.frontline = None
        left,right = self.units[first-1],self.units[second-1]
        a,b = random.randint(1,6),random.randint(1,6)
        if a == b:
            self.mark_battle(left,right)
            outcome = 'Draw.'
        else:
            winner,loser = (left,right) if a>b else (right,left)
            winner['wins'] = winner.get('wins',0)+1
            loser['losses'] = loser.get('losses',0)+1
            retreat = self.mark_battle(left,right,loser)
            outcome = winner['name']+' wins.' + (' '+loser['name']+' retreats.' if retreat else '')
        self.status.set(f"{left['name']} rolled {a}, {right['name']} rolled {b}. {outcome}")

    def refresh_terrain_costs(self):
        for road in self.roads:
            road.__dict__.pop('cost_breakdown', None)

    def finish_paint(self):
        changes = self.paint_previous
        self.paint_previous = self.paint_last = None
        if not changes:
            return
        self.refresh_terrain_costs()
        if not all(self.crossing_allowed(road) for road in self.roads) or not self.budget_allows(self.spending()):
            for cell, kind in changes.items():
                self.paint_cell(cell, kind)
            self.refresh_terrain_costs()
        else:
            self.history.append(('paint', 0, changes))
        self.update_totals()

    def paint_cell(self, cell, kind):
        if kind is None:
            self.terrain.paint.pop(cell, None)
            item = self.paint_items.pop(cell, None)
            if item is not None:
                self.canvas.delete(item)
            return
        self.terrain.paint[cell] = kind
        if cell in self.paint_items:
            self.canvas.itemconfigure(self.paint_items[cell], fill=PALETTE[kind][0])
            return
        x, y = (axis * CELL for axis in cell)
        item = self.canvas.create_rectangle(*self.coords(((x, y), (x + CELL, y + CELL))), fill=PALETTE[kind][0], outline='')
        self.canvas.tag_lower(item)
        self.paint_items[cell] = item

    def map_summary(self):
        routes = [road for road in self.roads if road.kind.category != BOUNDARIES]
        bridges = sum(road.kind.category == BRIDGES for road in routes)
        base = sum(road.cost_breakdown[0] for road in routes)
        surcharge = sum(road.cost_breakdown[1] for road in routes)
        total = base + surcharge
        money = lambda amount: 'Off' if amount is None else '$' + format(amount, ',.2f')
        lines = [
            f'Roads: {len(routes)-bridges}  Bridges: {bridges}  Boundaries: {len(self.roads)-len(routes)}',
            f'Cities: {len(self.cities)}  Facilities: {len(self.facilities)}  Units: {len(self.units)}',
            f'Road and bridge length: {sum(road.length for road in routes):,.0f} map pixels',
            '',
            'Base construction: ' + money(base),
            'Terrain surcharge: ' + money(surcharge),
            'Total construction: ' + money(total),
            'Budget guideline: ' + money(self.budget_guideline),
            'Absolute cap: ' + money(self.budget_cap),
        ]
        if self.budget_cap is not None:
            label = 'Remaining under cap: ' if total <= self.budget_cap else 'Over cap: '
            lines.append(label + money(abs(self.budget_cap-total)))
        return '\n'.join(lines)

    def show_map_summary(self):
        messagebox.showinfo('Map summary', self.map_summary(), parent=self.root)

    def save_map(self):
        file = filedialog.asksaveasfilename(parent=self.root, defaultextension='.json', filetypes=[('Road Builder map', '*.json')])
        if not file:
            return
        data = {'version': 1, 'title': self.map_title, 'blank': self.blank, 'varied': self.varied_terrain, 'seed': self.seed, 'paint': [(x, y, kind) for (x, y), kind in self.terrain.paint.items()], 'roads': [(road.points, road.kind.category, road.kind.label, road.control_points, road.name, road.roundabout, road.design) for road in self.roads], 'cities': [(city.center, city.radius, self.city_names.get(item, '')) for city, item in zip(self.cities, self.city_items)], 'facilities': [(self.canvas.coords(item)[0] / self.sx, self.canvas.coords(item)[1] / self.sy, self.canvas.itemcget(item, 'text'), self.canvas.itemcget(item, 'fill')) for item in self.facilities], 'units': self.units, 'zones': [(a,b,density) for a,b,_,density in self.zones], 'frontline': self.frontline, 'conflict': self.conflict, 'weather': self.weather, 'auto_weather': self.auto_weather, 'signs': self.signs, 'wrecks': self.wrecks, 'budgets': (self.budget_cap, self.budget_guideline)}
        try:
            Path(file).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
            self.status.set('Map saved.')
        except OSError as error:
            self.status.set(str(error))

    def load_map(self):
        file = filedialog.askopenfilename(parent=self.root, filetypes=[('Road Builder map', '*.json')])
        if file:
            try:
                self.restore_map(json.loads(Path(file).read_text(encoding='utf-8')))
            except (OSError, ValueError, TypeError, KeyError) as error:
                messagebox.showerror('Could not load map', str(error), parent=self.root)

    def restore_map(self, data):
        if data.get('version') != 1:
            raise ValueError('Unknown map format.')
        kinds = {(kind.category, kind.label): kind for kind in ROAD_TYPES + BRIDGE_TYPES + BOUNDARY_TYPES}

        def point(value):
            x, y = value
            if not (0 <= x <= WIDTH and 0 <= y <= HEIGHT):
                raise ValueError('Map point is outside the world.')
            return (x, y)
        roads = [(tuple(map(point, points)), kinds[category, label], tuple(map(point, controls)), name, ring, design) for points, category, label, controls, name, ring, design in data['roads']]
        if any((len(road[0]) < 2 for road in roads)):
            raise ValueError('Invalid road geometry.')
        cities = [(City(point(center), int(radius)), name) for center, radius, name in data['cities']]
        if any((city.radius not in CITY_SIZES.values() for city, _ in cities)):
            raise ValueError('Invalid city size.')
        paint = [((int(x), int(y)), kind) for x, y, kind in data['paint'] if kind in PALETTE and 0 <= x < WIDTH / CELL and (0 <= y < HEIGHT / CELL)]
        facilities = [(point((x, y)), str(label), str(color)) for x, y, label, color in data['facilities']]
        for _, _, color in facilities:
            try:
                self.root.winfo_rgb(color)
            except tk.TclError as error:
                raise ValueError('Invalid facility color.') from error
        zones = [(point(zone[0]),point(zone[1]),zone[2] if len(zone)>2 else 'Medium') for zone in data.get('zones', [])]
        if any(density not in ('Low','Medium','High') for _,_,density in zones):
            raise ValueError('Invalid residential density.')
        signs = [(point(center),limit) for center,limit in data.get('signs', [])]
        if any(type(limit) is not int or not -5<=limit<=1000 for _,limit in signs):
            raise ValueError('Invalid road sign.')
        frontline = tuple(map(point,data['frontline'])) if data.get('frontline') else None
        if frontline is not None and len(frontline)!=2:
            raise ValueError('Invalid frontline.')
        units = data['units']
        for unit in units:
            if unit['position'] is not None:
                point(unit['position'])
            if unit['target'] is not None:
                point(unit['target'])
        cap, guide = data['budgets']
        if any((value is not None and (not isfinite(value) or value < 0) for value in (cap, guide))):
            raise ValueError('Invalid budget.')
        self.blank = bool(data['blank'])
        self.varied_terrain = data.get('varied', False) is True
        self.seed = int(data['seed'])
        self.draw_map()
        for cell, kind in paint:
            self.paint_cell(cell, kind)
        for points, kind, controls, name, ring, design in roads:
            route = Route(points, kind, self.terrain, controls, name, ring, design)
            self.roads.append(route)
            self.draw_segment(route, self.road_tag(route))
        for index, (city, name) in enumerate(cities):
            self.cities.append(city)
            self.draw_city(city)
            if name:
                self.apply_name('city', index, name)
        for center, label, color in facilities:
            self.facilities.append(self.canvas.create_text(*self.coords((center,)), text=label, fill=color, tags='facility'))
        for a,b,density in zones:
            self.add_zone(a,b,density)
        self.frontline = frontline
        title=data.get('title','')
        self.map_title=title[:60] if isinstance(title,str) else ''
        self.signs = signs
        self.wrecks = [(x,y,angle) for x,y,angle in data.get('wrecks', []) if 0<=x<=WIDTH and 0<=y<=HEIGHT and isfinite(angle)]
        self.auto_weather = data.get('auto_weather', True) is True
        conflict = data.get('conflict')
        if isinstance(conflict,dict) and isinstance(conflict.get('name'),str):
            sides = conflict.get('sides')
            if isinstance(sides,list) and len(sides)==2 and all(type(i) is int and 0<=i<len(units) for i in sides) and sides[0]!=sides[1]:
                self.conflict = conflict
        weather = data.get('weather')
        if weather in ('Clear','Cloudy','Rain','Snow'):
            self.weather = weather
        self.units = units
        self.budget_cap, self.budget_guideline = (cap, guide)
        self.update_city_count()
        self.update_totals()
        self.render_sandbox()
        self.status.set('Map loaded.')

    def list_units(self):
        return '\n'.join((f'{i + 1}. ' + '  ' * unit['depth'] + unit['name'] + ' [' + unit['type'] + ']' for i, unit in enumerate(self.units)))

    def add_unit(self):
        parent = simpledialog.askinteger('Unit hierarchy', 'Parent number, or 0 for a new branch.\n' + self.list_units(), minvalue=0, maxvalue=len(self.units), initialvalue=0, parent=self.root)
        if parent is None:
            return
        kind = simpledialog.askstring('Unit type', 'Enter branch, command, or unit type.', parent=self.root)
        if not kind:
            return
        name = simpledialog.askstring('Unit name', 'Enter a display name, such as 1st Battalion.', parent=self.root)
        if not name:
            return
        self.units.append(dict(name=name, type=kind, parent=parent - 1 if parent else None, depth=self.units[parent - 1]['depth'] + 1 if parent else 0, position=None, target=None))
        self.status.set(f'Added {name}. Use Unit orders to place it.')

    def unit_orders(self):
        if not self.units:
            self.status.set('Add a branch or unit first.')
            return
        index = simpledialog.askinteger('Unit orders', 'Select unit number.\n' + self.list_units(), minvalue=1, maxvalue=len(self.units), parent=self.root)
        if index is None:
            return
        unit = self.units[index - 1]
        hold = unit['position'] is not None and messagebox.askyesno('Unit order', 'Hold here? Choose No to give a move order.', parent=self.root)
        if hold:
            unit['target'] = None
            self.status.set(unit['name'] + ' is holding.')
            return
        self.clear_sandbox_modes()
        self.selected_unit = index - 1
        self.sandbox_mode = 'unit'
        self.status.set('Click the map to place or move ' + unit['name'] + '.')

    def place_unit(self, event):
        p = (max(0, min(WIDTH, self.canvas.canvasx(event.x) / self.sx)), max(0, min(HEIGHT, self.canvas.canvasy(event.y) / self.sy)))
        unit = self.units[self.selected_unit]
        unit['target' if unit['position'] is not None else 'position'] = p
        self.sandbox_mode = ''
        self.render_sandbox()

    def change_traffic_density(self, _event=None):
        allowed={name for name,enabled in self.traffic_types.items() if enabled.get()}
        self.traffic=[car for car in self.traffic if self.traffic_density.get()!='None' and car['model'][0] in allowed]
        self.render_sandbox()
        self.canvas.focus_set()

    def advance_traffic(self,car,step,now,steer=0):
        road=car['road']
        length=car['distances'][-1]
        sign=car['direction']
        position=car['position']+sign*step
        edge=position<0 or position>=length
        endpoint=max(0,min(length,position))
        x,y,heading=self.drive_road_pose(car,endpoint)
        connection=None
        if steer and now>=car.get('junction_at',0):
            turn_hit=self.road_turn(car,endpoint,steer)
            if turn_hit:
                _,other,entry,direction,turn=turn_hit
                connection=(other,entry,direction,turn)
        if not connection and road.roundabout:
            car['position']=position%length
            return
        if not connection and edge:
            hit=self.next_drivable_road(road,(x,y),heading)
            if hit:
                _,other,entry,direction,turn=hit
                connection=(other,entry,direction,turn)
        elif not connection and not car.get('locked_path') and now>=car.get('junction_at',0):
            start=self.drive_road_pose(car)[:2]
            dx,dy=x-start[0],y-start[1]
            gap=hypot(dx,dy)
            if gap:
                for other in self.roads:
                    if other is road or other.kind.category==BOUNDARIES or other.length<1:
                        continue
                    for direction,point in ((1,other.start),(-1,other.end)):
                        t=((point[0]-start[0])*dx+(point[1]-start[1])*dy)/(gap*gap)
                        if not (0<t<=1) or hypot(point[0]-start[0]-t*dx,point[1]-start[1]-t*dy)>2:
                            continue
                        a,b=other.points[:2] if direction>0 else other.points[-2:][::-1]
                        angle=atan2(b[1]-a[1],b[0]-a[0])
                        turn=turn_angle(heading,angle)
                        if turn<pi*.72 and (other is car['pursuit_road'] if 'pursuit_road' in car else random.random()<.35):
                            connection=(other,0 if direction>0 else other.length,direction,turn)
                            break
                    if connection:
                        break
        if connection:
            other,entry,direction,turn=connection
            car.update(road=other,distances=other.distances,position=entry,direction=direction,
                       lane_slot=0,lane_offset=self.lane_target(other.kind.lanes,0),junction_at=now+1.2)
            if turn>.12:
                _,_,next_angle=self.drive_road_pose(car)
                car['signal_side']=1 if sin(next_angle-heading)>0 else -1
                car['signal_until']=now+1.6
            return
        if edge:
            if car.get('locked_path'):
                car['at_dead_end']=True
            else:
                car['direction']*=-1
        car['position']=endpoint

    def traffic_headways(self):
        lanes={}
        player=self.drive
        for car in self.traffic:
            if 'crash' not in car:
                key=(id(car['road']),car['direction'],car.get('lane_slot',0))
                lanes.setdefault(key,[]).append((car['position']*car['direction'],car))
        if player and self.road_lock.get() and not player.get('needs_lock') and player['speed']>=0:
            key=(id(player['road']),player['direction'],self.lane_slot)
            lanes.setdefault(key,[]).append((player['position']*player['direction'],None))
        gaps={}
        for line in lanes.values():
            line.sort(key=lambda item:item[0])
            for (position,car),(ahead,_) in zip(line,line[1:]):
                if car is not None:
                    buffer=20 if self.weather=='Clear' else 28
                    gaps[id(car)]=max(0,ahead-position-buffer)
        return gaps

    def sandbox_tick(self):
        changed = False
        if self.auto_weather and perf_counter()>=self.weather_at:
            self.weather=random.choice([kind for kind in ('Clear','Cloudy','Rain','Snow') if kind!=self.weather])
            self.weather_at=perf_counter()+random.uniform(12,24)
            changed=True
        for unit in self.units:
            if unit['position'] is not None and unit['target'] is not None:
                a, b = (unit['position'], unit['target'])
                span = hypot(b[0] - a[0], b[1] - a[1])
                if span <= 8:
                    unit['position'] = b
                    unit['target'] = None
                else:
                    unit['position'] = tuple((x + (y - x) * 8 / span for x, y in zip(a, b)))
                changed = True
        density=self.traffic_density.get()
        models=[model for model in TRAFFIC_MODELS if self.traffic_types[model[0]].get()]
        if density!='None' and models:
            now = perf_counter()
            roads = [road for road in self.roads if road.kind.category != BOUNDARIES and road.length > 0]
            road_ids={id(road) for road in roads}
            self.traffic=[car for car in self.traffic if id(car['road']) in road_ids and car.get('crash',now+1)>now]
            spacing=TRAFFIC_DENSITIES[density]
            total=sum(road.length for road in roads)
            target=int(total/spacing)
            slots=[]
            covered=allocated=0
            for road in roads if target else ():
                covered+=road.length
                cumulative=int(covered*target/total+1e-9)
                count=cumulative-allocated
                if count:
                    slots.append((road,count))
                allocated=cumulative
            del self.traffic[target:]
            if len(self.traffic)<target:
                occupied=set()
                counts={id(road):count for road,count in slots}
                for car in self.traffic:
                    road=car['road']
                    count=counts.get(id(road))
                    if count:
                        occupied.add((id(road),min(count-1,int(car['position']/road.length*count))))
                for road,count in slots:
                    for slot in range(count):
                        if len(self.traffic)>=target:
                            break
                        if (id(road),slot) in occupied:
                            continue
                        position=(slot+.5)*road.length/count
                        direction=1 if slot%2==0 else -1
                        model=random.choice(models)
                        car=dict(road=road,distances=road.distances,position=position,direction=direction,
                                 model=model,speed=model[3]*random.uniform(.85,1.15),
                                 police=model[0]=='Police car',reckless=random.random()<.20)
                        car['point']=self.lane_pose(self.drive_road_pose(car),road.kind.lanes,
                                                    self.lane_target(road.kind.lanes,0))[:2]
                        if self.drive and hypot(car['point'][0]-self.drive['free'][0],car['point'][1]-self.drive['free'][1])<30:
                            continue
                        self.traffic.append(car)
            headways=self.traffic_headways()
            for car in self.traffic:
                if 'crash' in car:
                    continue
                car['point']=self.drive_road_pose(car)[:2]
                if car.get('pulled',0)>now:
                    continue
                length=car['distances'][-1]
                step=car['speed']*.05
                cap=self.adaptive_limit(car['road'])
                sign=self.near_sign(car['point'])
                gap=hypot(car['point'][0]-sign[0][0],car['point'][1]-sign[0][1]) if sign else float('inf')
                limit=sign[1] if sign else None
                lookahead=dict(car,position=max(0,min(length,car['position']+car['direction']*8)))
                ahead=self.drive_road_pose(lookahead)[:2]
                approaching=sign is not None and hypot(ahead[0]-sign[0][0],ahead[1]-sign[0][1])<gap
                if any(hypot(ahead[0]-x,ahead[1]-y)<12 and
                       hypot(ahead[0]-x,ahead[1]-y)<hypot(car['point'][0]-x,car['point'][1]-y)
                       for x,y,_ in self.wrecks):
                    continue
                blocked=(limit==0 and gap<=32 or limit==-2 and gap<=24 and self.light_red(sign[0],now) or limit==-4 and gap<=24 and self.yield_traffic(sign[0],car['point'],car))
                if sign!=car.get('current_sign'):
                    car['current_sign']=sign
                    car.pop('last_stop',None)
                    car.pop('wait_until',None)
                if limit==-1 and gap<=24 and approaching and not car.get('last_stop') and not car.get('wait_until'):
                    car['wait_until']=now+.8
                waiting=car.get('wait_until',0)>now
                if not waiting and car.get('wait_until'):
                    car['last_stop']=sign
                breaking=blocked and approaching or waiting or limit is not None and (limit>0 and limit<22 or limit==-3)
                if car['reckless'] and not car['police'] and breaking:
                    car['wanted']=True
                elif not car['police']:
                    if limit==0 and gap<=32 and approaching:
                        car['direction']*=-1
                        continue
                    if blocked and approaching or waiting:
                        continue
                    if limit in (-3,-5) or limit is not None and limit>0:
                        cap=self.adaptive_limit(car['road'],{-3:15,-5:20}.get(limit,limit))
                    step=min(step,cap*1609.344/(3600*METERS_PER_MAP_PIXEL)*.05)
                step=min(step,headways.get(id(car),float('inf'))*.2)
                if step>0:
                    self.advance_traffic(car,step,now)
                car['point']=self.drive_road_pose(car)[:2]
            by_position={}
            wanted_by_road={}
            for car in self.traffic:
                if 'crash' not in car:
                    road_id=id(car['road'])
                    by_position.setdefault((road_id,int(car['position']/45)),[]).append(car)
                    if car.get('wanted'):
                        wanted_by_road.setdefault(road_id,[]).append(car)
            for car in self.traffic:
                if 'crash' in car:
                    continue
                lanes=car['road'].kind.lanes
                slot=car.get('lane_slot',0)
                block=int(car['position']/45)
                ahead=lanes>=4 and now>=car.get('lane_at',0) and any(
                    other['direction']==car['direction'] and other.get('lane_slot',0)==slot
                    and 0<(other['position']-car['position'])*car['direction']<45
                    for nearby in (block,block+car['direction'])
                    for other in by_position.get((id(car['road']),nearby),()))
                if ahead:
                    slot=1-slot
                    car['signal_side']=-1 if slot else 1
                    car['signal_until']=now+1.6
                    car['lane_slot']=slot
                    car['lane_at']=now+2
                target=self.lane_target(lanes,slot)
                previous=min(self.lane_target(lanes,0),car.get('lane_offset',target))
                offset=previous+(target-previous)*.28
                car['lane_offset']=offset
                car['point']=self.lane_pose(self.drive_road_pose(car),lanes,offset)[:2]
            for officer in (car for car in self.traffic if self.police_enabled.get() and car['police'] and 'crash' not in car):
                wanted=min((car for car in wanted_by_road.get(id(officer['road']),()) if car.get('wanted')),
                           key=lambda car:abs(car['position']-officer['position']),default=None)
                if wanted is None:
                    continue
                gap=wanted['position']-officer['position']
                if abs(gap)<=22:
                    wanted.update(wanted=False,reckless=False,pulled=now+4)
                else:
                    officer['direction']=1 if gap>0 else -1
            collision_range=min(7,3/max(self.sx,self.sy))
            collision_cells={}
            for car in self.traffic:
                if car['police'] or car.get('pulled',0)>now or 'crash' in car:
                    continue
                x,y=car['point']
                cx,cy=int(x//collision_range),int(y//collision_range)
                other=next((other for dx in (-1,0,1) for dy in (-1,0,1)
                            for other in collision_cells.get((cx+dx,cy+dy),())
                            if 'crash' not in other and hypot(x-other['point'][0],y-other['point'][1])<collision_range),None)
                if other is None:
                    collision_cells.setdefault((cx,cy),[]).append(car)
                else:
                    self.crash_traffic(car,now)
                    self.crash_traffic(other,now)
            changed = True
        if changed or self.weather != 'Clear' or any(limit==-2 for _,limit in self.signs):
            self.render_sandbox()
        self.root.after(50, self.sandbox_tick)

    def render_sandbox(self):
        self.canvas.delete('sandbox-object')
        self.update_frontline()
        for x,y,angle in self.wrecks:
            sx,sy=self.coords(((x,y),))
            points=[]
            for a,b in ((-9,-5),(9,-5),(9,5),(-9,5)):
                points.extend((sx+a*cos(angle)-b*sin(angle),sy+a*sin(angle)+b*cos(angle)))
            self.canvas.create_polygon(*points,fill='#625754',outline='#272322',tags='sandbox-object')
            self.canvas.create_text(sx,sy,text='×',fill='#f8ba73',tags='sandbox-object')
        for point,limit in self.signs:
            x,y=self.coords((point,))
            label={0:'×',-1:'STOP',-2:'●',-3:'WORK',-4:'YIELD',-5:'SCHOOL'}.get(limit,str(limit))
            fill='#ffb962' if limit==-3 else '#d74c4c' if limit==-1 or (limit==-2 and self.light_red(point,perf_counter())) else '#67ab70' if limit==-2 else '#fffaf0'
            self.canvas.create_oval(x-12,y-10,x+12,y+10,fill=fill,outline='#a63232',width=2,tags='sandbox-object')
            self.canvas.create_text(x,y,text=label,fill='#501b1b',font=('TkDefaultFont',8,'bold'),tags='sandbox-object')
        if self.police is not None and self.drive is not None:
            x,y=self.coords((self.police,))
            self.canvas.create_rectangle(x-9,y-5,x+9,y+5,fill='#255e9b',outline='#fff',tags='sandbox-object')
            self.canvas.create_rectangle(x-2,y-5,x+2,y+5,fill='#df554e',outline='',tags='sandbox-object')
        if self.frontline:
            self.canvas.create_line(*self.coords(self.frontline),fill='#923c59',width=3,dash=(5,4),tags='sandbox-object')
            if self.conflict:
                x,y = self.coords((tuple((a+b)/2 for a,b in zip(*self.frontline)),))
                suffix = ' (ended)' if self.conflict.get('ended') else ''
                self.canvas.create_text(x,y-12,text=self.conflict['name']+suffix,fill='#923c59',tags='sandbox-object')
        if self.weather != 'Clear':
            x0,y0 = self.canvas.canvasx(0),self.canvas.canvasy(0)
            w,h = max(1,self.canvas.winfo_width()),max(1,self.canvas.winfo_height())
            phase = perf_counter()
            for i in range(48 if self.weather != 'Cloudy' else 9):
                x = x0+(i*149+phase*22)%w
                y = y0+(i*97+phase*(120 if self.weather=='Rain' else 27))%h
                if self.weather == 'Rain':
                    self.canvas.create_line(x,y,x-3,y+9,fill='#739aaa',tags='sandbox-object')
                elif self.weather == 'Snow':
                    self.canvas.create_oval(x,y,x+3,y+3,fill='#fbffff',outline='',tags='sandbox-object')
                else:
                    self.canvas.create_oval(x,y,x+95,y+30,fill='#b5beb9',outline='',stipple='gray25',tags='sandbox-object')
        left,top=self.canvas.canvasx(0),self.canvas.canvasy(0)
        right,bottom=left+self.canvas.winfo_width(),top+self.canvas.winfo_height()
        for car in self.traffic:
            if 'point' not in car:
                continue
            x,y=self.coords((car['point'],))
            if not (left-20<=x<=right+20 and top-20<=y<=bottom+20):
                continue
            _,_,angle=self.drive_road_pose(car)
            ux,uy=cos(angle)*self.sx,sin(angle)*self.sy
            norm=hypot(ux,uy) or 1
            ux,uy=ux/norm,uy/norm
            name,length,width,_=car['model']
            detail=self.lane_width()/18
            length,width=length*detail,width*detail
            color='#c0442d' if 'crash' in car else '#2879bd' if car['police'] else VEHICLES[name][4]
            points=[coordinate for front,side in ((-length,-width),(length,-width),(length,width),(-length,width))
                    for coordinate in (x+front*ux-side*uy,y+front*uy+side*ux)]
            self.canvas.create_polygon(*points,fill=color,outline='',tags='sandbox-object')
            if car['police'] and 'crash' not in car:
                self.canvas.create_line(x-uy,y+ux,x+uy,y-ux,fill='white',tags='sandbox-object')
            now=perf_counter()
            if now<car.get('signal_until',0) and int(now*5)%2==0:
                side=car['signal_side']*width
                sx,sy=x+ux*length-uy*side,y+uy*length+ux*side
                self.canvas.create_oval(sx-1,sy-1,sx+1,sy+1,fill='#ff9c24',outline='',tags='sandbox-object')
        for unit in self.units:
            if unit['position'] is not None:
                x, y = self.coords((unit['position'],))
                self.canvas.create_rectangle(x - 5, y - 5, x + 5, y + 5, fill='#51458a', tags='sandbox-object')
                self.canvas.create_text(x, y - 12, text=unit['name'], fill='#51458a', tags='sandbox-object')

    def pan_end(self, event):
        super().pan_end(event)
        if self.deleting.get():
            self.canvas.configure(cursor='X_cursor')
Game = AdvancedGame

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version='cedarmille.com 2.0.0')
    parser.add_argument('--seed', type=int, help='recreate a particular map')
    parser.add_argument('--terrain', action='store_true', help='start with generated terrain')
    args = parser.parse_args()
    root = tk.Tk()
    root.withdraw()
    messagebox.showinfo('Responsible use', 'You are responsible for fair, appropriate, sensible, and good use of this sandbox.', parent=root)
    root.deiconify()
    seed = args.seed if args.seed is not None else random.randrange(1000000000)
    Game(root, seed, blank=not (args.terrain or args.seed is not None))
    root.mainloop()
if __name__ == '__main__':
    main()
