import math
from functools import lru_cache

import pygame

import config
from engine import asset_manager as assets

WHITE = (235, 235, 225)
DIM = (150, 154, 160)
GOLD = (245, 200, 80)
RED = (230, 80, 70)
GREEN = (110, 210, 110)
PANEL = (22, 26, 34)


@lru_cache(maxsize=256)
def render(message: str, size: int, color: tuple) -> pygame.Surface:
    return assets.font(size).render(message, True, color)


def draw_text(screen: pygame.Surface, message: str, size: int, pos: tuple, color: tuple = WHITE,
              anchor: str = "center") -> None:
    """anchor is any pygame.Rect attribute: "center", "topleft", "bottomright", ..."""
    surface = render(message, size, color)
    screen.blit(surface, surface.get_rect(**{anchor: pos}))


def draw_bar(screen: pygame.Surface, rect: tuple, fraction: float, color: tuple) -> None:
    x, y, w, h = rect
    pygame.draw.rect(screen, (12, 12, 16), (x - 2, y - 2, w + 4, h + 4))
    pygame.draw.rect(screen, color, (x, y, round(w * min(1.0, max(0.0, fraction))), h))


def shade(screen: pygame.Surface, alpha: int, color: tuple = (0, 0, 0)) -> None:
    layer = pygame.Surface(screen.get_size())
    layer.fill(color)
    layer.set_alpha(alpha)
    screen.blit(layer, (0, 0))


def draw_stars(screen: pygame.Surface, left: float, middle: float, filled: int, size: float = 8) -> None:
    """A gun's star rating, drawn so it does not depend on a font having the glyph."""
    for i in range(config.MAX_STARS):
        cx = left + size + i * size * 2.3
        points = [
            (cx + math.sin(k * math.pi / 5) * (size if k % 2 == 0 else size * 0.45),
             middle - math.cos(k * math.pi / 5) * (size if k % 2 == 0 else size * 0.45))
            for k in range(10)
        ]
        pygame.draw.polygon(screen, GOLD if i < filled else (70, 72, 80), points)
