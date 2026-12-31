"""The much larger maps of quest mode. Pure data, like maps.generator.generate. No outline is square.

forest: woods with a cabin as safe room, ruined huts, fallen trees and thickets. highway: a winding
road with jams and filling stations, a helicopter in the middle. hospital: corridors, a lobby, wards
and store rooms, with a yard around them. graveyard: a maze. warehouse: a compound full of racks.
"""

import math
import random
from dataclasses import dataclass, field

from maps.generator import (PROP_AREA, Cell, Layout, _inside, _spawns, generate, scatter_props)
from systems.pathfinding import flow_field

# cells of scenery around the walkable ground: the camera stays half a screen from the map edge
MARGIN = (14, 9)
MAZE = (28, 21)  # most corridor squares across and down, each 3 tiles wide with a 1 tile wall
BRAID = (0.9, 0.5, 0.0)  # share of dead ends opened up: peaceful, contagious, deadly
FOREST = (180, 124)  # tiles the walkable ground fits in
HIGHWAY = (240, 100)
HOSPITAL = (150, 110)
WAREHOUSE = (180, 135)  # tiles, the whole map
WAREHOUSE_SCALE = 2.7  # its compound against the first survival size, each way


@dataclass
class Plan:
    cols: int
    rows: int
    start: Cell
    goal: Cell
    safe: tuple | None = None  # x, y, width, height in tiles: no zombie gets in
    spots: list = field(default_factory=list)  # where things to find may lie
    indoor: set = field(default_factory=set)  # which of the spots are under a roof
    squares: list = field(default_factory=list)  # maze: top left tile of each corridor square


def _rect(x: int, y: int, w: int, h: int) -> set[Cell]:
    return {(i, j) for i in range(x, x + w) for j in range(y, y + h)}


def _ring(x: int, y: int, w: int, h: int) -> set[Cell]:
    return {(i, j) for i, j in _rect(x, y, w, h) if i in (x, x + w - 1) or j in (y, y + h - 1)}


def _around(cells: set, reach: int = 1) -> set[Cell]:
    """The cells themselves and everything within reach of them."""
    span = range(-reach, reach + 1)
    return {(x + i, y + j) for x, y in cells for i in span for j in span}


def _blob(rng: random.Random, x: int, y: int, w: int, h: int) -> set[Cell]:
    """A lopsided region filling most of the rectangle."""
    corners = rng.randint(11, 16)
    polygon = []
    for i in range(corners):
        angle = math.tau * (i + rng.uniform(-0.3, 0.3)) / corners
        c, s = math.cos(angle), math.sin(angle)
        reach = rng.uniform(0.7, 1.0) / (c ** 4 + s ** 4) ** 0.25  # squarish, so it stays roomy, then dented
        polygon.append((x + w / 2 + c * reach * w / 2, y + h / 2 + s * reach * h / 2))
    return {cell for cell in _rect(x, y, w, h) if _inside((cell[0] + 0.5, cell[1] + 0.5), polygon)}


