import math

import pygame
from pygame import Vector2

import config
from engine import asset_manager as assets
from systems import bosses, throwables, waves
from systems.world import World
from ui.camera import HALF, Camera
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
        (58, "Armor", player.armor, player.max_armor, ARMOR),
    ):
        draw_text(screen, label, 21, (30, y), DIM, "midleft")
        draw_bar(screen, (90, y - 6, 160, 12), value / limit, color)
        draw_text(screen, f"{math.ceil(value)}", 22, (294, y), BONE, "midright")
    draw_text(screen, f"${world.money}", 32, (30, 96), AMBER, "midleft", "title")
    tags = draw_text(screen, f"+{world.tags}", 26, (294, 96), BONE, "midright")
    picture = assets.icon("tags", 28, 28)
    screen.blit(picture, picture.get_rect(midright=(tags.left - 4, 96)))


def _wave(screen: pygame.Surface, world: World) -> None:
    plate(screen, WAVE, SEE_THROUGH)
    if world.quest:
        title, note = world.quest.objective(world)
        plate(screen, WAVE.inflate(160, 0), SEE_THROUGH)
    elif world.in_wave:
        title, note = f"WAVE {world.wave}", f"{world.remaining} zombies left"
        if world.boss_due:
            note += "  ·  boss coming"
        if waves.rage(world.wave):
            title += f"  ·  RAGE {waves.rage(world.wave)}"
    else:
        title = f"WAVE {world.wave + 1} IN {math.ceil(world.break_left)}s"
        note = "Space: start now    B: shop"
    draw_text(screen, title, 26, (WAVE.centerx, WAVE.y + 24), face="title")
    draw_text(screen, note, 21, (WAVE.centerx, WAVE.y + 52), DIM)


def _gun(screen: pygame.Surface, world: World) -> None:
    player = world.player
    gun = player.gun
    plate(screen, GUN, SEE_THROUGH)
    picture = assets.icon(gun.spec.key, 136, 52)
    screen.blit(picture, picture.get_rect(center=(GUN.x + 84, GUN.y + 42)))
    draw_text(screen, gun.spec.name, 23, (GUN.x + 84, GUN.y + 80), BONE)
    draw_stars(screen, GUN.x + 55, GUN.y + 98, gun.stars, 5)

    low = gun.rounds <= gun.mag // 4
    reserve = "∞" if gun.reserve is None else str(gun.reserve)
    spare = draw_text(screen, "belt" if gun.beltfed else f"/ {reserve}", 28, (GUN.right - 16, GUN.y + 50), DIM,
                      "midright")
    draw_text(screen, str(gun.rounds), 56, (spare.left - 8, GUN.y + 42),
              ALERT if gun.rounds == 0 else AMBER if low else BONE, "midright", "title")
    if gun.reloading:
        draw_text(screen, "Reloading", 20, (GUN.right - 16, GUN.y + 80), AMBER, "midright")
        draw_bar(screen, (GUN.right - 136, GUN.y + 94, 120, 6), 1 - gun.reload_left / gun.reload_total, AMBER)
    elif gun.rounds == 0 and gun.reserve == 0:
        draw_text(screen, "Out of ammo: B to buy", 21, (GUN.right - 16, GUN.y + 90), ALERT, "midright")
    elif low and not gun.beltfed:
        draw_text(screen, "R to reload", 19, (GUN.right - 16, GUN.y + 90), AMBER, "midright")


def _slots(screen: pygame.Surface, world: World) -> None:
    """Owned guns, numbered for the number keys (0 is the tenth; the wheel reaches them all)."""
    for i, gun in enumerate(world.player.guns):
        rect = pygame.Rect(16 + i * 82, config.HEIGHT - 72, 76, 56)
        current = i == world.player.index
        plate(screen, rect, (*RAISED, 235) if current else SEE_THROUGH, AMBER if current else EDGE, 3 if current else 2, 8)
        picture = assets.icon(gun.spec.key, 62, 28)
        screen.blit(picture, picture.get_rect(center=(rect.centerx, rect.y + 33)))
        if i < 10:
            draw_text(screen, str((i + 1) % 10), 19, (rect.x + 9, rect.y + 12), AMBER if current else DIM, "midleft")


