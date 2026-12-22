"""A new irregular compound every game: random outline, barricade openings, cover and spawns.

generate() is pure data so it can be tested; GameMap adds the painted surface.
"""

import math
import random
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


def _outline(rng: random.Random) -> set[Cell]:
    """Cells inside a lopsided polygon: every side a different length and angle."""
    corners = rng.randint(7, 11)
    rx, ry = rng.uniform(13, 17), rng.uniform(9, 12)
    polygon = []
    for i in range(corners):
        angle = math.tau * (i + rng.uniform(-0.3, 0.3)) / corners
        reach = rng.uniform(0.55, 1.1)
        polygon.append((CENTRE[0] + 0.5 + math.cos(angle) * rx * reach,
                        CENTRE[1] + 0.5 + math.sin(angle) * ry * reach))
    return {
        (x, y) for x in range(2, COLS - 2) for y in range(2, ROWS - 2) if _inside((x + 0.5, y + 0.5), polygon)
    }


def _openings(interior: set[Cell], walls: set[Cell], rng: random.Random) -> list[list[Cell]]:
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
    wanted = rng.randint(7, 11)
    chosen: list[list[Cell]] = []
    for run in candidates:
        if all(math.dist(run[0], other[0]) >= 6 for other in chosen):
            chosen.append(run)
            if len(chosen) == wanted:
                break
    return chosen


def _props(theme: str, walls: set[Cell], openings: set[Cell], rng: random.Random) -> list:
    """Scatter cover, always leaving a free tile around it so nothing gets sealed off."""
    keep_clear = {(x + i, y + j) for x, y in openings for i in range(-2, 3) for j in range(-2, 3)}
    keep_clear |= {(CENTRE[0] + i, CENTRE[1] + j) for i in range(-3, 4) for j in range(-3, 4)}
    taken = set(walls) | keep_clear
    placed = []
    for picture, width, height, count in PROPS[theme]:
        done = 0
        for _ in range(count * 20):
            if done == count:
                break
            x, y = rng.randrange(1, COLS - width - 1), rng.randrange(1, ROWS - height - 1)
            around = {(x + i, y + j) for i in range(-1, width + 1) for j in range(-1, height + 1)}
            if around & taken:
                continue
            taken |= {(x + i, y + j) for i in range(width) for j in range(height)}
            placed.append((picture, x, y, width, height))
            done += 1
    return placed


def _spawns(interior: set[Cell], solid: set[Cell]) -> list[Cell]:
    """Every open cell outside the compound that can reach the middle, out to the map edges."""
    reachable = flow_field(CENTRE, COLS, ROWS, solid, {})
    return sorted(c for c in reachable if c not in interior and c not in solid)


def generate(theme: str, rng: random.Random) -> Layout:
    while True:
        interior = _outline(rng)
        walls = {
            (x + i, y + j) for x, y in interior for i in (-1, 0, 1) for j in (-1, 0, 1)
        } - interior
        barricades = _openings(interior, walls, rng)
        if len(barricades) < 6 or CENTRE not in interior:
            continue
        openings = {c for run in barricades for c in run}
        walls -= openings
        layout = Layout(interior, walls, barricades, _props(theme, walls | openings, openings, rng), [])
        layout.spawns = _spawns(interior | openings, layout.solid)
        if layout.spawns:
            return layout


class GameMap:
    def __init__(self, theme: str, seed: int | None = None) -> None:
        self.theme = theme
        self.layout = generate(theme, random.Random(seed))
        self.tile = TILE
        self.cols, self.rows = COLS, ROWS
        self.walls = self.layout.solid  # block walking
        self.tall = self.walls - {  # block bullets and sight
            (x + i, y + j) for n, x, y, w, h in self.layout.props if n in LOW[theme] for i in range(w) for j in range(h)
        }
        self.barricade_cells = self.layout.barricades
        self.start = self.centre(CENTRE)
        self.spawns = [self.centre(c) for c in self.layout.spawns]
        self.background = self._paint()

    def _paint(self) -> pygame.Surface:
        """The whole map at screen scale. It never changes, so it is rendered once."""
        zoom = config.ZOOM
        step = round(TILE * zoom)
        surface = pygame.Surface((COLS * step, ROWS * step)).convert()
        ground = pygame.image.load(resource("backgrounds", f"{self.theme}.jpg")).convert()
        # Mirror every other copy so the seams do not show.
        flips = {(fx, fy): pygame.transform.flip(ground, fx, fy) for fx in (False, True) for fy in (False, True)}
        for i, x in enumerate(range(0, surface.get_width(), ground.get_width())):
            for j, y in enumerate(range(0, surface.get_height(), ground.get_height())):
                surface.blit(flips[bool(i % 2), bool(j % 2)], (x, y))

        wall = pygame.image.load(resource("tiles", f"wall_{self.theme}.png")).convert_alpha()
        shadow = pygame.Surface((step, step), pygame.SRCALPHA)
        shadow.fill((0, 0, 0, 90))
        for x, y in self.layout.walls:
            surface.blit(shadow, (x * step + 10, y * step + 13))
        for x, y in self.layout.walls:
            surface.blit(wall, (x * step, y * step))

        images = {n: pygame.image.load(resource("props", f"{self.theme}_{n}.png")).convert_alpha() for n in (1, 2, 3)}
        for picture, x, y, width, height in self.layout.props:
            self._draw_prop(surface, images[picture], pygame.Rect(x * step, y * step, width * step, height * step),
                            picture in LOW[self.theme])
        return surface

    @staticmethod
    def _draw_prop(surface: pygame.Surface, image: pygame.Surface, rect: pygame.Rect, low: bool) -> None:
        """Fit the picture to its footprint, turning it if the footprint is the other way round."""
        if (rect.width > rect.height * 1.2 and image.get_height() > image.get_width()) or (
            rect.height > rect.width * 1.2 and image.get_width() > image.get_height()
        ):
            image = pygame.transform.rotate(image, 90)
        scale = min(rect.width / image.get_width(), rect.height / image.get_height()) * 1.2
        image = pygame.transform.smoothscale_by(image, scale)
        shadow = pygame.mask.from_surface(image).to_surface(setcolor=(0, 0, 0, 90), unsetcolor=(0, 0, 0, 0))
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
