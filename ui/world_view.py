"""Draw the world. Reads state only."""

import math
import random

import pygame
from pygame import Vector2

import config
from engine import asset_manager as assets
from engine.animation import frame_index
from entities.zombie import KINDS, Zombie
from systems.weapons import WEAPONS
from systems.world import World, heading
from ui.widgets import GREEN, RED, draw_bar, draw_text

GUN_ROWS = {spec.name: row for row, spec in enumerate(WEAPONS)}
MUZZLE = (16, 20, 28, 28, 32)  # px from player centre, per gun row
ANGLE_STEP = 6  # degrees; limits the rotation cache


def blit_turned(screen: pygame.Surface, sheet: str, size: int, row: int, col: int, angle: float,
                pos: Vector2, alpha: int = 255) -> None:
    degrees = round(math.degrees(angle) / ANGLE_STEP) * ANGLE_STEP % 360
    image = assets.rotated(sheet, size, row, col, degrees)
    if alpha < 255:
        image = image.copy()
        image.set_alpha(alpha)
    screen.blit(image, image.get_rect(center=(round(pos.x), round(pos.y))))


def zombie_frame(zombie: Zombie) -> tuple[int, int]:
    """(sheet row, column). Attack frames are timed so the lunge lands with the damage."""
    if zombie.attacking:
        progress = 1 - zombie.cooldown / zombie.kind.interval
        return 1, (min(int(progress * 6), 5) + 4) % 6
    return 0, frame_index(zombie.anim, 4 + zombie.kind.speed / 15, 6)


def draw_world(screen: pygame.Surface, world: World, offset: Vector2) -> None:
    screen.blit(world.map.background, offset)
    _draw_barrels(screen, world, offset)

    for casing in world.casings:
        tip = Vector2(4, 0).rotate(casing.angle)
        pygame.draw.line(screen, (214, 170, 70), casing.pos + offset - tip / 2, casing.pos + offset + tip / 2, 2)

    for effect in world.effects:
        if effect.kind == "corpse":
            size = KINDS[effect.data].sprite
            fade = min(255, int((effect.life - effect.age) / 2 * 255))
            blit_turned(screen, f"sprites/zombie_{effect.data}.png", size, 2,
                        frame_index(effect.age, 12, 6, loop=False), effect.angle, effect.pos + offset, fade)

    for zombie in world.zombies:
        row, col = zombie_frame(zombie)
        pos = zombie.pos + offset
        blit_turned(screen, f"sprites/zombie_{zombie.kind.name}.png", zombie.kind.sprite, row, col,
                    zombie.angle, pos)
        if zombie.hp < zombie.max_hp:
            width = zombie.kind.radius * 2
            draw_bar(screen, (pos.x - width / 2, pos.y - zombie.kind.radius - 14, width, 4),
                     zombie.hp / zombie.max_hp, RED)

    _draw_player(screen, world, offset)

    for bullet in world.bullets:
        if bullet.travelled > 20:
            tail = bullet.velocity.normalize() * min(26.0, bullet.travelled - 16)
            pygame.draw.line(screen, (255, 228, 140), bullet.pos + offset - tail, bullet.pos + offset, 2)

    for effect in world.effects:
        pos = effect.pos + offset
        if effect.kind == "blood":
            for spread in (-0.5, 0.0, 0.4):
                end = pos + heading(effect.angle + spread) * (10 + effect.age * 90)
                pygame.draw.circle(screen, (150, 24, 28), end, 3)
        elif effect.kind == "blast":
            radius = 95 * effect.age / effect.life + 8
            pygame.draw.circle(screen, (200, 230, 80), pos, radius, 6)
            pygame.draw.circle(screen, (240, 250, 170), pos, radius * 0.5, 3)


def _draw_player(screen: pygame.Surface, world: World, offset: Vector2) -> None:
    player = world.player
    gun = player.gun
    row = GUN_ROWS[gun.spec.name]
    if gun.reloading:
        col = 6 + min(3, int((1 - gun.reload_left / gun.reload_total) * 4))
    else:
        col = frame_index(player.walk_time, 12, 6)
    pos = player.pos + offset
    blit_turned(screen, "sprites/player.png", 64, row, col, player.angle, pos)
    if player.flash > 0:
        muzzle = pos + heading(player.angle) * MUZZLE[row]
        for length, spread, color in ((22, 0.0, (255, 170, 50)), (12, 0.9, (255, 220, 110)), (12, -0.9, (255, 220, 110))):
            tip = muzzle + heading(player.angle + spread) * (length + random.uniform(-3, 3))
            pygame.draw.line(screen, color, muzzle, tip, 4)
        pygame.draw.circle(screen, (255, 250, 210), muzzle, 5)


def _draw_barrels(screen: pygame.Surface, world: World, offset: Vector2) -> None:
    barrels = assets.sheet("sprites/barrel.png", config.TILE_SIZE)[0]
    for barricade in world.barricades:
        ratio = barricade.hp / config.BARRICADE_HP
        count = len(barricade.cells)
        for i, (x, y) in enumerate(barricade.cells):
            # Barrels break and get rebuilt one at a time.
            health = min(1.0, max(0.0, ratio * count - i))
            state = 3 if health == 0 else 2 if health < 0.4 else 1 if health < 0.8 else 0
            screen.blit(barrels[state], Vector2(x, y) * config.TILE_SIZE + offset)
        if ratio < 1:
            centre = Vector2(barricade.rect.center) + offset
            draw_bar(screen, (centre.x - 32, barricade.rect.top + offset.y - 8, 64, 6), ratio,
                     GREEN if barricade is world.repairing else RED)

    target = world.repair_target()
    if target:
        label = "Repairing..." if target is world.repairing else "Hold E to repair"
        centre = Vector2(target.rect.center) + offset
        draw_text(screen, label, 26, (centre.x, target.rect.bottom + offset.y + 14))
