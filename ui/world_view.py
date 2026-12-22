"""Draw the world. Reads state only."""

import math
import random
from functools import cache

import pygame
from pygame import Vector2

import config
from engine import asset_manager as assets
from engine.animation import frame_index
from entities.zombie import KINDS, Zombie
from systems.barricades import Barricade
from systems.weapons import WEAPONS
from systems.world import World, heading
from ui.widgets import GREEN, RED, draw_bar, draw_text

GUN_ROWS = {spec.name: row for row, spec in enumerate(WEAPONS)}
ANGLE_STEP = 6  # degrees; limits the rotation cache


def blit_turned(screen: pygame.Surface, sheet: str, size: int, row: int, col: int, angle: float,
                pos: Vector2, alpha: int = 255) -> None:
    degrees = round(math.degrees(angle) / ANGLE_STEP) * ANGLE_STEP % 360
    image = assets.rotated(sheet, size, row, col, degrees)
    if alpha < 255:
        image = image.copy()
        image.set_alpha(alpha)
    screen.blit(image, image.get_rect(center=(round(pos.x), round(pos.y))))


def zombie_art(theme: str, kind: str) -> tuple[str, int]:
    """Sheet and cell size. Every location has its own dead."""
    return f"sprites/{theme}/zombie_{kind}.png", assets.meta("sprites/zombies.json")[theme][kind]


def zombie_frame(zombie: Zombie) -> tuple[int, int]:
    """(sheet row, column). Attack frames are timed so the lunge lands with the damage."""
    if zombie.attacking:
        progress = 1 - zombie.cooldown / zombie.kind.interval
        return 1, (min(int(progress * 6), 5) + 4) % 6
    return 0, frame_index(zombie.anim, 4 + zombie.kind.speed / 15, 6)


@cache
def _shadow(radius: int) -> pygame.Surface:
    surface = pygame.Surface((radius * 3, radius * 3), pygame.SRCALPHA)
    pygame.draw.ellipse(surface, (0, 0, 0, 80), (radius * 0.4, radius * 0.6, radius * 2.2, radius * 2.0))
    return surface


@cache
def _glow(radius: int) -> pygame.Surface:
    """Soft warm light, meant to be added onto the scene."""
    surface = pygame.Surface((radius * 2, radius * 2))
    for r in range(radius, 0, -3):
        k = (1 - r / radius) ** 1.5
        pygame.draw.circle(surface, (int(150 * k), int(100 * k), int(35 * k)), (radius, radius), r)
    return surface


def preload(theme: str) -> None:
    """Load sheets before the fight so the first zombie of a kind does not stall a frame."""
    for kind in KINDS:
        assets.sheet(*zombie_art(theme, kind))
    for i in range(4):
        assets.image(f"sprites/plank_{i}.png")


def draw_world(screen: pygame.Surface, world: World, offset: Vector2) -> None:
    theme = world.map.theme
    screen.blit(world.map.background, offset)

    for effect in world.effects:
        if effect.kind == "corpse":
            sheet, cell = zombie_art(theme, effect.data)
            fade = min(255, int((effect.life - effect.age) / 2 * 255))
            blit_turned(screen, sheet, cell, 2, frame_index(effect.age, 12, 6, loop=False),
                        effect.angle, effect.pos + offset, fade)

    for casing in world.casings:
        tip = Vector2(5, 0).rotate(casing.angle)
        pygame.draw.line(screen, (230, 184, 74), casing.pos + offset - tip / 2, casing.pos + offset + tip / 2, 3)

    for index, barricade in enumerate(world.barricades):
        _draw_barricade(screen, barricade, index, offset, barricade is world.repairing)

    for zombie in world.zombies:
        row, col = zombie_frame(zombie)
        pos = zombie.pos + offset
        radius = int(zombie.kind.radius)
        screen.blit(_shadow(radius), _shadow(radius).get_rect(center=pos))
        sheet, cell = zombie_art(theme, zombie.kind.name)
        blit_turned(screen, sheet, cell, row, col, zombie.angle, pos)
        if zombie.hp < zombie.max_hp:
            draw_bar(screen, (pos.x - radius, pos.y - radius - 18, radius * 2, 4), zombie.hp / zombie.max_hp, RED)

    _draw_player(screen, world, offset)

    for bullet in world.bullets:
        if bullet.travelled > 16:
            tail = bullet.velocity.normalize() * min(70.0, bullet.travelled - 8)
            head = bullet.pos + offset
            pygame.draw.line(screen, (255, 150, 40), head - tail, head, 5)
            pygame.draw.line(screen, (255, 250, 200), head - tail * 0.6, head, 2)

    for effect in world.effects:
        pos = effect.pos + offset
        if effect.kind == "blood":
            for spread in (-0.6, -0.2, 0.15, 0.5):
                end = pos + heading(effect.angle + spread) * (10 + effect.age * 130)
                pygame.draw.circle(screen, (140, 14, 20), end, 4)
        elif effect.kind == "spark":
            for i in range(6):
                pygame.draw.line(screen, (255, 210, 110), pos + heading(i) * 3,
                                 pos + heading(i) * (8 + effect.age * 60), 2)
        elif effect.kind == "splinter":
            for spread in (-0.9, -0.3, 0.4, 1.0):
                start = pos + heading(effect.angle + math.pi + spread) * (6 + effect.age * 80)
                pygame.draw.line(screen, (170, 122, 70), start, start + heading(spread * 3) * 8, 3)
        elif effect.kind == "blast":
            radius = 95 * effect.age / effect.life + 8
            pygame.draw.circle(screen, (200, 230, 80), pos, radius, 6)
            pygame.draw.circle(screen, (240, 250, 170), pos, radius * 0.5, 3)


