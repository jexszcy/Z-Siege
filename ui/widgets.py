"""The one visual system for every screen: scavenged steel plates, bone lettering, amber prices."""

import math
from functools import lru_cache

import pygame

import config
from engine import asset_manager as assets

INK = (15, 13, 10)
PANEL = (30, 27, 21)
RAISED = (44, 40, 31)
EDGE = (92, 83, 62)
BONE = (232, 222, 196)
DIM = (170, 160, 138)
BLOOD = (192, 57, 43)
ALERT = (240, 108, 88)  # blood red lightened until small text reads on a plate
AMBER = (238, 170, 66)
SICK = (150, 198, 80)
ARMOR = (112, 164, 206)

DOUBLE_CLICK_MS = 400


class Clicks:
    """Everything that costs something is bought with a double click, so a stray click spends nothing."""

    def __init__(self) -> None:
        self._last = (None, -10_000)

    def twice(self, what: object, now: int) -> bool:
        last, when = self._last
        double = what == last and now - when <= DOUBLE_CLICK_MS
        self._last = (None, now) if double else (what, now)  # a triple click must not buy twice
        return double


@lru_cache(maxsize=512)
def render(message: str, size: int, color: tuple, face: str = "body") -> pygame.Surface:
    return assets.font(size, face).render(message, True, color)


def draw_text(screen: pygame.Surface, message: str, size: int, pos: tuple, color: tuple = BONE,
              anchor: str = "center", face: str = "body") -> pygame.Rect:
    """anchor is any pygame.Rect attribute: "center", "topleft", "midright", ..."""
    surface = render(message, size, color, face)
    return screen.blit(surface, surface.get_rect(**{anchor: (round(pos[0]), round(pos[1]))}))


@lru_cache(maxsize=256)
def _plate(width: int, height: int, fill: tuple, edge: tuple, thickness: int, cut: int) -> pygame.Surface:
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    w, h = width - 1, height - 1
    points = [(cut, 0), (w - cut, 0), (w, cut), (w, h - cut), (w - cut, h), (cut, h), (0, h - cut), (0, cut)]
    pygame.draw.polygon(surface, fill, points)
    pygame.draw.polygon(surface, edge, points, thickness)
    return surface


def plate(screen: pygame.Surface, rect: pygame.Rect, fill: tuple = PANEL, edge: tuple = EDGE,
          thickness: int = 2, cut: int = 10) -> None:
    """A chamfered plate. fill may carry an alpha value."""
    screen.blit(_plate(rect.width, rect.height, fill, edge, thickness, cut), rect)


def button(screen: pygame.Surface, rect: pygame.Rect, label: str, style: str = "primary",
           mouse: tuple | None = None) -> None:
    """style: primary, plain, danger or off."""
    hover = style != "off" and mouse is not None and rect.collidepoint(mouse)
    fill, edge, text = {
        "primary": ((216, 148, 46), (255, 214, 140), INK),
        "plain": (RAISED, EDGE, BONE),
        "danger": (BLOOD, (255, 150, 130), (255, 240, 232)),
        "off": (PANEL, (64, 58, 46), DIM),
    }[style]
    if hover:
        fill = tuple(min(255, c + 22) for c in fill)
        edge = BONE
    plate(screen, rect, fill, edge, 2, 8)
    draw_text(screen, label, 26, rect.center, text)


def draw_bar(screen: pygame.Surface, rect: tuple, fraction: float, color: tuple) -> None:
    x, y, w, h = rect
    pygame.draw.rect(screen, INK, (x - 2, y - 2, w + 4, h + 4))
    pygame.draw.rect(screen, color, (x, y, round(w * min(1.0, max(0.0, fraction))), h))


@lru_cache(maxsize=8)
def _layer(size: tuple, color: tuple) -> pygame.Surface:
    layer = pygame.Surface(size).convert()
    layer.fill(color)
    return layer


def shade(screen: pygame.Surface, alpha: int, color: tuple = (0, 0, 0)) -> None:
    layer = _layer(screen.get_size(), color)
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
        second = i < filled - config.MAX_STARS  # the second set paints over the first
        pygame.draw.polygon(screen, ALERT if second else AMBER if i < filled else (86, 78, 60), points)


@lru_cache(maxsize=256)  # screens ask every frame, and measuring text is slow
def wrap(message: str, width: int, size: int) -> tuple[str, ...]:
    lines, line = [], ""
    for word in message.split():
        candidate = f"{line} {word}".strip()
        if assets.font(size).size(candidate)[0] > width and line:
            lines.append(line)
            line = word
        else:
            line = candidate
    return (*lines, line)
