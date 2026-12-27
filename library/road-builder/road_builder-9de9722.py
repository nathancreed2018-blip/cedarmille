"""Road Builder, a standalone Tkinter sandbox. Run: python road_builder.py"""

import argparse
from dataclasses import dataclass
from math import hypot, sin
import random
import tkinter as tk
from tkinter import ttk


WIDTH, HEIGHT = 4200, 2800
CITY_COUNT = 110
LAND = "#e6ecdc"
INK = "#1d332b"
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
        unit = "lane" if self.lanes == 1 else "lanes"
        return f"{self.name} · {self.lanes} {unit}"


P, S, T = "Primary", "Secondary", "Tertiary"
ROAD_TYPES = (
    RoadType(P, "Tunnel", 2, 115, "#8b4059"),
    RoadType(P, "Tunnel", 4, 190, "#8b4059"),
    RoadType(P, "Highway", 4, 55, "#a64726"),
    RoadType(P, "Highway", 6, 80, "#a64726"),
    RoadType(P, "Highway", 8, 105, "#a64726"),
    RoadType(S, "Tunnel", 2, 95, "#63538d"),
    RoadType(S, "Highway", 2, 30, "#435c91"),
    RoadType(S, "Highway", 4, 48, "#435c91"),
    RoadType(S, "Road", 2, 18, "#435c91"),
    RoadType(T, "Tunnel", 2, 75, "#275f55"),
    RoadType(T, "Gravel road", 1, 4, "#876342"),
    RoadType(T, "Gravel road", 2, 7, "#876342"),
    RoadType(T, "Paved road", 1, 8, "#376857"),
    RoadType(T, "Paved road", 2, 13, "#376857"),
)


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
    for index in range(7):
        center = (index + 0.5) * WIDTH / 7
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
        rivers.append(River(tuple(points), rng.randint(13, 36)))

    cities = []
    sizes = (4, 6, 9, 13, 18)
    while len(cities) < CITY_COUNT:
        x = rng.randint(50, WIDTH - 50)
        y = rng.randint(50, HEIGHT - 50)
        radius = (sizes[len(cities)] if len(cities) < len(sizes)
                  else rng.choices(sizes, (29, 30, 24, 12, 5))[0])
        row, fraction = divmod(y + 80, 70)
        near_water = False
        for river in rivers:
            left_x = river.points[row][0]
            right_x = river.points[row + 1][0]
            river_x = left_x + (right_x - left_x) * fraction / 70
            if abs(river_x - x) < river.width / 2 + radius + 18:
                near_water = True
                break
        if near_water or any(hypot(x - cx, y - cy) < 57
                             for cx, cy in (city.center for city in cities)):
            continue
        cities.append(City((x, y), radius))
    return rivers, cities


