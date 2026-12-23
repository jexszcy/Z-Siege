"""A new irregular compound every game: random outline, barricade openings, cover and spawns.

generate() is pure data so it can be tested; GameMap adds the painted surface.
"""

import math
import random
from collections import OrderedDict
from dataclasses import dataclass

import pygame
from pygame import Vector2

import config
from systems.pathfinding import flow_field, neighbours
from utils.resource_paths import resource

Cell = tuple[int, int]

COLS, ROWS = config.MAP_SIZE
TILE = config.TILE_SIZE
CENTRE = (COLS // 2, ROWS // 2)
CHUNK = 512  # px of a quest map painted at once
CHUNKS_KEPT = 36  # enough for the widest view and a ring around it

# theme: (picture number, width, height in tiles, how many)
PROPS = {
    "forest": ((1, 2, 2, 40), (2, 2, 1, 14), (3, 1, 1, 24)),
    "highway": ((1, 3, 2, 18), (2, 3, 2, 8), (3, 1, 1, 24)),
    "hospital": ((1, 2, 1, 30), (2, 1, 1, 20), (3, 1, 1, 20)),
    "graveyard": ((1, 1, 2, 40), (2, 2, 2, 14), (3, 2, 1, 16)),
    "warehouse": ((1, 2, 2, 24), (2, 1, 1, 30), (3, 3, 2, 8)),
}
# pictures low enough to shoot over; everyone still has to walk around them
LOW = {"forest": {2}, "highway": {3}, "hospital": {1, 2, 3}, "graveyard": {1, 3}, "warehouse": {2}}


@dataclass
class Layout:
    interior: set[Cell]
    walls: set[Cell]  # compound walls only
    barricades: list[list[Cell]]
    props: list[tuple[int, int, int, int, int]]  # picture, column, row, width, height
    spawns: list[Cell]

    @property
    def solid(self) -> set[Cell]:
        return self.walls | {
            (x + i, y + j) for _, x, y, w, h in self.props for i in range(w) for j in range(h)
        }


def _inside(point: tuple, polygon: list) -> bool:
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) / (y2 - y1) * (x2 - x1):
            inside = not inside
    return inside


