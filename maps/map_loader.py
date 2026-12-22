"""Load a Tiled map. Needs: layers "ground" and "decor", object layer "path" with a polyline."""

from pathlib import Path

import pygame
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
        for layer_name in ("ground", "decor"):
            for x, y, image in tmx.get_layer_by_name(layer_name).tiles():
                self.background.blit(image, (x * self.tile, y * self.tile))

        ground = tmx.layers.index(tmx.get_layer_by_name("ground"))
        decor = tmx.get_layer_by_name("decor").data
        self.buildable: set[Cell] = {
            (x, y)
            for x in range(self.cols)
            for y in range(self.rows)
            if not decor[y][x] and (tmx.get_tile_properties(x, y, ground) or {}).get("buildable")
        }

        points = next((o.points for o in tmx.get_layer_by_name("path") if hasattr(o, "points")), ())
        if len(points) < 2:
            raise ValueError(f'{name}: object layer "path" needs a polyline')
        self.waypoints = [pygame.Vector2(p[0], p[1]) for p in points]

    def cell_at(self, pos: tuple[float, float]) -> Cell | None:
        x, y = int(pos[0] // self.tile), int(pos[1] // self.tile)
        return (x, y) if 0 <= x < self.cols and 0 <= y < self.rows else None
