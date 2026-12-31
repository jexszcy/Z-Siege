"""Life in the scenery: burning wrecks, rising dead, fireflies, sparks. Decoration only.

Every effect is a pure function of the clock and its own phase, so there is no particle state.
"""

import math
import random
from functools import cache

import pygame
from pygame import Vector2

import config
from engine import asset_manager as assets
from maps.generator import CENTRE, TILE, GameMap
from ui.camera import Camera


@cache
def _light(radius: int, colour: tuple) -> pygame.Surface:
    """Soft light, meant to be added onto the scene."""
    surface = pygame.Surface((radius * 2, radius * 2))
    for r in range(radius, 0, -3):
        k = (1 - r / radius) ** 1.5
        pygame.draw.circle(surface, [int(c * k) for c in colour], (radius, radius), r)
    return surface


@cache
def _puff(radius: int, colour: tuple, alpha: int) -> pygame.Surface:
    """A soft see-through cloud."""
    surface = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    for i in range(5):
        pygame.draw.circle(surface, (*colour, alpha * (i + 1) // 5), (radius, radius), radius * (5 - i) // 5)
    return surface


@cache
def _frame(sheet: str, index: int, size: int) -> pygame.Surface:
    frames = assets.image(f"sprites/{sheet}.png")
    cell = frames.get_height()
    index %= frames.get_width() // cell
    return pygame.transform.smoothscale(frames.subsurface((index * cell, 0, cell, cell)), (size, size))


def _shine(screen: pygame.Surface, pos: Vector2, radius: int, colour: tuple) -> None:
    light = _light(radius, colour)
    screen.blit(light, light.get_rect(center=pos), special_flags=pygame.BLEND_ADD)


def _cloud(screen: pygame.Surface, pos: Vector2, radius: float, colour: tuple, alpha: float) -> None:
    if alpha >= 8:
        cloud = _puff(max(4, int(radius) // 4 * 4), colour, int(alpha) // 8 * 8)
        screen.blit(cloud, cloud.get_rect(center=pos))


# -- the effects: (screen, position, seconds, phase 0..1) ---------------

def fire(screen, pos, t, p):
    _shine(screen, pos, 90, (int(110 + 30 * math.sin(t * 9 + p * 20)), 62, 18))
    for i, (dx, dy, size) in enumerate(((0, 0, 66), (-24, 10, 42), (22, 12, 46))):
        image = _frame("fire", int(t * 18 + p * 12 + i * 4), size)
        screen.blit(image, image.get_rect(midbottom=(pos.x + dx, pos.y + dy + size * 0.35)))
    for i in range(5):  # smoke leaning downwind
        k = (t * 0.3 + p + i / 5) % 1
        _cloud(screen, pos + Vector2(k * 70 + math.sin(t + i) * 8, -20 - k * 110), 12 + k * 30, (80, 74, 72),
               150 * (1 - k))
    for i in range(6):  # embers
        k = (t * 0.7 + p * 3 + i * 0.37) % 1
        ember = pos + Vector2(math.sin(t * 2 + i * 2.1) * 22, -k * 90)
        pygame.draw.circle(screen, (255, 170 - int(k * 90), 40), ember, max(1, round(3 * (1 - k))))


def wreck(screen, pos, t, p):
    """A car going up: the engine end roars, the cabin catches."""
    _shine(screen, pos + Vector2(-50, 0), 140, (int(100 + 34 * math.sin(t * 8 + p * 20)), 52, 14))
    for i, (dx, dy, size) in enumerate(((-66, 4, 104), (-38, -16, 68), (-30, 24, 60), (26, -2, 76), (52, 12, 46))):
        image = _frame("fire", int(t * 18 + p * 12 + i * 4), size)
        screen.blit(image, image.get_rect(midbottom=(pos.x + dx, pos.y + dy + size * 0.35)))
    for i in range(7):  # a tall dirty column
        k = (t * 0.28 + p + i / 7) % 1
        _cloud(screen, pos + Vector2(-50 + k * 120 + math.sin(t + i) * 10, -30 - k * 170), 18 + k * 46, (78, 72, 70),
               185 * (1 - k))
    for i in range(10):
        k = (t * 0.7 + p * 3 + i * 0.37) % 1
        ember = pos + Vector2(-50 + math.sin(t * 2 + i * 2.1) * 40, -k * 140)
        pygame.draw.circle(screen, (255, 170 - int(k * 90), 40), ember, max(1, round(4 * (1 - k))))


def siren(screen, pos, t, p):
    red = int(t * 2.6 + p * 2) % 2
    for side, colour, lit in ((-10, (190, 20, 20), red), (10, (20, 50, 200), not red)):
        if lit:
            _shine(screen, pos + Vector2(side, 0), 66, colour)
            pygame.draw.circle(screen, [min(255, c + 60) for c in colour], pos + Vector2(side, 0), 6)


def litter(screen, pos, t, p):
    k = (t * 0.11 + p) % 1
    at = pos + Vector2(k * 420 - 210, math.sin(t * 2.3 + p * 12) * 16 + k * 30)
    turn = t * 4 + p * 9
    wide, tall = Vector2(9, 0).rotate_rad(turn), Vector2(0, 6 * abs(math.sin(turn * 0.7)) + 1).rotate_rad(turn)
    pygame.draw.polygon(screen, (188, 180, 160), [at + wide + tall, at - wide + tall, at - wide - tall, at + wide - tall])


def leaf(screen, pos, t, p):
    k = (t * 0.14 + p) % 1
    at = pos + Vector2(math.sin(t * 1.6 + p * 11) * 34 + k * 70, k * 150 - 75)
    size = 9 * math.sin(math.pi * k) + 1
    along = Vector2(size, 0).rotate_rad(t * 2 + p * 7)
    across = Vector2(-along.y, along.x) * (0.25 + 0.3 * abs(math.sin(t * 3 + p)))
    colour = ((150, 116, 42), (108, 132, 50), (158, 78, 34))[int(p * 30) % 3]
    pygame.draw.polygon(screen, colour, [at + along, at + across, at - along, at - across])


def firefly(screen, pos, t, p):
    at = pos + Vector2(math.sin(t * 0.7 + p * 20) * 42, math.cos(t * 0.9 + p * 33) * 28)
    glow = math.sin(t * 2.2 + p * 40)
    if glow > -0.3:
        _shine(screen, at, 18, (90, 130, 30))
        pygame.draw.circle(screen, (225, 255, 130), at, 2 if glow < 0.4 else 3)


def wisp(screen, pos, t, p):
    at = pos + Vector2(math.sin(t * 0.5 + p * 17) * 60, math.cos(t * 0.8 + p * 29) * 30)
    for i in range(3):
        _shine(screen, at - Vector2(math.cos(t * 0.5 + p * 17) * i * 9, -i * 3), 30 - i * 7, (30, 150, 110))
    pygame.draw.circle(screen, (200, 255, 230), at, 4)


def fog(screen, pos, t, p):
    k = (t * 0.035 + p) % 1
    at = pos + Vector2(k * 520 - 260, math.sin(t * 0.4 + p * 8) * 14)
    for i in range(3):
        _cloud(screen, at + Vector2(i * 62 - 62, (i % 2) * 22), 70 - i * 6, (150, 168, 190), 56 * math.sin(math.pi * k))


def grave(screen, pos, t, p):
    """Someone digs their way up, gives up, and slides back."""
    k = (t / 8 + p) % 1
    out = max(0.0, min(1.0, (k - 0.3) / 0.3, (0.95 - k) / 0.15))  # up, a while at the top, back down
    frame = round(out * 11)
    shake = math.sin(t * 30) * 1.5 if 0.3 < k < 0.6 else 0.0
    image = _frame("grave", frame, 104)
    screen.blit(image, image.get_rect(center=(pos.x + shake, pos.y)))


def lamp(screen, pos, t, p):
    stutter = math.sin(t * 17 + p * 11) * math.sin(t * 2.7 + p * 30)
    if stutter < 0.45:
        level = 1.0 if stutter < 0.2 else 0.45
        _shine(screen, pos, 150, (int(62 * level), int(70 * level), int(56 * level)))


def sparks(screen, pos, t, p):
    pygame.draw.line(screen, (20, 20, 22), pos + Vector2(-26, -12), pos, 4)
    k = (t * 0.6 + p) % 1
    if k < 0.18:
        _shine(screen, pos, 56, (80, 130, 200))
        rng = random.Random(int(t * 14) + int(p * 1000))
        for _ in range(7):
            away = Vector2(rng.uniform(8, 30), 0).rotate(rng.uniform(0, 360))
            pygame.draw.line(screen, (190, 230, 255), pos + away * 0.3, pos + away, 2)


def drip(screen, pos, t, p):
    pygame.draw.ellipse(screen, (70, 14, 18), (pos.x - 17, pos.y - 10, 34, 20))
    k = (t * 0.7 + p) % 1
    if k < 0.45:  # falling
        pygame.draw.circle(screen, (170, 30, 36), pos - Vector2(0, 60 * (1 - (k / 0.45) ** 2)), 3)
    else:
        ring = (k - 0.45) / 0.55
        wide, tall = 8 + ring * 34, 5 + ring * 20
        pygame.draw.ellipse(screen, (170, 40, 46), (pos.x - wide / 2, pos.y - tall / 2, wide, tall), 2 if ring < 0.5 else 1)


def bubbles(screen, pos, t, p):
    _shine(screen, pos, 54, (30, int(100 + 25 * math.sin(t * 2 + p * 9)), 14))
    for i in range(5):
        k = (t * 0.8 + p + i * 0.21) % 1
        at = pos + Vector2(math.sin(i * 2.4 + p * 6) * 20, math.cos(i * 1.7) * 14 - k * 10)
        pygame.draw.circle(screen, (150, 245, 80), at, 2 + k * 6, 2 if k < 0.85 else 1)


def beacon(screen, pos, t, p):
    turn = Vector2(1, 0).rotate_rad(t * 4 + p * 6)
    for reach in (20, 40, 60):
        _shine(screen, pos + turn * reach, 16 + reach // 3, (110, 72, 6))
    pygame.draw.circle(screen, (255, 190, 40), pos, 7)
    pygame.draw.circle(screen, (255, 240, 180), pos + turn * 3, 3)


def steam(screen, pos, t, p):
    pygame.draw.rect(screen, (30, 32, 34), (pos.x - 16, pos.y - 9, 32, 18), border_radius=4)
    for x in (-8, 0, 8):
        pygame.draw.line(screen, (90, 94, 96), (pos.x + x, pos.y - 6), (pos.x + x, pos.y + 6), 3)
    burst = (t * 0.22 + p) % 1
    if burst < 0.55:
        for i in range(6):
            k = (t * 1.1 + i / 6) % 1
            _cloud(screen, pos + Vector2(math.sin(i * 3 + t * 2) * 10 * k, -k * 96), 8 + k * 26, (205, 214, 214),
                   120 * (1 - k) * math.sin(math.pi * burst / 0.55))


# theme: (effect, on which picture, share of them) and (effect, spacing in tiles, layer)
ON_PROPS = {
    "highway": ((wreck, 1, 0.5), (siren, 2, 1.0), (fire, 3, 0.3)),
    "warehouse": ((bubbles, 2, 1.0), (beacon, 3, 1.0)),
}
SCATTERED = {
    "forest": ((firefly, 4, "air"), (leaf, 5, "air"), (fog, 13, "air")),
    "highway": ((litter, 8, "air"),),
    "hospital": ((lamp, 7, "ground"), (sparks, 9, "ground"), (drip, 7, "ground")),
    "graveyard": ((grave, 6, "ground"), (wisp, 8, "air"), (fog, 9, "air")),
    "warehouse": ((steam, 8, "ground"), (sparks, 11, "ground")),
}


class Ambient:
    def __init__(self, game_map: GameMap) -> None:
        theme = game_map.theme
        rng = random.Random(len(game_map.walls))
        self.ground: list = []  # (effect, world position, phase), under the actors
        self.air: list = []  # over them
        taken = game_map.walls | {c for run in game_map.barricade_cells for c in run}
        for effect, picture, share in ON_PROPS.get(theme, ()):
            for number, x, y, w, h in game_map.layout.props:
                near = math.dist((x, y), CENTRE) < 14  # the ones by the start always show off
                if number == picture and (near or rng.random() < share):
                    centre = Vector2((x + w / 2) * TILE, (y + h / 2) * TILE)
                    self.ground.append((effect, centre, rng.random()))
        for effect, spacing, layer in SCATTERED[theme]:
            for left in range(0, game_map.cols, spacing):
                for top in range(0, game_map.rows, spacing):
                    cell = (left + rng.randrange(spacing), top + rng.randrange(spacing))
                    if cell not in taken and cell[0] < game_map.cols and cell[1] < game_map.rows:
                        getattr(self, layer).append((effect, game_map.centre(cell), rng.random()))

    def draw(self, screen: pygame.Surface, camera: Camera, layer: list) -> None:
        t = pygame.time.get_ticks() / 1000
        x, y = camera.target
        wide, tall = (camera.half.x + 300) / config.ZOOM, (camera.half.y + 300) / config.ZOOM
        for effect, pos, phase in layer:
            if abs(pos.x - x) < wide and abs(pos.y - y) < tall:  # a quest map has thousands
                effect(screen, camera.to_screen(pos), t, phase)
