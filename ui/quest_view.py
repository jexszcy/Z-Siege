"""What a quest puts into the world: people, things to collect, and the way out."""

import math
from functools import cache

import pygame
from pygame import Vector2

import config
from engine import asset_manager as assets
from engine.animation import frame_index
from systems.world import World
from ui.camera import Camera

CYAN = (90, 220, 255)


@cache
def _people() -> list:
    sheet = assets.image("quest/civilians.png")
    cell = sheet.get_height() // 4
    return [[sheet.subsurface((col * cell, row * cell, cell, cell)) for col in range(12)] for row in range(4)]


@cache
def _person(look: int, frame: int, degrees: int) -> pygame.Surface:
    return pygame.transform.rotate(_people()[look][frame], -degrees)


@cache
def _rotor(turn: int) -> pygame.Surface:
    return pygame.transform.rotate(assets.image("quest/rotor.png"), turn * 90 / 8)  # four blades: 90° repeats


def preload(world: World) -> None:
    if not world.quest:
        return
    _people()
    for name in ("fuel", "syringe", "gate", "heli", "rotor"):
        assets.image(f"quest/{name}.png")


def _put(screen: pygame.Surface, image: pygame.Surface, pos: Vector2) -> None:
    screen.blit(image, image.get_rect(center=pos))


def draw_quest(screen: pygame.Surface, world: World, camera: Camera, patient: tuple) -> None:
    """patient: (frames, ...) of the walker sheet, which the sick look like."""
    quest, theme = world.quest, world.map.theme
    if not quest:
        return
    ticks = pygame.time.get_ticks()
    goal = camera.to_screen(quest.goal)
    if theme == "forest":
        safe = quest.sanctuary
        corner = camera.to_screen(Vector2(safe.topleft))
        pygame.draw.rect(screen, (90, 200, 110), (*corner, safe.width * config.ZOOM, safe.height * config.ZOOM), 4,
                         border_radius=14)
    elif theme == "highway" and camera.sees(quest.goal, 320):
        pygame.draw.circle(screen, (232, 196, 72), goal, 250, 5)  # the landing pad
        _put(screen, assets.image("quest/heli.png"), goal)
        spinning = quest.done / quest.need  # the more fuel, the faster it turns over
        _put(screen, _rotor(int(ticks * (0.004 + 0.05 * spinning)) % 8), goal + Vector2(12, 0))
    elif theme == "graveyard" and camera.sees(quest.goal, 260):
        _put(screen, assets.image("quest/gate.png"), goal)

    bob = math.sin(ticks / 220) * 3
    thing = "quest/fuel.png" if theme == "highway" else "quest/syringe.png"
    for item in quest.items:
        if camera.sees(item):
            at = camera.to_screen(item)
            pygame.draw.circle(screen, (255, 214, 90), at, 30, 2)
            _put(screen, assets.image(thing), at + Vector2(0, bob))

    for npc in [*quest.npcs, *getattr(quest, "saved", ())]:
        if not camera.sees(npc.pos):
            continue
        at = camera.to_screen(npc.pos)
        degrees = round(math.degrees(npc.angle) / 8) * 8 % 360
        if theme == "hospital":  # sick: they look like the dead, ringed so nobody mistakes them
            pygame.draw.circle(screen, CYAN, at, 38, 3)
            image = pygame.transform.rotate(patient[frame_index(npc.anim, 9, 12)], -degrees)
        else:
            moving = npc.leader >= 0
            image = _person(npc.look, frame_index(npc.anim, 14, 12) if moving else 4, degrees)
            if theme == "forest" and npc.leader < 0 and npc not in quest.saved:
                pygame.draw.circle(screen, (255, 214, 90), at, 34, 2)  # still out here, waiting for you
        _put(screen, image, at)