class Game:
    def __init__(self, root, seed):
        self.root = root
        root.title("Road Builder")
        root.configure(background=LAND)
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(1450, int(screen_w * .93))}x{min(950, int(screen_h * .86))}")
        root.minsize(min(620, int(screen_w * .85)), min(380, int(screen_h * .75)))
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
        header.grid(row=0, column=0, sticky="ew")
        tk.Label(header, text="Road Builder", bg=INK, fg="white",
                 font=("TkDefaultFont", 16, "bold")).pack(side="left")
        tk.Label(header, textvariable=self.totals, bg=INK, fg="white",
                 font=("TkDefaultFont", 11)).pack(side="right")

        controls = ttk.Frame(root, padding=(8, 6))
        controls.grid(row=1, column=0, sticky="ew")
        ttk.Label(controls, text="Class").grid(row=0, column=0, padx=(0, 4))
        classes = ttk.Combobox(controls, textvariable=self.category, values=(P, S, T),
                               width=10, state="readonly")
        classes.grid(row=0, column=1, padx=(0, 8))
        classes.bind("<<ComboboxSelected>>", self.change_category)
        self.options = ttk.Combobox(controls, textvariable=self.choice, width=21,
                                    state="readonly")
        self.options.grid(row=0, column=2, padx=(0, 8))
        self.options.bind("<<ComboboxSelected>>", self.change_type)
        ttk.Label(controls, textvariable=self.rate).grid(row=0, column=3, sticky="w")
        self.undo_button = ttk.Button(controls, text="Undo", command=self.undo)
        self.undo_button.grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 0))
        ttk.Button(controls, text="New map", command=self.new_map).grid(
            row=1, column=2, sticky="w", pady=(5, 0))
        ttk.Label(controls, textvariable=self.map_info).grid(row=1, column=3, sticky="w")

        view = ttk.Frame(root)
        view.grid(row=2, column=0, sticky="nsew")
        view.rowconfigure(0, weight=1)
        view.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(view, background=LAND, highlightthickness=1,
                                highlightbackground="#a9b4a7", cursor="crosshair",
                                scrollregion=(0, 0, WIDTH, HEIGHT))
        self.canvas.grid(row=0, column=0, sticky="nsew")
        horizontal = ttk.Scrollbar(view, orient="horizontal", command=self.canvas.xview)
        vertical = ttk.Scrollbar(view, orient="vertical", command=self.canvas.yview)
        horizontal.grid(row=1, column=0, sticky="ew")
        vertical.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)

        footer = ttk.Frame(root, padding=(9, 4))
        footer.grid(row=3, column=0, sticky="ew")
        ttk.Label(footer, textvariable=self.status).pack(anchor="w")
        ttk.Label(footer, text="Pan with scrollbars, arrow keys, or right-drag. "
                              "Shift + wheel scrolls sideways. Esc cancels.").pack(anchor="w")

        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Motion>", self.preview)
        self.canvas.bind("<Leave>", lambda event: self.canvas.delete("preview"))
        self.canvas.bind("<ButtonPress-3>", self.pan_start)
        self.canvas.bind("<B3-Motion>", self.pan_move)
        self.canvas.bind("<ButtonRelease-3>", self.pan_end)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Button-4>", self.wheel)
        self.canvas.bind("<Button-5>", self.wheel)
        for key, axis, step in (("Left", "x", -1), ("Right", "x", 1),
                                ("Up", "y", -1), ("Down", "y", 1)):
            self.canvas.bind(f"<{key}>", lambda event, a=axis, s=step: self.scroll(a, s))
        root.bind("<Escape>", lambda event: self.cancel())
        root.bind("<Control-z>", lambda event: self.undo())
        root.bind("<F11>", self.toggle_fullscreen)

        self.change_category()
        self.draw_map()
        self.canvas.focus_set()

    @property
    def kind(self):
        return self.available[self.options.current()]

    def change_category(self, event=None):
        self.available = [kind for kind in ROAD_TYPES if kind.category == self.category.get()]
        self.options.configure(values=[kind.label for kind in self.available])
        self.options.current(0)
        self.change_type()

    def change_type(self, event=None):
        self.rate.set(f"${self.kind.rate:,} / pixel")
        self.canvas.delete("preview")
        self.canvas.focus_set()

    def draw_map(self):
        self.canvas.delete("all")
        self.roads.clear()
        rivers, self.cities = make_map(self.seed)
        for x in range(200, WIDTH, 200):
            self.canvas.create_line(x, 0, x, HEIGHT, fill="#dae3d2")
        for y in range(200, HEIGHT, 200):
            self.canvas.create_line(0, y, WIDTH, y, fill="#dae3d2")
        for river in rivers:
            points = [coordinate for point in river.points for coordinate in point]
            self.canvas.create_line(*points, fill="#abd2d9", width=river.width + 7,
                                    smooth=True, capstyle=tk.ROUND)
            self.canvas.create_line(*points, fill="#74b2c7", width=river.width,
                                    smooth=True, capstyle=tk.ROUND)
        for city in self.cities:
            x, y = city.center
            r = city.radius
            self.canvas.create_oval(x-r, y-r, x+r, y+r, fill=INK, outline="white",
                                    width=2, tags="city")
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.map_info.set(f"{len(self.cities)} cities · Map {self.seed}")
        self.cancel()
        self.update_totals()

    def new_map(self):
        # Each click generates a fresh seed and starts a new sandbox.
        from tkinter import messagebox
        if self.roads and not messagebox.askyesno(
            "Start a new map?", "Starting a new map clears the roads you built.",
            parent=self.root,
        ):
            return
        self.seed = random.randrange(1_000_000_000)
        self.draw_map()
        self.canvas.focus_set()

    def point_at(self, event):
        x = min(WIDTH, max(0, self.canvas.canvasx(event.x)))
        y = min(HEIGHT, max(0, self.canvas.canvasy(event.y)))
        for city in self.cities:
            cx, cy = city.center
            if hypot(cx - x, cy - y) <= city.radius + 7:
                return city.center
        return x, y

    def click(self, event):
        self.canvas.focus_set()
        point = self.point_at(event)
        if self.start is None:
            self.start = point
            x, y = point
            self.canvas.create_oval(x-7, y-7, x+7, y+7, outline="#c3481e",
                                    width=3, tags="anchor")
            self.status.set("Click a second location to build.")
            return
        road = Road(self.start, point, self.kind)
        if road.length == 0:
            self.status.set("Choose a different end point.")
            return
        tag = f"road-{len(self.roads)}"
        coords = (*road.start, *road.end)
        width = 2 + road.kind.lanes
        dash = (7, 5) if road.kind.name == "Tunnel" else ()
        self.canvas.create_line(*coords, fill="#fffaf0", width=width + 3,
                                capstyle=tk.ROUND, tags=tag)
        self.canvas.create_line(*coords, fill=road.kind.color, width=width,
                                dash=dash, capstyle=tk.ROUND, tags=tag)
        self.canvas.tag_lower(tag, "city")
        self.roads.append(road)
        self.cancel()
        self.update_totals()
        self.status.set(f"Built {road.kind.label} · {self.estimate(road)}")

    @staticmethod
    def estimate(road):
        return f"{road.length:,.1f} px · ${road.cost:,.2f}"

    def preview(self, event):
        if self.start is None or self.dragging:
            return
        self.canvas.delete("preview")
        road = Road(self.start, self.point_at(event), self.kind)
        self.canvas.create_line(*road.start, *road.end, fill=road.kind.color,
                                dash=(3, 4), width=2, tags="preview")
        self.canvas.tag_raise("anchor")
        self.status.set(f"Click to build · {self.estimate(road)}")

    def cancel(self):
        self.start = None
        self.canvas.delete("anchor", "preview")
        self.status.set("Click a city or open ground to start a road.")

    def update_totals(self):
        total = sum(road.cost for road in self.roads)
        self.totals.set(f"Roads {len(self.roads):,}    ·    Total ${total:,.2f}")
        self.undo_button.configure(state="normal" if self.roads else "disabled")

    def undo(self):
        if self.roads:
            self.roads.pop()
            self.canvas.delete(f"road-{len(self.roads)}")
            self.update_totals()
            self.cancel()
            self.status.set("Last road removed. Click a location to start another.")
        self.canvas.focus_set()

    def pan_start(self, event):
        self.canvas.focus_set()
        self.dragging = True
        self.canvas.delete("preview")
        self.canvas.scan_mark(event.x, event.y)
        self.canvas.configure(cursor="fleur")

    def pan_move(self, event):
        self.canvas.scan_dragto(event.x, event.y, gain=1)

    def pan_end(self, event):
        self.dragging = False
        self.canvas.configure(cursor="crosshair")
        self.preview(event)

    def scroll(self, axis, amount):
        self.canvas.delete("preview")
        view = self.canvas.xview_scroll if axis == "x" else self.canvas.yview_scroll
        view(amount, "units")
        return "break"

    def wheel(self, event):
        if event.num in (4, 5):
            amount = -1 if event.num == 4 else 1
        elif event.delta:
            steps = max(1, abs(event.delta) // 120)
            amount = -steps if event.delta > 0 else steps
        else:
            return "break"
        return self.scroll("x" if event.state & 1 else "y", amount)

    def toggle_fullscreen(self, event):
        self.root.attributes("-fullscreen", not self.root.attributes("-fullscreen"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, help="recreate a particular map")
    args = parser.parse_args()
    root = tk.Tk()
    seed = args.seed if args.seed is not None else random.randrange(1_000_000_000)
    Game(root, seed)
    root.mainloop()


if __name__ == "__main__":
    main()
