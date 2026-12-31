"""Starting gear: guns and throwables bought with dog tags, carried into the next run and no further."""

from collections.abc import Callable

import pygame

import config
from engine import asset_manager as assets, audio
from engine.scene_manager import Scene
from systems.characters import BY_NAME, room
from systems.profile import PACKS, SUPPLIES, Profile
from systems.throwables import THROWABLES
from systems.weapons import WEAPONS
from ui.widgets import (ALERT, AMBER, BONE, DIM, EDGE, INK, PANEL, RAISED, SICK, Clicks, button, draw_text,
                        plate)

NAMES = {spec.key: spec.name for spec in WEAPONS} | {thing.key: thing.short for thing in THROWABLES}
KEYS = tuple(SUPPLIES)  # the guns, then the throwables
GUNS = len(WEAPONS) - 1
COLUMNS = 6
BACK = pygame.Rect(config.WIDTH // 2 - 140, 652, 280, 50)


def card(index: int) -> pygame.Rect:
    """Guns in two rows, throwables in the third."""
    row, column = divmod(index, COLUMNS) if index < GUNS else (2, index - GUNS)
    return pygame.Rect(26 + column * 206, 142 + row * 164 + (16 if row == 2 else 0), 198, 154)


class GearScene(Scene):
    def __init__(self, back: Callable[[], Scene]) -> None:
        self.back = back
        self.profile = Profile.load()
        self.selected = 0
        self.message = ""
        self.clicks = Clicks()

    def _buy(self, index: int) -> None:
        self.selected, self.message = index, ""
        key = KEYS[index]
        if self.profile.stock(key):
            audio.play("buy")
            return
        audio.play("deny")
        survivor = BY_NAME[self.profile.chosen]
        if self.profile.loadout.get(key, 0) >= room(survivor, key):
            self.message = f"{survivor.name} has no use for more of that"
        else:
            self.message = f"{NAMES[key]}: {SUPPLIES[key] - self.profile.tags} more dog tags needed"

    def _sell(self, index: int) -> None:
        self.selected, self.message = index, ""
        if self.profile.unstock(KEYS[index]):
            audio.play("ui_back")

    def _press(self, index: int) -> None:
        """A packed gun goes back on the shelf; anything else is bought."""
        if index < GUNS and KEYS[index] in self.profile.loadout:
            self._sell(index)
        else:
            self._buy(index)

    def _row(self, step: int) -> None:
        here = card(self.selected)
        rows = sorted({card(i).y for i in range(len(KEYS))})
        y = rows[(rows.index(here.y) + step) % len(rows)]
        self.selected = min((i for i in range(len(KEYS)) if card(i).y == y), key=lambda i: abs(card(i).x - here.x))

    def _leave(self) -> None:
        audio.play("ui_back")
        self.next = self.back()

    def handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_g):
                self._leave()
            elif event.key == pygame.K_RETURN:
                self._press(self.selected)
            elif event.key in (pygame.K_BACKSPACE, pygame.K_DELETE):
                self._sell(self.selected)
            elif event.key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
                audio.play("ui_move")
                step = -1 if event.key in (pygame.K_LEFT, pygame.K_a) else 1
                self.selected, self.message = (self.selected + step) % len(KEYS), ""
            elif event.key in (pygame.K_UP, pygame.K_w, pygame.K_DOWN, pygame.K_s):
                audio.play("ui_move")
                self.message = ""
                self._row(-1 if event.key in (pygame.K_UP, pygame.K_w) else 1)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 3):
            if event.button == 1 and BACK.collidepoint(event.pos):
                self._leave()
            for i in range(len(KEYS)):
                if card(i).collidepoint(event.pos):
                    if event.button == 3:
                        self._sell(i)
                    elif self.clicks.twice(i, pygame.time.get_ticks()):
                        self._press(i)
                    else:
                        self.selected, self.message = i, ""
                        audio.play("ui_move")

    def update(self, dt: float) -> None:
        pass

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(True)
        screen.fill(INK)
        middle, mouse = config.WIDTH // 2, pygame.mouse.get_pos()
        survivor = BY_NAME[self.profile.chosen]
        draw_text(screen, "STARTING GEAR", 60, (middle, 46), BONE, face="title")
        draw_text(screen, f"{self.profile.tags} dog tags. For your next run only, as {survivor.name}.", 26,
                  (middle, 94), AMBER)
        draw_text(screen, self.message or "Double-click to buy. Right click to sell back.", 22, (middle, 122),
                  ALERT if self.message else DIM)
        for i, key in enumerate(KEYS):
            rect, count, most = card(i), self.profile.loadout.get(key, 0), room(survivor, key)
            edge = AMBER if i == self.selected else BONE if rect.collidepoint(mouse) else EDGE
            plate(screen, rect, RAISED if count else PANEL, edge, 3 if i == self.selected else 2)
            picture = assets.icon(key, 150, 64)
            screen.blit(picture, picture.get_rect(center=(rect.centerx, rect.y + 46)))
            draw_text(screen, NAMES[key], 24, (rect.centerx, rect.y + 96))
            if not most:
                label, colour = "Comes with them", DIM
            elif i < GUNS and count:
                label, colour = "Packed", SICK
            else:
                label = f"{SUPPLIES[key]} tags" + (f" for {PACKS[key]}" if PACKS.get(key, 1) > 1 else "")
                colour = AMBER if self.profile.tags >= SUPPLIES[key] and count < most else DIM
            draw_text(screen, label, 26, (rect.centerx, rect.y + 130), colour)
            if i >= GUNS and count:
                draw_text(screen, f"x{count}", 30, (rect.right - 14, rect.y + 20), SICK, "midright")
        button(screen, BACK, "Back  (Esc)", "plain", mouse)