def _outline(rng: random.Random, cols: int, rows: int, scale: float) -> set[Cell]:
    """Cells inside a lopsided polygon: every side a different length and angle."""
    corners = rng.randint(7, 11)
    rx, ry = rng.uniform(13, 17) * scale, rng.uniform(9, 12) * scale
    polygon = []
    for i in range(corners):
        angle = math.tau * (i + rng.uniform(-0.3, 0.3)) / corners
        reach = rng.uniform(0.55, 1.1)
        polygon.append((cols // 2 + 0.5 + math.cos(angle) * rx * reach,
                        rows // 2 + 0.5 + math.sin(angle) * ry * reach))
    return {
        (x, y) for x in range(2, cols - 2) for y in range(2, rows - 2) if _inside((x + 0.5, y + 0.5), polygon)
    }


def _openings(interior: set[Cell], walls: set[Cell], rng: random.Random, extra: int) -> list[list[Cell]]:
    """Straight runs of 2 or 3 wall cells with inside on one face and outside on the other."""
    def outside(cell: Cell) -> bool:
        return cell not in interior and cell not in walls

    candidates = []
    for x, y in sorted(walls):
        for along, across in (((1, 0), (0, 1)), ((0, 1), (1, 0))):
            for length in (2, 3):
                run = [(x + along[0] * i, y + along[1] * i) for i in range(length)]
                for side in (1, -1):
                    if all(
                        c in walls
                        and (c[0] + across[0] * side, c[1] + across[1] * side) in interior
                        and outside((c[0] - across[0] * side, c[1] - across[1] * side))
                        for c in run
                    ):
                        candidates.append(run)
    rng.shuffle(candidates)
    wanted = rng.randint(7, 11) + extra
    chosen: list[list[Cell]] = []
    for run in candidates:
        if all(math.dist(run[0], other[0]) >= 6 for other in chosen):
            chosen.append(run)
            if len(chosen) == wanted:
                break
    return chosen


def _props(theme: str, walls: set[Cell], openings: set[Cell], rng: random.Random, cols: int, rows: int) -> list:
    """Cover for the compound, clear of its openings and of the middle."""
    keep_clear = {(x + i, y + j) for x, y in openings for i in range(-2, 3) for j in range(-2, 3)}
    keep_clear |= {(cols // 2 + i, rows // 2 + j) for i in range(-3, 4) for j in range(-3, 4)}
    return scatter_props(theme, set(walls) | keep_clear, rng, cols, rows, cols * rows / (COLS * ROWS))


def scatter_props(theme: str, taken: set[Cell], rng: random.Random, cols: int = COLS, rows: int = ROWS,
                  amount: float = 1.0) -> list:
    """Scatter cover, always leaving a free tile around it so nothing gets sealed off."""
    taken = set(taken)
    placed = []
    for picture, width, height, count in PROPS[theme]:
        count = round(count * amount)
        done = 0
        for _ in range(count * 20):
            if done == count:
                break
            x, y = rng.randrange(1, cols - width - 1), rng.randrange(1, rows - height - 1)
            around = {(x + i, y + j) for i in range(-1, width + 1) for j in range(-1, height + 1)}
            if around & taken:
                continue
            taken |= {(x + i, y + j) for i in range(width) for j in range(height)}
            placed.append((picture, x, y, width, height))
            done += 1
    return placed


def _spawns(interior: set[Cell], solid: set[Cell], cols: int, rows: int) -> list[Cell]:
    """Every open cell outside the compound that can reach the middle, out to the map edges."""
    reachable = flow_field((cols // 2, rows // 2), cols, rows, solid, {})
    return sorted(c for c in reachable if c not in interior and c not in solid)


def generate(theme: str, rng: random.Random, cols: int = COLS, rows: int = ROWS, scale: float = 1.0) -> Layout:
    """scale: how much wider and taller than usual the compound is."""
    while True:
        interior = _outline(rng, cols, rows, scale)
        walls = {
            (x + i, y + j) for x, y in interior for i in (-1, 0, 1) for j in (-1, 0, 1)
        } - interior
        barricades = _openings(interior, walls, rng, round((scale - 1) * 8))
        if len(barricades) < 6 or (cols // 2, rows // 2) not in interior:
            continue
        openings = {c for run in barricades for c in run}
        walls -= openings
        layout = Layout(interior, walls, barricades, _props(theme, walls | openings, openings, rng, cols, rows), [])
        layout.spawns = _spawns(interior | openings, layout.solid, cols, rows)
        if layout.spawns:
            return layout


class GameMap:
    def __init__(self, theme: str, seed: int | None = None, level: int | None = None) -> None:
        """level: None for survival, else the quest's difficulty, 0 to 2."""
        self.theme, self.level = theme, level
        rng = random.Random(seed)
        self.tile = TILE
        if level is None:
            self.layout, self.plan = generate(theme, rng), None
            self.cols, self.rows, start = COLS, ROWS, CENTRE
        else:
            from maps.quest_maps import build  # it builds on this module
            self.layout, self.plan = build(theme, level, rng)
            self.cols, self.rows, start = self.plan.cols, self.plan.rows, self.plan.start
        self.walls = self.layout.solid  # block walking
        self.tall = self.walls - {  # block bullets and sight
            (x + i, y + j) for n, x, y, w, h in self.layout.props if n in LOW[theme] for i in range(w) for j in range(h)
        }
        self.barricade_cells = self.layout.barricades
        self.start = self.centre(start)
        self.spawns = [self.centre(c) for c in self.layout.spawns]
        self._art: dict | None = None
        self._fitted: dict = {}  # prop pictures sized to their footprints
        self._chunks: OrderedDict = OrderedDict()
        # A quest map is too big to hold as one picture: it is painted a chunk at a time, as it is seen.
        self.background = None
        if self.cols * self.rows <= COLS * ROWS:
            step = round(TILE * config.ZOOM)
            self.background = self._paint(pygame.Rect(0, 0, self.cols * step, self.rows * step))

    def _pictures(self) -> dict:
        if self._art is None:
            ground = pygame.image.load(resource("backgrounds", f"{self.theme}.jpg")).convert()
            step = round(TILE * config.ZOOM)
            shadow = pygame.Surface((step, step), pygame.SRCALPHA)
            shadow.fill((0, 0, 0, 90))
            self._art = {
                # Mirror every other copy so the seams do not show.
                "ground": {(fx, fy): pygame.transform.flip(ground, fx, fy) for fx in (False, True) for fy in (False, True)},
                "wall": pygame.image.load(resource("tiles", f"wall_{self.theme}.png")).convert_alpha(),
                "shadow": shadow,
                "props": {n: pygame.image.load(resource("props", f"{self.theme}_{n}.png")).convert_alpha()
                          for n in (1, 2, 3)},
            }
        return self._art

    def _paint(self, area: pygame.Rect) -> pygame.Surface:
        """One rectangle of the map at screen scale. It never changes."""
        step = round(TILE * config.ZOOM)
        art = self._pictures()
        surface = pygame.Surface(area.size).convert()
        ground = art["ground"][False, False]
        gw, gh = ground.get_size()
        for i in range(area.left // gw, (area.right - 1) // gw + 1):
            for j in range(area.top // gh, (area.bottom - 1) // gh + 1):
                surface.blit(art["ground"][bool(i % 2), bool(j % 2)], (i * gw - area.left, j * gh - area.top))

        near = area.inflate(step * 8, step * 8)  # what can reach into this rectangle
        walls = sorted((x, y) for x in range(near.left // step, near.right // step)
                       for y in range(near.top // step, near.bottom // step) if (x, y) in self.layout.walls)
        for x, y in walls:
            surface.blit(art["shadow"], (x * step + 10 - area.left, y * step + 13 - area.top))
        for x, y in walls:
            surface.blit(art["wall"], (x * step - area.left, y * step - area.top))

        for picture, x, y, width, height in self.layout.props:
            rect = pygame.Rect(x * step, y * step, width * step, height * step)
            if rect.colliderect(near):
                self._draw_prop(surface, picture, rect.move(-area.left, -area.top))
        return surface

    def draw(self, screen: pygame.Surface, corner: tuple) -> None:
        """Put the ground on screen; corner is where the screen's top left falls on the map."""
        left, top = corner
        if self.background is not None:
            screen.blit(self.background, (0, 0), pygame.Rect(corner, screen.get_size()))
            return
        wide, tall = screen.get_size()
        seen = [(i, j) for i in range(left // CHUNK, (left + wide - 1) // CHUNK + 1)
                for j in range(top // CHUNK, (top + tall - 1) // CHUNK + 1)]
        missing = [key for key in seen if key not in self._chunks]
        if not missing:  # nothing urgent: paint one of the neighbours before it is needed
            missing = [(i, j) for i in range(left // CHUNK - 1, (left + wide) // CHUNK + 2)
                       for j in range(top // CHUNK - 1, (top + tall) // CHUNK + 2)
                       if (i, j) not in self._chunks and i >= 0 and j >= 0][:1]
        for key in missing:
            self._chunks[key] = self._paint(pygame.Rect(key[0] * CHUNK, key[1] * CHUNK, CHUNK, CHUNK))
        for key in seen:
            self._chunks.move_to_end(key)
            screen.blit(self._chunks[key], (key[0] * CHUNK - left, key[1] * CHUNK - top))
        while len(self._chunks) > CHUNKS_KEPT:
            self._chunks.popitem(last=False)

    def _draw_prop(self, surface: pygame.Surface, picture: int, rect: pygame.Rect) -> None:
        """Fit the picture to its footprint, turning it if the footprint is the other way round."""
        low = picture in LOW[self.theme]
        fitted = self._fitted.get((picture, rect.size))
        if fitted is None:  # scaling is the slow part, and there are only a handful of sizes
            image = self._pictures()["props"][picture]
            if (rect.width > rect.height * 1.2 and image.get_height() > image.get_width()) or (
                rect.height > rect.width * 1.2 and image.get_width() > image.get_height()
            ):
                image = pygame.transform.rotate(image, 90)
            scale = min(rect.width / image.get_width(), rect.height / image.get_height()) * 1.2
            image = pygame.transform.smoothscale_by(image, scale)
            shadow = pygame.mask.from_surface(image).to_surface(setcolor=(0, 0, 0, 90), unsetcolor=(0, 0, 0, 0))
            fitted = self._fitted[picture, rect.size] = (image, shadow)
        image, shadow = fitted
        # a short shadow says "low enough to shoot over"
        drop = (3, 4) if low else (10, 13)
        surface.blit(shadow, shadow.get_rect(center=(rect.centerx + drop[0], rect.centery + drop[1])))
        surface.blit(image, image.get_rect(center=rect.center))

    def cell_of(self, pos: Vector2) -> Cell:
        """Cell containing pos, clamped to the map."""
        return (
            min(max(int(pos.x // self.tile), 0), self.cols - 1),
            min(max(int(pos.y // self.tile), 0), self.rows - 1),
        )

    def centre(self, cell: Cell) -> Vector2:
        return Vector2((cell[0] + 0.5) * self.tile, (cell[1] + 0.5) * self.tile)
