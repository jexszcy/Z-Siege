"""Load each asset once. Call only after the display mode is set."""

import json
from functools import cache, lru_cache

import pygame

from utils.resource_paths import resource


@cache
def image(name: str) -> pygame.Surface:
    return pygame.image.load(resource(name)).convert_alpha()


@cache
def sheet(name: str, size: int) -> list[list[pygame.Surface]]:
    """Slice a sprite sheet into rows of square frames."""
    full = image(name)
    cols, rows = full.get_width() // size, full.get_height() // size
    return [
        [full.subsurface((col * size, row * size, size, size)) for col in range(cols)]
        for row in range(rows)
    ]


@lru_cache(maxsize=500)
def rotated(name: str, size: int, row: int, col: int, degrees: int) -> pygame.Surface:
    """A sheet frame turned clockwise on screen. Callers quantize degrees so this caches well."""
    return pygame.transform.rotate(sheet(name, size)[row][col], -degrees)


FACES = {"body": "BarlowCondensed-SemiBold.ttf", "title": "BlackOpsOne-Regular.ttf"}


@cache
def font(size: int, face: str = "body") -> pygame.font.Font:
    return pygame.font.Font(resource("fonts", FACES[face]), size)


@cache
def icon(name: str, width: int, height: int) -> pygame.Surface:
    """A shop picture scaled to fit inside width x height."""
    full = image(f"icons/{name}.png")
    scale = min(width / full.get_width(), height / full.get_height())
    return pygame.transform.smoothscale_by(full, scale)


@cache
def meta(name: str) -> dict:
    """Sizes written by tools/build_art.py."""
    return json.loads(resource(name).read_text())