class _Site:
    """What stands on a map so far."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.walls: set[Cell] = set()
        self.indoor: set[Cell] = set()
        self.clear: set[Cell] = set()  # nothing is put here
        self.props: list = []
        self.taken: set[Cell] = set()  # under a prop

    def put(self, picture: int, x: int, y: int, w: int, h: int) -> None:
        cells = _rect(x, y, w, h)
        if not cells & (self.walls | self.clear | self.taken):
            self.taken |= cells
            self.props.append((picture, x, y, w, h))

    def scatter(self, theme: str, cols: int, rows: int, amount: float, only: set | None = None) -> None:
        blocked = self.walls | self.clear | self.taken
        if only is not None:
            blocked |= _rect(0, 0, cols, rows) - only
        for prop in scatter_props(theme, blocked, self.rng, cols, rows, amount):
            _, x, y, w, h = prop
            self.taken |= _rect(x, y, w, h)
            self.props.append(prop)

    def ruin(self, x: int, y: int, w: int, h: int, gaps: int) -> bool:
        """A broken down hut, if there is room for it."""
        if _rect(x - 2, y - 2, w + 4, h + 4) & (self.walls | self.clear):
            return False
        ring = _ring(x, y, w, h)
        for side in self.rng.sample(range(4), gaps):
            if side < 2:
                gx, gy = x + self.rng.randint(1, w - 5), y + side * (h - 1)
                ring -= _rect(gx, gy, 4, 1)
            else:
                gx, gy = x + (side - 2) * (w - 1), y + self.rng.randint(1, h - 5)
                ring -= _rect(gx, gy, 1, 4)
        self.walls |= ring
        self.indoor |= _rect(x + 1, y + 1, w - 2, h - 2)
        return True

    def finish(self, plan: Plan, ground: set, far: float) -> Layout:
        """ground: where one can walk. far: things to find lie at least this far from the start."""
        layout = Layout(self.indoor, self.walls, [], self.props, [])
        reach = flow_field(plan.start, plan.cols, plan.rows, layout.solid, {})
        plan.spots = sorted(c for c in reach if c in ground and math.dist(c, plan.start) > far)
        plan.indoor = {c for c in plan.spots if c in self.indoor}
        return layout


def _forest(rng: random.Random) -> tuple[Layout, Plan]:
    (mx, my), (w, h) = MARGIN, FOREST
    cols, rows = w + 2 * mx, h + 2 * my
    cx, cy = cols // 2, rows // 2
    ground = _blob(rng, mx, my, w, h)
    site = _Site(rng)
    site.walls = _around(ground) - ground
    # the cabin: the safe room, door to the south, and a lean-to on one side
    sx, sy, sw, sh = cx - 6, cy - 5, 13, 11
    side = rng.choice((-1, 1))
    shed = _ring(sx + (sw - 1 if side > 0 else -6), sy + 3, 7, 8)
    site.walls |= _ring(sx, sy, sw, sh) | shed
    site.walls -= _rect(cx - 1, sy + sh - 1, 3, 1) | _rect(sx + (sw + 1 if side > 0 else -4), sy + 10, 3, 1)
    site.indoor |= _rect(sx + 1, sy + 1, sw - 2, sh - 2)
    site.clear = _rect(cx - 13, cy - 8, 27, 18)

    open_ground = sorted(ground)
    built = 0
    for _ in range(200):
        x, y = rng.choice(open_ground)
        hw, hh = rng.randint(8, 15), rng.randint(7, 12)
        if _rect(x - 2, y - 2, hw + 4, hh + 4) <= ground and site.ruin(x, y, hw, hh, rng.randint(2, 3)):
            built += 1
            if built == 9:
                break
    for _ in range(70):  # fallen trees
        x, y = rng.choice(open_ground)
        dx, dy = rng.choice(((1, 0), (0, 1)))
        log = set()
        for i in range(rng.randint(3, 9)):
            log.add((x, y))
            x, y = x + dx, y + dy
            if rng.random() < 0.2:
                x, y = x + dy, y + dx
        if not _around(log, 3) & (site.walls | site.clear | site.indoor):
            site.walls |= log

    thickets: set[Cell] = set()
    for _ in range(130):
        x, y = rng.choice(open_ground)
        r = rng.randint(3, 7)
        thickets |= {c for c in _rect(x - r, y - r, 2 * r, 2 * r) if math.dist(c, (x, y)) < r}
    site.clear |= _around(site.indoor, 3)
    site.scatter("forest", cols, rows, cols * rows / PROP_AREA * 1.2, thickets & ground)

    plan = Plan(cols, rows, (cx, cy), (cx, cy), safe=(sx + 1, sy + 1, sw - 2, sh - 2))
    return site.finish(plan, ground, 22), plan


def _highway(rng: random.Random) -> tuple[Layout, Plan]:
    (mx, my), (w, h) = MARGIN, HIGHWAY
    cols, rows = w + 2 * mx, h + 2 * my
    cx = cols // 2
    bends = [(rng.uniform(6, 11), rng.uniform(34, 55), rng.uniform(0, math.tau)),
             (rng.uniform(2, 5), rng.uniform(13, 22), rng.uniform(0, math.tau))]

    def road(x: int) -> int:
        return rows // 2 + round(sum(a * math.sin(x / length + phase) for a, length, phase in bends))

    step = 8
    widths = [rng.randint(22, 33) for _ in range(w // step + 2)]  # half widths: the verge is ragged
    ground: set[Cell] = set()
    for x in range(mx, mx + w):
        i, part = divmod(x - mx, step)
        half = widths[i] + (widths[i + 1] - widths[i]) * part / step
        end = min(x - mx, mx + w - 1 - x)
        half *= min(1.0, 0.4 + end / 30)  # the ends taper
        ground |= {(x, y) for y in range(max(my, road(x) - round(half)), min(rows - my, road(x) + round(half)))}

    site = _Site(rng)
    site.walls = _around(ground) - ground
    start = (cx, road(cx) + 6)
    site.clear = _rect(cx - 10, road(cx) - 9, 21, 20)

    x = mx + 6
    while x < mx + w - 10:  # the barrier down the middle
        length = rng.randint(7, 18)
        rail = {(i, road(i)) for i in range(x, x + length)}
        rail |= {(i, j) for i in range(x + 1, x + length)  # no diagonal holes where it bends
                 for j in range(min(road(i - 1), road(i)), max(road(i - 1), road(i)) + 1)}
        site.walls |= rail - site.clear
        x += length + rng.randint(9, 16)

    open_ground = sorted(ground)
    built = 0
    for _ in range(300):  # filling stations and sheds beside the road
        x, y = rng.choice(open_ground)
        hw, hh = rng.randint(10, 17), rng.randint(8, 12)
        if abs(y - road(x)) > 10 and _rect(x - 2, y - 2, hw + 4, hh + 4) <= ground and site.ruin(x, y, hw, hh, 2):
            built += 1
            if built == 6:
                break
    for _ in range(55):  # jams: a few wrecks nose to tail in one lane
        x = rng.randrange(mx + 8, mx + w - 20)
        lane = rng.choice((-15, -8, 5, 12))
        for n in range(rng.randint(1, 4)):
            site.put(rng.choice((1, 1, 2)), x + n * 4, road(x + n * 4) + lane, 3, 2)
    for _ in range(140):  # loose tyres
        x, y = rng.choice(open_ground)
        site.put(3, x, y, 1, 1)

    plan = Plan(cols, rows, start, start)
    plan.goal = start
    layout = site.finish(plan, ground, 22)
    return layout, plan


def _hospital(rng: random.Random) -> tuple[Layout, Plan]:
    (mx, my), (w, h) = MARGIN, HOSPITAL
    cols, rows = w + 2 * mx, h + 2 * my
    cx, cy = cols // 2, rows // 2
    lobby = (cx - 10, cy - 8, 21, 17)
    # corridors, 5 wide: (x, y, width, height)
    left, right = cx - rng.randint(56, 62), cx + rng.randint(56, 62)
    corridors = [(left, cy - 2, right - left, 5)]
    for x in (cx - rng.randint(27, 35), cx + rng.randint(27, 35)):
        top, bottom = cy - rng.randint(24, 40), cy + rng.randint(24, 40)
        corridors.append((x - 2, top, 5, bottom - top))
    floor = _rect(*lobby)
    for corridor in corridors:
        floor |= _rect(*corridor)

    rooms, doors = [], set()
    for x, y, cw, ch in corridors:  # rooms open off both sides of every corridor
        flat = cw > ch
        for side in (-1, 1):
            along, end = (x, x + cw) if flat else (y, y + ch)
            while along < end - 6:
                width, depth = rng.randint(7, 14), rng.randint(7, 12)
                if flat:
                    room = (along, y - 1 - depth if side < 0 else y + ch + 1, width, depth)
                else:
                    room = (x - 1 - depth if side < 0 else x + cw + 1, along, depth, width)
                if _around(_rect(*room)) & floor:  # its walls may be shared, its floor may not
                    along += 2
                    continue
                at = along + rng.randint(1, width - 4)
                if flat:
                    door = _rect(at, y - 1 if side < 0 else y + ch, 3, 1)
                else:
                    door = _rect(x - 1 if side < 0 else x + cw, at, 1, 3)
                floor |= _rect(*room)
                doors |= door
                rooms.append((room, rng.choices(("ward", "supply", "office", "waiting"), (5, 2, 2, 2))[0], flat))
                along += width + 1
    outside: set[Cell] = set()  # the step beyond a way out: the building's ring must not wall it up
    for x, y, cw, ch in corridors:  # the ends lead out into the yard
        if cw > ch:
            doors |= _rect(x - 1, y + 1, 1, 3) | _rect(x + cw, y + 1, 1, 3)
            outside |= _rect(x - 2, y + 1, 1, 3) | _rect(x + cw + 1, y + 1, 1, 3)
        else:
            doors |= _rect(x + 1, y - 1, 3, 1) | _rect(x + 1, y + ch, 3, 1)
            outside |= _rect(x + 1, y - 2, 3, 1) | _rect(x + 1, y + ch + 1, 3, 1)
    front = lobby[1] + lobby[3]  # the front entrance
    doors |= _rect(cx - 2, front, 5, 1)
    outside |= _rect(cx - 2, front + 1, 5, 1)
    floor |= doors

    site = _Site(rng)
    building = _around(floor) - floor - outside
    playable = _rect(mx, my, w, h)
    ground = (_blob(rng, mx, my, w, h) | _around(building, 7)) & playable
    site.walls = (_around(ground) - ground) | building
    site.indoor = floor - site.walls
    start = (cx, cy)
    site.clear = _around(doors | outside, 2) | _rect(cx - 3, cy - 3, 7, 7)

    for (x, y, rw, rh), kind, _ in rooms:
        if kind == "ward":  # beds side by side along two walls
            for j in range(y + 1, y + rh - 1, 3):
                site.put(1, x, j, 2, 1)
                site.put(1, x + rw - 2, j, 2, 1)
        elif kind == "supply":  # carts lined up
            for i in range(x + 1, x + rw - 1, 2):
                site.put(2, i, y, 1, 1)
                site.put(2, i, y + rh - 1, 1, 1)
        elif kind == "office":
            site.put(2, x, y, 1, 1)
            site.put(2, x + 1, y, 1, 1)
            site.put(3, x + rw - 2, y + rh - 2, 1, 1)
        else:  # rows of wheelchairs
            for i in range(x + 2, x + rw - 2, 3):
                for j in range(y + 2, y + rh - 2, 3):
                    site.put(3, i, j, 1, 1)
    for i in range(lobby[0] + 2, lobby[0] + lobby[2] - 2, 3):
        site.put(3, i, lobby[1] + 1, 1, 1)
        site.put(3, i, lobby[1] + lobby[3] - 2, 1, 1)
    for x, y, cw, ch in corridors:  # things left standing in the corridors
        for along in range(6, max(cw, ch) - 4, 13):
            spot = (x + along, y + rng.choice((0, 4))) if cw > ch else (x + rng.choice((0, 4)), y + along)
            site.put(rng.choice((2, 3)), *spot, 1, 1)
    site.scatter("hospital", cols, rows, cols * rows / PROP_AREA * 0.3, ground - _around(floor, 3))

    plan = Plan(cols, rows, start, start)
    return site.finish(plan, ground, 14), plan


def _graveyard(level: int, rng: random.Random) -> tuple[Layout, Plan]:
    mx, my = MARGIN
    across, down = MAZE
    w, h = across * 4 + 1, down * 4 + 1
    cols, rows = w + 2 * mx, h + 2 * my
    shape = _blob(rng, 0, 0, across, down)
    middle = (across // 2, down // 2)
    nodes = sorted(flow_field(middle, across, down, _rect(0, 0, across, down) - shape, {}))  # in one piece
    links: dict[Cell, set] = {node: set() for node in nodes}

    def around(node: Cell) -> list[Cell]:
        x, y = node
        return [n for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if n in links]

    first = min(nodes, key=lambda n: (n[0] + n[1], n))
    stack, seen = [first], {first}
    while stack:  # depth first: one way between any two places, full of dead ends
        fresh = [n for n in around(stack[-1]) if n not in seen]
        if not fresh:
            stack.pop()
            continue
        nxt = rng.choice(fresh)
        links[stack[-1]].add(nxt)
        links[nxt].add(stack[-1])
        seen.add(nxt)
        stack.append(nxt)
    for node in nodes:  # braid: the easier the game, the fewer of them stay dead
        if len(links[node]) == 1 and rng.random() < BRAID[level]:
            others = [n for n in around(node) if n not in links[node]]
            if others:
                other = rng.choice(others)
                links[node].add(other)
                links[other].add(node)

    def corner(node: Cell) -> Cell:  # top left tile of a corridor square
        return mx + 1 + node[0] * 4, my + 1 + node[1] * 4

    floor: set[Cell] = set()
    region: set[Cell] = set()
    for node in nodes:
        x, y = corner(node)
        floor |= _rect(x, y, 3, 3)
        region |= _rect(x - 1, y - 1, 5, 5)
        for other in sorted(links[node]):
            ox, oy = corner(other)
            floor |= {(x + i, y + j) for i in range(min(0, ox - x), max(0, ox - x) + 3)
                      for j in range(min(0, oy - y), max(0, oy - y) + 3)}

    distance, queue = {first: 0}, [first]
    for node in queue:  # breadth first: the way out is the farthest place from the start
        for other in sorted(links[node]):
            if other not in distance:
                distance[other] = distance[node] + 1
                queue.append(other)
    last = max(nodes, key=distance.__getitem__)

    # burial courts: four squares knocked into one, with rows of graves
    courts = [n for n in nodes if all(other in links and other not in (first, last) for other in
                                      (n, (n[0] + 1, n[1]), (n[0], n[1] + 1), (n[0] + 1, n[1] + 1)))]
    site = _Site(rng)
    chosen = rng.sample(courts, min(9, len(courts)))
    for node in chosen:
        floor |= _rect(*corner(node), 7, 7)
    site.walls = region - floor
    for node in chosen:
        x, y = corner(node)
        if rng.random() < 0.5:
            site.put(2, x + 2, y + 2, 2, 2)  # a dead tree
        else:
            for i in (1, 3, 5):
                site.put(1, x + i, y + 2, 1, 2)
    layout = Layout(floor, site.walls, [], site.props, [])
    near, far = corner(first), corner(last)
    plan = Plan(cols, rows, (near[0] + 1, near[1] + 1), (far[0] + 1, far[1] + 1))
    plan.spots = sorted(floor - site.taken)
    plan.squares = [corner(node) for node in nodes]
    return layout, plan


def _warehouse(rng: random.Random) -> tuple[Layout, Plan]:
    cols, rows = WAREHOUSE
    centre = (cols // 2, rows // 2)
    layout = generate("warehouse", rng, cols, rows, WAREHOUSE_SCALE)
    inside = sorted(layout.interior)
    site = _Site(rng)
    site.walls = layout.walls
    site.taken = layout.solid - layout.walls
    site.props = layout.props
    openings = {c for run in layout.barricades for c in run}
    site.clear = _around(openings, 3) | _rect(centre[0] - 5, centre[1] - 5, 11, 11)
    free = layout.interior - _around(site.walls, 3)
    built = 0
    for _ in range(200):  # offices
        x, y = rng.choice(inside)
        w, h = rng.randint(9, 14), rng.randint(8, 11)
        if _rect(x - 2, y - 2, w + 4, h + 4) <= free and not _rect(x, y, w, h) & site.taken \
                and site.ruin(x, y, w, h, 2):
            built += 1
            if built == 4:
                break
    for _ in range(14):  # storage: racks in rows with aisles a boss fits through
        x, y = rng.choice(inside)
        length = rng.randint(4, 8)
        for row in range(rng.randint(2, 3)):
            for i in range(length):
                cell = (x + i * 2, y + row * 7)
                if _rect(*cell, 2, 2) <= free:
                    site.put(1, *cell, 2, 2)
    layout.spawns = _spawns(layout.interior | openings, layout.solid, cols, rows)
    return layout, Plan(cols, rows, centre, centre)


def build(theme: str, level: int, rng: random.Random) -> tuple[Layout, Plan]:
    if theme == "graveyard":
        return _graveyard(level, rng)
    return {"forest": _forest, "highway": _highway, "hospital": _hospital, "warehouse": _warehouse}[theme](rng)
