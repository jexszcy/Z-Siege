"""The much larger maps of quest mode. Pure data, like maps.generator.generate.

forest: a safe room in open woods. highway: a helicopter on an open road. hospital: a building of
rooms with a yard around it. graveyard: a maze. warehouse: a compound far larger than survival's.
"""

import math
import random
from dataclasses import dataclass, field

from maps.generator import COLS, ROWS, Cell, Layout, generate, scatter_props
from systems.pathfinding import flow_field

# cells of scenery around the walkable ground: the camera stays half a screen from the map edge
MARGIN = (14, 9)
MAZE = (18, 13)  # corridors, each 3 tiles wide with a 1 tile wall
BRAID = (0.9, 0.5, 0.0)  # share of dead ends opened up: peaceful, contagious, deadly
ROOMS = (5, 4)
ROOM = (13, 11)  # tiles, one wall included
WAREHOUSE = (120, 90)  # tiles
WAREHOUSE_SCALE = 1.8  # its compound against survival's, each way


@dataclass
class Plan:
    cols: int
    rows: int
    start: Cell
    goal: Cell
    safe: tuple | None = None  # x, y, width, height in tiles: no zombie gets in
    spots: list = field(default_factory=list)  # where things to find may lie
    indoor: set = field(default_factory=set)  # which of the spots are under a roof


def _ring(x: int, y: int, w: int, h: int) -> set[Cell]:
    return {(i, j) for i in range(x, x + w) for j in range(y, y + h) if i in (x, x + w - 1) or j in (y, y + h - 1)}


def _open_cells(plan: Plan, solid: set[Cell], inside: tuple) -> list[Cell]:
    """Cells the player can walk to, within the playable rectangle."""
    x, y, w, h = inside
    reachable = flow_field(plan.start, plan.cols, plan.rows, solid, {})
    return sorted(c for c in reachable if x < c[0] < x + w - 1 and y < c[1] < y + h - 1 and c not in solid)


