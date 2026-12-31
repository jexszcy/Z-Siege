"""The shop's team page: who carries which gun.

Drag a gun onto a companion, or click the gun and then the companion. Drag it back to take it.
"""

from collections.abc import Callable
from functools import cache

import pygame
from pygame import Vector2

from engine import asset_manager as assets
from systems import companions
from systems.weapons import WEAPONS, Gun
from systems.world import World
from ui.widgets import AMBER, BONE, DIM, EDGE, PANEL, RAISED, SICK, button, draw_stars, draw_text, plate
from ui.world_view import STANDING, player_art

MINE = pygame.Rect(24, 96, 600, 560)
ROWS = tuple(pygame.Rect(656, 96 + i * 190, 600, 180) for i in range(companions.MOST))
DRAGGED = 8  # px the mouse moves before a press is a drag and not a click


def card(place: int) -> pygame.Rect:
    return pygame.Rect(MINE.x + 10 + place % 3 * 196, MINE.y + 48 + place // 3 * 112, 188, 108)


def slot(row: pygame.Rect) -> pygame.Rect:
    return pygame.Rect(row.x + 150, row.y + 50, 250, 116)


def take_button(row: pygame.Rect) -> pygame.Rect:
    return pygame.Rect(row.x + 420, row.y + 86, 160, 44)


@cache
def _portrait(sheet: str, cell: int) -> pygame.Surface:
    picture = assets.rotated(sheet, cell, 0, STANDING, 90)[0]  # facing down, out of the screen
    return pygame.transform.smoothscale_by(picture, min(1.0, 128 / max(picture.get_size())))


class TeamView:
    def __init__(self, world: World, act: Callable) -> None:
        self.world, self.act = world, act
        self.reset()

    def reset(self) -> None:
        self.picked: int | None = None  # a gun clicked, waiting for a companion
        self.drag: int | None = None  # the gun under the held button
        self.pressed = Vector2()

    # -- input -----------------------------------------------------------

    def _gun_at(self, pos: tuple) -> int | None:
        for place, gun in enumerate(self.world.player.guns):
            if card(place).collidepoint(pos):
                return WEAPONS.index(gun.spec)
        for row, friend in zip(ROWS, self.world.friends()):
            if friend.lent and slot(row).collidepoint(pos):
                return WEAPONS.index(friend.lent.spec)
        return None

    def press(self, pos: tuple) -> None:
        self.drag, self.pressed = None, Vector2(pos)
        for row, friend in zip(ROWS, self.world.friends()):
            if friend.lent and take_button(row).collidepoint(pos):
                self.take(WEAPONS.index(friend.lent.spec))
                return
        self.drag = self._gun_at(pos)

    def release(self, pos: tuple) -> None:
        index, self.drag = self.drag, None
        row = next((i for i in range(len(self.world.friends())) if ROWS[i].collidepoint(pos)), None)
        if self.pressed.distance_to(pos) <= DRAGGED:  # a click
            if row is not None and self.picked is not None and self.picked != index:
                self.give(self.picked, row)
            else:
                self.picked = None if index == self.picked else index
        elif index is not None:
            if row is not None:
                self.give(index, row)
            elif MINE.collidepoint(pos):
                self.take(index)

    def give(self, index: int, row: int) -> None:
        holder = self.world.holder(WEAPONS[index].name)
        if holder is not self.world.friends()[row] and (holder or len(self.world.player.guns) > 1):
            self.act("hand_over", index, row)
            self.picked = None

    def take(self, index: int) -> None:
        if holder := self.world.holder(WEAPONS[index].name):
            self.act("hand_over", index, self.world.friends().index(holder))  # their own holder: comes back
            self.picked = None

    # -- drawing ---------------------------------------------------------

    def _gun(self, screen: pygame.Surface, gun: Gun, rect: pygame.Rect) -> None:
        picture = assets.icon(gun.spec.key, 150, 44)
        screen.blit(picture, picture.get_rect(center=(rect.centerx, rect.y + 32)))
        draw_text(screen, gun.spec.name, 20, (rect.centerx, rect.y + 64))
        draw_stars(screen, rect.centerx - 34, rect.y + 81, gun.stars, 6)
        ammo = "Unlimited" if gun.reserve is None else f"Ammo {gun.rounds + gun.reserve}"
        draw_text(screen, ammo, 17, (rect.centerx, rect.y + 98), DIM)

    def draw(self, screen: pygame.Surface, mouse: tuple) -> None:
        player, friends = self.world.player, self.world.friends()
        plate(screen, MINE, PANEL, EDGE, 2, 16)
        draw_text(screen, "Your guns", 26, (MINE.x + 18, MINE.y + 24), DIM, "midleft")
        for place, gun in enumerate(player.guns):
            rect, lit = card(place), WEAPONS.index(gun.spec) == self.picked
            plate(screen, rect, RAISED if lit or rect.collidepoint(mouse) else PANEL,
                  AMBER if lit else EDGE, 3 if lit else 2)
            self._gun(screen, gun, rect)
        if friends and len(player.guns) < 2:
            draw_text(screen, "Keep one gun. Buy another to share.", 22, (MINE.centerx, MINE.bottom - 22), AMBER)

        offering = self.picked is not None or self.drag is not None
        for i, row in enumerate(ROWS):
            plate(screen, row, PANEL, EDGE, 2, 16)
            if i >= len(friends):
                draw_text(screen, "Kill a boss to get a companion.", 24, row.center, DIM)
                continue
            friend, box = friends[i], slot(row)
            picture = _portrait(*player_art(friend.character.key, friend.gun.spec.key))
            screen.blit(picture, picture.get_rect(center=(row.x + 74, row.centery)))
            draw_text(screen, f"#{i + 1}  {friend.character.name}", 30, (row.x + 150, row.y + 26), BONE, "midleft")
            plate(screen, box, RAISED, AMBER if offering else EDGE, 2)
            if friend.lent:
                self._gun(screen, friend.lent, box)
                button(screen, take_button(row), "Take back", "plain", mouse)
                if friend.gun is not friend.lent:
                    draw_text(screen, "Out of ammo", 22, (take_button(row).centerx, row.y + 58), AMBER)
            else:
                draw_text(screen, "Drop a gun here", 24, (box.centerx, box.centery - 12), DIM)
                draw_text(screen, "Using own SIG P226", 20, (box.centerx, box.centery + 18), SICK)

        draw_text(screen, "Drag a gun onto a companion, or click the gun and then the companion.", 22, (640, 690), DIM)
        if self.drag is not None and self.pressed.distance_to(mouse) > DRAGGED:
            picture = assets.icon(WEAPONS[self.drag].key, 170, 60)
            screen.blit(picture, picture.get_rect(center=(round(mouse[0]), round(mouse[1]))))