def _draw_player(screen: pygame.Surface, world: World, offset: Vector2) -> None:
    player = world.player
    gun = player.gun
    row = GUN_ROWS[gun.spec.name]
    art = assets.meta("sprites/player.json")
    if gun.reloading:
        col = 6 + min(3, int((1 - gun.reload_left / gun.reload_total) * 4))
    else:
        col = frame_index(player.walk_time, 12, 6)

    pos = player.pos + offset
    screen.blit(_shadow(18), _shadow(18).get_rect(center=pos))
    kick = heading(player.angle) * -(3 + min(5, gun.spec.recoil_push)) * (player.flash / config.FLASH_TIME)
    blit_turned(screen, "sprites/player.png", art["cell"], row, col, player.angle, pos + kick)

    if player.flash <= 0:
        return
    muzzle = pos + kick + heading(player.angle) * art["muzzle"][row]
    screen.blit(_glow(90), _glow(90).get_rect(center=muzzle), special_flags=pygame.BLEND_ADD)
    side = heading(player.angle + math.pi / 2)
    length = random.uniform(24, 34)
    for scale, color in ((1.0, (255, 140, 30)), (0.6, (255, 232, 130))):
        forward = heading(player.angle) * length * scale
        pygame.draw.polygon(screen, color, [muzzle + side * 9 * scale, muzzle + forward, muzzle - side * 9 * scale,
                                            muzzle - forward * 0.2])
    pygame.draw.circle(screen, (255, 252, 220), muzzle, 5)


def _draw_barricade(screen: pygame.Surface, barricade: Barricade, index: int, offset: Vector2,
                    repairing: bool) -> None:
    """Planks come off one at a time, and go back on from one end as they are nailed."""
    rect = barricade.rect.move(offset)
    flat = rect.width >= rect.height  # opening in a horizontal wall
    ratio = barricade.hp / config.BARRICADE_HP
    rng = random.Random(index)
    length, depth = max(rect.size), min(rect.size)
    # Drawn horizontally in its own surface, then turned for side walls.
    layer = pygame.Surface((length + 24, depth + 16), pygame.SRCALPHA)
    for i in range(config.PLANKS):
        plank = assets.image(f"sprites/plank_{i % 4}.png")
        plank = pygame.transform.rotate(plank, rng.uniform(-6, 6))
        place = plank.get_rect(center=(layer.get_width() / 2, 12 + i * (depth - 8) / (config.PLANKS - 1)))
        amount = min(1.0, max(0.0, ratio * config.PLANKS - i))
        if amount >= 1:
            layer.blit(plank, place)
            continue
        # Splintered stubs stay nailed to the frame.
        for x in (0, plank.get_width() - 14):
            layer.blit(plank, (place.x + x, place.y), (x, 0, 14, plank.get_height()))
        if amount > 0:
            layer.blit(plank, place.topleft, (0, 0, int(plank.get_width() * amount), plank.get_height()))
    if not flat:
        layer = pygame.transform.rotate(layer, 90)
    screen.blit(layer, layer.get_rect(center=rect.center))
    if ratio < 1:
        draw_bar(screen, (rect.centerx - 32, rect.top - 12, 64, 6), ratio, GREEN if repairing else RED)


def draw_prompt(screen: pygame.Surface, world: World, offset: Vector2) -> None:
    target = world.repair_target()
    if target:
        label = "Nailing planks..." if target is world.repairing else "Hold E to repair"
        rect = target.rect.move(offset)
        draw_text(screen, label, 30, (rect.centerx, rect.bottom + 20))
