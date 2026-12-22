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


@lru_cache(maxsize=900)
def rotated(name: str, size: int, row: int, col: int, degrees: int) -> pygame.Surface:
    """A sheet frame turned clockwise on screen. Callers quantize degrees so this caches well."""
    return pygame.transform.rotate(sheet(name, size)[row][col], -degrees)


@cache
def font(size: int) -> pygame.font.Font:
    return pygame.font.Font(None, size)


@cache
def meta(name: str) -> dict:
    """Sizes written by tools/build_art.py."""
    return json.loads(resource(name).read_text())
