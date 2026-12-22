import math

import pygame
from pygame import Vector2

import config
from engine import asset_manager as assets
from systems import waves
from systems.world import World
from ui.camera import HALF, Camera
from ui.shop import GUN_ICONS
from ui.widgets import (ALERT, AMBER, ARMOR, BLOOD, BONE, DIM, EDGE, INK, PANEL, RAISED, SICK, draw_bar,
                        draw_stars, draw_text, plate)

SEE_THROUGH = (*PANEL, 222)
RAGE_COLOURS = {1: (255, 150, 40), 2: (255, 60, 40), 3: (190, 90, 255)}
VITALS = pygame.Rect(16, 16, 292, 108)
WAVE = pygame.Rect(config.WIDTH // 2 - 150, 12, 300, 70)
GUN = pygame.Rect(config.WIDTH - 344, config.HEIGHT - 128, 328, 112)


def _vitals(screen: pygame.Surface, world: World) -> None:
    player = world.player
    plate(screen, VITALS, SEE_THROUGH)
    for y, label, value, limit, color in (
        (34, "Health", player.hp, player.max_hp, BLOOD if player.hp > 35 else ALERT),
        (58, "Armor", player.armor, config.ARMOR_POINTS, ARMOR),
    ):
        draw_text(screen, label, 21, (30, y), DIM, "midleft")
        draw_bar(screen, (90, y - 6, 160, 12), value / limit, color)
        draw_text(screen, f"{math.ceil(value)}", 22, (294, y), BONE, "midright")
    draw_text(screen, f"${world.money}", 32, (30, 96), AMBER, "midleft", "title")


def _wave(screen: pygame.Surface, world: World) -> None:
    plate(screen, WAVE, SEE_THROUGH)
    if world.in_wave:
        title, note = f"WAVE {world.wave}", f"{world.remaining} zombies left"
        if waves.tier(world.wave):
            title += f"  ·  RAGE {waves.tier(world.wave)}"
    else:
        title = f"WAVE {world.wave + 1} IN {math.ceil(world.break_left)}s"
        note = "Space: start now    B: shop"
    draw_text(screen, title, 26, (WAVE.centerx, WAVE.y + 24), face="title")
    draw_text(screen, note, 21, (WAVE.centerx, WAVE.y + 52), DIM)


def _gun(screen: pygame.Surface, world: World) -> None:
    player = world.player
    gun = player.gun
    plate(screen, GUN, SEE_THROUGH)
    picture = assets.icon(GUN_ICONS[gun.spec.name], 136, 52)
    screen.blit(picture, picture.get_rect(center=(GUN.x + 84, GUN.y + 42)))
    draw_text(screen, gun.spec.name, 23, (GUN.x + 84, GUN.y + 80), BONE)
    draw_stars(screen, GUN.x + 55, GUN.y + 98, gun.stars, 5)

    low = gun.rounds <= gun.mag // 4
    reserve = "∞" if gun.reserve is None else str(gun.reserve)
    spare = draw_text(screen, f"/ {reserve}", 28, (GUN.right - 16, GUN.y + 50), DIM, "midright")
    draw_text(screen, str(gun.rounds), 56, (spare.left - 8, GUN.y + 42),
              ALERT if gun.rounds == 0 else AMBER if low else BONE, "midright", "title")
    if gun.reloading:
        draw_text(screen, "Reloading", 20, (GUN.right - 16, GUN.y + 80), AMBER, "midright")
        draw_bar(screen, (GUN.right - 136, GUN.y + 94, 120, 6), 1 - gun.reload_left / gun.reload_total, AMBER)
    elif gun.rounds == 0 and gun.reserve == 0:
        draw_text(screen, "Out of ammo: B to buy", 21, (GUN.right - 16, GUN.y + 90), ALERT, "midright")
    elif low:
        draw_text(screen, "Right click to reload", 19, (GUN.right - 16, GUN.y + 90), AMBER, "midright")


def _slots(screen: pygame.Surface, world: World) -> None:
    """Owned guns, numbered for the 1-5 keys."""
    for i, gun in enumerate(world.player.guns):
        rect = pygame.Rect(16 + i * 84, config.HEIGHT - 72, 78, 56)
        current = i == world.player.index
        plate(screen, rect, (*RAISED, 235) if current else SEE_THROUGH, AMBER if current else EDGE, 3 if current else 2, 8)
        picture = assets.icon(GUN_ICONS[gun.spec.name], 62, 28)
        screen.blit(picture, picture.get_rect(center=(rect.centerx, rect.y + 33)))
        draw_text(screen, str(i + 1), 19, (rect.x + 9, rect.y + 12), AMBER if current else DIM, "midleft")


def _rage_banner(screen: pygame.Surface, world: World) -> None:
    """Say what just changed, the first seconds of every fifth wave."""
    wave = world.wave
    if not (world.in_wave and world.wave_time < 4.0 and waves.tier(wave) > waves.tier(max(1, wave - 1))):
        return
    gained = [round((scale(wave) / scale(wave - 1) - 1) * 100)
              for scale in (waves.hp_scale, waves.speed_scale, waves.damage_scale)]
    draw_text(screen, f"RAGE {waves.tier(wave)}", 64, (config.WIDTH // 2, 150), RAGE_COLOURS[min(waves.tier(wave), 3)],
              face="title")
    draw_text(screen, "Zombies: +{}% health   +{}% speed   +{}% damage".format(*gained), 30,
              (config.WIDTH // 2, 200), BONE)
    draw_text(screen, "They cut you off and lunge. Sidestep the crouch.", 24, (config.WIDTH // 2, 232), AMBER)


def draw_hud(screen: pygame.Surface, world: World) -> None:
    _vitals(screen, world)
    _wave(screen, world)
    _rage_banner(screen, world)
    _gun(screen, world)
    _slots(screen, world)
    draw_text(screen, "B shop    Esc pause    M mute", 20, (config.WIDTH - 18, 24), BONE, "midright")


def draw_alarms(screen: pygame.Surface, world: World, camera: Camera) -> None:
    """Arrows at the screen edge toward off-screen barricades that are being attacked."""
    for barricade in world.barricades:
        where = Vector2(barricade.rect.center)
        if not barricade.alarm or camera.sees(where, 0):
            continue
        toward = camera.on_screen(where) - HALF
        toward *= min((HALF.x - 60) / max(abs(toward.x), 1), (HALF.y - 90) / max(abs(toward.y), 1))
        tip = HALF + toward
        forward = toward.normalize()
        side = Vector2(-forward.y, forward.x)
        points = [tip + forward * 18, tip - forward * 12 + side * 16, tip - forward * 12 - side * 16]
        pygame.draw.polygon(screen, BLOOD, points)
        pygame.draw.polygon(screen, INK, points, 2)


def draw_crosshair(screen: pygame.Surface, world: World, mouse: Vector2, camera: Camera) -> None:
    """The gap widens with recoil so the spread is visible."""
    gun = world.player.gun
    distance = (mouse - camera.on_screen(world.player.pos)).length()
    gap = max(5.0, math.tan(math.radians((gun.spec.spread + gun.bloom) * gun.spread_scale)) * distance)
    for direction in (Vector2(1, 0), Vector2(-1, 0), Vector2(0, 1), Vector2(0, -1)):
        start, end = mouse + direction * gap, mouse + direction * (gap + 8)
        pygame.draw.line(screen, INK, start, end, 4)
        pygame.draw.line(screen, BONE, start, end, 2)
    pygame.draw.circle(screen, ALERT, mouse, 2)
