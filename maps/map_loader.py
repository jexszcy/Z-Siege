"""Load a Tiled map. The file name is the theme and picks its art.

Needs: tile layer "walls" (any tile is solid), object layer "barricades" (rectangles snapped to
tiles), object layer "props" (solid rectangles named 1, 2 or 3 for the picture) and object layer
"markers" (points named "player" or "spawn").
"""

from pathlib import Path

import pygame
from pygame import Vector2
from pytmx.util_pygame import load_pygame

from utils.resource_paths import ROOT, resource

Cell = tuple[int, int]


class GameMap:
    def __init__(self, theme: str) -> None:
        self.theme = theme
        tmx = load_pygame(str(Path(ROOT, "maps", "map_data", f"{theme}.tmx")))
        self.tile: int = tmx.tilewidth
        self.cols: int = tmx.width
        self.rows: int = tmx.height
        size = (self.cols * self.tile, self.rows * self.tile)

        layer = tmx.get_layer_by_name("walls")
        self.walls: set[Cell] = {(x, y) for y in range(self.rows) for x in range(self.cols) if layer.data[y][x]}

        # Nothing here ever changes, so render it once.
        ground = pygame.image.load(resource("backgrounds", f"{theme}.jpg")).convert()
        self.background = pygame.transform.smoothscale(ground, size)
        shadow = pygame.Surface((self.tile, self.tile), pygame.SRCALPHA)
        shadow.fill((0, 0, 0, 90))
        for x, y in self.walls:
            self.background.blit(shadow, (x * self.tile + 7, y * self.tile + 9))
        for x, y, image in layer.tiles():
            self.background.blit(image, (x * self.tile, y * self.tile))

        for prop in tmx.get_layer_by_name("props"):
            self.walls.update(self._cells(prop))
            self._draw_prop(prop, pygame.image.load(resource("props", f"{theme}_{prop.name}.png")).convert_alpha())

        self.barricade_cells = [self._cells(rect) for rect in tmx.get_layer_by_name("barricades")]

        markers = tmx.get_layer_by_name("markers")
        self.spawns = [Vector2(o.x, o.y) for o in markers if o.name == "spawn"]
        start = next((Vector2(o.x, o.y) for o in markers if o.name == "player"), None)
        if start is None or not self.spawns or not all(self.barricade_cells):
            raise ValueError(f"{theme}: needs a player marker, spawn markers and tile-sized barricades")
        self.start = start

    def _cells(self, rect) -> list[Cell]:
        xs = range(int(rect.x // self.tile), int((rect.x + rect.width) // self.tile))
        ys = range(int(rect.y // self.tile), int((rect.y + rect.height) // self.tile))
        return [(x, y) for x in xs for y in ys]

    def _draw_prop(self, rect, image: pygame.Surface) -> None:
        """Fit the picture to its footprint, turning it if the footprint is the other way round."""
        if (rect.width > rect.height * 1.2 and image.get_height() > image.get_width()) or (
            rect.height > rect.width * 1.2 and image.get_width() > image.get_height()
        ):
            image = pygame.transform.rotate(image, 90)
        scale = min(rect.width / image.get_width(), rect.height / image.get_height()) * 1.2
        image = pygame.transform.smoothscale_by(image, scale)
        centre = (rect.x + rect.width / 2, rect.y + rect.height / 2)
        shadow = pygame.mask.from_surface(image).to_surface(setcolor=(0, 0, 0, 90), unsetcolor=(0, 0, 0, 0))
        self.background.blit(shadow, shadow.get_rect(center=(centre[0] + 7, centre[1] + 9)))
        self.background.blit(image, image.get_rect(center=centre))

    def cell_of(self, pos: Vector2) -> Cell:
        """Cell containing pos, clamped to the map."""
        return (
            min(max(int(pos.x // self.tile), 0), self.cols - 1),
            min(max(int(pos.y // self.tile), 0), self.rows - 1),
        )

    def centre(self, cell: Cell) -> Vector2:
        return Vector2((cell[0] + 0.5) * self.tile, (cell[1] + 0.5) * self.tile)