def _field(theme: str, rng: random.Random) -> tuple[Layout, Plan]:
    """Open country inside a boundary wall."""
    mx, my = MARGIN
    w, h = 110, 76
    cols, rows = w + 2 * mx, h + 2 * my
    centre = (cols // 2, rows // 2)
    walls = _ring(mx - 1, my - 1, w + 2, h + 2)
    plan = Plan(cols, rows, centre, centre)
    interior: set[Cell] = set()
    taken = set()
    if theme == "forest":  # the safe room, door to the south
        sx, sy, sw, sh = centre[0] - 6, centre[1] - 5, 13, 11
        door = {(centre[0] + i, sy + sh - 1) for i in (-1, 0, 1)}
        walls |= _ring(sx, sy, sw, sh) - door
        plan.safe = (sx + 1, sy + 1, sw - 2, sh - 2)
        interior = {(i, j) for i in range(sx + 1, sx + sw - 1) for j in range(sy + 1, sy + sh - 1)}
        taken = {(centre[0] + i, sy + sh + j) for i in range(-3, 4) for j in range(4)}
    else:  # the helicopter stands in the middle; players arrive just south of it
        plan.start = (centre[0], centre[1] + 6)
    taken |= {(centre[0] + i, centre[1] + j) for i in range(-8, 9) for j in range(-7, 9)}
    props = scatter_props(theme, walls | interior | taken, rng, cols, rows, cols * rows / (COLS * ROWS))
    layout = Layout(interior, walls, [], props, [])
    plan.spots = [c for c in _open_cells(plan, layout.solid, (mx, my, w, h)) if math.dist(c, centre) > 22]
    return layout, plan


def _hospital(rng: random.Random) -> tuple[Layout, Plan]:
    mx, my = MARGIN
    w, h = 96, 70
    cols, rows = w + 2 * mx, h + 2 * my
    (across, down), (rw, rh) = ROOMS, ROOM
    width, height = across * rw + 1, down * rh + 1
    bx, by = (cols - width) // 2, (rows - height) // 2
    walls = _ring(mx - 1, my - 1, w + 2, h + 2)
    for i in range(across + 1):
        walls |= {(bx + i * rw, y) for y in range(by, by + height)}
    for j in range(down + 1):
        walls |= {(x, by + j * rh) for x in range(bx, bx + width)}

    doors: set[Cell] = set()

    def door(x: int, y: int, along: tuple) -> None:
        doors.update((x + along[0] * k, y + along[1] * k) for k in range(3))

    for i in range(across):
        for j in range(down):
            if i:  # to the room on the left
                door(bx + i * rw, by + j * rh + rng.randint(2, rh - 4), (0, 1))
            if j:  # to the room above
                door(bx + i * rw + rng.randint(2, rw - 4), by + j * rh, (1, 0))
    for i in (0, 2, 4):  # ways out into the yard
        door(bx + i * rw + rng.randint(2, rw - 4), by, (1, 0))
        door(bx + i * rw + rng.randint(2, rw - 4), by + height - 1, (1, 0))
    for j in (1, 3):
        door(bx, by + j * rh + rng.randint(2, rh - 4), (0, 1))
        door(bx + width - 1, by + j * rh + rng.randint(2, rh - 4), (0, 1))
    walls -= doors

    start = (bx + 2 * rw + rw // 2, by + 2 * rh + rh // 2)
    keep = {(x + i, y + j) for x, y in doors for i in range(-2, 3) for j in range(-2, 3)}
    keep |= {(start[0] + i, start[1] + j) for i in range(-3, 4) for j in range(-3, 4)}
    interior = {(x, y) for x in range(bx + 1, bx + width - 1) for y in range(by + 1, by + height - 1)} - walls
    props = scatter_props("hospital", walls | keep, rng, cols, rows, cols * rows / (COLS * ROWS) * 1.4)
    layout = Layout(interior, walls, [], props, [])
    plan = Plan(cols, rows, start, start)
    plan.spots = [c for c in _open_cells(plan, layout.solid, (mx, my, w, h)) if math.dist(c, start) > 12]
    plan.indoor = {c for c in plan.spots if c in interior}
    return layout, plan


def _graveyard(level: int, rng: random.Random) -> tuple[Layout, Plan]:
    mx, my = MARGIN
    across, down = MAZE
    w, h = across * 4 + 1, down * 4 + 1
    cols, rows = w + 2 * mx, h + 2 * my
    nodes = [(i, j) for i in range(across) for j in range(down)]
    links: dict[Cell, set] = {node: set() for node in nodes}

    def around(node: Cell) -> list[Cell]:
        x, y = node
        return [n for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if n in links]

    stack, seen = [(0, 0)], {(0, 0)}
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
            other = rng.choice([n for n in around(node) if n not in links[node]])
            links[node].add(other)
            links[other].add(node)

    def corner(node: Cell) -> Cell:  # top left tile of a corridor square
        return mx + 1 + node[0] * 4, my + 1 + node[1] * 4

    floor: set[Cell] = set()
    for node in nodes:
        x, y = corner(node)
        floor |= {(x + i, y + j) for i in range(3) for j in range(3)}
        for other in links[node]:
            ox, oy = corner(other)
            floor |= {(x + i, y + j) for i in range(min(0, ox - x), max(0, ox - x) + 3)
                      for j in range(min(0, oy - y), max(0, oy - y) + 3)}
    walls = {(x, y) for x in range(mx, mx + w) for y in range(my, my + h)} - floor

    distance, queue = {(0, 0): 0}, [(0, 0)]
    for node in queue:  # breadth first: the way out is the farthest place from the start
        for other in sorted(links[node]):
            if other not in distance:
                distance[other] = distance[node] + 1
                queue.append(other)
    far = corner(max(nodes, key=distance.__getitem__))
    near = corner((0, 0))
    layout = Layout(floor, walls, [], [], [])
    plan = Plan(cols, rows, (near[0] + 1, near[1] + 1), (far[0] + 1, far[1] + 1))
    plan.spots = sorted(floor)
    return layout, plan


def build(theme: str, level: int, rng: random.Random) -> tuple[Layout, Plan]:
    if theme in ("forest", "highway"):
        return _field(theme, rng)
    if theme == "hospital":
        return _hospital(rng)
    if theme == "graveyard":
        return _graveyard(level, rng)
    cols, rows = WAREHOUSE
    centre = (cols // 2, rows // 2)
    return generate(theme, rng, cols, rows, WAREHOUSE_SCALE), Plan(cols, rows, centre, centre)
