"""Load a Tiled map.

Needs: tile layers "ground" and "walls" (any tile in "walls" is solid), object layer "barricades"
(rectangles snapped to tiles) and object layer "markers" (points named "player" or "spawn").
"""

from pathlib import Path

import pygame
from pygame import Vector2
from pytmx.util_pygame import load_pygame

from utils.resource_paths import ROOT

Cell = tuple[int, int]


class GameMap:
    def __init__(self, name: str) -> None:
        tmx = load_pygame(str(Path(ROOT, "maps", "map_data", name)))
        self.tile: int = tmx.tilewidth
        self.cols: int = tmx.width
        self.rows: int = tmx.height

        # Tiles never change, so render them once.
        self.background = pygame.Surface((self.cols * self.tile, self.rows * self.tile))
        for layer_name in ("ground", "walls"):
            for x, y, image in tmx.get_layer_by_name(layer_name).tiles():
                self.background.blit(image, (x * self.tile, y * self.tile))

        data = tmx.get_layer_by_name("walls").data
        self.walls: set[Cell] = {(x, y) for y in range(self.rows) for x in range(self.cols) if data[y][x]}

        self.barricade_cells: list[list[Cell]] = []
        for rect in tmx.get_layer_by_name("barricades"):
            xs = range(int(rect.x // self.tile), int((rect.x + rect.width) // self.tile))
            ys = range(int(rect.y // self.tile), int((rect.y + rect.height) // self.tile))
            self.barricade_cells.append([(x, y) for x in xs for y in ys])

        markers = tmx.get_layer_by_name("markers")
        self.spawns = [Vector2(o.x, o.y) for o in markers if o.name == "spawn"]
        start = next((Vector2(o.x, o.y) for o in markers if o.name == "player"), None)
        if start is None or not self.spawns or not all(self.barricade_cells):
            raise ValueError(f"{name}: needs a player marker, spawn markers and tile-sized barricades")
        self.start = start

    def cell_of(self, pos: Vector2) -> Cell:
        """Cell containing pos, clamped to the map."""
        return (
            min(max(int(pos.x // self.tile), 0), self.cols - 1),
            min(max(int(pos.y // self.tile), 0), self.rows - 1),
        )

    def centre(self, cell: Cell) -> Vector2:
        return Vector2((cell[0] + 0.5) * self.tile, (cell[1] + 0.5) * self.tile)
