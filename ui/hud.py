import math

import pygame
from pygame import Vector2

import config
from systems.world import World
from ui.camera import HALF, Camera
from ui.widgets import DIM, GOLD, GREEN, RED, WHITE, draw_bar, draw_stars, draw_text


def draw_hud(screen: pygame.Surface, world: World) -> None:
    player = world.player
    gun = player.gun
    draw_bar(screen, (20, 20, 220, 18), player.hp / player.max_hp, GREEN if player.hp > 35 else RED)
    draw_text(screen, f"{math.ceil(player.hp)}", 24, (130, 30))
    if player.armor > 0:
        draw_bar(screen, (20, 46, 220, 8), player.armor / config.ARMOR_POINTS, (90, 160, 230))
    draw_text(screen, f"${world.money}", 44, (20, 62), GOLD, "topleft")

    if world.in_wave:
        draw_text(screen, f"Wave {world.wave}", 44, (config.WIDTH // 2, 24))
        draw_text(screen, f"{world.remaining} zombies left", 26, (config.WIDTH // 2, 52), DIM)
    else:
        draw_text(screen, f"Wave {world.wave + 1} in {math.ceil(world.break_left)}", 44, (config.WIDTH // 2, 24))
        draw_text(screen, "Space: start now    B: shop", 26, (config.WIDTH // 2, 52))

    draw_text(screen, "B: shop    Esc: pause    M: mute", 24, (config.WIDTH - 20, 24), DIM, "midright")

    corner = (config.WIDTH - 24, config.HEIGHT - 24)
    reserve = "INF" if gun.reserve is None else str(gun.reserve)
    draw_text(screen, f"{gun.rounds} / {reserve}", 60, corner, RED if gun.rounds == 0 else WHITE, "bottomright")
    draw_text(screen, gun.spec.name, 30, (corner[0], corner[1] - 46), DIM, "bottomright")
    draw_stars(screen, corner[0] - 320, corner[1] - 56, gun.stars)
    if gun.reloading:
        draw_bar(screen, (corner[0] - 150, corner[1] - 80, 150, 8), 1 - gun.reload_left / gun.reload_total, GOLD)
    elif gun.rounds == 0:
        hint = "No ammo: buy more (B)" if gun.reserve == 0 else "Right click to reload"
        draw_text(screen, hint, 30, (corner[0], corner[1] - 76), RED, "bottomright")

    for i, owned in enumerate(player.guns):
        color = GOLD if i == player.index else DIM
        draw_text(screen, owned.spec.name, 26, (20, config.HEIGHT - 20 - (len(player.guns) - 1 - i) * 24),
                  color, "bottomleft")


def draw_alarms(screen: pygame.Surface, world: World, camera: Camera) -> None:
    """Arrows at the screen edge toward off-screen barricades that are being attacked."""
    for barricade in world.barricades:
        where = Vector2(barricade.rect.center)
        if not barricade.alarm or camera.sees(where, 0):
            continue
        toward = camera.to_screen(where) - HALF
        toward *= min((HALF.x - 60) / max(abs(toward.x), 1), (HALF.y - 90) / max(abs(toward.y), 1))
        tip = HALF + toward
        forward = toward.normalize()
        side = Vector2(-forward.y, forward.x)
        points = [tip + forward * 18, tip - forward * 12 + side * 16, tip - forward * 12 - side * 16]
        pygame.draw.polygon(screen, RED, points)
        pygame.draw.polygon(screen, (0, 0, 0), points, 2)


def draw_crosshair(screen: pygame.Surface, world: World, mouse: Vector2, camera: Camera) -> None:
    """The gap widens with recoil so the spread is visible."""
    gun = world.player.gun
    distance = (mouse - camera.to_screen(world.player.pos)).length()
    gap = max(5.0, math.tan(math.radians(gun.spec.spread + gun.bloom)) * distance)
    for direction in (Vector2(1, 0), Vector2(-1, 0), Vector2(0, 1), Vector2(0, -1)):
        start, end = mouse + direction * gap, mouse + direction * (gap + 8)
        pygame.draw.line(screen, (0, 0, 0), start, end, 4)
        pygame.draw.line(screen, WHITE, start, end, 2)
    pygame.draw.circle(screen, RED, mouse, 2)