def _throwable(screen: pygame.Surface, world: World) -> None:
    player = world.player
    count = player.throwables.get(player.throw_kind, 0)
    if not count:
        return
    rect = pygame.Rect(GUN.x, GUN.y - 60, GUN.width, 54)
    plate(screen, rect, SEE_THROUGH)
    picture = assets.icon(player.throw_kind, 44, 44)
    screen.blit(picture, picture.get_rect(center=(rect.x + 34, rect.centery)))
    draw_text(screen, f"{throwables.BY_KEY[player.throw_kind].name}  x{count}", 22, (rect.x + 66, rect.y + 18),
              BONE, "midleft")
    draw_text(screen, "R-click use  F switch", 19, (rect.x + 66, rect.y + 40), DIM, "midleft")


def _boss_bar(screen: pygame.Surface, world: World) -> None:
    boss = world.boss
    if not boss:
        return
    rect = pygame.Rect(config.WIDTH // 2 - 260, WAVE.bottom + 8, 520, 46)
    plate(screen, rect, SEE_THROUGH, ALERT if boss.raged else EDGE)
    title = boss.boss.title.upper() + ("  ·  ENRAGED" if boss.raged else "")
    draw_text(screen, title, 24, (rect.centerx, rect.y + 15), ALERT if boss.raged else BONE, face="title")
    bar = (rect.x + 20, rect.y + 31, rect.width - 40, 9)
    draw_bar(screen, bar, boss.hp / boss.max_hp, (255, 90, 30) if boss.raged else BLOOD)
    mark = bar[0] + round(bar[2] * bosses.RAGE_AT)  # where the rage starts
    pygame.draw.line(screen, BONE, (mark, bar[1] - 2), (mark, bar[1] + bar[3] + 2), 2)


def _rage_banner(screen: pygame.Surface, world: World) -> None:
    """Say what just changed, the first seconds of every fifth wave."""
    wave = world.wave
    if world.quest or not (world.in_wave and world.wave_time < 4.0 and waves.rage(wave)):
        return
    gained = [round((more - 1) * 100) for more in waves.RAGE_WAVE]
    draw_text(screen, f"RAGE {waves.rage(wave)}", 64, (config.WIDTH // 2, 150), RAGE_COLOURS[min(waves.rage(wave), 3)],
              face="title")
    draw_text(screen, "This wave: +{}% speed   +{}% damage   +{}% attack rate".format(*gained), 30,
              (config.WIDTH // 2, 200), BONE)
    draw_text(screen, "They cut you off and lunge. Sidestep the crouch.", 24, (config.WIDTH // 2, 232), AMBER)


def draw_hud(screen: pygame.Surface, world: World) -> None:
    _vitals(screen, world)
    _wave(screen, world)
    _rage_banner(screen, world)
    _gun(screen, world)
    _slots(screen, world)
    _throwable(screen, world)
    _boss_bar(screen, world)
    if world.player.vanisher:
        wait = world.player.vanish_wait
        draw_text(screen, f"V: vanish in {math.ceil(wait)}s" if wait else "V: vanish ready", 22,
                  (20, VITALS.bottom + 16), BONE if wait else ARMOR, "midleft")
    if world.player.ghost:
        draw_text(screen, f"INVISIBLE  {math.ceil(world.player.ghost)}", 28, (config.WIDTH // 2, config.HEIGHT // 2 - 90),
                  ARMOR, face="title")
    escape = "menu" if len(world.players) > 1 else "pause"
    draw_text(screen, f"B shop    Esc {escape}    M mute", 20, (config.WIDTH - 18, 24), BONE, "midright")


def draw_alarms(screen: pygame.Surface, world: World, camera: Camera) -> None:
    """Arrows at the screen edge toward off-screen barricades that are being attacked."""
    for barricade in world.barricades:
        where = Vector2(barricade.rect.center)
        if not barricade.alarm or camera.sees(where, 0):
            continue
        _arrow(screen, camera.on_screen(where) - HALF, BLOOD)


def draw_objective(screen: pygame.Surface, world: World, camera: Camera) -> None:
    """A green arrow toward what to do next, while it is off screen."""
    where = world.quest.target(world) if world.quest else None
    if where is None or camera.sees(where, -40):
        return
    _arrow(screen, camera.on_screen(where) - HALF, (110, 220, 130))


def _arrow(screen: pygame.Surface, toward: Vector2, colour: tuple) -> None:
    """At the screen edge, pointing the way."""
    toward = toward * min((HALF.x - 60) / max(abs(toward.x), 1), (HALF.y - 90) / max(abs(toward.y), 1))
    tip = HALF + toward
    forward = toward.normalize()
    side = Vector2(-forward.y, forward.x)
    points = [tip + forward * 18, tip - forward * 12 + side * 16, tip - forward * 12 - side * 16]
    pygame.draw.polygon(screen, colour, points)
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
