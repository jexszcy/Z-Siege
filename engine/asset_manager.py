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


@cache
def _trimmed(name: str, size: int, row: int, col: int) -> tuple[pygame.Surface, float, float]:
    """A frame without its see-through border, and where its middle sits from the cell's middle."""
    frame = sheet(name, size)[row][col]
    box = frame.get_bounding_rect()
    return frame.subsurface(box), box.x + box.w / 2 - size / 2, box.y + box.h / 2 - size / 2


@lru_cache(maxsize=1000)
def rotated(name: str, size: int, row: int, col: int, degrees: int) -> tuple[pygame.Surface, int, int]:
    """A sheet frame turned clockwise on screen, and where to put its corner from the middle.
    Callers quantize degrees so this caches well.

    Only the picture is turned and blitted: the see-through border around a frame cost several
    times as much as the picture itself, and a crowd turns new frames every refresh.
    """
    part, dx, dy = _trimmed(name, size, row, col)
    turned = pygame.transform.rotate(part, -degrees)
    middle = pygame.Vector2(dx, dy).rotate(degrees)
    return turned, round(middle.x - turned.get_width() / 2), round(middle.y - turned.get_height() / 2)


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
